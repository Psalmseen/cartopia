"""The dispute state machine (plan §5.5).

Like returns, every change locks the order first. An open dispute holds the seller's money, so
every waiting step has a deadline.
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.storage import UploadRejected, sniff_video, storage
from app.models import (
    OPEN_DISPUTE,
    Dispute,
    DisputeEvidence,
    DisputeItem,
    DisputeMessage,
    DisputeReason,
    DisputeStatus,
    FulfilmentStatus,
    Party,
    Remedy,
    ReturnStatus,
    SellerOrder,
    SellerProfile,
    User,
)
from app.services import order_service, refund_service, return_service
from app.services.errors import OrderError
from app.services.image_service import process_chat_image
from app.services.platform import Outbox, audit, get_settings, naira, notify_admins

S = DisputeStatus
MAX_EVIDENCE = 10  # per dispute
NOT_DELIVERED = DisputeReason.NOT_DELIVERED


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Upload:
    """A checked photo or video, saved but not yet attached to a dispute."""

    key: str
    content_type: str
    size: int


def store_evidence(files: list[bytes], prefix: str) -> list[Upload]:
    """Check and save evidence files. Photos are re-encoded, which strips their location data.
    All or nothing: a bad file removes the ones already saved."""
    saved: list[Upload] = []
    try:
        for data in files:
            if video := sniff_video(data):
                if len(data) > settings.max_video_mb * 1024 * 1024:
                    raise UploadRejected(f"Videos must be {settings.max_video_mb} MB or smaller.")
                mime, ext = video
                saved.append(Upload(storage.save(prefix, data, ext), mime, len(data)))
            else:
                key = process_chat_image(data, prefix)
                saved.append(Upload(key, "image/webp", storage.path_for(key).stat().st_size))
    except UploadRejected:
        discard(saved)
        raise
    return saved


def discard(uploads: list[Upload]) -> None:
    for upload in uploads:
        storage.delete(upload.key)


# ---------- what can be disputed ----------


def open_dispute(so: SellerOrder) -> Dispute | None:
    return next((d for d in so.disputes if d.status in OPEN_DISPUTE), None)


def claimable(so: SellerOrder) -> dict[UUID, int]:
    """How many of each item can still be complained about: not already refunded."""
    gone: dict[UUID, int] = {}
    for d in so.disputes:
        if d.resolution in return_service.COMPENSATED:
            for line in d.items:
                gone[line.order_item_id] = gone.get(line.order_item_id, 0) + line.quantity
    for r in so.returns:
        if r.status == ReturnStatus.REFUNDED:
            for line in r.items:
                gone[line.order_item_id] = gone.get(line.order_item_id, 0) + line.quantity
    return {i.id: max(0, i.quantity - gone.get(i.id, 0)) for i in so.items}


def can_report_missing(so: SellerOrder) -> bool:
    """Shipped, or marked delivered by the timer, and the buyer hasn't got it."""
    auto = so.status == FulfilmentStatus.DELIVERED and so.delivery_confirmed_by == "auto"
    return (
        (so.status == FulfilmentStatus.SHIPPED or auto)
        and not so.not_received_at
        and not so.returns
        and open_dispute(so) is None
    )


def problem_with(so: SellerOrder, window_days: int) -> str | None:
    """Why a complaint about delivered items can't be opened, if it can't."""
    if so.status not in (FulfilmentStatus.DELIVERED, FulfilmentStatus.COMPLETED):
        return "You can report a problem once the order is delivered"
    if open_dispute(so) or so.not_received_at:
        return "A problem report is already open for this order"
    if return_service.open_return(so):
        return "Finish or cancel the open return first"
    deadline = return_service.return_by(so, window_days)
    if so.status == FulfilmentStatus.COMPLETED or now() > deadline:
        return f"Problems must be reported within {window_days} days of delivery"
    if not any(claimable(so).values()):
        return "Everything in this order has already been refunded"
    return None


