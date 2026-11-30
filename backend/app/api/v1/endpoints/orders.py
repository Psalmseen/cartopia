"""Order history and fulfilment for buyers and sellers (plan §5.6)."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SellerUser, SessionDep
from app.core import queue
from app.models import DisputeReason, FulfilmentStatus, Order, SellerOrder
from app.schemas.commerce import (
    OrderOut,
    ReasonIn,
    SellerOrderDetail,
    ShipIn,
)
from app.services import dispute_service, order_service, order_views
from app.services.platform import Outbox, get_settings

router = APIRouter(tags=["orders"])


def _http(e: order_service.OrderError) -> HTTPException:
    return HTTPException(e.status, e.detail)


async def _window(session) -> int:
    return (await get_settings(session))["return_window_days"]


async def _my_order(session, user, order_id: UUID, lock: bool = False) -> Order:
    owner = await session.scalar(select(Order.buyer_id).where(Order.id == order_id))
    if owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return await order_service.load_order(session, order_id, lock=lock)


@router.get("/me/orders", response_model=list[OrderOut])
async def my_orders(user: CurrentUser, session: SessionDep):
    rows = await session.scalars(
        order_service.order_query()
        .where(Order.buyer_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(50)
    )
    window = await _window(session)
    return [order_views.order_out(o, window) for o in rows]


@router.get("/me/orders/{order_id}", response_model=OrderOut)
async def my_order(order_id: UUID, user: CurrentUser, session: SessionDep):
    return order_views.order_out(await _my_order(session, user, order_id), await _window(session))


@router.post("/me/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_unpaid(order_id: UUID, user: CurrentUser, session: SessionDep):
    order = await _my_order(session, user, order_id, lock=True)
    outbox = Outbox()
    try:
        await order_service.cancel_unpaid(session, order, user.id, "Cancelled by buyer", outbox)
    except order_service.OrderError as e:
        raise _http(e) from None
    await session.commit()
    await outbox.send()
    return order_views.order_out(
        await order_service.load_order(session, order_id), await _window(session)
    )


async def _buyer_action(session, user, seller_order_id: UUID, action: str, note: str = ""):
    order_id = await session.scalar(
        select(SellerOrder.order_id)
        .join(Order, Order.id == SellerOrder.order_id)
        .where(SellerOrder.id == seller_order_id, Order.buyer_id == user.id)
    )
    if order_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    outbox = Outbox()
    so = await order_service.lock_seller_order(session, seller_order_id)
    try:
        if action not in order_views.buyer_actions(so):
            raise order_service.OrderError("That isn't possible for this order any more")
        if action == "confirm_received":
            await dispute_service.order_received(session, outbox, so, user.id)
            await order_service.confirm_received(session, so, user.id, outbox)
        elif action == "report_not_received":
            await dispute_service.open_(
                session,
                outbox,
                user,
                so.id,
                DisputeReason.NOT_DELIVERED,
                note,
                {},
                [],
            )
        elif action == "give_up":
            await order_service.cancel_and_refund(
                session,
                so,
                user.id,
                "Cancelled by buyer before paying the balance",
                outbox,
                keep_fee=True,
            )
        elif action == "cancel_late":
            await order_service.cancel_and_refund(
                session, so, user.id, "The seller couldn't get the item in time", outbox
            )
        else:
            await order_service.cancel_and_refund(
                session, so, user.id, "Cancelled by buyer before preparation", outbox
            )
    except order_service.OrderError as e:
        raise _http(e) from None
    await session.commit()
    await outbox.send()
    if action in ("cancel", "give_up", "cancel_late"):
        await queue.enqueue("process_refunds")
        await queue.enqueue("process_payouts")
    return order_views.order_out(
        await order_service.load_order(session, order_id), await _window(session)
    )


@router.post("/me/seller-orders/{seller_order_id}/confirm-received", response_model=OrderOut)
async def confirm_received(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    return await _buyer_action(session, user, seller_order_id, "confirm_received")


@router.post("/me/seller-orders/{seller_order_id}/not-received", response_model=OrderOut)
async def not_received(
    seller_order_id: UUID, body: ReasonIn, user: CurrentUser, session: SessionDep
):
    return await _buyer_action(session, user, seller_order_id, "report_not_received", body.reason)


@router.post("/me/seller-orders/{seller_order_id}/cancel", response_model=OrderOut)
async def buyer_cancel(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    return await _buyer_action(session, user, seller_order_id, "cancel")


@router.post("/me/seller-orders/{seller_order_id}/give-up", response_model=OrderOut)
async def give_up(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    """Stop an instalment order: the first payment comes back, less the agreed fee."""
    return await _buyer_action(session, user, seller_order_id, "give_up")


@router.post("/me/seller-orders/{seller_order_id}/cancel-late", response_model=OrderOut)
async def cancel_late(seller_order_id: UUID, user: CurrentUser, session: SessionDep):
    """The pre-order is overdue: cancel for a full refund."""
    return await _buyer_action(session, user, seller_order_id, "cancel_late")


# ---------- seller ----------


@router.get("/seller/orders", response_model=list[SellerOrderDetail])
async def seller_orders(
    user: SellerUser, session: SessionDep, state: FulfilmentStatus | None = None
):
    """Paid orders only: unpaid checkouts never reach sellers."""
    if user.seller_profile is None:
        return []
    stmt = (
        select(SellerOrder.id, SellerOrder.order_id)
        .join(Order, Order.id == SellerOrder.order_id)
        .where(SellerOrder.seller_id == user.seller_profile.id, Order.paid_at.is_not(None))
        .order_by(Order.paid_at.desc(), SellerOrder.number)
        .limit(100)
    )
    if state:
        stmt = stmt.where(SellerOrder.status == state)
    rows = (await session.execute(stmt)).all()
    orders = {
        o.id: o
        for o in await session.scalars(
            order_service.order_query().where(Order.id.in_([r.order_id for r in rows]))
        )
    }
    window = await _window(session)
    return [
        order_views.seller_order_detail(
            orders[r.order_id],
            next(so for so in orders[r.order_id].seller_orders if so.id == r.id),
            window,
        )
        for r in rows
    ]


async def _my_sale(session, user, seller_order_id: UUID) -> None:
    owner = await session.execute(
        select(SellerOrder.seller_id, Order.paid_at)
        .join(Order, Order.id == SellerOrder.order_id)
        .where(SellerOrder.id == seller_order_id)
    )
    row = owner.first()
    profile = user.seller_profile
    if row is None or profile is None or row.seller_id != profile.id or row.paid_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")


async def _sale_detail(session, seller_order_id: UUID) -> SellerOrderDetail:
    order_id = await session.scalar(
        select(SellerOrder.order_id).where(SellerOrder.id == seller_order_id)
    )
    order = await order_service.load_order(session, order_id)
    so = next(s for s in order.seller_orders if s.id == seller_order_id)
    return order_views.seller_order_detail(order, so, await _window(session))


@router.get("/seller/orders/{seller_order_id}", response_model=SellerOrderDetail)
async def seller_order(seller_order_id: UUID, user: SellerUser, session: SessionDep):
    await _my_sale(session, user, seller_order_id)
    return await _sale_detail(session, seller_order_id)


async def _seller_action(session, user, seller_order_id: UUID, action) -> SellerOrderDetail:
    await _my_sale(session, user, seller_order_id)
    outbox = Outbox()
    so = await order_service.lock_seller_order(session, seller_order_id)
    try:
        await action(so, outbox)
    except order_service.OrderError as e:
        raise _http(e) from None
    await session.commit()
    await outbox.send()
    return await _sale_detail(session, seller_order_id)


@router.post("/seller/orders/{seller_order_id}/process", response_model=SellerOrderDetail)
async def process(seller_order_id: UUID, user: SellerUser, session: SessionDep):
    async def action(so, _):
        await order_service.start_processing(session, so, user.id)

    return await _seller_action(session, user, seller_order_id, action)


@router.post("/seller/orders/{seller_order_id}/sourced", response_model=SellerOrderDetail)
async def sourced(seller_order_id: UUID, user: SellerUser, session: SessionDep):
    """You've bought the pre-order item. Part of the money is released to you."""

    async def action(so, outbox):
        await order_service.mark_sourced(session, so, user.id, outbox)

    result = await _seller_action(session, user, seller_order_id, action)
    await queue.enqueue("process_payouts")
    return result


@router.post("/seller/orders/{seller_order_id}/ship", response_model=SellerOrderDetail)
async def ship(seller_order_id: UUID, body: ShipIn, user: SellerUser, session: SessionDep):
    async def action(so, outbox):
        await order_service.ship(session, so, user.id, body.carrier, body.tracking_number, outbox)

    return await _seller_action(session, user, seller_order_id, action)


@router.post("/seller/orders/{seller_order_id}/cancel", response_model=SellerOrderDetail)
async def seller_cancel(
    seller_order_id: UUID, body: ReasonIn, user: SellerUser, session: SessionDep
):
    async def action(so, outbox):
        if so.status not in order_service.SELLER_CANCELLABLE:
            raise order_service.OrderError("You can only cancel before the order is shipped")
        await order_service.cancel_and_refund(session, so, user.id, body.reason, outbox)

    result = await _seller_action(session, user, seller_order_id, action)
    await queue.enqueue("process_refunds")
    await queue.enqueue("process_payouts")
    return result
