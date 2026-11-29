"""Checkout, fulfilment statuses and cancellations (plan §5.6, §5.11)."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.models import (
    Address,
    CartItem,
    FulfilmentStatus,
    FulfilmentType,
    LedgerType,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentStatus,
    Product,
    ProductVariant,
    Refund,
    SellerOrder,
    User,
    UserEvent,
    UserRole,
)
from app.models.user_event import EventType
from app.services import cart_service, ledger
from app.services.platform import (
    Outbox,
    audit,
    commission_amount,
    commission_rate,
    get_settings,
    naira,
)

REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alikes
SELLER_CANCELLABLE = {FulfilmentStatus.PAID, FulfilmentStatus.PROCESSING}


class OrderError(Exception):
    def __init__(self, detail: str, status: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status = status


def now() -> datetime:
    return datetime.now(UTC)


def order_query():
    return select(Order).options(
        selectinload(Order.buyer),
        selectinload(Order.payments),
        selectinload(Order.seller_orders).selectinload(SellerOrder.items),
        selectinload(Order.seller_orders).selectinload(SellerOrder.seller),
        selectinload(Order.seller_orders).selectinload(SellerOrder.refund),
        selectinload(Order.seller_orders).selectinload(SellerOrder.payout),
    )


async def load_order(session: AsyncSession, order_id: UUID, lock: bool = False) -> Order | None:
    """With `lock`, the order row is held until commit: all money and status changes for one
    order happen one at a time."""
    if lock:
        await session.execute(select(Order.id).where(Order.id == order_id).with_for_update())
    order = await session.scalar(
        order_query().where(Order.id == order_id).execution_options(populate_existing=True)
    )
    for so in order.seller_orders if order else []:
        set_committed_value(so, "order", order)  # the back-reference, without another query
    return order


async def lock_seller_order(session: AsyncSession, seller_order_id: UUID) -> SellerOrder:
    order_id = await session.scalar(
        select(SellerOrder.order_id).where(SellerOrder.id == seller_order_id)
    )
    if order_id is None:
        raise OrderError("Order not found", 404)
    order = await load_order(session, order_id, lock=True)
    return next(so for so in order.seller_orders if so.id == seller_order_id)


def set_status(
    session: AsyncSession,
    so: SellerOrder,
    status: FulfilmentStatus,
    actor_id: UUID | None,
    note: str | None = None,
) -> None:
    audit(session, "seller_order", so.id, so.status.value, status.value, actor_id, note)
    so.status = status


# ---------- stock ----------


async def reserve_stock(session: AsyncSession, lines: list[tuple[UUID, int, str]]) -> None:
    """Atomically take stock for (variant, quantity, title) lines; all or nothing within the
    caller's transaction. Ordered by id so concurrent checkouts can't deadlock."""
    for variant_id, quantity, title in sorted(lines, key=lambda x: str(x[0])):
        taken = await session.execute(
            update(ProductVariant)
            .where(ProductVariant.id == variant_id, ProductVariant.stock_quantity >= quantity)
            .values(stock_quantity=ProductVariant.stock_quantity - quantity)
            .execution_options(synchronize_session=False)
        )
        if taken.rowcount != 1:
            raise OrderError(f"Not enough stock left for {title}")


async def release_stock(session: AsyncSession, items: list[OrderItem]) -> None:
    for item in sorted(items, key=lambda i: str(i.variant_id)):
        if item.variant_id is None:
            continue
        in_stock = (
            select(ProductVariant.id)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(
                ProductVariant.id == item.variant_id,
                Product.fulfilment_type == FulfilmentType.IN_STOCK,
            )
        )
        await session.execute(
            update(ProductVariant)
            .where(ProductVariant.id.in_(in_stock))
            .values(stock_quantity=ProductVariant.stock_quantity + item.quantity)
            .execution_options(synchronize_session=False)
        )


# ---------- checkout ----------


async def create_order(
    session: AsyncSession,
    buyer: User,
    address_id: UUID,
    expected_total: int,
    store_slug: str | None,
) -> tuple[Order, Payment]:
    """Turn the (store-scoped) cart into an unpaid order, reserving stock. The caller commits,
    then starts the payment."""
    address = await session.get(Address, address_id)
    if address is None or address.user_id != buyer.id:
        raise OrderError("Choose a delivery address", 422)

    # Replace earlier unpaid checkouts so their reserved stock doesn't block this one.
    items = await cart_service.stored(session, buyer.id)
    wanted_ids = {i.variant_id for i in items}
    pending = await session.scalars(
        select(Order.id).where(
            Order.buyer_id == buyer.id, Order.status == OrderStatus.PENDING_PAYMENT
        )
    )
    for order_id in list(pending):
        old = await load_order(session, order_id, lock=True)
        if old.status == OrderStatus.PENDING_PAYMENT and wanted_ids & {
            i.variant_id for so in old.seller_orders for i in so.items
        }:
            await cancel_unpaid(session, old, buyer.id, "Replaced by a new checkout")

    view = await cart_service.view_for(session, buyer, store_slug)
    if not view.groups:
        raise OrderError("Your cart is empty")
    if view.needs_price_confirmation:
        raise OrderError("Some prices changed. Review your cart before paying.")
    if not view.can_checkout:
        raise OrderError("Some items can't be bought right now. Review your cart.")
    if view.total != expected_total:
        raise OrderError("Your cart changed. Review the total before paying.")

    variants = await cart_service.load_variants(
        session, [line.variant_id for g in view.groups for line in g.lines]
    )
    await reserve_stock(
        session,
        [(line.variant_id, line.quantity, line.title) for g in view.groups for line in g.lines],
    )
    expiry = (await get_settings(session))["payment_expiry_minutes"]
    reference = "CT-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8))
    order = Order(
        id=uuid4(),
        reference=reference,
        buyer_id=buyer.id,
        total=view.total,
        store_slug=store_slug,
        expires_at=now() + timedelta(minutes=expiry),
        shipping_address={
            k: getattr(address, k)
            for k in ("full_name", "phone", "state", "city", "street", "note")
        },
        seller_orders=[],
    )
    for number, group in enumerate(view.groups, start=1):
        first = variants[group.lines[0].variant_id].product
        so = SellerOrder(
            id=uuid4(),
            seller_id=first.seller_id,
            number=f"{reference}-{number}",
            subtotal=group.subtotal,
            commission_total=0,
            items=[],
        )
        for line in group.lines:
            v = variants[line.variant_id]
            percent, flat = await commission_rate(
                session, first.seller_id, v.product.category_id, v.product.category.parent_id
            )
            fee = commission_amount(line.line_total, percent, flat)
            so.commission_total += fee
            so.items.append(
                OrderItem(
                    product_id=v.product_id,
                    variant_id=v.id,
                    title=line.title,
                    variant_label=line.variant_label,
                    product_slug=line.product_slug,
                    thumb_key=v.product.images[0].key_thumb if v.product.images else None,
                    unit_price=line.unit_price,
                    quantity=line.quantity,
                    commission_percent=percent,
                    commission_flat=flat,
                    commission_amount=fee,
                )
            )
        order.seller_orders.append(so)
    session.add(order)
    payment = new_payment(order)
    session.add(payment)
    audit(session, "order", order.id, None, OrderStatus.PENDING_PAYMENT.value, buyer.id)
    await session.flush()
    return order, payment


def new_payment(order: Order) -> Payment:
    return Payment(
        order_id=order.id,
        reference=f"{order.reference.lower()}-{secrets.token_hex(6)}",
        amount=order.total,
    )


async def cancel_unpaid(
    session: AsyncSession, order: Order, actor_id: UUID | None, reason: str
) -> None:
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise OrderError("Only unpaid orders can be cancelled this way")
    audit(session, "order", order.id, order.status.value, "cancelled", actor_id, reason)
    order.status = OrderStatus.CANCELLED
    for so in order.seller_orders:
        set_status(session, so, FulfilmentStatus.CANCELLED, actor_id, reason)
        so.cancelled_at = now()
        so.cancel_reason = reason
        await release_stock(session, so.items)


async def mark_paid(session: AsyncSession, order: Order, payment: Payment, outbox: Outbox) -> None:
    """Money received: hold it for each seller and tell everyone. Order row must be locked."""
    audit(session, "order", order.id, order.status.value, "paid", None, payment.reference)
    order.status = OrderStatus.PAID
    order.paid_at = now()
    bought: dict[UUID, int] = {}
    for so in order.seller_orders:
        set_status(session, so, FulfilmentStatus.PAID, None)
        so.cancelled_at = so.cancel_reason = None
        await ledger.record(session, so, LedgerType.SALE, so.subtotal, payment.reference)
        await ledger.record(
            session, so, LedgerType.COMMISSION, -so.commission_total, payment.reference
        )
        await outbox.add(
            session,
            so.seller.user_id,
            "order_new",
            f"New order {so.number}",
            f"{naira(so.subtotal)} paid. Prepare it for delivery.",
            f"/seller/orders/{so.id}",
            group_key=f"order:{so.id}",
        )
        for item in so.items:
            if item.variant_id:
                bought[item.variant_id] = bought.get(item.variant_id, 0) + item.quantity
            session.add(
                UserEvent(
                    user_id=order.buyer_id,
                    session_id=order.buyer_id,
                    event_type=EventType.PURCHASE,
                    product_id=item.product_id,
                    properties={"order": order.reference, "quantity": item.quantity},
                )
            )
    # Take what was bought out of the cart; anything added since stays.
    for item in await cart_service.stored(session, order.buyer_id):
        if qty := bought.get(item.variant_id):
            if item.quantity <= qty:
                await session.execute(delete(CartItem).where(CartItem.id == item.id))
            else:
                item.quantity -= qty
    await outbox.add(
        session,
        order.buyer_id,
        "order_paid",
        f"Payment received for {order.reference}",
        f"{naira(order.total)}. We hold it safely until you receive your order.",
        f"/account/orders/{order.id}",
        group_key=f"purchase:{order.id}",
    )


# ---------- fulfilment (plan §5.6) ----------


async def _notify_buyer(session, so: SellerOrder, outbox: Outbox, title: str, body: str) -> None:
    await outbox.add(
        session,
        so.order.buyer_id,
        "order_update",
        title,
        body,
        f"/account/orders/{so.order_id}",
        group_key=f"purchase:{so.order_id}",
    )


async def _notify_seller(session, so: SellerOrder, outbox: Outbox, title: str, body: str) -> None:
    await outbox.add(
        session,
        so.seller.user_id,
        "order_update",
        title,
        body,
        f"/seller/orders/{so.id}",
        group_key=f"order:{so.id}",
    )


async def _notify_admins(session, outbox: Outbox, title: str, body: str, key: str) -> None:
    admins = await session.scalars(
        select(User.id).where(User.roles.contains([UserRole.ADMIN.value]), User.is_active)
    )
    for admin_id in list(admins):
        await outbox.add(session, admin_id, "admin_attention", title, body, "/admin/orders", key)


def _require(so: SellerOrder, allowed: set[FulfilmentStatus], action: str) -> None:
    if so.status not in allowed:
        raise OrderError(f"You can't {action} an order that is {so.status.value.replace('_', ' ')}")


async def start_processing(session, so: SellerOrder, actor_id: UUID) -> None:
    _require(so, {FulfilmentStatus.PAID}, "start preparing")
    set_status(session, so, FulfilmentStatus.PROCESSING, actor_id)


async def ship(
    session, so: SellerOrder, actor_id: UUID, carrier: str | None, tracking: str | None, outbox
) -> None:
    _require(so, {FulfilmentStatus.PAID, FulfilmentStatus.PROCESSING}, "ship")
    set_status(session, so, FulfilmentStatus.SHIPPED, actor_id)
    so.carrier, so.tracking_number, so.shipped_at = carrier, tracking, now()
    via = f" via {carrier}" if carrier else ""
    await _notify_buyer(
        session,
        so,
        outbox,
        f"{so.seller.store_name} shipped your order",
        f"{so.number} is on its way{via}. Confirm when you receive it.",
    )


async def mark_delivered(session, so: SellerOrder, by: str, actor_id: UUID | None, outbox) -> None:
    _require(so, {FulfilmentStatus.SHIPPED}, "mark as delivered")
    set_status(session, so, FulfilmentStatus.DELIVERED, actor_id, by)
    so.delivered_at, so.delivery_confirmed_by = now(), by
    so.not_received_at = so.not_received_note = None
    days = (await get_settings(session))["return_window_days"]
    await _notify_seller(
        session,
        so,
        outbox,
        f"{so.number} was delivered",
        f"Your payout is released in {days} days if there are no problems.",
    )
    if by != "buyer":
        await _notify_buyer(
            session,
            so,
            outbox,
            f"{so.number} marked as delivered",
            "Didn't get it? Report it on the order page.",
        )


async def confirm_received(session, so: SellerOrder, actor_id: UUID, outbox) -> None:
    if so.status == FulfilmentStatus.DELIVERED and so.delivery_confirmed_by != "buyer":
        # Confirming after auto-delivery withdraws any "not received" report.
        so.delivery_confirmed_by = "buyer"
        so.not_received_at = so.not_received_note = None
        return
    await mark_delivered(session, so, "buyer", actor_id, outbox)


async def report_not_received(
    session, so: SellerOrder, actor_id: UUID, note: str, outbox: Outbox
) -> None:
    """Pauses auto-confirmation and the payout until an admin resolves it (disputes: Phase 10)."""
    auto_delivered = so.status == FulfilmentStatus.DELIVERED and so.delivery_confirmed_by == "auto"
    if not (so.status == FulfilmentStatus.SHIPPED or auto_delivered):
        raise OrderError("You can only report an order that was shipped but hasn't arrived")
    if so.not_received_at:
        raise OrderError("You've already reported this order")
    so.not_received_at, so.not_received_note = now(), note
    audit(session, "seller_order", so.id, so.status.value, "not_received", actor_id, note)
    body = f"The buyer says {so.number} hasn't arrived. The payout is on hold."
    await _notify_seller(session, so, outbox, "Delivery problem reported", body)
    await _notify_admins(session, outbox, "Order not received", body, f"attention:{so.id}")


async def cancel_and_refund(
    session, so: SellerOrder, actor_id: UUID | None, reason: str, outbox: Outbox
) -> Refund:
    """Cancel a paid seller order and send its money back to the buyer."""
    if so.status in (
        FulfilmentStatus.PENDING_PAYMENT,
        FulfilmentStatus.CANCELLED,
        FulfilmentStatus.COMPLETED,
    ):
        raise OrderError("This order can't be refunded")
    payment = await session.scalar(
        select(Payment)
        .where(Payment.order_id == so.order_id, Payment.status == PaymentStatus.SUCCESS)
        .order_by(Payment.paid_at)
        .limit(1)
    )
    if payment is None:
        raise OrderError("No payment found for this order")
    restock = so.status in SELLER_CANCELLABLE  # shipped goods aren't back on the shelf
    set_status(session, so, FulfilmentStatus.CANCELLED, actor_id, reason)
    so.cancelled_at, so.cancel_reason = now(), reason
    so.not_received_at = None
    if restock:
        await release_stock(session, so.items)
    refund = Refund(payment_id=payment.id, seller_order_id=so.id, amount=so.subtotal, reason=reason)
    session.add(refund)
    await session.flush()
    await ledger.record(session, so, LedgerType.REFUND, -so.subtotal, str(refund.id))
    await ledger.record(
        session, so, LedgerType.COMMISSION_REVERSAL, so.commission_total, str(refund.id)
    )
    await _notify_buyer(
        session,
        so,
        outbox,
        f"{so.number} cancelled",
        f"{naira(so.subtotal)} will go back to your original payment method.",
    )
    await _notify_seller(session, so, outbox, f"{so.number} cancelled", reason)
    return refund