def actions(d: Dispute, viewer: Party) -> list[str]:
    if viewer == Party.ADMIN:
        return ["resolve"] if d.status == S.ESCALATED else []
    if viewer == Party.SELLER:
        if d.status == S.AWAITING_SELLER:
            return ["accept", "propose", "reject"]
        if d.status == S.REPLACING and not d.replacement_sent_at:
            return ["send_replacement"]
        return []
    if d.status == S.AWAITING_SELLER:
        return ["withdraw"]
    if d.status == S.AWAITING_BUYER:
        return ["accept", "escalate", "withdraw"]
    if d.status == S.REPLACING:
        return (["confirm_replacement"] if d.replacement_sent_at else []) + ["escalate"]
    return []


def _require(d: Dispute, action: str, viewer: Party) -> None:
    if action not in actions(d, viewer):
        raise OrderError("That isn't possible for this report any more")


# ---------- plumbing ----------


async def _move(
    session: AsyncSession,
    d: Dispute,
    status: DisputeStatus,
    actor_id: UUID | None,
    note: str | None = None,
    deadline: str | None = None,
) -> None:
    audit(session, "dispute", d.id, d.status.value, status.value, actor_id, note)
    d.status = status
    d.deadline_at = None
    if deadline:
        value = (await get_settings(session))[deadline]
        unit = "hours" if deadline.endswith("_hours") else "days"
        d.deadline_at = now() + timedelta(**{unit: value})
    if status not in OPEN_DISPUTE:
        d.resolved_at = now()


async def _tell(session, outbox: Outbox, d: Dispute, who: Party, title: str, body: str) -> None:
    if who == Party.BUYER:
        user_id, url = d.buyer_id, f"/account/disputes/{d.id}"
    else:
        seller = await session.get(SellerProfile, d.seller_id)
        user_id, url = seller.user_id, f"/seller/disputes/{d.id}"
    await outbox.add(
        session, user_id, "dispute_update", title, body[:300], url, group_key=f"dispute:{d.id}"
    )


def query():
    return select(Dispute).options(
        selectinload(Dispute.items).selectinload(DisputeItem.order_item),
        selectinload(Dispute.messages),
        selectinload(Dispute.evidence),
        selectinload(Dispute.seller_order).selectinload(SellerOrder.seller),
        selectinload(Dispute.seller_order).selectinload(SellerOrder.order),
    )


async def load(session: AsyncSession, dispute_id: UUID) -> tuple[Dispute, SellerOrder]:
    """The dispute and its seller order, with the order locked."""
    seller_order_id = await session.scalar(
        select(Dispute.seller_order_id).where(Dispute.id == dispute_id)
    )
    if seller_order_id is None:
        raise OrderError("Report not found", 404)
    so = await order_service.lock_seller_order(session, seller_order_id)
    d = next(d for d in so.disputes if d.id == dispute_id)
    await session.refresh(d, ["messages", "evidence"])
    return d, so


# ---------- opening ----------


async def open_(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    seller_order_id: UUID,
    reason: DisputeReason,
    description: str,
    lines: dict[UUID, int],
    evidence: list[Upload],
) -> Dispute:
    so = await order_service.lock_seller_order(session, seller_order_id)
    if so.order.buyer_id != buyer.id:
        raise OrderError("Order not found", 404)
    values = await get_settings(session)
    by_id = {i.id: i for i in so.items}
    if reason == NOT_DELIVERED:
        if not can_report_missing(so):
            raise OrderError("You can only report an order that was shipped but hasn't arrived")
        lines = {i: q for i, q in claimable(so).items() if q}
    else:
        if problem := problem_with(so, values["return_window_days"]):
            raise OrderError(problem)
        if not evidence:
            raise OrderError("Add at least one photo or video showing the problem", 422)
        left = claimable(so)
        if not lines:
            raise OrderError("Choose what has the problem", 422)
        for item_id, quantity in lines.items():
            if item_id not in by_id:
                raise OrderError("That item isn't part of this order", 422)
            if quantity > left[item_id]:
                raise OrderError(f"Only {left[item_id]} of {by_id[item_id].title} can be reported")
    claim = sum(by_id[i].unit_price * q for i, q in lines.items())
    d = Dispute(
        id=uuid4(),
        reference="DS-"
        + "".join(secrets.choice(order_service.REFERENCE_ALPHABET) for _ in range(8)),
        seller_order_id=so.id,
        buyer_id=buyer.id,
        seller_id=so.seller_id,
        status=S.AWAITING_SELLER,
        reason=reason,
        description=description,
        claim_amount=claim,
        items=[DisputeItem(order_item_id=i, quantity=q) for i, q in lines.items()],
        evidence=[_evidence(u, buyer.id, Party.BUYER) for u in evidence],
        messages=[],
        deadline_at=now() + timedelta(hours=values["dispute_response_hours"]),
    )
    session.add(d)
    if reason == NOT_DELIVERED:  # no automatic delivery or payout while this is open
        so.not_received_at, so.not_received_note = now(), description[:500]
    audit(session, "dispute", d.id, None, S.AWAITING_SELLER.value, buyer.id, reason.value)
    await session.flush()
    hours = values["dispute_response_hours"]
    await _tell(
        session,
        outbox,
        d,
        Party.SELLER,
        f"Problem reported on {so.number}",
        f"Answer within {hours} hours or Cartopia decides. Your payout is held.",
    )
    return d


