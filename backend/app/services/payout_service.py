"""Releasing escrow to sellers through Paystack transfers (plan §5.11)."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    OPEN_DISPUTE,
    OPEN_RETURN,
    FulfilmentStatus,
    LedgerType,
    Payout,
    PayoutAccount,
    PayoutKind,
    PayoutStatus,
    SellerOrder,
    SellerProfile,
    VerificationStatus,
)
from app.services import ledger, paystack
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira, notify_admins, set_status

logger = logging.getLogger("cartopia.payouts")

OTP_MESSAGE = "Paystack asked for a one-time code. Turn off transfer OTP in the Paystack dashboard."


def new_reference() -> str:
    return f"ctpo-{uuid4().hex}"  # Paystack: 16-50 lowercase letters, digits, - or _


async def _recover_debt(session: AsyncSession, so: SellerOrder, amount: int, reference: str) -> int:
    """Repay what the seller owes from other orders (a refund after an early release) out of
    this payout. Returns how much was kept back."""
    debts = sorted(
        (value, order_id)
        for order_id, value in (await ledger.positions(session, so.seller_id)).items()
        if value < 0 and order_id != so.id
    )
    kept = 0
    for value, order_id in debts:
        take = min(-value, amount - kept)
        if take <= 0:
            break
        debtor = await session.get(SellerOrder, order_id)
        await ledger.record(
            session, so, LedgerType.DEBT_RECOVERY, -take, f"{reference}:{debtor.number}"
        )
        await ledger.record(session, debtor, LedgerType.DEBT_RECOVERY, take, reference)
        kept += take
    return kept


async def create(
    session: AsyncSession, so: SellerOrder, kind: PayoutKind, amount: int, outbox: Outbox
) -> Payout:
    """Turn held money into a payout, first recovering anything the seller owes."""
    # One payout at a time per seller, so a debt is never recovered twice. NO KEY: ledger rows
    # that merely reference the seller aren't blocked.
    await session.execute(
        select(SellerProfile.id)
        .where(SellerProfile.id == so.seller_id)
        .with_for_update(key_share=True)
    )
    reference = new_reference()
    amount = max(0, amount)
    kept = await _recover_debt(session, so, amount, reference) if amount else 0
    amount -= kept
    account = await session.get(PayoutAccount, so.seller_id)
    if amount == 0:  # nothing to send
        status = PayoutStatus.SUCCESS
    else:
        status = PayoutStatus.PENDING if account else PayoutStatus.AWAITING_ACCOUNT
    payout = Payout(
        seller_order_id=so.id,
        seller_id=so.seller_id,
        kind=kind,
        amount=amount,
        reference=reference,
        status=status,
        paid_at=datetime.now(UTC) if amount == 0 else None,
    )
    session.add(payout)
    await session.flush()
    if kept:
        await outbox.add(
            session,
            so.seller.user_id,
            "debt_recovered",
            f"{naira(kept)} kept from a payout",
            f"It repays money you owed from an earlier order. From {so.number}.",
            "/seller/payouts",
            group_key=f"debt:{payout.id}",
        )
    if status == PayoutStatus.AWAITING_ACCOUNT:
        await outbox.add(
            session,
            so.seller.user_id,
            "payout_account",
            "Add your bank account to get paid",
            f"{naira(amount)} from {so.number} is waiting for you.",
            "/seller/payouts",
            group_key="payout-account",
        )
    return payout


async def complete(session: AsyncSession, so: SellerOrder, outbox: Outbox) -> Payout:
    """The return window closed with nothing open: the held money becomes a payout."""
    if so.status != FulfilmentStatus.DELIVERED or so.not_received_at:
        raise OrderError("This order isn't ready to be completed")
    if any(r.status in OPEN_RETURN for r in so.returns):
        raise OrderError("A return is open: the money stays held")
    if any(d.status in OPEN_DISPUTE for d in so.disputes):
        raise OrderError("A dispute is open: the money stays held")
    set_status(session, so, FulfilmentStatus.COMPLETED, None)
    so.completed_at = datetime.now(UTC)
    return await create(
        session, so, PayoutKind.FINAL, await ledger.available(session, so.id), outbox
    )


async def release_early(session: AsyncSession, so: SellerOrder, outbox: Outbox) -> Payout | None:
    """A verified pre-order seller has bought the item: send part of what's held so they can
    pay their vendor (plan §5.11)."""
    percent = (await get_settings(session))["early_release_pct"]
    if so.seller.verification_status != VerificationStatus.VERIFIED:
        return None
    amount = await ledger.available(session, so.id) * percent // 100
    if amount <= 0:
        return None
    return await create(session, so, PayoutKind.EARLY, amount, outbox)


async def void_unsent(session: AsyncSession, so: SellerOrder, actor_id: UUID | None) -> None:
    """The order is being refunded: stop payouts that haven't left yet. One already on its way
    still arrives, and the seller then owes it back."""
    unsent = await session.scalars(
        select(Payout)
        .where(
            Payout.seller_order_id == so.id,
            Payout.status.in_(
                [PayoutStatus.PENDING, PayoutStatus.AWAITING_ACCOUNT, PayoutStatus.FAILED]
            ),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for payout in unsent:
        audit(session, "payout", payout.id, payout.status.value, "cancelled", actor_id)
        payout.status = PayoutStatus.CANCELLED


async def _lock(session: AsyncSession, **where) -> Payout | None:
    return await session.scalar(
        select(Payout)
        .filter_by(**where)
        .options(selectinload(Payout.seller_order), selectinload(Payout.seller))
        .with_for_update(of=Payout)
        .execution_options(populate_existing=True)
    )


async def _succeed(session, payout: Payout, outbox: Outbox) -> None:
    if payout.status == PayoutStatus.SUCCESS:
        return
    audit(session, "payout", payout.id, payout.status.value, "success", None, payout.reference)
    payout.status = PayoutStatus.SUCCESS
    payout.paid_at = datetime.now(UTC)
    payout.failure_reason = None
    await ledger.record(
        session, payout.seller_order, LedgerType.PAYOUT, -payout.amount, payout.reference
    )
    await outbox.add(
        session,
        payout.seller.user_id,
        "payout_sent",
        f"{naira(payout.amount)} sent to your bank",
        f"Payout for {payout.seller_order.number}.",
        "/seller/payouts",
        group_key=f"payout:{payout.id}",
    )


async def _fail(session, payout: Payout, reason: str, outbox: Outbox) -> None:
    audit(session, "payout", payout.id, payout.status.value, "failed", None, reason)
    payout.status = PayoutStatus.FAILED
    payout.failure_reason = reason[:300]
    await notify_admins(
        session,
        outbox,
        "Payout failed",
        f"{payout.seller_order.number}: {reason}",
        f"attention:{payout.id}",
    )


async def _apply(session, payout: Payout, state: str | None, outbox: Outbox) -> None:
    if state == "success":
        await _succeed(session, payout, outbox)
    elif state in ("failed", "reversed", "rejected", "abandoned", "blocked"):
        await _fail(session, payout, f"The bank transfer {state}", outbox)
    elif state == "otp":
        await _fail(session, payout, OTP_MESSAGE, outbox)
    else:
        payout.status = PayoutStatus.PROCESSING


async def process(session: AsyncSession, payout_id: UUID) -> None:
    """Send one pending payout. The same reference is used for every try of this transfer, and an
    unknown outcome is looked up before anything is sent again."""
    payout = await _lock(session, id=payout_id)
    if payout is None or payout.status != PayoutStatus.PENDING:
        await session.rollback()
        return
    outbox = Outbox()
    account = await session.get(PayoutAccount, payout.seller_id)
    if payout.amount == 0:
        await _succeed(session, payout, outbox)
    elif account is None:
        payout.status = PayoutStatus.AWAITING_ACCOUNT
    else:
        try:
            existing = await paystack.find_transfer(payout.reference) if payout.attempts else None
            if existing:
                await _apply(session, payout, existing.get("status"), outbox)
            else:
                payout.recipient_code = account.recipient_code
                payout.attempts += 1
                payout.status = PayoutStatus.PROCESSING
                await session.commit()  # record the intent before money moves
                payout = await _lock(session, id=payout_id)
                if payout.status != PayoutStatus.PROCESSING:
                    return
                result = await paystack.transfer(
                    payout.amount,
                    payout.recipient_code,
                    payout.reference,
                    f"Cartopia {payout.seller_order.number}",
                )
                await _apply(session, payout, result.get("status"), outbox)
        except paystack.PaymentError as e:
            if e.ambiguous:  # may or may not have gone: the reconcile job will find out
                payout.failure_reason = str(e)[:300]
            else:
                await _fail(session, payout, str(e), outbox)
    await session.commit()
    await outbox.send()


async def reconcile(session: AsyncSession, older_than: timedelta = timedelta(minutes=10)) -> int:
    """Resolve transfers stuck in processing (missed webhook, crash or timeout)."""
    cutoff = datetime.now(UTC) - older_than
    ids = list(
        await session.scalars(
            select(Payout.id).where(
                Payout.status == PayoutStatus.PROCESSING, Payout.updated_at <= cutoff
            )
        )
    )
    for payout_id in ids:
        payout = await _lock(session, id=payout_id)
        if payout is None or payout.status != PayoutStatus.PROCESSING:
            await session.rollback()
            continue
        outbox = Outbox()
        try:
            found = await paystack.find_transfer(payout.reference)
        except paystack.PaymentError:
            await session.rollback()
            continue
        if found is None:  # never reached the provider: safe to send, with the same reference
            payout.status = PayoutStatus.PENDING
        else:
            await _apply(session, payout, found.get("status"), outbox)
        await session.commit()
        await outbox.send()
    return len(ids)


async def transfer_event(session: AsyncSession, event: str, data: dict) -> None:
    """transfer.success / transfer.failed / transfer.reversed webhooks."""
    payout = await _lock(session, reference=str(data.get("reference") or ""))
    if payout is None:
        return
    outbox = Outbox()
    if event == "transfer.success":
        await _succeed(session, payout, outbox)
    elif payout.status == PayoutStatus.SUCCESS:
        if event == "transfer.reversed":  # the bank sent it back: we hold the money again
            await ledger.record(
                session,
                payout.seller_order,
                LedgerType.PAYOUT_REVERSAL,
                payout.amount,
                payout.reference,
            )
            await _fail(session, payout, "The bank reversed this transfer", outbox)
    elif payout.status not in (PayoutStatus.FAILED, PayoutStatus.CANCELLED):
        await _fail(session, payout, f"The bank transfer {event.split('.')[1]}", outbox)
    await session.commit()
    await outbox.send()


async def retry(session: AsyncSession, payout_id: UUID, admin_id: UUID) -> Payout:
    """Admin retry of a failed payout. Checks the old transfer first; only a confirmed failure
    gets a fresh reference."""
    payout = await _lock(session, id=payout_id)
    if payout is None:
        raise OrderError("Payout not found", 404)
    if payout.status != PayoutStatus.FAILED:
        raise OrderError("Only failed payouts can be retried")
    outbox = Outbox()
    found = await paystack.find_transfer(payout.reference)
    reversed_here = payout.paid_at is not None
    if found and found.get("status") == "success" and not reversed_here:
        await _succeed(session, payout, outbox)
    elif found and found.get("status") in ("pending", "received", "queued"):
        payout.status = PayoutStatus.PROCESSING
    else:
        if found is not None:  # the reference is used up
            payout.reference = new_reference()
            payout.attempts = 0
        account = await session.get(PayoutAccount, payout.seller_id)
        audit(session, "payout", payout.id, "failed", "pending", admin_id, "retry")
        payout.status = PayoutStatus.PENDING if account else PayoutStatus.AWAITING_ACCOUNT
        payout.failure_reason = None
        payout.paid_at = None
    await session.commit()
    await outbox.send()
    return payout


async def save_account(
    session: AsyncSession, seller: SellerProfile, bank_code: str, account_number: str
) -> PayoutAccount:
    """Verify the account with the provider, then store only what's needed to pay it."""
    banks = {b["code"]: b["name"] for b in await paystack.banks()}
    if bank_code not in banks:
        raise OrderError("Choose a bank from the list", 422)
    name = await paystack.resolve_account(account_number, bank_code)
    recipient = await paystack.create_recipient(name, account_number, bank_code)
    account = await session.get(PayoutAccount, seller.id)
    if account is None:
        account = PayoutAccount(seller_id=seller.id)
        session.add(account)
    account.bank_code = bank_code
    account.bank_name = banks[bank_code]
    account.account_name = name
    account.account_last4 = account_number[-4:]
    account.recipient_code = recipient
    await session.execute(
        update(Payout)
        .where(Payout.seller_id == seller.id, Payout.status == PayoutStatus.AWAITING_ACCOUNT)
        .values(status=PayoutStatus.PENDING)
    )
    return account
