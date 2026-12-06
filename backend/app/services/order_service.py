"""Checkout, fulfilment statuses and cancellations (plan §5.6, §5.9-5.11)."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import settings
from app.models import (
    Address,
    CartItem,
    Dispute,
    FulfilmentStatus,
    LedgerType,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentPlan,
    PaymentPurpose,
    PaymentStatus,
    PayoutKind,
    PlanStatus,
    ProductVariant,
    Quote,
    QuoteStatus,
    Refund,
    Return,
    SellerOrder,
    User,
)
from app.models.user_event import EventType
from app.services import (
    cart_service,
    ledger,
    offer_service,
    payout_service,
    pilot,
    plans,
    quote_service,
    review_service,
    stock,
)
from app.services import recommendation_service as recommendations
from app.services.catalog_service import variant_label
from app.services.deal_threads import lock_thread
from app.services.errors import OrderError
from app.services.platform import (
    Outbox,
    audit,
    commission_amount,
    commission_rate,
    get_settings,
    naira,
    set_status,
)

REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alikes
SELLER_CANCELLABLE = {
    FulfilmentStatus.PAID,
    FulfilmentStatus.SOURCING,
    FulfilmentStatus.SOURCED,
    FulfilmentStatus.PROCESSING,
}
# Goods still on the seller's shelf when cancelled go back into stock.
UNSHIPPED = {FulfilmentStatus.PAID, FulfilmentStatus.PROCESSING}


def now() -> datetime:
    return datetime.now(UTC)


def order_query():
    return select(Order).options(
        selectinload(Order.buyer),
        selectinload(Order.payments),
        selectinload(Order.seller_orders).selectinload(SellerOrder.items),
        selectinload(Order.seller_orders).selectinload(SellerOrder.seller),
        selectinload(Order.seller_orders).selectinload(SellerOrder.refunds),
        selectinload(Order.seller_orders).selectinload(SellerOrder.payouts),
        selectinload(Order.seller_orders).selectinload(SellerOrder.plan),
        selectinload(Order.seller_orders)
        .selectinload(SellerOrder.returns)
        .selectinload(Return.items),
        selectinload(Order.seller_orders)
        .selectinload(SellerOrder.disputes)
        .selectinload(Dispute.items),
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


# ---------- checkout ----------


async def create_order(
    session: AsyncSession,
    buyer: User,
    address_id: UUID,
    expected_total: int,
    store_slug: str | None,
    outbox: Outbox,
) -> tuple[Order, Payment]:
    """Turn the (store-scoped) cart into an unpaid order, reserving stock. The caller commits,
    then starts the payment."""
    address = await _address(session, buyer, address_id)

    # Replace earlier unpaid checkouts so their reserved stock doesn't block this one.
    items = await cart_service.stored(session, buyer.id)
    wanted_ids = {i.variant_id for i in items}
    pending = await session.scalars(
        select(Order.id).where(
            Order.buyer_id == buyer.id,
            Order.status == OrderStatus.PENDING_PAYMENT,
            Order.quote_id.is_(None),
        )
    )
    for order_id in list(pending):
        old = await load_order(session, order_id, lock=True)
        if old.status == OrderStatus.PENDING_PAYMENT and wanted_ids & {
            i.variant_id for so in old.seller_orders for i in so.items
        }:
            await cancel_unpaid(session, old, buyer.id, "Replaced by a new checkout", outbox)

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
    await stock.reserve(
        session,
        [(line.variant_id, line.quantity, line.title) for g in view.groups for line in g.lines],
    )
    order = await _new_order(session, buyer, address, view.total, store_slug)
    for number, group in enumerate(view.groups, start=1):
        first = variants[group.lines[0].variant_id].product
        so = _new_seller_order(order, number, first.seller_id, group.subtotal)
        for line in group.lines:
            await _add_item(session, so, variants[line.variant_id], line.quantity, line.unit_price)
        order.seller_orders.append(so)
    return await _save_order(session, order, buyer)


async def create_quote_order(
    session: AsyncSession,
    buyer: User,
    quote_id: UUID,
    address_id: UUID,
    expected_total: int,
    first_percent: int | None,
    expected_fee: int | None,
    outbox: Outbox,
    first_amount: int | None = None,
) -> tuple[Order, Payment]:
    """Pay for a quote, in full or as the first of two instalments (a share of the total, or any
    amount within the seller's range). The price, and any held
    stock, come from the quote."""
    address = await _address(session, buyer, address_id)
    # The thread first, then the quote: the order answering an offer takes them in.
    conversation_id = await session.scalar(
        select(Quote.conversation_id).where(Quote.id == quote_id, Quote.buyer_id == buyer.id)
    )
    if conversation_id is not None:
        await lock_thread(session, conversation_id)
    quote = await quote_service.lock(session, quote_id)
    if quote is None or quote.buyer_id != buyer.id:
        raise OrderError("Quote not found", 404)
    if quote.status == QuoteStatus.CHECKOUT:
        raise OrderError("You've started paying for this. Finish or cancel it in your orders.")
    if quote.status != QuoteStatus.ACTIVE or quote.expires_at <= now():
        raise OrderError("This quote has expired. Ask the seller for a new one.")
    variant = await quote_service.buyable(session, buyer.id, quote.variant_id)
    seller = variant.product.seller
    total = quote.unit_price * quote.quantity
    if total != expected_total:
        raise OrderError("The total changed. Review it before paying.")
    plan = None
    if first_percent is not None or first_amount is not None:
        if not quote.instalments:
            raise OrderError("The seller hasn't approved instalments for this quote")
        if first_percent is not None and first_amount is not None:
            raise OrderError("Choose a percentage or an amount, not both", 422)
        low, high = plans.first_bounds(quote.min_first_percent)
        if first_amount is not None:
            lowest, highest = plans.first_amount(total, low), total * high // 100
            if not lowest <= first_amount <= highest:
                raise OrderError(
                    f"Pay between {naira(lowest)} and {naira(highest)} now ({low}% to {high}%)", 422
                )
        elif not low <= first_percent <= high:
            raise OrderError(f"Choose a first payment between {low}% and {high}%", 422)
        percent = await plans.fee_percent(session, seller)
        fee = plans.fee_amount(total, percent)
        if expected_fee != fee:
            raise OrderError("The cancellation fee changed. Review the terms before paying.")
        first = (
            first_amount if first_amount is not None else plans.first_amount(total, first_percent)
        )
        plan = PaymentPlan(
            total=total,
            first_amount=first,
            balance_amount=total - first,
            fee_percent=percent,
            fee_amount=fee,
            due_days=quote.balance_due_days or plans.DEFAULT_BALANCE_DAYS,
        )
    order = await _new_order(session, buyer, address, total, None)
    order.quote_id = quote.id
    so = _new_seller_order(order, 1, seller.id, total)
    so.is_preorder = quote.preorder
    so.plan = plan
    await _add_item(session, so, variant, quote.quantity, quote.unit_price)
    order.seller_orders.append(so)
    quote.status = QuoteStatus.CHECKOUT
    await offer_service.close_open(session, outbox, buyer.id, variant.id)
    result = await _save_order(session, order, buyer)
    await outbox.update_card(session, quote.message_id, status="checkout", order_id=str(order.id))
    return result


async def _address(session: AsyncSession, buyer: User, address_id: UUID) -> Address:
    address = await session.get(Address, address_id)
    if address is None or address.user_id != buyer.id:
        raise OrderError("Choose a delivery address", 422)
    return address


async def _new_order(
    session: AsyncSession, buyer: User, address: Address, total: int, store_slug: str | None
) -> Order:
    expiry = (await get_settings(session))["payment_expiry_minutes"]
    return Order(
        id=uuid4(),
        reference="CT-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8)),
        buyer_id=buyer.id,
        total=total,
        store_slug=store_slug,
        expires_at=now() + timedelta(minutes=expiry),
        shipping_address={
            k: getattr(address, k)
            for k in ("full_name", "phone", "state", "city", "street", "note")
        },
        seller_orders=[],
    )


def _new_seller_order(order: Order, number: int, seller_id: UUID, subtotal: int) -> SellerOrder:
    return SellerOrder(
        id=uuid4(),
        seller_id=seller_id,
        number=f"{order.reference}-{number}",
        subtotal=subtotal,
        commission_total=0,
        items=[],
        plan=None,
        payouts=[],
        refunds=[],
        returns=[],
        disputes=[],
    )


async def _add_item(
    session: AsyncSession,
    so: SellerOrder,
    v: ProductVariant,
    quantity: int,
    unit_price: int,
) -> None:
    """Snapshot the item and the commission rate that applies to it today."""
    product = v.product
    percent, flat = await commission_rate(
        session, product.seller_id, product.category_id, product.category.parent_id
    )
    fee = commission_amount(unit_price * quantity, percent, flat)
    so.commission_total += fee
    so.items.append(
        OrderItem(
            product_id=product.id,
            variant_id=v.id,
            title=product.title,
            variant_label=variant_label(v.option_values, product.options),
            product_slug=product.slug,
            thumb_key=product.images[0].key_thumb if product.images else None,
            unit_price=unit_price,
            quantity=quantity,
            commission_percent=percent,
            commission_flat=flat,
            commission_amount=fee,
            returnable=product.is_returnable,
        )
    )


async def _save_order(session: AsyncSession, order: Order, buyer: User) -> tuple[Order, Payment]:
    session.add(order)
    payment = new_payment(order)
    session.add(payment)
    audit(session, "order", order.id, None, OrderStatus.PENDING_PAYMENT.value, buyer.id)
    await session.flush()
    return order, payment


def new_payment(order: Order) -> Payment:
    """The payment an unpaid order needs: everything, or the first instalment."""
    plan = order.seller_orders[0].plan
    return _payment(
        order,
        PaymentPurpose.FIRST if plan else PaymentPurpose.FULL,
        plan.first_amount if plan else order.total,
    )


def balance_payment(order: Order) -> Payment:
    so = order.seller_orders[0]
    if so.plan is None or so.plan.status != PlanStatus.PARTIALLY_PAID:
        raise OrderError("There's no balance to pay on this order")
    return _payment(order, PaymentPurpose.BALANCE, so.plan.balance_amount)


def _payment(order: Order, purpose: PaymentPurpose, amount: int) -> Payment:
    return Payment(
        order_id=order.id,
        reference=f"{order.reference.lower()}-{secrets.token_hex(6)}",
        amount=amount,
        purpose=purpose,
    )


async def cancel_unpaid(
    session: AsyncSession, order: Order, actor_id: UUID | None, reason: str, outbox: Outbox
) -> None:
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise OrderError("Only unpaid orders can be cancelled this way")
    audit(session, "order", order.id, order.status.value, "cancelled", actor_id, reason)
    order.status = OrderStatus.CANCELLED
    for so in order.seller_orders:
        set_status(session, so, FulfilmentStatus.CANCELLED, actor_id, reason)
        so.cancelled_at = now()
        so.cancel_reason = reason
        if so.plan:
            so.plan.status = PlanStatus.CANCELLED
        if order.quote_id is None:  # a quote keeps hold of its own units
            await stock.release(session, [(i.variant_id, i.quantity) for i in so.items])
    if order.quote_id is not None:
        await quote_service.order_cancelled(session, outbox, order)


async def mark_paid(session: AsyncSession, order: Order, payment: Payment, outbox: Outbox) -> None:
    """Money received: hold it for each seller and tell everyone. Order row must be locked."""
    audit(session, "order", order.id, order.status.value, "paid", None, payment.reference)
    order.status = OrderStatus.PAID
    order.paid_at = now()
    quote = await quote_service.order_paid(session, outbox, order)
    grace = (await get_settings(session))["sourcing_grace_days"]
    bought: dict[UUID, int] = {}
    for so in order.seller_orders:
        plan = so.plan
        received = payment.amount if plan else so.subtotal
        # Commission is taken as the money arrives.
        fee = so.commission_total * received // so.subtotal
        set_status(
            session,
            so,
            FulfilmentStatus.SOURCING if so.is_preorder else FulfilmentStatus.PAID,
            None,
        )
        so.cancelled_at = so.cancel_reason = None
        if so.is_preorder:
            lead = (quote.lead_time_days if quote else None) or 14
            so.source_by = now() + timedelta(days=lead + grace)
        await ledger.record(session, so, LedgerType.SALE, received, payment.reference)
        await ledger.record(session, so, LedgerType.COMMISSION, -fee, payment.reference)
        if so.is_preorder and await pilot.flag(session, "manual_payouts"):
            # The admin pays the seller the first part now, so they can buy the goods.
            await payout_service.release_early(session, so, outbox)
        if plan:
            plan.status = PlanStatus.PARTIALLY_PAID
            plan.due_at = now() + timedelta(days=plan.due_days)
            plan.reminder_stage = 0
            body = (
                f"First payment of {naira(received)} received. Don't ship until the "
                f"{naira(plan.balance_amount)} balance is paid."
            )
        elif so.is_preorder:
            body = f"{naira(so.subtotal)} paid. Buy the item, then mark it purchased."
        else:
            body = f"{naira(so.subtotal)} paid. Prepare it for delivery."
        await outbox.add(
            session,
            so.seller.user_id,
            "order_new",
            f"New order {so.number}",
            body,
            f"/seller/orders/{so.id}",
            group_key=f"order:{so.id}",
        )
        for item in so.items:
            if item.variant_id:
                bought[item.variant_id] = bought.get(item.variant_id, 0) + item.quantity
            await recommendations.record(
                session,
                order.buyer_id,
                EventType.PURCHASE,
                product_id=item.product_id,
                properties={"order": order.reference, "quantity": item.quantity},
            )
    if order.quote_id is not None:
        bought = {}  # bought from a quote, not from the cart
    # Take what was bought out of the cart; anything added since stays.
    for item in await cart_service.stored(session, order.buyer_id):
        if qty := bought.get(item.variant_id):
            if item.quantity <= qty:
                await session.execute(delete(CartItem).where(CartItem.id == item.id))
            else:
                item.quantity -= qty
    plan = order.seller_orders[0].plan
    await outbox.add(
        session,
        order.buyer_id,
        "order_paid",
        f"Payment received for {order.reference}",
        f"{naira(payment.amount)} received. Pay the {naira(plan.balance_amount)} balance by "
        f"{plan.due_at:%d %b}."
        if plan
        else f"{naira(order.total)}. We hold it safely until you receive your order.",
        f"/account/orders/{order.id}",
        group_key=f"purchase:{order.id}",
    )


async def mark_balance_paid(
    session: AsyncSession, order: Order, payment: Payment, outbox: Outbox
) -> None:
    so = order.seller_orders[0]
    commission = so.commission_total - await ledger.commission_taken(session, so.id)
    await ledger.record(session, so, LedgerType.SALE, payment.amount, payment.reference)
    await ledger.record(session, so, LedgerType.COMMISSION, -commission, payment.reference)
    audit(session, "plan", so.plan.id, so.plan.status.value, "paid", None, payment.reference)
    so.plan.status = PlanStatus.PAID
    await _notify_seller(
        session,
        so,
        outbox,
        f"{so.number} is fully paid",
        f"The {naira(payment.amount)} balance arrived. You can ship it when it's ready.",
    )
    await _notify_buyer(session, so, outbox, "Balance received", f"{so.number} is now fully paid.")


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


def _require(so: SellerOrder, allowed: set[FulfilmentStatus], action: str) -> None:
    if so.status not in allowed:
        raise OrderError(f"You can't {action} an order that is {so.status.value.replace('_', ' ')}")


def owes_balance(so: SellerOrder) -> bool:
    return so.plan is not None and so.plan.status == PlanStatus.PARTIALLY_PAID


def sourcing_overdue(so: SellerOrder) -> bool:
    return (
        so.status == FulfilmentStatus.SOURCING and so.source_by is not None and so.source_by < now()
    )


async def start_processing(session, so: SellerOrder, actor_id: UUID) -> None:
    _require(so, {FulfilmentStatus.PAID, FulfilmentStatus.SOURCED}, "start preparing")
    set_status(session, so, FulfilmentStatus.PROCESSING, actor_id)


async def mark_sourced(session, so: SellerOrder, actor_id: UUID, outbox: Outbox) -> None:
    """The seller has bought a pre-order item from their vendor."""
    _require(so, {FulfilmentStatus.SOURCING}, "mark as purchased")
    set_status(session, so, FulfilmentStatus.SOURCED, actor_id)
    so.sourced_at = now()
    await payout_service.release_early(session, so, outbox)
    await _notify_buyer(
        session,
        so,
        outbox,
        f"{so.seller.store_name} has your item",
        f"{so.number}: bought from their supplier and being prepared.",
    )


async def ship(
    session, so: SellerOrder, actor_id: UUID, carrier: str | None, tracking: str | None, outbox
) -> None:
    _require(so, UNSHIPPED | {FulfilmentStatus.SOURCED}, "ship")
    if owes_balance(so):
        raise OrderError("You can ship once the buyer has paid the balance")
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
    if await pilot.flag(session, "manual_payouts"):
        # Paid by hand: the admin is told the next day, not after the whole return window.
        days = settings.manual_final_payout_days
        when = "tomorrow" if days == 1 else f"in {days} days"
        text = f"The rest of your payout is due {when} if there are no problems."
    else:
        days = (await get_settings(session))["return_window_days"]
        text = f"Your payout is released in {days} days if there are no problems."
    await _notify_seller(session, so, outbox, f"{so.number} was delivered", text)
    if by != "buyer":
        await _notify_buyer(
            session,
            so,
            outbox,
            f"{so.number} marked as delivered",
            "Didn't get it? Report it on the order page.",
        )
    await review_service.prompt_for(session, so, outbox)


async def confirm_received(session, so: SellerOrder, actor_id: UUID, outbox) -> None:
    if so.status == FulfilmentStatus.DELIVERED and so.delivery_confirmed_by != "buyer":
        # Confirming after auto-delivery withdraws any "not received" report.
        so.delivery_confirmed_by = "buyer"
        so.not_received_at = so.not_received_note = None
        return
    await mark_delivered(session, so, "buyer", actor_id, outbox)


async def cancel_and_refund(
    session,
    so: SellerOrder,
    actor_id: UUID | None,
    reason: str,
    outbox: Outbox,
    keep_fee: bool = False,
) -> None:
    """Cancel a paid seller order and send its money back to the buyer. `keep_fee`: the buyer
    didn't finish paying, so the agreed cancellation fee goes to the seller."""
    if so.status in (
        FulfilmentStatus.PENDING_PAYMENT,
        FulfilmentStatus.CANCELLED,
        FulfilmentStatus.COMPLETED,
    ):
        raise OrderError("This order can't be refunded")
    refunded_whole = select(Refund.payment_id).where(Refund.seller_order_id.is_(None))
    payments = list(
        await session.scalars(
            select(Payment)
            .where(
                Payment.order_id == so.order_id,
                Payment.status == PaymentStatus.SUCCESS,
                Payment.id.not_in(refunded_whole),  # duplicates are already going back
            )
            .order_by(Payment.paid_at)
        )
    )
    if not payments:
        raise OrderError("No payment found for this order")
    plan = so.plan
    if plan is None:
        payments = payments[:1]  # one payment can cover several stores
        paid = so.subtotal
    else:
        paid = sum(p.amount for p in payments)
    # Anything already given back for returned items isn't refunded twice.
    paid -= await session.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.seller_order_id == so.id)
    )
    penalise = keep_fee and owes_balance(so)
    fee = min(plan.fee_amount, paid) if penalise else 0
    restock = so.status in UNSHIPPED  # shipped goods aren't back on the shelf
    set_status(session, so, FulfilmentStatus.CANCELLED, actor_id, reason)
    so.cancelled_at, so.cancel_reason = now(), reason
    so.not_received_at = None
    if plan:
        status = PlanStatus.DEFAULTED if penalise else PlanStatus.CANCELLED
        audit(session, "plan", plan.id, plan.status.value, status.value, actor_id, reason)
        plan.status = status
    if restock:
        await stock.release(session, [(i.variant_id, i.quantity) for i in so.items])

    await payout_service.void_unsent(session, so, actor_id)
    remaining = paid - fee
    for payment in reversed(payments):  # newest first, never more than that charge took
        amount = min(payment.amount, remaining)
        if amount <= 0:
            break
        refund = Refund(payment_id=payment.id, seller_order_id=so.id, amount=amount, reason=reason)
        session.add(refund)
        await session.flush()
        await ledger.record(session, so, LedgerType.REFUND, -amount, str(refund.id))
        remaining -= amount
    # Commission is given back, except the share on a fee the seller keeps.
    on_fee = commission_amount(fee, so.items[0].commission_percent, 0)
    given_back = await ledger.commission_taken(session, so.id) - on_fee
    await ledger.record(session, so, LedgerType.COMMISSION_REVERSAL, given_back, f"cancel:{so.id}")
    if fee:
        held = await ledger.available(session, so.id)
        if held > 0:
            await payout_service.create(session, so, PayoutKind.FEE, held, outbox)
    kept = f" The {naira(fee)} cancellation fee was kept." if fee else ""
    await _notify_buyer(
        session,
        so,
        outbox,
        f"{so.number} cancelled",
        f"{naira(paid - fee)} will go back to your original payment method.{kept}",
    )
    await _notify_seller(session, so, outbox, f"{so.number} cancelled", reason)