def _evidence(upload: Upload, user_id: UUID, party: Party) -> DisputeEvidence:
    return DisputeEvidence(
        uploader_id=user_id,
        party=party,
        storage_key=upload.key,
        content_type=upload.content_type,
        size_bytes=upload.size,
    )


def add_evidence(d: Dispute, user: User, party: Party, uploads: list[Upload]) -> None:
    if d.status not in OPEN_DISPUTE:
        raise OrderError("This report is closed")
    if len(d.evidence) + len(uploads) > MAX_EVIDENCE:
        raise OrderError(f"A report can have {MAX_EVIDENCE} files")
    d.evidence.extend(_evidence(u, user.id, party) for u in uploads)


async def say(
    session: AsyncSession, outbox: Outbox, d: Dispute, user: User, party: Party, body: str
) -> None:
    if d.status not in OPEN_DISPUTE:
        raise OrderError("This report is closed")
    d.messages.append(DisputeMessage(author_id=user.id, party=party, body=body))
    for other in (Party.BUYER, Party.SELLER):
        if other != party:
            await _tell(session, outbox, d, other, f"New message on {d.reference}", body)


# ---------- outcomes ----------


async def _arrived(session, outbox, so: SellerOrder, by: str, actor_id: UUID | None) -> None:
    """A "not delivered" report is over and the goods are with the buyer."""
    so.not_received_at = so.not_received_note = None
    if so.status == FulfilmentStatus.SHIPPED:
        await order_service.mark_delivered(session, so, by, actor_id, outbox)
    elif so.status == FulfilmentStatus.DELIVERED:
        so.delivery_confirmed_by = by


async def _apply(
    session: AsyncSession,
    outbox: Outbox,
    d: Dispute,
    so: SellerOrder,
    remedy: Remedy,
    amount: int | None,
    actor_id: UUID,
    note: str | None,
) -> None:
    """Settle in the buyer's favour."""
    d.resolution = remedy
    if remedy == Remedy.RETURN_REFUND:
        if d.reason == NOT_DELIVERED:
            raise OrderError("There's nothing to send back", 422)
        await _move(session, d, S.RESOLVED_BUYER, actor_id, note)
        await return_service.open_fault_return(session, outbox, so, d, actor_id)
        return
    if d.reason == NOT_DELIVERED:
        if remedy != Remedy.REFUND:
            raise OrderError("An order that never arrived is refunded in full", 422)
        d.resolved_amount = so.subtotal - await refund_service.refunded(session, so)
        await _move(session, d, S.RESOLVED_BUYER, actor_id, note)
        await order_service.cancel_and_refund(
            session, so, actor_id, f"Not delivered ({d.reference})", outbox
        )
        return
    if remedy == Remedy.PARTIAL_REFUND:
        if not amount or not 0 < amount < d.claim_amount:
            raise OrderError("A partial refund is less than the value of the items", 422)
    else:
        amount = d.claim_amount
    d.resolved_amount = await refund_service.give_back(
        session, so, amount, f"Problem report {d.reference}", dispute_id=d.id
    )
    await _move(session, d, S.RESOLVED_BUYER, actor_id, note)
    await _tell(
        session,
        outbox,
        d,
        Party.BUYER,
        f"{naira(d.resolved_amount)} is being refunded",
        "It goes back to your original payment method.",
    )


