"""The return state machine (plan §5.4).

Every change locks the order first, then reads the return, so a return and the payout job can
never act on the same money at once. Each waiting step has a deadline, so held money can't be
stuck for ever: `advance` moves a return on when its deadline passes.
"""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    OPEN_DISPUTE,
    OPEN_RETURN,
    Dispute,
    FulfilmentStatus,
    OrderItem,
    Remedy,
    Return,
    ReturnItem,
    ReturnReason,
    ReturnStatus,
    SellerOrder,
    SellerProfile,
    User,
)
from app.services import order_service, refund_service
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira, notify_admins

S = ReturnStatus
# Returns that never gave anything back leave their items free to return again only if the
# buyer withdrew (or never sent) them; a rejection or an adverse ruling is final.
RELEASES_ITEMS = (S.CANCELLED,)


def now() -> datetime:
    return datetime.now(UTC)


def _reference() -> str:
    return "RT-" + "".join(secrets.choice(order_service.REFERENCE_ALPHABET) for _ in range(8))


def open_return(so: SellerOrder) -> Return | None:
    return next((r for r in so.returns if r.status in OPEN_RETURN), None)


COMPENSATED = (Remedy.REFUND, Remedy.PARTIAL_REFUND)


def used_quantities(so: SellerOrder) -> dict[UUID, int]:
    """How many of each item are already in a return, or were paid for through a dispute."""
    used: dict[UUID, int] = {}
    disputed: list[Dispute] = [d for d in so.disputes if d.resolution in COMPENSATED]
    for d in disputed:
        for item in d.items:
            used[item.order_item_id] = used.get(item.order_item_id, 0) + item.quantity
    for r in so.returns:
        if r.status in RELEASES_ITEMS:
            continue
        for item in r.items:
            used[item.order_item_id] = used.get(item.order_item_id, 0) + item.quantity
    return used


def left_to_return(so: SellerOrder) -> dict[UUID, int]:
    used = used_quantities(so)
    return {i.id: i.quantity - used.get(i.id, 0) for i in so.items}


def return_by(so: SellerOrder, window_days: int) -> datetime | None:
    return so.delivered_at + timedelta(days=window_days) if so.delivered_at else None


def problem_with(so: SellerOrder, window_days: int) -> str | None:
    """Why a return can't be started on this order, if it can't."""
    if so.status not in (FulfilmentStatus.DELIVERED, FulfilmentStatus.COMPLETED):
        return "You can return items after they're delivered"
    if so.not_received_at:
        return "You reported this order as not received"
    if open_return(so):
        return "A return is already open for this order"
    if any(d.status in OPEN_DISPUTE for d in so.disputes):
        return "A problem report is open for this order"
    if so.status == FulfilmentStatus.COMPLETED or now() > return_by(so, window_days):
        return f"The {window_days}-day return window has closed"
    left = left_to_return(so)
    if not any(i.returnable and left[i.id] > 0 for i in so.items):
        return "Nothing in this order can be returned"
    return None


def actions(r: Return, viewer: str) -> list[str]:
    """`viewer`: buyer, seller or admin."""
    table = {
        "buyer": {
            S.REQUESTED: ["cancel"],
            S.APPROVED: ["sent", "cancel"],
            S.INSPECTION_FAILED: ["appeal"],
        },
        "seller": {
            S.REQUESTED: ["approve", "reject"],
            S.IN_TRANSIT: ["receive"],
            S.RECEIVED: ["inspect"],
        },
        "admin": {S.ESCALATED: ["resolve"]},
    }
    return table[viewer].get(r.status, [])


# ---------- transitions ----------


async def _move(
    session: AsyncSession,
    r: Return,
    status: ReturnStatus,
    actor_id: UUID | None,
    note: str | None = None,
    deadline: str | None = None,
) -> None:
    """Change state, record it, and start the next step's clock (`deadline`: a setting name)."""
    audit(session, "return", r.id, r.status.value, status.value, actor_id, note)
    r.status = status
    r.deadline_at = None
    if deadline:
        settings = await get_settings(session)
        unit = "hours" if deadline.endswith("_hours") else "days"
        r.deadline_at = now() + timedelta(**{unit: settings[deadline]})
    if status not in OPEN_RETURN:
        r.resolved_at = now()


