""" "Is it available?" and "may I pay in two parts?" requests (plan §5.9)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    EventType,
    FulfilmentType,
    Offer,
    OfferStatus,
    Product,
    ProductStatus,
    PurchaseRequest,
    Quote,
    QuoteSource,
    RequestStatus,
    User,
)
from app.services import chat_service, offer_service, quote_service
from app.services import recommendation_service as recommendations
from app.services.deal_threads import lock_thread, open_thread
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira


async def create(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    variant_id: UUID,
    quantity: int,
    instalments: bool,
    note: str | None,
    offered_price: int | None = None,
) -> PurchaseRequest:
    """Ask the seller. A negotiable pre-order may name a price: one reply then settles both."""
    variant = await quote_service.buyable(session, buyer.id, variant_id)
    product = variant.product
    preorder = product.fulfilment_type == FulfilmentType.ON_REQUEST
    if not preorder and not instalments:
        raise OrderError("This item is in stock: add it to your cart", 422)
    if instalments and not product.allow_instalments:
        raise OrderError("The seller doesn't take instalments for this item")
    if offered_price is not None:
        if not preorder:
            raise OrderError("Make an offer on this item instead", 422)
        if not product.is_negotiable:
            raise OrderError("The price of this item isn't negotiable")
        if offered_price > variant.price:
            raise OrderError("That's above the listed price", 422)
        if offered_price == variant.price:
            offered_price = None
    quote_service.check_stock(variant, quantity)
    conversation = await open_thread(session, buyer, product.seller.slug)
    pending = await session.scalar(
        select(PurchaseRequest.id).where(
            PurchaseRequest.buyer_id == buyer.id,
            PurchaseRequest.variant_id == variant.id,
            PurchaseRequest.status == RequestStatus.PENDING,
        )
    )
    if pending:
        raise OrderError("You've already asked. The seller hasn't replied yet.")
    if await quote_service.open_for(session, buyer.id, variant.id):
        raise OrderError("You already have a locked price for this item. Check your chat.")
    if preorder and await session.scalar(
        select(Offer.id).where(
            Offer.buyer_id == buyer.id,
            Offer.variant_id == variant.id,
            Offer.status == OfferStatus.OPEN,
        )
    ):
        raise OrderError("Your offer on this item is still waiting for an answer")
    # Below the seller's hidden floor: still ask about availability, but without that price.
    too_low = (
        offered_price is not None
        and variant.min_offer_price is not None
        and offered_price < variant.min_offer_price
    )
    low_price = offered_price if too_low else None
    if too_low:
        offered_price = None
    hours = (await get_settings(session))["availability_response_hours"]
    request = PurchaseRequest(
        id=uuid4(),
        conversation_id=conversation.id,
        buyer_id=buyer.id,
        seller_id=product.seller_id,
        variant_id=variant.id,
        quantity=quantity,
        wants_instalments=instalments,
        offered_price=offered_price,
        note=note,
        respond_by=datetime.now(UTC) + timedelta(hours=hours),
    )
    session.add(request)
    await recommendations.record(
        session, buyer.id, EventType.AVAILABILITY_ASKED, product_id=product.id
    )
    message = await outbox.post_card(
        session,
        conversation.id,
        buyer.id,
        "request",
        {
            **quote_service.card_payload(variant, quantity),
            "id": str(request.id),
            "status": RequestStatus.PENDING.value,
            "instalments": instalments,
            "offered_price": offered_price,
            "note": note,
            "expires_at": request.respond_by.isoformat(),
        },
    )
    request.message_id = message.id
    if low_price is not None:
        # Recorded like any low offer, so the limit on probing for the floor covers both.
        await offer_service.decline_low(
            session,
            outbox,
            conversation_id=conversation.id,
            buyer=buyer,
            variant=variant,
            quantity=quantity,
            amount=low_price,
            instalments=instalments,
        )
    title = "Is this available?" if preorder else "Instalment request"
    if offered_price is not None:
        await recommendations.record(session, buyer.id, EventType.OFFER_MADE, product_id=product.id)
        title = f"Is this available at {naira(offered_price)}?"
    await outbox.chat(
        session, product.seller.user_id, conversation.id, title, f"{quantity} x {product.title}"
    )
    return request


async def _pending(session: AsyncSession, request_id: UUID) -> PurchaseRequest:
    conversation_id = await session.scalar(
        select(PurchaseRequest.conversation_id).where(PurchaseRequest.id == request_id)
    )
    if conversation_id is None:
        raise OrderError("Request not found", 404)
    await lock_thread(session, conversation_id)
    request = await session.get(
        PurchaseRequest, request_id, with_for_update=True, populate_existing=True
    )
    if request.status != RequestStatus.PENDING:
        raise OrderError(f"This request is already {request.status.value}")
    if request.respond_by <= datetime.now(UTC):
        raise OrderError("This request has expired")
    return request


async def for_seller(session: AsyncSession, seller: User, request_id: UUID) -> PurchaseRequest:
    owner = await session.scalar(
        select(PurchaseRequest.seller_id).where(PurchaseRequest.id == request_id)
    )
    if seller.seller_profile is None or owner != seller.seller_profile.id:
        raise OrderError("Request not found", 404)
    return await _pending(session, request_id)


def reply_summary(
    request: PurchaseRequest, unit_price: int, instalments: bool, min_first_percent: int | None
) -> str:
    """What the seller decided about the parts of the request, in words the buyer can't miss."""
    parts = []
    if request.offered_price is not None:
        if unit_price == request.offered_price:
            parts.append("Your price was accepted.")
        else:
            parts.append(
                f"Your price of {naira(request.offered_price)} wasn't accepted: "
                f"the price is {naira(unit_price)}."
            )
    if request.wants_instalments:
        if instalments:
            low = min_first_percent or 0
            parts.append(
                "Paying in 2 parts is allowed" + (f", with at least {low}% first." if low else ".")
            )
        else:
            parts.append("Paying in 2 parts isn't available for this one.")
    return " ".join(parts)


