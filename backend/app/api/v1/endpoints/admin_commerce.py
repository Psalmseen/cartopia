"""Admin: commission rules, platform settings and money problems that need a person."""

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, SessionDep
from app.core import box, queue
from app.core.storage import UploadRejected, storage, validate_upload
from app.models import (
    OPEN_DISPUTE,
    AuditLog,
    Category,
    CommissionRule,
    CommissionScope,
    Dispute,
    DisputeStatus,
    Order,
    Payment,
    PaymentStatus,
    Payout,
    PayoutAccount,
    PayoutStatus,
    Refund,
    RefundStatus,
    Return,
    ReturnStatus,
    SellerOrder,
    SellerProfile,
    VerificationStatus,
)
from app.schemas.commerce import (
    AttentionItem,
    CommissionRuleIn,
    CommissionRuleOut,
    CommissionTarget,
    ReasonIn,
    SettingsIO,
)
from app.services import order_service, payout_service, paystack, pilot
from app.services.platform import Outbox, audit, get_settings, save_settings

router = APIRouter(prefix="/admin", tags=["admin commerce"])


async def _rules_out(session, rules: list[CommissionRule]) -> list[CommissionRuleOut]:
    ids = [r.target_id for r in rules if r.target_id]
    names = dict(
        (
            await session.execute(select(Category.id, Category.name).where(Category.id.in_(ids)))
        ).all()
    )
    names.update(
        (
            await session.execute(
                select(SellerProfile.id, SellerProfile.store_name).where(SellerProfile.id.in_(ids))
            )
        ).all()
    )
    return [
        CommissionRuleOut(
            id=r.id,
            scope=r.scope,
            target_id=r.target_id,
            target_name="Everything (default)"
            if r.scope == CommissionScope.GLOBAL
            else names.get(r.target_id, "Removed"),
            percent=r.percent,
            flat_fee=r.flat_fee,
            created_at=r.created_at,
            ended_at=r.ended_at,
        )
        for r in rules
    ]


@router.get("/commission-rules", response_model=list[CommissionRuleOut])
async def list_rules(_: AdminUser, session: SessionDep):
    """Active rules first, then the history."""
    rules = await session.scalars(
        select(CommissionRule)
        .order_by(CommissionRule.ended_at.desc().nulls_first(), CommissionRule.created_at.desc())
        .limit(200)
    )
    return await _rules_out(session, list(rules))


@router.get("/commission-targets", response_model=list[CommissionTarget])
async def commission_targets(_: AdminUser, session: SessionDep, scope: CommissionScope):
    if scope == CommissionScope.CATEGORY:
        rows = await session.execute(select(Category.id, Category.name).order_by(Category.name))
    elif scope == CommissionScope.SELLER:
        rows = await session.execute(
            select(SellerProfile.id, SellerProfile.store_name)
            .where(SellerProfile.verification_status == VerificationStatus.VERIFIED)
            .order_by(SellerProfile.store_name)
        )
    else:
        return []
    return [CommissionTarget(id=i, name=n) for i, n in rows]


async def _active(session, scope: CommissionScope, target_id: UUID | None):
    return await session.scalar(
        select(CommissionRule)
        .where(
            CommissionRule.scope == scope,
            CommissionRule.target_id == target_id,
            CommissionRule.ended_at.is_(None),
        )
        .with_for_update()
    )


