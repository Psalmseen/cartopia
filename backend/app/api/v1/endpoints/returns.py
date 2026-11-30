"""Returns for buyers, sellers and admins (plan §5.4)."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SellerUser, SessionDep
from app.api.v1.endpoints.deals_common import finish, run
from app.core import queue
from app.core.rate_limit import enforce_rate_limit
from app.core.storage import public_url
from app.models import (
    OPEN_RETURN,
    AuditLog,
    Order,
    Refund,
    RefundStatus,
    Return,
    SellerOrder,
    User,
    UserRole,
)
from app.schemas.returns import (
    ApproveIn,
    InspectIn,
    NoteIn,
    ResolveReturnIn,
    ReturnableItem,
    ReturnEvent,
    ReturnIn,
    ReturnItemOut,
    ReturnOptions,
    ReturnOut,
    ReturnSummary,
    SentIn,
    ShipTo,
)
from app.services import order_service, return_service
from app.services.chat_service import buyer_display_name
from app.services.platform import Outbox, get_settings

router = APIRouter(tags=["returns"])


def _thumb(key: str | None) -> str | None:
    return public_url(key) if key else None


def _summary(r: Return) -> dict:
    so = r.seller_order
    return {
        "id": r.id,
        "reference": r.reference,
        "status": r.status,
        "seller_order_id": so.id,
        "order_id": so.order_id,
        "order_number": so.number,
        "store_name": so.seller.store_name,
        "refund_amount": r.refund_amount,
        "created_at": r.created_at,
        "deadline_at": r.deadline_at,
        "items": [
            ReturnItemOut(
                title=line.order_item.title,
                variant_label=line.order_item.variant_label,
                product_slug=line.order_item.product_slug,
                thumb_url=_thumb(line.order_item.thumb_key),
                unit_price=line.order_item.unit_price,
                quantity=line.quantity,
            )
            for line in r.items
        ],
    }


async def _summaries(session, where, limit: int = 100) -> list[ReturnSummary]:
    rows = list(
        await session.scalars(
            return_service.query().where(*where).order_by(Return.created_at.desc()).limit(limit)
        )
    )
    buyers = {
        u.id: u
        for u in await session.scalars(select(User).where(User.id.in_([r.buyer_id for r in rows])))
    }
    return [
        ReturnSummary(**_summary(r), buyer_name=buyer_display_name(buyers[r.buyer_id]))
        for r in rows
    ]


def _viewer(user: User, r: Return) -> str:
    """Which side of this return the user is on. Anyone else gets a 404."""
    if r.buyer_id == user.id:
        return "buyer"
    if user.seller_profile and r.seller_id == user.seller_profile.id:
        return "seller"
    if user.has_role(UserRole.ADMIN):
        return "admin"
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Return not found")


async def _detail(session, user: User, return_id: UUID) -> ReturnOut:
    r = await session.scalar(
        return_service.query()
        .where(Return.id == return_id)
        .execution_options(populate_existing=True)
    )
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Return not found")
    viewer = _viewer(user, r)
    buyer = await session.get(User, r.buyer_id)
    refunds = list(await session.scalars(select(Refund.status).where(Refund.return_id == r.id)))
    refund_status = None
    for state in (RefundStatus.FAILED, RefundStatus.QUEUED, RefundStatus.PROCESSING):
        if state in refunds:
            refund_status = state
            break
    else:
        refund_status = RefundStatus.PROCESSED if refunds else None
    events = await session.scalars(
        select(AuditLog)
        .where(AuditLog.entity == "return", AuditLog.entity_id == r.id)
        .order_by(AuditLog.id)
    )
    return ReturnOut(
        **_summary(r),
        buyer_name=buyer_display_name(buyer),
        reason=r.reason,
        comment=r.comment,
        fault=r.fault,
        dispute_id=r.dispute_id,
        ship_to=ShipTo(**r.ship_to) if r.ship_to else None,
        carrier=r.carrier,
        tracking_number=r.tracking_number,
        seller_note=r.seller_note,
        appeal_note=r.appeal_note,
        admin_note=r.admin_note,
        refund_status=refund_status,
        timeline=[ReturnEvent(status=e.to_status, at=e.created_at, note=e.note) for e in events],
        actions=return_service.actions(r, viewer),
    )


async def _party(session, user: User, return_id: UUID, side: str) -> None:
    """404 unless this user is the return's buyer (or seller)."""
    r = await session.get(Return, return_id)
    mine = r is not None and (
        r.buyer_id == user.id
        if side == "buyer"
        else bool(user.seller_profile and r.seller_id == user.seller_profile.id)
    )
    if not mine:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Return not found")


async def _act(session, user: User, return_id: UUID, action) -> ReturnOut:
    outbox = Outbox()
    r, so = await run(return_service.load(session, return_id))
    await run(action(outbox, r, so))
    await finish(session, outbox)
    await queue.enqueue("process_refunds")
    return await _detail(session, user, return_id)


# ---------- buyer ----------


