"""Offers and counter-offers (plan §5.10)."""

from uuid import UUID

from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, SessionDep
from app.api.v1.endpoints.deals_common import finish, run
from app.core.rate_limit import enforce_rate_limit
from app.models import Offer
from app.schemas.deals import AcceptIn, CounterIn, DealResult, OfferIn
from app.services import offer_service
from app.services.platform import Outbox

router = APIRouter(prefix="/offers", tags=["deals"])


def _result(offer: Offer, quote_id: UUID | None = None) -> DealResult:
    return DealResult(
        conversation_id=offer.conversation_id,
        id=offer.id,
        status=offer.status.value,
        quote_id=quote_id,
    )


@router.post("", response_model=DealResult, status_code=201)
async def make_offer(body: OfferIn, request: Request, user: CurrentUser, session: SessionDep):
    await enforce_rate_limit(request, "offer", str(user.id), 10)
    outbox = Outbox()
    offer = await run(
        offer_service.create(
            session,
            outbox,
            user,
            body.variant_id,
            body.quantity,
            body.amount,
            body.instalments,
        )
    )
    await finish(session, outbox)
    return _result(offer)


@router.post("/{offer_id}/counter", response_model=DealResult, status_code=201)
async def counter(
    offer_id: UUID, body: CounterIn, request: Request, user: CurrentUser, session: SessionDep
):
    await enforce_rate_limit(request, "offer", str(user.id), 10)
    outbox = Outbox()
    offer = await run(
        offer_service.counter(
            session,
            outbox,
            user,
            offer_id,
            body.amount,
            body.instalments,
            body.balance_due_days,
            body.min_first_percent,
        )
    )
    await finish(session, outbox)
    return _result(offer)


@router.post("/{offer_id}/accept", response_model=DealResult)
async def accept(offer_id: UUID, body: AcceptIn, user: CurrentUser, session: SessionDep):
    outbox = Outbox()
    offer, quote = await run(
        offer_service.accept(
            session,
            outbox,
            user,
            offer_id,
            body.instalments,
            body.balance_due_days,
            body.min_first_percent,
        )
    )
    await finish(session, outbox)
    return _result(offer, quote.id)


@router.post("/{offer_id}/decline", response_model=DealResult)
async def decline(offer_id: UUID, user: CurrentUser, session: SessionDep):
    outbox = Outbox()
    offer = await run(offer_service.decline(session, outbox, user, offer_id))
    await finish(session, outbox)
    return _result(offer)


@router.post("/{offer_id}/withdraw", response_model=DealResult)
async def withdraw(offer_id: UUID, user: CurrentUser, session: SessionDep):
    outbox = Outbox()
    offer = await run(offer_service.withdraw(session, outbox, user, offer_id))
    await finish(session, outbox)
    return _result(offer)