async def _tell_buyer(session, outbox: Outbox, r: Return, title: str, body: str) -> None:
    await outbox.add(
        session,
        r.buyer_id,
        "return_update",
        title,
        body,
        f"/account/returns/{r.id}",
        group_key=f"return:{r.id}",
    )


async def _tell_seller(session, outbox: Outbox, r: Return, title: str, body: str) -> None:
    seller = await session.get(SellerProfile, r.seller_id)
    await outbox.add(
        session,
        seller.user_id,
        "return_update",
        title,
        body,
        f"/seller/returns/{r.id}",
        group_key=f"return:{r.id}",
    )


async def load(session: AsyncSession, return_id: UUID) -> tuple[Return, SellerOrder]:
    """The return and its seller order, with the order locked."""
    seller_order_id = await session.scalar(
        select(Return.seller_order_id).where(Return.id == return_id)
    )
    if seller_order_id is None:
        raise OrderError("Return not found", 404)
    so = await order_service.lock_seller_order(session, seller_order_id)
    return next(r for r in so.returns if r.id == return_id), so


def _require(r: Return, action: str, viewer: str) -> None:
    if action not in actions(r, viewer):
        raise OrderError("That isn't possible for this return any more")


async def request(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    seller_order_id: UUID,
    lines: dict[UUID, int],
    reason: ReturnReason,
    comment: str | None,
) -> Return:
    so = await order_service.lock_seller_order(session, seller_order_id)
    if so.order.buyer_id != buyer.id:
        raise OrderError("Order not found", 404)
    window = (await get_settings(session))["return_window_days"]
    if problem := problem_with(so, window):
        raise OrderError(problem)
    left = left_to_return(so)
    by_id = {i.id: i for i in so.items}
    for item_id, quantity in lines.items():
        item = by_id.get(item_id)
        if item is None:
            raise OrderError("That item isn't part of this order", 422)
        if not item.returnable:
            raise OrderError(f"The seller doesn't accept returns of {item.title}")
        if quantity > left[item_id]:
            raise OrderError(f"Only {left[item_id]} of {item.title} can be returned")
    amount = sum(by_id[i].unit_price * q for i, q in lines.items())
    r = Return(
        id=uuid4(),
        reference=_reference(),
        seller_order_id=so.id,
        buyer_id=buyer.id,
        seller_id=so.seller_id,
        status=S.REQUESTED,
        reason=reason,
        comment=comment,
        refund_amount=amount,
        items=[ReturnItem(order_item_id=i, quantity=q) for i, q in lines.items()],
    )
    hours = (await get_settings(session))["return_response_hours"]
    r.deadline_at = now() + timedelta(hours=hours)
    session.add(r)
    audit(session, "return", r.id, None, S.REQUESTED.value, buyer.id, comment)
    await session.flush()
    await _tell_seller(
        session,
        outbox,
        r,
        f"Return requested on {so.number}",
        f"{naira(amount)}. Answer within {hours} hours or it's approved. Your payout is held.",
    )
    return r


async def approve(
    session: AsyncSession,
    outbox: Outbox,
    r: Return,
    actor_id: UUID | None,
    instructions: str | None = None,
) -> None:
    _require(r, "approve", "seller")
    seller = await session.get(SellerProfile, r.seller_id)
    r.ship_to = {
        "name": seller.store_name,
        "phone": seller.phone,
        "address": seller.address,
        "city": seller.city,
        "state": seller.state,
        "instructions": instructions,
    }
    await _move(
        session,
        r,
        S.APPROVED,
        actor_id,
        None if actor_id else "Approved automatically: no reply from the seller",
        deadline="return_ship_days",
    )
    who = "The seller pays" if r.fault else "You pay"
    await _tell_buyer(
        session,
        outbox,
        r,
        "Return approved: send it back",
        f"Send it by {r.deadline_at:%d %b}. {who} the delivery for this return.",
    )
    if actor_id is None:
        await _tell_seller(
            session, outbox, r, f"{r.reference} approved automatically", "No reply in time."
        )