@router.post("/commission-rules", response_model=CommissionRuleOut, status_code=201)
async def set_rule(body: CommissionRuleIn, admin: AdminUser, session: SessionDep):
    """Replaces the active rule for this target. Past orders keep the rate they were made with."""
    if body.scope != CommissionScope.GLOBAL:
        model = Category if body.scope == CommissionScope.CATEGORY else SellerProfile
        if await session.get(model, body.target_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Target not found")
    if current := await _active(session, body.scope, body.target_id):
        current.ended_at = datetime.now(UTC)
        await session.flush()
    rule = CommissionRule(**body.model_dump(), created_by_id=admin.id)
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return (await _rules_out(session, [rule]))[0]


@router.delete("/commission-rules/{rule_id}", status_code=204)
async def end_rule(rule_id: UUID, _: AdminUser, session: SessionDep) -> None:
    rule = await session.get(CommissionRule, rule_id)
    if rule is None or rule.ended_at:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No active rule with that id")
    rule.ended_at = datetime.now(UTC)
    await session.commit()


@router.get("/settings", response_model=SettingsIO)
async def read_settings(_: AdminUser, session: SessionDep):
    return await get_settings(session)


@router.put("/settings", response_model=SettingsIO)
async def write_settings(body: SettingsIO, admin: AdminUser, session: SessionDep):
    try:
        await save_settings(session, body.model_dump(), admin.id)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    await session.commit()
    return await get_settings(session)


@router.get("/attention", response_model=list[AttentionItem])
async def attention(_: AdminUser, session: SessionDep):
    """Everything about money or delivery that's stuck."""
    items: list[AttentionItem] = []
    rows = await session.scalars(
        select(SellerOrder)
        .where(
            SellerOrder.not_received_at.is_not(None),
            # Reports made since disputes exist are handled there.
            ~SellerOrder.disputes.any(Dispute.status.in_(OPEN_DISPUTE)),
        )
        .limit(100)
    )
    items += [
        AttentionItem(
            kind="not_received",
            id=so.id,
            title=f"{so.number} not received",
            detail=so.not_received_note or "",
            amount=so.subtotal,
            created_at=so.not_received_at,
        )
        for so in rows
    ]
    disputes = await session.scalars(
        select(Dispute).where(Dispute.status == DisputeStatus.ESCALATED).limit(100)
    )
    items += [
        AttentionItem(
            kind="dispute",
            id=d.id,
            title=f"Problem report {d.reference} needs a decision",
            detail=d.escalation or "",
            amount=d.claim_amount,
            created_at=d.updated_at,
        )
        for d in disputes
    ]
    returns = await session.scalars(
        select(Return).where(Return.status == ReturnStatus.ESCALATED).limit(100)
    )
    items += [
        AttentionItem(
            kind="return",
            id=r.id,
            title=f"Return {r.reference} needs a decision",
            detail=" · ".join(filter(None, [r.escalation, r.appeal_note or r.seller_note])),
            amount=r.refund_amount,
            created_at=r.updated_at,
        )
        for r in returns
    ]
    payouts = await session.execute(
        select(Payout, SellerOrder.number)
        .join(SellerOrder, SellerOrder.id == Payout.seller_order_id)
        .where(Payout.status == PayoutStatus.FAILED)
        .limit(100)
    )
    items += [
        AttentionItem(
            kind="payout",
            id=p.id,
            title=f"Payout for {number} failed",
            detail=p.failure_reason or "",
            amount=p.amount,
            created_at=p.updated_at,
        )
        for p, number in payouts
    ]
    refunds = await session.execute(
        select(Refund, Order.reference)
        .join(Payment, Payment.id == Refund.payment_id)
        .join(Order, Order.id == Payment.order_id)
        .where(Refund.status == RefundStatus.FAILED)
        .limit(100)
    )
    items += [
        AttentionItem(
            kind="refund",
            id=r.id,
            title=f"Refund on {reference} failed",
            detail=r.last_error or "The provider reported a failure",
            amount=r.amount,
            created_at=r.updated_at,
        )
        for r, reference in refunds
    ]
    payments = await session.execute(
        select(Payment, Order.reference)
        .join(Order, Order.id == Payment.order_id)
        .where(Payment.status == PaymentStatus.MISMATCH)
        .limit(100)
    )
    items += [
        AttentionItem(
            kind="payment",
            id=p.id,
            title=f"Payment amount mismatch on {reference}",
            detail="Check this transaction in the Paystack dashboard",
            amount=p.amount,
            created_at=p.updated_at,
        )
        for p, reference in payments
    ]
    return sorted(items, key=lambda i: i.created_at)


async def _resolve_delivery(session, admin, seller_order_id: UUID, action) -> None:
    outbox = Outbox()
    so = await order_service.lock_seller_order(session, seller_order_id)
    try:
        if not so.not_received_at:
            raise order_service.OrderError("This order has no open delivery report")
        if any(d.status in OPEN_DISPUTE for d in so.disputes):
            raise order_service.OrderError("Decide this from the problem report")
        await action(so, outbox)
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    await session.commit()
    await outbox.send()


@router.post("/seller-orders/{seller_order_id}/mark-delivered", status_code=204)
async def admin_delivered(
    seller_order_id: UUID, body: ReasonIn, admin: AdminUser, session: SessionDep
) -> None:
    """The evidence shows it arrived: the payout clock starts again."""

    async def action(so, outbox):
        audit(session, "seller_order", so.id, so.status.value, "delivered", admin.id, body.reason)
        if so.status.value == "shipped":
            await order_service.mark_delivered(session, so, "admin", admin.id, outbox)
        else:
            so.delivery_confirmed_by = "admin"
            so.not_received_at = so.not_received_note = None

    await _resolve_delivery(session, admin, seller_order_id, action)


@router.post("/seller-orders/{seller_order_id}/refund", status_code=204)
async def admin_refund(
    seller_order_id: UUID, body: ReasonIn, admin: AdminUser, session: SessionDep
) -> None:
    async def action(so, outbox):
        await order_service.cancel_and_refund(session, so, admin.id, body.reason, outbox)

    await _resolve_delivery(session, admin, seller_order_id, action)
    await queue.enqueue("process_refunds")


@router.post("/payouts/{payout_id}/retry", status_code=204)
async def retry_payout(payout_id: UUID, admin: AdminUser, session: SessionDep) -> None:
    try:
        await payout_service.retry(session, payout_id, admin.id)
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    except paystack.PaymentError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from None
    await queue.enqueue("process_payouts")


@router.post("/refunds/{refund_id}/retry", status_code=204)
async def retry_refund(refund_id: UUID, admin: AdminUser, session: SessionDep) -> None:
    refund = await session.get(Refund, refund_id, with_for_update=True)
    if refund is None or refund.status != RefundStatus.FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only failed refunds can be retried")
    # A previous attempt may still exist at the provider: it's looked up before resending, and a
    # refund the provider reports as failed is sent afresh.
    audit(session, "refund", refund.id, "failed", "queued", admin.id, "retry")
    refund.status = RefundStatus.QUEUED
    refund.provider_id = None
    refund.attempts = 1
    await session.commit()
    await queue.enqueue("process_refunds")


# --- Sellers paid by hand (the platform's payment account can't send transfers) ---


class ManualPayout(BaseModel):
    id: UUID
    state: Literal["waiting", "needs_account", "failed"]
    has_receipt: bool = False
    seller_email: str
    store_name: str
    order_number: str
    amount: int
    bank_name: str
    account_name: str
    account_number: str | None = Field(description="Only shown to admins, here")
    created_at: datetime
    paid_at: datetime | None = None


class MarkPaidIn(BaseModel):
    reference: str | None = Field(default=None, max_length=120, description="Your bank's reference")


@router.get("/manual-payouts", response_model=list[ManualPayout])
async def manual_payouts(_: AdminUser, session: SessionDep) -> list[ManualPayout]:
    """What to pay by hand: payouts ready to send, ones stuck because the seller has no bank
    account (or the old Paystack attempt failed), and the last few done."""
    manual = await pilot.flag(session, "manual_payouts")
    load = (
        selectinload(Payout.seller).selectinload(SellerProfile.user),
        selectinload(Payout.seller_order),
    )

    async def fetch(*where, order=Payout.created_at, limit: int = 200) -> list[Payout]:
        query = select(Payout).where(*where).options(*load).order_by(order).limit(limit)
        return list(await session.scalars(query))

    waiting = await fetch(Payout.status == PayoutStatus.AWAITING_MANUAL)
    needs_account = (
        await fetch(Payout.status == PayoutStatus.AWAITING_ACCOUNT, Payout.amount > 0)
        if manual
        else []
    )
    failed = await fetch(Payout.status == PayoutStatus.FAILED, Payout.amount > 0) if manual else []
    everyone = [*waiting, *needs_account, *failed]
    accounts = {
        a.seller_id: a
        for a in await session.scalars(
            select(PayoutAccount).where(
                PayoutAccount.seller_id.in_({p.seller_id for p in everyone})
            )
        )
    }

    def out(p: Payout, state: str) -> ManualPayout:
        a = accounts.get(p.seller_id)
        return ManualPayout(
            id=p.id,
            state=state,
            seller_email=p.seller.user.email,
            store_name=p.seller.store_name,
            order_number=p.seller_order.number,
            amount=p.amount,
            bank_name=a.bank_name if a else "",
            account_name=a.account_name if a else "",
            account_number=box.unseal(a.account_number_enc) if a and state == "waiting" else None,
            created_at=p.created_at,
            paid_at=p.paid_at,
            has_receipt=p.receipt_key is not None,
        )

    return (
        [out(p, "waiting") for p in waiting]
        + [out(p, "needs_account") for p in needs_account]
        + [out(p, "failed") for p in failed]
    )


@router.post("/payouts/{payout_id}/mark-paid", status_code=204)
async def mark_payout_paid(
    payout_id: UUID, body: MarkPaidIn, admin: AdminUser, session: SessionDep
) -> None:
    try:
        await payout_service.mark_paid(session, payout_id, admin.id, body.reference)
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None


# --- Receipts for payouts made by hand, and the history of every payout ---


async def _hand_payout(session, payout_id: UUID) -> Payout:
    payout = await session.get(Payout, payout_id)
    if payout is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payout not found")
    return payout


@router.post("/payouts/{payout_id}/receipt", status_code=204)
async def upload_receipt(
    payout_id: UUID, admin: AdminUser, session: SessionDep, file: Annotated[UploadFile, File()]
) -> None:
    """Proof that a payout was sent by hand: a photo or PDF. Replaces an earlier one."""
    payout = await _hand_payout(session, payout_id)
    by_hand = payout.status == PayoutStatus.AWAITING_MANUAL or (
        payout.status == PayoutStatus.SUCCESS and payout.recipient_code is None
    )
    if not by_hand:
        raise HTTPException(status.HTTP_409_CONFLICT, "Receipts are for payouts made by hand")
    data = await file.read()
    try:
        content_type, ext = validate_upload(data)
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    old = payout.receipt_key
    payout.receipt_key = await asyncio.to_thread(
        storage.save, f"payout-receipts/{payout.id}", data, ext
    )
    payout.receipt_type = content_type
    payout.receipt_name = (file.filename or f"receipt.{ext}")[:255]
    audit(session, "payout", payout.id, None, "receipt_added", admin.id, payout.receipt_name)
    await session.commit()
    if old:
        await asyncio.to_thread(storage.delete, old)


@router.get("/payouts/{payout_id}/receipt", response_class=FileResponse)
async def download_receipt(payout_id: UUID, _: AdminUser, session: SessionDep) -> FileResponse:
    payout = await _hand_payout(session, payout_id)
    if not payout.receipt_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No receipt for this payout")
    path = await asyncio.to_thread(storage.path_for, payout.receipt_key)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File missing from storage")
    return FileResponse(
        path,
        media_type=payout.receipt_type,
        filename=payout.receipt_name,
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store"},
    )


class PayoutHistoryItem(BaseModel):
    id: UUID
    store_name: str
    order_number: str
    kind: Literal["final", "early", "fee"]
    amount: int
    paid_at: datetime
    method: Literal["hand", "paystack"]
    reference: str | None = Field(description="The bank reference the admin typed, if any")
    has_receipt: bool


class PayoutHistory(BaseModel):
    total_paid: int
    count: int
    items: list[PayoutHistoryItem]


@router.get("/payouts/history", response_model=PayoutHistory)
async def payout_history(
    _: AdminUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PayoutHistory:
    """Every payout that was actually paid, newest first, however it was sent."""
    paid = (Payout.status == PayoutStatus.SUCCESS, Payout.amount > 0, Payout.paid_at.is_not(None))
    totals = (
        await session.execute(
            select(func.coalesce(func.sum(Payout.amount), 0), func.count(Payout.id)).where(*paid)
        )
    ).one()
    rows = list(
        await session.scalars(
            select(Payout)
            .where(*paid)
            .options(selectinload(Payout.seller), selectinload(Payout.seller_order))
            .order_by(Payout.paid_at.desc(), Payout.id)
            .limit(limit)
            .offset(offset)
        )
    )
    notes = dict(
        (
            await session.execute(
                select(AuditLog.entity_id, AuditLog.note).where(
                    AuditLog.entity == "payout",
                    AuditLog.to_status == "paid_by_hand",
                    AuditLog.entity_id.in_([p.id for p in rows]),
                )
            )
        ).all()
    )
    return PayoutHistory(
        total_paid=int(totals[0]),
        count=int(totals[1]),
        items=[
            PayoutHistoryItem(
                id=p.id,
                store_name=p.seller.store_name,
                order_number=p.seller_order.number,
                kind=p.kind.value,
                amount=p.amount,
                paid_at=p.paid_at,
                method="paystack" if p.recipient_code else "hand",
                reference=notes.get(p.id),
                has_receipt=p.receipt_key is not None,
            )
            for p in rows
        ],
    )
