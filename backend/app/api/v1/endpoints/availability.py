"""Availability and instalment requests, and the seller's queue of things to answer."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, SellerUser, SessionDep
from app.api.v1.endpoints.deals_common import finish, run
from app.core.rate_limit import enforce_rate_limit
from app.models import (
    Conversation,
    Message,
    Offer,
    OfferStatus,
    PurchaseRequest,
    RequestStatus,
    User,
)
from app.schemas.deals import (
    ConfirmIn,
    DealCard,
    DealResult,
    DeclineIn,
    PoliciesIn,
    PoliciesOut,
    RequestIn,
    SellerRequestItem,
)
from app.services import availability_service, plans
from app.services.chat_service import buyer_display_name
from app.services.platform import Outbox, get_settings

router = APIRouter(tags=["deals"])


def _result(request: PurchaseRequest) -> DealResult:
    return DealResult(
        conversation_id=request.conversation_id,
        id=request.id,
        status=request.status.value,
        quote_id=request.quote_id,
    )


@router.post("/availability-requests", response_model=DealResult, status_code=201)
async def ask(body: RequestIn, request: Request, user: CurrentUser, session: SessionDep):
    """Ask a seller whether a pre-order item is available, or to pay in two instalments."""
    await enforce_rate_limit(request, "deal-request", str(user.id), 10)
    outbox = Outbox()
    row = await run(
        availability_service.create(
            session,
            outbox,
            user,
            body.variant_id,
            body.quantity,
            body.instalments,
            (body.note or "").strip() or None,
            body.offered_price,
        )
    )
    await finish(session, outbox)
    return _result(row)


@router.post("/availability-requests/{request_id}/cancel", response_model=DealResult)
async def cancel(request_id: UUID, user: CurrentUser, session: SessionDep):
    outbox = Outbox()
    row = await run(availability_service.cancel(session, outbox, user, request_id))
    await finish(session, outbox)
    return _result(row)


@router.post("/seller/availability-requests/{request_id}/confirm", response_model=DealResult)
async def confirm(request_id: UUID, body: ConfirmIn, user: SellerUser, session: SessionDep):
    """Available: lock the price (it may differ from the listing) in a quote."""
    outbox = Outbox()
    quote = await run(
        availability_service.confirm(
            session,
            outbox,
            user,
            request_id,
            body.unit_price,
            body.lead_time_days,
            body.instalments,
            body.balance_due_days,
            body.min_first_percent,
        )
    )
    await finish(session, outbox)
    return DealResult(
        conversation_id=quote.conversation_id,
        id=request_id,
        status=RequestStatus.CONFIRMED.value,
        quote_id=quote.id,
    )


@router.post("/seller/availability-requests/{request_id}/decline", response_model=DealResult)
async def decline(request_id: UUID, body: DeclineIn, user: SellerUser, session: SessionDep):
    outbox = Outbox()
    row = await run(
        availability_service.decline(
            session,
            outbox,
            user,
            request_id,
            (body.reason or "").strip() or None,
            body.alternative_slug,
        )
    )
    await finish(session, outbox)
    return _result(row)


@router.get("/seller/requests", response_model=list[SellerRequestItem])
async def waiting(user: SellerUser, session: SessionDep):
    """Requests and buyer offers waiting for this seller's answer, oldest first."""
    if user.seller_profile is None:
        return []
    items: list[tuple[str, PurchaseRequest | Offer]] = []
    for kind, model, where in (
        ("request", PurchaseRequest, [PurchaseRequest.status == RequestStatus.PENDING]),
        ("offer", Offer, [Offer.status == OfferStatus.OPEN, Offer.from_seller.is_(False)]),
    ):
        rows = await session.scalars(
            select(model).where(model.seller_id == user.seller_profile.id, *where).limit(100)
        )
        items += [(kind, row) for row in rows]
    cards = {
        m.id: m.payload
        for m in await session.scalars(
            select(Message).where(Message.id.in_([r.message_id for _, r in items]))
        )
    }
    buyers = {
        c.id: c.buyer
        for c in await session.scalars(
            select(Conversation)
            .where(Conversation.id.in_([r.conversation_id for _, r in items]))
            .options(selectinload(Conversation.buyer))
        )
    }
    return [
        SellerRequestItem(
            kind=kind,
            buyer_name=buyer_display_name(buyers[row.conversation_id]),
            conversation_id=row.conversation_id,
            created_at=row.created_at,
            card=DealCard.model_validate(cards[row.message_id]),
        )
        for kind, row in sorted(items, key=lambda i: i[1].created_at)
        if row.message_id in cards
    ]


# ---------- the seller's instalment policy ----------


async def _policies(session, user: User) -> PoliciesOut:
    seller = user.seller_profile
    if seller is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return PoliciesOut(
        cancellation_fee_pct=seller.cancellation_fee_pct,
        max_cancellation_fee_pct=(await get_settings(session))["max_cancellation_fee_pct"],
        applied_fee_pct=await plans.fee_percent(session, seller),
    )


@router.get("/seller/policies", response_model=PoliciesOut)
async def policies(user: SellerUser, session: SessionDep):
    return await _policies(session, user)


@router.put("/seller/policies", response_model=PoliciesOut)
async def save_policies(body: PoliciesIn, user: SellerUser, session: SessionDep):
    current = await _policies(session, user)
    if body.cancellation_fee_pct > current.max_cancellation_fee_pct:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The most you can keep is {current.max_cancellation_fee_pct}%",
        )
    user.seller_profile.cancellation_fee_pct = body.cancellation_fee_pct
    await session.commit()
    return await _policies(session, user)