async def open_fault_return(
    session: AsyncSession,
    outbox: Outbox,
    so: SellerOrder,
    dispute: Dispute,
    actor_id: UUID,
) -> Return:
    """The seller's fault is settled: an approved return the seller pays delivery for."""
    by_id = {i.id: i for i in so.items}
    r = Return(
        id=uuid4(),
        reference=_reference(),
        seller_order_id=so.id,
        buyer_id=dispute.buyer_id,
        seller_id=so.seller_id,
        status=S.REQUESTED,
        reason=ReturnReason.FAULTY,
        comment=f"From problem report {dispute.reference}",
        fault=True,
        dispute_id=dispute.id,
        refund_amount=sum(by_id[i.order_item_id].unit_price * i.quantity for i in dispute.items),
        items=[
            ReturnItem(order_item_id=i.order_item_id, quantity=i.quantity) for i in dispute.items
        ],
    )
    session.add(r)
    audit(session, "return", r.id, None, S.REQUESTED.value, actor_id, r.comment)
    await session.flush()
    await approve(session, outbox, r, actor_id)
    return r


async def reject(
    session: AsyncSession, outbox: Outbox, r: Return, actor_id: UUID, note: str
) -> None:
    _require(r, "reject", "seller")
    r.seller_note = note
    await _move(session, r, S.REJECTED, actor_id, note)
    await _tell_buyer(session, outbox, r, "Return declined", note)


async def cancel(session: AsyncSession, outbox: Outbox, r: Return, actor_id: UUID) -> None:
    _require(r, "cancel", "buyer")
    await _move(session, r, S.CANCELLED, actor_id, "Cancelled by buyer")
    await _tell_seller(
        session, outbox, r, f"{r.reference} cancelled", "The buyer is keeping the items."
    )


async def mark_sent(
    session: AsyncSession,
    outbox: Outbox,
    r: Return,
    actor_id: UUID,
    carrier: str | None,
    tracking: str | None,
) -> None:
    _require(r, "sent", "buyer")
    r.carrier, r.tracking_number = carrier, tracking
    await _move(session, r, S.IN_TRANSIT, actor_id, carrier, deadline="return_receive_days")
    via = f" via {carrier}" if carrier else ""
    await _tell_seller(
        session,
        outbox,
        r,
        f"{r.reference} is on its way back",
        f"Sent{via}. Mark it received when it arrives.",
    )


async def receive(session: AsyncSession, outbox: Outbox, r: Return, actor_id: UUID) -> None:
    _require(r, "receive", "seller")
    await _move(session, r, S.RECEIVED, actor_id, deadline="return_inspect_days")
    await _tell_buyer(
        session, outbox, r, "The seller has your return", "They're checking the items."
    )


async def inspect(
    session: AsyncSession,
    outbox: Outbox,
    r: Return,
    so: SellerOrder,
    actor_id: UUID,
    passed: bool,
    note: str | None,
) -> None:
    _require(r, "inspect", "seller")
    if passed:
        await refund(session, outbox, r, so, actor_id, note)
        return
    if not note or len(note.strip()) < 5:
        raise OrderError("Say what's wrong with the returned items", 422)
    r.seller_note = note
    await _move(session, r, S.INSPECTION_FAILED, actor_id, note, deadline="return_appeal_days")
    await _tell_buyer(
        session,
        outbox,
        r,
        "The seller didn't accept the return",
        f"{note} If you disagree, ask Cartopia to review by {r.deadline_at:%d %b}.",
    )


async def _escalate(session: AsyncSession, outbox: Outbox, r: Return, actor_id, why: str) -> None:
    r.escalation = why
    await _move(session, r, S.ESCALATED, actor_id, why)
    await notify_admins(
        session, outbox, f"Return {r.reference} needs you", why, f"attention:{r.id}"
    )