async def confirm(
    session: AsyncSession,
    outbox: Outbox,
    seller: User,
    request_id: UUID,
    unit_price: int,
    lead_time_days: int | None,
    instalments: bool,
    balance_due_days: int | None,
    min_first_percent: int | None = None,
) -> Quote:
    """Yes: lock today's price (it may differ from the listing) in a quote. Price and paying in
    two parts are the seller's separate decisions, and the buyer is told each one."""
    request = await for_seller(session, seller, request_id)
    variant = await quote_service.buyable(session, request.buyer_id, request.variant_id)
    instalments = instalments and request.wants_instalments
    if variant.product.fulfilment_type == FulfilmentType.IN_STOCK and not instalments:
        raise OrderError("Approve the instalments, or decline the request", 422)
    quote = await quote_service.create(
        session,
        outbox,
        conversation_id=request.conversation_id,
        buyer_id=request.buyer_id,
        variant=variant,
        quantity=request.quantity,
        unit_price=unit_price,
        source=QuoteSource.AVAILABILITY,
        instalments=instalments,
        balance_due_days=balance_due_days,
        lead_time_days=lead_time_days,
        sender_id=seller.id,
        min_first_percent=min_first_percent,
    )
    request.status = RequestStatus.CONFIRMED
    request.quote_id = quote.id
    audit(session, "request", request.id, "pending", "confirmed", seller.id)
    decisions = reply_summary(request, unit_price, quote.instalments, quote.min_first_percent)
    await outbox.update_card(
        session, request.message_id, status="confirmed", note=decisions or None
    )
    await outbox.chat(
        session,
        request.buyer_id,
        request.conversation_id,
        f"Yes, it's available: {naira(unit_price)}",
        f"{variant.product.title}. "
        + (f"{decisions} " if decisions else "")
        + "The price is held for you: pay before it expires.",
    )
    return quote


async def decline(
    session: AsyncSession,
    outbox: Outbox,
    seller: User,
    request_id: UUID,
    reason: str | None,
    alternative_slug: str | None,
) -> PurchaseRequest:
    request = await for_seller(session, seller, request_id)
    alternative = None
    if alternative_slug:
        product = await session.scalar(
            select(Product).where(
                Product.slug == alternative_slug,
                Product.seller_id == request.seller_id,
                Product.status == ProductStatus.ACTIVE,
            )
        )
        if product is None:
            raise OrderError("Choose one of your live products as the alternative", 422)
        alternative = {"slug": product.slug, "title": product.title}
    request.status = RequestStatus.DECLINED
    audit(session, "request", request.id, "pending", "declined", seller.id, reason)
    changes = {"status": "declined", "alternative": alternative}
    if reason:
        changes["note"] = reason
    await outbox.update_card(session, request.message_id, **changes)
    await outbox.chat(
        session,
        request.buyer_id,
        request.conversation_id,
        "Not available",
        reason or "The seller can't supply this one.",
    )
    return request


async def cancel(
    session: AsyncSession, outbox: Outbox, buyer: User, request_id: UUID
) -> PurchaseRequest:
    owner = await session.scalar(
        select(PurchaseRequest.buyer_id).where(PurchaseRequest.id == request_id)
    )
    if owner != buyer.id:
        raise OrderError("Request not found", 404)
    request = await _pending(session, request_id)
    request.status = RequestStatus.CANCELLED
    audit(session, "request", request.id, "pending", "cancelled", buyer.id)
    await outbox.update_card(session, request.message_id, status="cancelled")
    return request


# ---------- timers ----------


async def remind(session: AsyncSession, outbox: Outbox, request: PurchaseRequest) -> bool:
    """Halfway to the deadline, nudge the seller once."""
    halfway = request.created_at + (request.respond_by - request.created_at) / 2
    now = datetime.now(UTC)
    if (
        request.status != RequestStatus.PENDING
        or request.reminded_at
        or not halfway <= now < request.respond_by
    ):
        return False
    request.reminded_at = now
    conversation = await session.get(Conversation, request.conversation_id)
    seller_user_id = await chat_service.seller_user_id(session, conversation.seller_id)
    await outbox.chat(
        session,
        seller_user_id,
        conversation.id,
        "A buyer is waiting for your reply",
        "Confirm or decline their request before it expires.",
    )
    return True


async def expire(session: AsyncSession, outbox: Outbox, request: PurchaseRequest) -> bool:
    if request.status != RequestStatus.PENDING or request.respond_by > datetime.now(UTC):
        return False
    request.status = RequestStatus.EXPIRED
    audit(session, "request", request.id, "pending", "expired")
    await outbox.update_card(session, request.message_id, status="expired")
    await outbox.chat(
        session,
        request.buyer_id,
        request.conversation_id,
        "No reply from the seller",
        "Your request expired. Look at similar items.",
    )
    return True
