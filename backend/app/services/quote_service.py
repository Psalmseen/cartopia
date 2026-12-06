"""Price-locked quotes: what an accepted offer or a confirmed request turns into (plan §5.9)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import public_url
from app.models import (
    FulfilmentType,
    Order,
    ProductStatus,
    ProductVariant,
    Quote,
    QuoteSource,
    QuoteStatus,
    VerificationStatus,
)
from app.services import cart_service, plans, stock
from app.services.catalog_service import variant_label
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira

OPEN = (QuoteStatus.ACTIVE, QuoteStatus.CHECKOUT)


async def buyable(session: AsyncSession, buyer_id: UUID, variant_id: UUID | None) -> ProductVariant:
    """The variant, if this buyer can currently deal for it."""
    ids = [variant_id] if variant_id else []
    variant = (await cart_service.load_variants(session, ids)).get(variant_id)
    if variant is None:
        raise OrderError("That item no longer exists", 404)
    product = variant.product
    if (
        product.status != ProductStatus.ACTIVE
        or product.seller.verification_status != VerificationStatus.VERIFIED
        or not variant.is_active
    ):
        raise OrderError("That item is no longer available")
    if product.seller.user_id == buyer_id:
        raise OrderError("This is your own product")
    return variant


def check_stock(variant: ProductVariant, quantity: int) -> None:
    if variant.product.fulfilment_type == FulfilmentType.IN_STOCK:
        left = variant.stock_quantity or 0
        if quantity > left:
            raise OrderError(f"Only {left} left" if left else "Out of stock")


def card_payload(variant: ProductVariant, quantity: int) -> dict:
    """The parts of a chat card that describe the item (never the seller's hidden floor)."""
    product = variant.product
    return {
        "title": product.title,
        "product": {
            "slug": product.slug,
            "title": product.title,
            "thumb_url": public_url(product.images[0].key_thumb) if product.images else None,
        },
        "variant_id": str(variant.id),
        "variant_label": variant_label(variant.option_values, product.options),
        "quantity": quantity,
        "list_price": variant.price,
        "preorder": product.fulfilment_type == FulfilmentType.ON_REQUEST,
    }


async def lock(session: AsyncSession, quote_id: UUID) -> Quote | None:
    return await session.scalar(
        select(Quote)
        .where(Quote.id == quote_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def open_for(session: AsyncSession, buyer_id: UUID, variant_id: UUID) -> Quote | None:
    return await session.scalar(
        select(Quote)
        .where(Quote.buyer_id == buyer_id, Quote.variant_id == variant_id, Quote.status.in_(OPEN))
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def create(
    session: AsyncSession,
    outbox: Outbox,
    *,
    conversation_id: UUID,
    buyer_id: UUID,
    variant: ProductVariant,
    quantity: int,
    unit_price: int,
    source: QuoteSource,
    instalments: bool,
    balance_due_days: int | None,
    lead_time_days: int | None,
    sender_id: UUID,
    min_first_percent: int | None = None,
) -> Quote:
    """Lock a price for this buyer, holding in-stock units until it expires. Replaces any
    earlier unused quote for the same item."""
    previous = await open_for(session, buyer_id, variant.id)
    if previous is not None:
        if previous.status == QuoteStatus.CHECKOUT:
            raise OrderError("The buyer is paying for an earlier quote on this item")
        await release(session, outbox, previous, QuoteStatus.CANCELLED)
        await session.flush()
    product = variant.product
    preorder = product.fulfilment_type == FulfilmentType.ON_REQUEST
    if not preorder:
        await stock.reserve(session, [(variant.id, quantity, product.title)])
    settings = await get_settings(session)
    instalments = instalments and product.allow_instalments
    quote = Quote(
        id=uuid4(),
        conversation_id=conversation_id,
        buyer_id=buyer_id,
        seller_id=product.seller_id,
        variant_id=variant.id,
        quantity=quantity,
        unit_price=unit_price,
        source=source,
        preorder=preorder,
        lead_time_days=(lead_time_days or product.lead_time_days) if preorder else None,
        instalments=instalments,
        balance_due_days=plans.balance_days(balance_due_days, settings["max_balance_days"])
        if instalments
        else None,
        min_first_percent=plans.first_bounds(min_first_percent)[0] if instalments else None,
        holds_stock=not preorder,
        expires_at=datetime.now(UTC) + timedelta(hours=settings["quote_hours"]),
    )
    session.add(quote)
    message = await outbox.post_card(
        session,
        conversation_id,
        sender_id,
        "quote",
        {
            **card_payload(variant, quantity),
            "id": str(quote.id),
            "status": QuoteStatus.ACTIVE.value,
            "unit_price": unit_price,
            "instalments": quote.instalments,
            "balance_due_days": quote.balance_due_days,
            "min_first_percent": quote.min_first_percent,
            "lead_time_days": quote.lead_time_days,
            # A confirmed availability price on a negotiable item can still be haggled over.
            "can_offer": source == QuoteSource.AVAILABILITY and product.is_negotiable,
            "expires_at": quote.expires_at.isoformat(),
        },
    )
    quote.message_id = message.id
    await session.flush()
    audit(session, "quote", quote.id, None, "active", sender_id, naira(unit_price))
    return quote


async def release(session: AsyncSession, outbox: Outbox, quote: Quote, status: QuoteStatus) -> None:
    """End an unused quote (expired, dismissed or replaced) and free its units."""
    if quote.holds_stock:
        await stock.release(session, [(quote.variant_id, quote.quantity)])
        quote.holds_stock = False
    audit(session, "quote", quote.id, quote.status.value, status.value)
    quote.status = status
    await outbox.update_card(session, quote.message_id, status=status.value, order_id=None)


async def order_paid(session: AsyncSession, outbox: Outbox, order: Order) -> Quote | None:
    """The held units now belong to the order."""
    if order.quote_id is None:
        return None
    quote = await lock(session, order.quote_id)
    audit(session, "quote", quote.id, quote.status.value, "used", None, order.reference)
    quote.status = QuoteStatus.USED
    quote.holds_stock = False
    await outbox.update_card(session, quote.message_id, status="used", order_id=str(order.id))
    return quote


async def order_cancelled(session: AsyncSession, outbox: Outbox, order: Order) -> None:
    """An unpaid order gave up: the quote can be used again until it expires."""
    quote = await lock(session, order.quote_id)
    if quote is None or quote.status != QuoteStatus.CHECKOUT:
        return
    if quote.expires_at <= datetime.now(UTC):
        await release(session, outbox, quote, QuoteStatus.EXPIRED)
        return
    quote.status = QuoteStatus.ACTIVE
    await outbox.update_card(session, quote.message_id, status="active", order_id=None)