async def appeal(
    session: AsyncSession, outbox: Outbox, r: Return, actor_id: UUID, note: str
) -> None:
    _require(r, "appeal", "buyer")
    r.appeal_note = note
    await _escalate(session, outbox, r, actor_id, "The buyer disputes the inspection")
    await _tell_seller(
        session, outbox, r, f"{r.reference} is being reviewed", "The buyer asked Cartopia to look."
    )


async def resolve(
    session: AsyncSession,
    outbox: Outbox,
    r: Return,
    so: SellerOrder,
    admin_id: UUID,
    give_refund: bool,
    reason: str,
) -> None:
    """An admin settles an escalated return."""
    _require(r, "resolve", "admin")
    r.admin_note = reason
    if give_refund:
        await refund(session, outbox, r, so, admin_id, reason)
        return
    await _move(session, r, S.CLOSED, admin_id, reason)
    await _tell_buyer(session, outbox, r, "Return closed", reason)
    await _tell_seller(session, outbox, r, f"{r.reference} closed", reason)


# ---------- the money ----------


async def _commission_share(session: AsyncSession, r: Return, so: SellerOrder) -> int:
    """The commission on the returned units. Computed against units refunded before, so returns
    of one line always add up to exactly its commission."""
    done = dict(
        (
            await session.execute(
                select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity))
                .join(Return, Return.id == ReturnItem.return_id)
                .where(Return.seller_order_id == so.id, Return.status == S.REFUNDED)
                .group_by(ReturnItem.order_item_id)
            )
        ).all()
    )
    items: dict[UUID, OrderItem] = {i.id: i for i in so.items}
    share = 0
    for line in r.items:
        item = items[line.order_item_id]
        before = int(done.get(item.id, 0))
        share += (
            item.commission_amount * (before + line.quantity) // item.quantity
            - item.commission_amount * before // item.quantity
        )
    return share


async def refund(
    session: AsyncSession,
    outbox: Outbox,
    r: Return,
    so: SellerOrder,
    actor_id: UUID | None,
    note: str | None,
) -> None:
    """Send the returned items' value back to the charges that took it, and take it (less the
    commission) out of what's held for the seller. A shortfall becomes the seller's debt."""
    r.refund_amount = await refund_service.give_back(
        session,
        so,
        r.refund_amount,
        f"Return {r.reference}",
        commission=await _commission_share(session, r, so),
        return_id=r.id,
    )
    await _move(session, r, S.REFUNDED, actor_id, note)
    await _tell_buyer(
        session,
        outbox,
        r,
        f"{naira(r.refund_amount)} is being refunded",
        "It goes back to your original payment method.",
    )
    await _tell_seller(
        session,
        outbox,
        r,
        f"{r.reference} refunded",
        f"{naira(r.refund_amount)} went back to the buyer.",
    )


# ---------- timers ----------


async def advance(session: AsyncSession, outbox: Outbox, r: Return) -> bool:
    """Move a return on if the current step's deadline has passed."""
    if r.deadline_at is None or r.deadline_at > now():
        return False
    if r.status == S.REQUESTED:
        await approve(session, outbox, r, None)
    elif r.status == S.APPROVED:
        await _move(session, r, S.CANCELLED, None, "Not sent back in time")
        await _tell_buyer(
            session, outbox, r, "Return cancelled", "It wasn't marked as sent in time."
        )
        await _tell_seller(session, outbox, r, f"{r.reference} cancelled", "It was never sent.")
    elif r.status == S.IN_TRANSIT:
        await _escalate(session, outbox, r, None, "The seller hasn't confirmed receiving it")
    elif r.status == S.RECEIVED:
        await _escalate(session, outbox, r, None, "The seller hasn't inspected it")
    elif r.status == S.INSPECTION_FAILED:
        await _move(session, r, S.CLOSED, None, "The inspection result wasn't disputed")
        await _tell_buyer(session, outbox, r, "Return closed", "No review was requested in time.")
    else:
        return False
    return True


def query():
    return select(Return).options(
        selectinload(Return.items).selectinload(ReturnItem.order_item),
        selectinload(Return.seller_order).selectinload(SellerOrder.seller),
        selectinload(Return.seller_order).selectinload(SellerOrder.order),
    )
