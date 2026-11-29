"""Seller payout bank account, earnings and fee preview (plan §5.7, §5.11)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.api.deps import SellerUser, SessionDep
from app.core import queue
from app.core.rate_limit import enforce_rate_limit
from app.core.security import verify_password
from app.models import (
    Category,
    FulfilmentStatus,
    Order,
    Payout,
    PayoutAccount,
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
from app.services import order_service, payout_service, paystack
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
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password isn't correct")
    try:
        account = await payout_service.save_account(
            session, seller, body.bank_code, body.account_number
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
    rows = (
        await session.execute(
            select(SellerOrder, Payout)
            .join(Order, Order.id == SellerOrder.order_id)
            .outerjoin(Payout, Payout.seller_order_id == SellerOrder.id)
            .where(SellerOrder.seller_id == seller.id, Order.paid_at.is_not(None))
            .order_by(Order.paid_at.desc())
            .limit(100)
        )
    ).all()
    open_states = (
        FulfilmentStatus.PAID,
        FulfilmentStatus.PROCESSING,
        FulfilmentStatus.SHIPPED,
        FulfilmentStatus.DELIVERED,
    )
    held = await session.scalar(
        select(
            func.coalesce(func.sum(SellerOrder.subtotal - SellerOrder.commission_total), 0)
        ).where(SellerOrder.seller_id == seller.id, SellerOrder.status.in_(open_states))
    )
    totals = dict(
        (
            await session.execute(
                select(Payout.status, func.sum(Payout.amount))
                .where(Payout.seller_id == seller.id)
                .group_by(Payout.status)
            )
        ).all()
    )
    paid = int(totals.pop(PayoutStatus.SUCCESS, 0) or 0)
    account = await session.get(PayoutAccount, seller.id)

    def row(so: SellerOrder, payout: Payout | None) -> PayoutRow:
        cancelled = so.status == FulfilmentStatus.CANCELLED
        return PayoutRow(
            id=payout.id if payout else None,
            seller_order_id=so.id,
            number=so.number,
            gross=so.subtotal,
            commission=0 if cancelled else so.commission_total,
            net=0 if cancelled else so.subtotal - so.commission_total,
            status=payout.status.value if payout else ("refunded" if cancelled else "held"),
            paid_at=payout.paid_at if payout else None,
        )

    return PayoutSummary(
        account=PayoutAccountOut.model_validate(account) if account else None,
        held=held,
        on_the_way=int(sum(v or 0 for v in totals.values())),
        paid=paid,
        rows=[row(so, p) for so, p in rows],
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
