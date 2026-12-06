"""Viewing and paying a price-locked quote (plan §5.9)."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep, checkout_return_base
from app.api.v1.endpoints.checkout import open_payment, require_checkout_open, require_payments
from app.api.v1.endpoints.deals_common import finish, run
from app.core.rate_limit import enforce_rate_limit
from app.models import Message, Order, OrderStatus, Quote, QuoteStatus, SellerProfile, User
from app.schemas.commerce import CheckoutOut
from app.schemas.deals import CardProduct, InstalmentTerms, QuoteCheckoutIn, QuoteOut
from app.services import order_service, plans, quote_service
from app.services.platform import Outbox, get_settings

router = APIRouter(prefix="/quotes", tags=["deals"])


async def _visible(session, user: User, quote_id: UUID) -> Quote:
    """The quote, for its buyer or its seller. Anyone else gets a 404."""
    quote = await session.get(Quote, quote_id, populate_existing=True)
    if quote is None or not (
        quote.buyer_id == user.id
        or (user.seller_profile and quote.seller_id == user.seller_profile.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    return quote


async def _out(session, quote: Quote) -> QuoteOut:
    seller = await session.get(SellerProfile, quote.seller_id)
    card = (await session.get(Message, quote.message_id)).payload
    total = quote.unit_price * quote.quantity
    terms = None
    if quote.instalments:
        percent = await plans.fee_percent(session, seller)
        terms = InstalmentTerms(
            min_percent=plans.first_bounds(quote.min_first_percent)[0],
            max_percent=plans.first_bounds(quote.min_first_percent)[1],
            balance_due_days=quote.balance_due_days or plans.DEFAULT_BALANCE_DAYS,
            fee_percent=percent,
            fee_amount=plans.fee_amount(total, percent),
            grace_hours=(await get_settings(session))["instalment_grace_hours"],
        )
    order_id = await session.scalar(
        select(Order.id)
        .where(Order.quote_id == quote.id, Order.status != OrderStatus.CANCELLED)
        .limit(1)
    )
    current = quote.status
    if current == QuoteStatus.ACTIVE and quote.expires_at <= datetime.now(UTC):
        current = QuoteStatus.EXPIRED  # the timer just hasn't run yet
    return QuoteOut(
        id=quote.id,
        conversation_id=quote.conversation_id,
        status=current,
        source=quote.source,
        store_slug=seller.slug,
        store_name=seller.store_name,
        product=CardProduct.model_validate(card["product"]),
        variant_label=card["variant_label"],
        quantity=quote.quantity,
        unit_price=quote.unit_price,
        total=total,
        preorder=quote.preorder,
        lead_time_days=quote.lead_time_days,
        expires_at=quote.expires_at,
        instalments=terms,
        order_id=order_id,
    )


@router.get("/{quote_id}", response_model=QuoteOut)
async def get_quote(quote_id: UUID, user: CurrentUser, session: SessionDep):
    return await _out(session, await _visible(session, user, quote_id))


@router.post("/{quote_id}/checkout", response_model=CheckoutOut, status_code=201)
async def checkout(
    quote_id: UUID,
    body: QuoteCheckoutIn,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
):
    """Pay the quoted price, in full or as the first of two instalments."""
    await enforce_rate_limit(request, "checkout", str(user.id), 10)
    require_payments()
    await require_checkout_open(session)
    outbox = Outbox()
    order, payment = await run(
        order_service.create_quote_order(
            session,
            user,
            quote_id,
            body.address_id,
            body.expected_total,
            body.first_percent,
            body.expected_fee,
            outbox,
            body.first_amount,
        )
    )
    return await open_payment(session, user, order, payment, outbox, checkout_return_base(request))


@router.post("/{quote_id}/cancel", response_model=QuoteOut)
async def dismiss(quote_id: UUID, user: CurrentUser, session: SessionDep):
    """The buyer doesn't want it: free the held units."""
    quote = await _visible(session, user, quote_id)
    if quote.buyer_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the buyer can dismiss a quote")
    quote = await quote_service.lock(session, quote_id)
    if quote.status != QuoteStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This quote can't be dismissed now")
    outbox = Outbox()
    await quote_service.release(session, outbox, quote, QuoteStatus.CANCELLED)
    await finish(session, outbox)
    return await _out(session, await _visible(session, user, quote_id))
