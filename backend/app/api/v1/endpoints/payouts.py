"""Seller payout bank account, earnings and fee preview (plan §5.7, §5.11)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import SellerUser, SessionDep
from app.core import queue
from app.core.rate_limit import enforce_rate_limit
from app.core.security import check_password
from app.models import (
    Category,
    FulfilmentStatus,
    Order,
    Payout,
    PayoutAccount,
    PayoutKind,
    PayoutStatus,
    SellerOrder,
    SellerProfile,
    User,
)
from app.schemas.commerce import (
    AccountIn,
    Bank,
    FeePreview,
    PayoutAccountOut,
    PayoutRow,
    PayoutSummary,
    ResolvedAccount,
    SaveAccountIn,
)
from app.services import ledger, order_service, payout_service, paystack, pilot
from app.services.email_service import send_email
from app.services.platform import commission_amount, commission_rate

router = APIRouter(prefix="/seller", tags=["payouts"])


def _seller(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return user.seller_profile


def _provider(e: paystack.PaymentError) -> HTTPException:
    code = status.HTTP_502_BAD_GATEWAY if e.ambiguous else status.HTTP_422_UNPROCESSABLE_CONTENT
    return HTTPException(code, str(e))


@router.get("/banks", response_model=list[Bank])
async def banks(_: SellerUser):
    try:
        rows = await paystack.banks()
    except paystack.PaymentError as e:
        raise _provider(e) from None
    return sorted(
        (Bank(name=b["name"], code=b["code"]) for b in rows), key=lambda b: b.name.lower()
    )


@router.post("/payout-account/resolve", response_model=ResolvedAccount)
async def resolve_account(body: AccountIn, request: Request, user: SellerUser):
    """Shows the account holder's name so the seller can check it before saving."""
    await enforce_rate_limit(request, "resolve-account", str(user.id), 10)
    try:
        name = await paystack.resolve_account(body.account_number, body.bank_code)
    except paystack.PaymentError as e:
        raise _provider(e) from None
    return ResolvedAccount(account_name=name)


@router.put("/payout-account", response_model=PayoutAccountOut)
async def save_account(
    body: SaveAccountIn, request: Request, user: SellerUser, session: SessionDep
):
    """Changing where money goes needs the password again, and the owner is emailed."""
    await enforce_rate_limit(request, "payout-account", str(user.id), 5)
    seller = _seller(user)
    if not await check_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password isn't correct")
    try:
        account = await payout_service.save_account(
            session,
            seller,
            body.bank_code,
            body.account_number,
            by_hand=await pilot.flag(session, "manual_payouts"),
        )
    except paystack.PaymentError as e:
        raise _provider(e) from None
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    await session.commit()
    await session.refresh(account)
    await send_email(
        user.email,
        "Your Cartopia payout account changed",
        f"Payouts for {seller.store_name} now go to {account.bank_name}, account ending "
        f"{account.account_last4} ({account.account_name}).\n\nIf you didn't do this, change "
        "your password now and contact support.\n\n— Cartopia",
    )
    await queue.enqueue("process_payouts")
    return account


@router.get("/payouts", response_model=PayoutSummary)
async def payouts(user: SellerUser, session: SessionDep):
    seller = _seller(user)
    orders = list(
        await session.scalars(
            select(SellerOrder)
            .join(Order, Order.id == SellerOrder.order_id)
            .where(SellerOrder.seller_id == seller.id, Order.paid_at.is_not(None))
            .options(selectinload(SellerOrder.payouts))
            .order_by(Order.paid_at.desc())
            .limit(100)
        )
    )
    positions = await ledger.positions(session, seller.id)
    totals = dict(
        (
            await session.execute(
                select(Payout.status, func.sum(Payout.amount))
                .where(Payout.seller_id == seller.id, Payout.status != PayoutStatus.CANCELLED)
                .group_by(Payout.status)
            )
        ).all()
    )
    paid = int(totals.pop(PayoutStatus.SUCCESS, 0) or 0)
    account = await session.get(PayoutAccount, seller.id)

    def row(so: SellerOrder) -> PayoutRow:
        sent = [p for p in so.payouts if p.status != PayoutStatus.CANCELLED]
        refunded = so.status == FulfilmentStatus.CANCELLED
        final = [p for p in sent if p.kind != PayoutKind.EARLY]
        # A cancelled order with a fee payout isn't simply "refunded".
        unpaid = "refunded" if refunded else "held"
        state = final[-1].status.value if final else unpaid
        fee_kept = sum(p.amount for p in sent if p.kind == PayoutKind.FEE)
        return PayoutRow(
            seller_order_id=so.id,
            number=so.number,
            gross=so.subtotal,
            commission=0 if refunded else so.commission_total,
            net=fee_kept if refunded else so.subtotal - so.commission_total,
            early=sum(p.amount for p in sent if p.kind == PayoutKind.EARLY),
            status=state,
            paid_at=final[-1].paid_at if final else None,
        )

    return PayoutSummary(
        account=PayoutAccountOut.model_validate(account) if account else None,
        held=sum(v for v in positions.values() if v > 0),
        on_the_way=int(sum(v or 0 for v in totals.values())),
        paid=paid,
        owed=-sum(v for v in positions.values() if v < 0),
        rows=[row(so) for so in orders],
    )


@router.get("/fee-preview", response_model=FeePreview)
async def fee_preview(
    user: SellerUser,
    session: SessionDep,
    price: Annotated[int, Query(gt=0, le=1_000_000_000_00)],
    category_id: UUID,
):
    """ "You'll receive ₦X after fees" for the product editor."""
    seller = _seller(user)
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    percent, flat = await commission_rate(session, seller.id, category.id, category.parent_id)
    fee = commission_amount(price, percent, flat)
    return FeePreview(percent=percent, flat_fee=flat, commission=fee, you_receive=price - fee)