# ---------- seller ----------


async def seller_accept(session, outbox, d: Dispute, so: SellerOrder, actor_id: UUID) -> None:
    """ "You're right": send it back for a refund (or, if it never arrived, refund now)."""
    _require(d, "accept", Party.SELLER)
    remedy = Remedy.REFUND if d.reason == NOT_DELIVERED else Remedy.RETURN_REFUND
    await _apply(session, outbox, d, so, remedy, None, actor_id, "The seller accepted")
    await _tell(session, outbox, d, Party.BUYER, "The seller accepted your report", d.reference)


async def propose(
    session, outbox, d: Dispute, actor_id: UUID, remedy: Remedy, amount: int | None, note: str
) -> None:
    _require(d, "propose", Party.SELLER)
    if remedy == Remedy.PARTIAL_REFUND:
        if d.reason == NOT_DELIVERED:
            raise OrderError("An order that never arrived can't be partly refunded", 422)
        if not amount or not 0 < amount < d.claim_amount:
            raise OrderError("Offer less than the value of the items, or accept the report", 422)
    elif remedy == Remedy.REPLACEMENT:
        amount = None
    else:
        raise OrderError("To refund in full, accept the report", 422)
    d.proposal, d.proposal_amount, d.seller_note = remedy, amount, note
    await _move(session, d, S.AWAITING_BUYER, actor_id, note, deadline="dispute_buyer_days")
    what = "a replacement" if remedy == Remedy.REPLACEMENT else f"{naira(amount)} back"
    await _tell(session, outbox, d, Party.BUYER, f"The seller offers {what}", note)


async def reject(session, outbox, d: Dispute, actor_id: UUID, note: str) -> None:
    _require(d, "reject", Party.SELLER)
    d.proposal = d.proposal_amount = None
    d.seller_note = note
    await _move(session, d, S.AWAITING_BUYER, actor_id, note, deadline="dispute_buyer_days")
    await _tell(session, outbox, d, Party.BUYER, "The seller disagrees", note)


async def send_replacement(
    session, outbox, d: Dispute, actor_id: UUID, carrier: str | None, tracking: str | None
) -> None:
    _require(d, "send_replacement", Party.SELLER)
    d.replacement_carrier, d.replacement_tracking = carrier, tracking
    d.replacement_sent_at = now()
    await _move(session, d, S.REPLACING, actor_id, carrier, deadline="replacement_days")
    await _tell(
        session,
        outbox,
        d,
        Party.BUYER,
        "Your replacement is on its way",
        "Confirm when it arrives.",
    )


# ---------- buyer ----------


async def buyer_accept(session, outbox, d: Dispute, so: SellerOrder, actor_id: UUID) -> None:
    """Take the seller's offer, or accept their "no"."""
    _require(d, "accept", Party.BUYER)
    if d.proposal == Remedy.PARTIAL_REFUND:
        await _apply(
            session, outbox, d, so, d.proposal, d.proposal_amount, actor_id, "Offer accepted"
        )
    elif d.proposal == Remedy.REPLACEMENT:
        await _move(
            session, d, S.REPLACING, actor_id, "Offer accepted", deadline="replacement_days"
        )
    else:
        await _move(session, d, S.CLOSED, actor_id, "The buyer accepted the seller's answer")
        if d.reason == NOT_DELIVERED:
            await _arrived(session, outbox, so, "buyer", actor_id)
    await _tell(session, outbox, d, Party.SELLER, f"{d.reference}: the buyer accepted", d.reference)