@router.get("/me/seller-orders/{seller_order_id}/return-options", response_model=ReturnOptions)
async def options(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    owner = await session.scalar(
        select(Order.buyer_id)
        .join(SellerOrder, SellerOrder.order_id == Order.id)
        .where(SellerOrder.id == seller_order_id)
    )
    if owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    order_id = await session.scalar(
        select(SellerOrder.order_id).where(SellerOrder.id == seller_order_id)
    )
    order = await order_service.load_order(session, order_id)
    so = next(s for s in order.seller_orders if s.id == seller_order_id)
    window = (await get_settings(session))["return_window_days"]
    left = return_service.left_to_return(so)
    return ReturnOptions(
        seller_order_id=so.id,
        order_id=order.id,
        number=so.number,
        store_name=so.seller.store_name,
        return_by=return_service.return_by(so, window),
        problem=return_service.problem_with(so, window),
        items=[
            ReturnableItem(
                order_item_id=i.id,
                title=i.title,
                variant_label=i.variant_label,
                thumb_url=_thumb(i.thumb_key),
                unit_price=i.unit_price,
                quantity=left[i.id],
                returnable=i.returnable,
            )
            for i in so.items
        ],
    )


@router.post("/returns", response_model=ReturnOut, status_code=201)
async def start(body: ReturnIn, request: Request, user: CurrentUser, session: SessionDep):
    await enforce_rate_limit(request, "return", str(user.id), 10)
    outbox = Outbox()
    r = await run(
        return_service.request(
            session,
            outbox,
            user,
            body.seller_order_id,
            {line.order_item_id: line.quantity for line in body.items},
            body.reason,
            (body.comment or "").strip() or None,
        )
    )
    await finish(session, outbox)
    return await _detail(session, user, r.id)


@router.get("/me/returns", response_model=list[ReturnSummary])
async def mine(user: CurrentUser, session: SessionDep):
    return await _summaries(session, [Return.buyer_id == user.id])


@router.get("/returns/{return_id}", response_model=ReturnOut)
async def detail(return_id: UUID, user: CurrentUser, session: SessionDep):
    return await _detail(session, user, return_id)


@router.post("/me/returns/{return_id}/cancel", response_model=ReturnOut)
async def cancel(return_id: UUID, user: CurrentUser, session: SessionDep):
    await _party(session, user, return_id, "buyer")
    return await _act(
        session, user, return_id, lambda out, r, so: return_service.cancel(session, out, r, user.id)
    )


@router.post("/me/returns/{return_id}/sent", response_model=ReturnOut)
async def sent(return_id: UUID, body: SentIn, user: CurrentUser, session: SessionDep):
    await _party(session, user, return_id, "buyer")
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.mark_sent(
            session, out, r, user.id, body.carrier, body.tracking_number
        ),
    )


@router.post("/me/returns/{return_id}/appeal", response_model=ReturnOut)
async def appeal(return_id: UUID, body: NoteIn, user: CurrentUser, session: SessionDep):
    await _party(session, user, return_id, "buyer")
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.appeal(session, out, r, user.id, body.note),
    )


# ---------- seller ----------


@router.get("/seller/returns", response_model=list[ReturnSummary])
async def seller_queue(user: SellerUser, session: SessionDep, open: bool = False):
    if user.seller_profile is None:
        return []
    where = [Return.seller_id == user.seller_profile.id]
    if open:
        where.append(Return.status.in_(OPEN_RETURN))
    return await _summaries(session, where)


@router.post("/seller/returns/{return_id}/approve", response_model=ReturnOut)
async def approve(return_id: UUID, body: ApproveIn, user: SellerUser, session: SessionDep):
    await _party(session, user, return_id, "seller")
    note = (body.instructions or "").strip() or None
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.approve(session, out, r, user.id, note),
    )


@router.post("/seller/returns/{return_id}/reject", response_model=ReturnOut)
async def reject(return_id: UUID, body: NoteIn, user: SellerUser, session: SessionDep):
    await _party(session, user, return_id, "seller")
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.reject(session, out, r, user.id, body.note),
    )


@router.post("/seller/returns/{return_id}/receive", response_model=ReturnOut)
async def receive(return_id: UUID, user: SellerUser, session: SessionDep):
    await _party(session, user, return_id, "seller")
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.receive(session, out, r, user.id),
    )


@router.post("/seller/returns/{return_id}/inspect", response_model=ReturnOut)
async def inspect(return_id: UUID, body: InspectIn, user: SellerUser, session: SessionDep):
    """Passed: the buyer is refunded. Failed: say why; the buyer may ask Cartopia to look."""
    await _party(session, user, return_id, "seller")
    note = (body.note or "").strip() or None
    return await _act(
        session,
        user,
        return_id,
        lambda out, r, so: return_service.inspect(session, out, r, so, user.id, body.passed, note),
    )


# ---------- admin ----------


@router.post("/admin/returns/{return_id}/resolve", status_code=204)
async def resolve(
    return_id: UUID, body: ResolveReturnIn, admin: AdminUser, session: SessionDep
) -> None:
    outbox = Outbox()
    r, so = await run(return_service.load(session, return_id))
    await run(return_service.resolve(session, outbox, r, so, admin.id, body.refund, body.reason))
    await finish(session, outbox)
    await queue.enqueue("process_refunds")
