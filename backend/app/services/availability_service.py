""" "Is it available?" and "may I pay in two parts?" requests (plan §5.9)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    EventType,
    FulfilmentType,
    Product,
    ProductStatus,
    PurchaseRequest,
    Quote,
    QuoteSource,
    RequestStatus,
    User,
)
from app.services import chat_service, quote_service
from app.services import recommendation_service as recommendations
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira


async def open_thread(session: AsyncSession, buyer: User, seller_slug: str) -> Conversation:
    """The buyer's thread with the store, locked, and not blocked."""
    try:
        conversation = await chat_service.start(session, buyer, seller_slug)
        p = await chat_service.participation(session, buyer, conversation.id, lock=True)
    except chat_service.ChatError as e:
        raise OrderError(e.detail, e.status) from None
    if p.blocked:
        raise OrderError("You can't send messages in this conversation.", 403)
    return p.conversation


async def lock_thread(session: AsyncSession, conversation_id: UUID) -> Conversation:
    """Deals in one thread change one at a time."""
    return await session.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def create(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    variant_id: UUID,
    quantity: int,
    instalments: bool,
    note: str | None,
) -> PurchaseRequest:
    variant = await quote_service.buyable(session, buyer.id, variant_id)
    product = variant.product
    preorder = product.fulfilment_type == FulfilmentType.ON_REQUEST
    if not preorder and not instalments:
        raise OrderError("This item is in stock: add it to your cart", 422)
    if instalments and not product.allow_instalments:
        raise OrderError("The seller doesn't take instalments for this item")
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
    hours = (await get_settings(session))["availability_response_hours"]
    request = PurchaseRequest(
        id=uuid4(),
        conversation_id=conversation.id,
        buyer_id=buyer.id,
        seller_id=product.seller_id,
        variant_id=variant.id,
        quantity=quantity,
        wants_instalments=instalments,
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
            "note": note,
            "expires_at": request.respond_by.isoformat(),
        },
    )
    request.message_id = message.id
    await outbox.chat(
        session,
        product.seller.user_id,
        conversation.id,
        "Is this available?" if preorder else "Instalment request",
        f"{quantity} x {product.title}",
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


async def confirm(
    session: AsyncSession,
    outbox: Outbox,
    seller: User,
    request_id: UUID,
    unit_price: int,
    lead_time_days: int | None,
    instalments: bool,
    balance_due_days: int | None,
) -> Quote:
    """Yes: lock today's price (it may differ from the listing) in a quote."""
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
    )
    request.status = RequestStatus.CONFIRMED
    request.quote_id = quote.id
    audit(session, "request", request.id, "pending", "confirmed", seller.id)
    await outbox.update_card(session, request.message_id, status="confirmed")
    await outbox.chat(
        session,
        request.buyer_id,
        request.conversation_id,
        f"Yes, it's available: {naira(unit_price)}",
        f"{variant.product.title}. The price is held for you: pay before it expires.",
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
