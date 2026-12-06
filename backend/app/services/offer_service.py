"""Offers and counter-offers inside a chat (plan §5.10)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    EventType,
    FulfilmentType,
    Offer,
    OfferStatus,
    ProductVariant,
    PurchaseRequest,
    Quote,
    QuoteSource,
    QuoteStatus,
    RequestStatus,
    User,
)
from app.services import chat_service, quote_service
from app.services import recommendation_service as recommendations
from app.services.deal_threads import lock_thread, open_thread
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira

MAX_ROUNDS = 5
# Low offers allowed per item per day before the buyer has to wait: stops probing for the floor.
MAX_AUTO_DECLINES = 3


def _check_terms(
    variant: ProductVariant, amount: int, instalments: bool, confirmed_price: int | None = None
) -> None:
    """`confirmed_price`: the price the seller gave for a pre-order, which then caps the haggling
    instead of the listed one."""
    product = variant.product
    if not product.is_negotiable:
        raise OrderError("The price of this item isn't negotiable")
    if instalments and not product.allow_instalments:
        raise OrderError("The seller doesn't take instalments for this item")
    if confirmed_price is not None:
        if amount > confirmed_price:
            raise OrderError("That's above the seller's price", 422)
    elif amount > variant.price:
        raise OrderError("That's above the listed price", 422)


async def _too_many_low_offers(session: AsyncSession, buyer_id: UUID, variant_id: UUID) -> bool:
    recent = await session.scalar(
        select(func.count())
        .select_from(Offer)
        .where(
            Offer.buyer_id == buyer_id,
            Offer.variant_id == variant_id,
            Offer.status == OfferStatus.AUTO_DECLINED,
            Offer.created_at >= datetime.now(UTC) - timedelta(days=1),
        )
    )
    return recent >= MAX_AUTO_DECLINES


async def _place(
    session: AsyncSession,
    outbox: Outbox,
    *,
    conversation_id: UUID,
    buyer_id: UUID,
    sender: User,
    variant: ProductVariant,
    quantity: int,
    amount: int,
    from_seller: bool,
    instalments: bool,
    balance_due_days: int | None,
    round_: int,
    confirmed_price: int | None = None,
    lead_time_days: int | None = None,
    min_first_percent: int | None = None,
) -> Offer:
    """Store an offer and show its card. A buyer's offer below the seller's hidden floor is
    declined on the spot, without bothering the seller."""
    floor = variant.min_offer_price
    low = not from_seller and floor is not None and amount < floor
    if low and await _too_many_low_offers(session, buyer_id, variant.id):
        raise OrderError("You've made several low offers on this item. Try again tomorrow.", 429)
    hours = (await get_settings(session))["offer_hours"]
    offer = Offer(
        id=uuid4(),
        conversation_id=conversation_id,
        buyer_id=buyer_id,
        seller_id=variant.product.seller_id,
        variant_id=variant.id,
        quantity=quantity,
        amount=amount,
        from_seller=from_seller,
        instalments=instalments,
        balance_due_days=balance_due_days,
        min_first_percent=min_first_percent,
        confirmed_price=confirmed_price,
        lead_time_days=lead_time_days,
        round=round_,
        status=OfferStatus.AUTO_DECLINED if low else OfferStatus.OPEN,
        expires_at=datetime.now(UTC) + timedelta(hours=hours),
    )
    session.add(offer)
    message = await outbox.post_card(
        session,
        conversation_id,
        sender.id,
        "offer",
        {
            **quote_service.card_payload(variant, quantity),
            "id": str(offer.id),
            "status": offer.status.value,
            "unit_price": amount,
            "from_seller": from_seller,
            "instalments": instalments,
            "balance_due_days": balance_due_days,
            "min_first_percent": min_first_percent,
            "round": round_,
            "expires_at": offer.expires_at.isoformat(),
            "note": "Thanks, but the seller isn't taking offers this low." if low else None,
        },
    )
    offer.message_id = message.id
    await session.flush()
    if not low:
        recipient = buyer_id if from_seller else variant.product.seller.user_id
        await outbox.chat(
            session,
            recipient,
            conversation_id,
            f"{'Counter-offer' if round_ > 1 else 'Offer'}: {naira(amount)}",
            f"{quantity} x {variant.product.title}",
        )
    return offer


async def decline_low(
    session: AsyncSession,
    outbox: Outbox,
    *,
    conversation_id: UUID,
    buyer: User,
    variant: ProductVariant,
    quantity: int,
    amount: int,
    instalments: bool,
) -> Offer:
    """Record a price below the floor that came with an availability request."""
    return await _place(
        session,
        outbox,
        conversation_id=conversation_id,
        buyer_id=buyer.id,
        sender=buyer,
        variant=variant,
        quantity=quantity,
        amount=amount,
        from_seller=False,
        instalments=instalments,
        balance_due_days=None,
        round_=1,
    )


async def create(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    variant_id: UUID,
    quantity: int,
    amount: int,
    instalments: bool,
) -> Offer:
    """A new offer: on the listing, or on the price a seller confirmed for a pre-order."""
    variant = await quote_service.buyable(session, buyer.id, variant_id)
    conversation = await open_thread(session, buyer, variant.product.seller.slug)
    quote = await quote_service.open_for(session, buyer.id, variant.id)
    # Only a confirmed availability price can still be haggled over, and only before paying.
    if quote is not None and not (
        quote.source == QuoteSource.AVAILABILITY
        and quote.status == QuoteStatus.ACTIVE
        and quote.expires_at > datetime.now(UTC)
    ):
        raise OrderError("You already have a locked price for this item. Check your chat.")
    confirmed = quote.unit_price if quote else None
    _check_terms(variant, amount, instalments, confirmed)
    if confirmed is not None and amount == confirmed:
        raise OrderError("That's the seller's price: you can pay it without an offer", 422)
    if confirmed is None and amount == variant.price and not instalments:
        raise OrderError("That's the listed price: you can buy it without an offer", 422)
    quote_service.check_stock(variant, quantity)
    if variant.product.fulfilment_type == FulfilmentType.ON_REQUEST and await session.scalar(
        select(PurchaseRequest.id).where(
            PurchaseRequest.buyer_id == buyer.id,
            PurchaseRequest.variant_id == variant.id,
            PurchaseRequest.status == RequestStatus.PENDING,
        )
    ):
        raise OrderError(
            "Your availability request is waiting for a reply. Cancel it to send a new price."
        )
    waiting = await session.scalar(
        select(Offer.id).where(
            Offer.conversation_id == conversation.id, Offer.status == OfferStatus.OPEN
        )
    )
    if waiting:
        raise OrderError("There's already an offer waiting for an answer in this chat")
    await recommendations.record(
        session, buyer.id, EventType.OFFER_MADE, product_id=variant.product_id
    )
    return await _place(
        session,
        outbox,
        conversation_id=conversation.id,
        buyer_id=buyer.id,
        sender=buyer,
        variant=variant,
        quantity=quantity,
        amount=amount,
        from_seller=False,
        instalments=instalments,
        balance_due_days=None,
        round_=1,
        confirmed_price=confirmed,
        lead_time_days=quote.lead_time_days if quote else None,
    )


async def close_open(
    session: AsyncSession, outbox: Outbox, buyer_id: UUID, variant_id: UUID
) -> None:
    """The buyer is paying: offers still waiting on this item are no longer wanted."""
    offers = await session.scalars(
        select(Offer)
        .where(
            Offer.buyer_id == buyer_id,
            Offer.variant_id == variant_id,
            Offer.status == OfferStatus.OPEN,
        )
        .with_for_update()
    )
    for offer in offers.all():
        await _close(session, outbox, offer, OfferStatus.WITHDRAWN, buyer_id)


async def _open(session: AsyncSession, user: User, offer_id: UUID) -> tuple[Offer, bool]:
    """An open offer this user is party to, with its thread locked. Returns (offer, whether
    the user is the seller)."""
    row = (
        await session.execute(
            select(Offer.conversation_id, Offer.buyer_id, Offer.seller_id).where(
                Offer.id == offer_id
            )
        )
    ).first()
    is_seller = bool(row and user.seller_profile and row.seller_id == user.seller_profile.id)
    if row is None or not (is_seller or row.buyer_id == user.id):
        raise OrderError("Offer not found", 404)
    await lock_thread(session, row.conversation_id)
    offer = await session.get(Offer, offer_id, with_for_update=True, populate_existing=True)
    if offer.status != OfferStatus.OPEN:
        raise OrderError("This offer has already been answered")
    if offer.expires_at <= datetime.now(UTC):
        raise OrderError("This offer has expired")
    return offer, is_seller


async def _require_not_blocked(session: AsyncSession, user: User, offer: Offer) -> None:
    p = await chat_service.participation(session, user, offer.conversation_id)
    if p.blocked:
        raise OrderError("You can't send messages in this conversation.", 403)


def _require_recipient(offer: Offer, is_seller: bool) -> None:
    if offer.from_seller == is_seller:
        raise OrderError("This is your offer: the other side answers it")


async def _close(
    session: AsyncSession, outbox: Outbox, offer: Offer, status: OfferStatus, actor_id=None
) -> None:
    audit(session, "offer", offer.id, offer.status.value, status.value, actor_id)
    offer.status = status
    await outbox.update_card(session, offer.message_id, status=status.value)
    await session.flush()


async def counter(
    session: AsyncSession,
    outbox: Outbox,
    user: User,
    offer_id: UUID,
    amount: int,
    instalments: bool,
    balance_due_days: int | None,
    min_first_percent: int | None = None,
) -> Offer:
    offer, is_seller = await _open(session, user, offer_id)
    _require_recipient(offer, is_seller)
    await _require_not_blocked(session, user, offer)
    if offer.round >= MAX_ROUNDS:
        raise OrderError("You've reached the last round: accept or decline")
    variant = await quote_service.buyable(session, offer.buyer_id, offer.variant_id)
    _check_terms(variant, amount, instalments, offer.confirmed_price)
    if amount == offer.amount:
        raise OrderError("That's the same price: accept it instead", 422)
    if is_seller:
        # A seller can only grant instalments that were asked for.
        instalments = instalments and offer.instalments
        if instalments:
            cap = (await get_settings(session))["max_balance_days"]
            balance_due_days = min(balance_due_days or 14, cap)
    await _close(session, outbox, offer, OfferStatus.COUNTERED, user.id)
    return await _place(
        session,
        outbox,
        conversation_id=offer.conversation_id,
        buyer_id=offer.buyer_id,
        sender=user,
        variant=variant,
        quantity=offer.quantity,
        amount=amount,
        from_seller=is_seller,
        instalments=instalments,
        balance_due_days=balance_due_days if is_seller and instalments else None,
        min_first_percent=min_first_percent if is_seller and instalments else None,
        round_=offer.round + 1,
        confirmed_price=offer.confirmed_price,
        lead_time_days=offer.lead_time_days,
    )


async def accept(
    session: AsyncSession,
    outbox: Outbox,
    user: User,
    offer_id: UUID,
    instalments: bool,
    balance_due_days: int | None,
    min_first_percent: int | None = None,
) -> tuple[Offer, Quote]:
    """Agree the price: it becomes a quote the buyer pays from."""
    offer, is_seller = await _open(session, user, offer_id)
    _require_recipient(offer, is_seller)
    await _require_not_blocked(session, user, offer)
    variant = await quote_service.buyable(session, offer.buyer_id, offer.variant_id)
    if is_seller:  # approving the buyer's instalment request is the seller's choice
        approved, days = instalments and offer.instalments, balance_due_days
        first = min_first_percent
    else:  # the seller already set the terms in their counter
        approved, days = offer.instalments, offer.balance_due_days
        first = offer.min_first_percent
    quote = await quote_service.create(
        session,
        outbox,
        conversation_id=offer.conversation_id,
        buyer_id=offer.buyer_id,
        variant=variant,
        quantity=offer.quantity,
        unit_price=offer.amount,
        source=QuoteSource.OFFER,
        instalments=approved,
        balance_due_days=days,
        lead_time_days=offer.lead_time_days,
        sender_id=user.id,
        min_first_percent=first,
    )
    await _close(session, outbox, offer, OfferStatus.ACCEPTED, user.id)
    recipient = offer.buyer_id if is_seller else variant.product.seller.user_id
    await outbox.chat(
        session,
        recipient,
        offer.conversation_id,
        f"Offer accepted: {naira(offer.amount)}",
        variant.product.title
        + (
            ""
            if not offer.instalments or not is_seller
            else (
                ". Paying in 2 parts is allowed."
                if quote.instalments
                else ". Paying in 2 parts isn't available for this one."
            )
        ),
    )
    return offer, quote


async def decline(session: AsyncSession, outbox: Outbox, user: User, offer_id: UUID) -> Offer:
    offer, is_seller = await _open(session, user, offer_id)
    _require_recipient(offer, is_seller)
    await _close(session, outbox, offer, OfferStatus.DECLINED, user.id)
    recipient = (
        offer.buyer_id if is_seller else await chat_service.seller_user_id(session, offer.seller_id)
    )
    await outbox.chat(
        session, recipient, offer.conversation_id, "Offer declined", naira(offer.amount)
    )
    return offer


async def withdraw(session: AsyncSession, outbox: Outbox, user: User, offer_id: UUID) -> Offer:
    offer, is_seller = await _open(session, user, offer_id)
    if offer.from_seller != is_seller:
        raise OrderError("Only the person who made this offer can withdraw it")
    await _close(session, outbox, offer, OfferStatus.WITHDRAWN, user.id)
    return offer


async def expire(session: AsyncSession, outbox: Outbox, offer: Offer) -> bool:
    if offer.status != OfferStatus.OPEN or offer.expires_at > datetime.now(UTC):
        return False
    await _close(session, outbox, offer, OfferStatus.EXPIRED)
    return True