async def escalate(session, outbox, d: Dispute, actor_id: UUID | None, why: str) -> None:
    if actor_id is not None:
        _require(d, "escalate", Party.BUYER)
    d.escalation = why
    await _move(session, d, S.ESCALATED, actor_id, why)
    await notify_admins(
        session, outbox, f"Problem report {d.reference} needs you", why, f"attention:{d.id}"
    )
    for who in (Party.BUYER, Party.SELLER):
        await _tell(session, outbox, d, who, f"{d.reference} is with Cartopia", why)


async def withdraw(session, outbox, d: Dispute, so: SellerOrder, actor_id: UUID) -> None:
    _require(d, "withdraw", Party.BUYER)
    await _move(session, d, S.CLOSED, actor_id, "Withdrawn by the buyer")
    if d.reason == NOT_DELIVERED:  # withdrawing it means it turned up
        await _arrived(session, outbox, so, "buyer", actor_id)
    await _tell(session, outbox, d, Party.SELLER, f"{d.reference} withdrawn", "No further action.")


async def confirm_replacement(
    session, outbox, d: Dispute, so: SellerOrder, actor_id: UUID | None
) -> None:
    if actor_id is not None:
        _require(d, "confirm_replacement", Party.BUYER)
    d.resolution = Remedy.REPLACEMENT
    await _move(session, d, S.RESOLVED_BUYER, actor_id, "Replacement received")
    if d.reason == NOT_DELIVERED:
        await _arrived(session, outbox, so, "buyer" if actor_id else "auto", actor_id)
    await _tell(session, outbox, d, Party.SELLER, f"{d.reference} resolved", "Replacement done.")


async def order_received(session, outbox, so: SellerOrder, actor_id: UUID) -> None:
    """The buyer confirmed receipt on the order page: a "not delivered" report is moot."""
    d = open_dispute(so)
    if d and d.reason == NOT_DELIVERED:
        await _move(session, d, S.CLOSED, actor_id, "The buyer received the order")
        await _tell(session, outbox, d, Party.SELLER, f"{d.reference} closed", "The order arrived.")


# ---------- admin ----------


async def resolve(
    session: AsyncSession,
    outbox: Outbox,
    d: Dispute,
    so: SellerOrder,
    admin_id: UUID,
    buyer_wins: bool,
    remedy: Remedy | None,
    amount: int | None,
    reason: str,
) -> None:
    _require(d, "resolve", Party.ADMIN)
    d.admin_note = reason
    if buyer_wins:
        if remedy is None or remedy == Remedy.REPLACEMENT:
            raise OrderError("Choose a refund, a partial refund or a return", 422)
        await _apply(session, outbox, d, so, remedy, amount, admin_id, reason)
    else:
        await _move(session, d, S.RESOLVED_SELLER, admin_id, reason)
        if d.reason == NOT_DELIVERED:
            await _arrived(session, outbox, so, "admin", admin_id)
    for who in (Party.BUYER, Party.SELLER):
        await _tell(session, outbox, d, who, f"Cartopia decided {d.reference}", reason)


# ---------- timers ----------


async def advance(session: AsyncSession, outbox: Outbox, d: Dispute, so: SellerOrder) -> bool:
    if d.deadline_at is None or d.deadline_at > now():
        return False
    if d.status == S.AWAITING_SELLER:
        await escalate(session, outbox, d, None, "The seller didn't answer in time")
    elif d.status == S.AWAITING_BUYER and d.proposal is None:
        await _move(session, d, S.CLOSED, None, "The seller's answer wasn't contested")
        if d.reason == NOT_DELIVERED:
            # Silence isn't proof of delivery: let the usual timer and report apply again.
            so.not_received_at = so.not_received_note = None
        await _tell(session, outbox, d, Party.BUYER, f"{d.reference} closed", "No reply in time.")
    elif d.status == S.AWAITING_BUYER:
        await escalate(session, outbox, d, None, "The buyer didn't answer the seller's offer")
    elif d.status == S.REPLACING and d.replacement_sent_at:
        await confirm_replacement(session, outbox, d, so, None)
    elif d.status == S.REPLACING:
        await escalate(session, outbox, d, None, "The replacement wasn't sent in time")
    else:
        return False
    return True
