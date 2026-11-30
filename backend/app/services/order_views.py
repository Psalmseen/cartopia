"""Serialise orders for buyers and sellers, including what each may do next."""

from app.core.storage import public_url
from app.models import FulfilmentStatus as F
from app.models import Order, RefundStatus, SellerOrder
from app.schemas.commerce import (
    CartStore,
    OrderDispute,
    OrderItemOut,
    OrderOut,
    OrderReturn,
    PlanOut,
    SellerOrderDetail,
    SellerOrderOut,
    SellerPayoutInfo,
    ShippingAddress,
)
from app.services import dispute_service, order_service, return_service
from app.services.chat_service import buyer_display_name


def buyer_actions(so: SellerOrder, window_days: int = 0) -> list[str]:
    actions = []
    owes = order_service.owes_balance(so)
    open_plan = owes and so.status in order_service.SELLER_CANCELLABLE
    if open_plan:
        actions.append("pay_balance")
    if order_service.sourcing_overdue(so):
        actions.append("cancel_late")  # the seller's fault: everything back
    elif open_plan:
        actions.append("give_up")  # costs the cancellation fee
    elif so.status == F.PAID:
        actions.append("cancel")
    auto = so.status == F.DELIVERED and so.delivery_confirmed_by == "auto" and not so.returns
    if so.status == F.SHIPPED or auto:
        actions.append("confirm_received")
        if dispute_service.can_report_missing(so):
            actions.append("report_not_received")
    if window_days and return_service.problem_with(so, window_days) is None:
        actions.append("request_return")
    if window_days and dispute_service.problem_with(so, window_days) is None:
        actions.append("open_dispute")
    return actions


def seller_actions(so: SellerOrder) -> list[str]:
    ship = [] if order_service.owes_balance(so) else ["ship"]
    if so.status == F.SOURCING:
        return ["sourced", "cancel"]
    if so.status in (F.PAID, F.SOURCED):
        return ["process", *ship, "cancel"]
    if so.status == F.PROCESSING:
        return [*ship, "cancel"]
    return []


def _refund_status(so: SellerOrder) -> RefundStatus | None:
    """One answer for an order whose money went back through more than one charge."""
    states = {r.status for r in so.refunds}
    for state in (RefundStatus.FAILED, RefundStatus.QUEUED, RefundStatus.PROCESSING):
        if state in states:
            return state
    return RefundStatus.PROCESSED if states else None


def _plan(so: SellerOrder) -> PlanOut | None:
    plan = so.plan
    if plan is None:
        return None
    return PlanOut(
        status=plan.status,
        total=plan.total,
        first_amount=plan.first_amount,
        balance_amount=plan.balance_amount,
        fee_amount=plan.fee_amount,
        fee_percent=plan.fee_percent,
        due_at=plan.due_at,
    )


def _items(so: SellerOrder, with_fees: bool) -> list[OrderItemOut]:
    return [
        OrderItemOut(
            id=i.id,
            title=i.title,
            variant_label=i.variant_label,
            product_slug=i.product_slug,
            thumb_url=public_url(i.thumb_key) if i.thumb_key else None,
            unit_price=i.unit_price,
            quantity=i.quantity,
            line_total=i.unit_price * i.quantity,
            commission_amount=i.commission_amount if with_fees else None,
        )
        for i in so.items
    ]


def _fields(so: SellerOrder, actions: list[str], window_days: int, with_fees: bool = False) -> dict:
    return {
        "id": so.id,
        "order_id": so.order_id,
        "number": so.number,
        "status": so.status,
        "store": CartStore(slug=so.seller.slug, name=so.seller.store_name),
        "subtotal": so.subtotal,
        "items": _items(so, with_fees),
        "carrier": so.carrier,
        "tracking_number": so.tracking_number,
        "shipped_at": so.shipped_at,
        "delivered_at": so.delivered_at,
        "delivery_confirmed_by": so.delivery_confirmed_by,
        "not_received_at": so.not_received_at,
        "completed_at": so.completed_at,
        "cancelled_at": so.cancelled_at,
        "cancel_reason": so.cancel_reason,
        "refund_status": _refund_status(so),
        "return_by": return_service.return_by(so, window_days),
        "disputes": [
            OrderDispute(id=d.id, reference=d.reference, status=d.status) for d in so.disputes
        ],
        "returns": [
            OrderReturn(id=r.id, reference=r.reference, status=r.status) for r in so.returns
        ],
        "refunded_amount": sum(r.amount for r in so.refunds),
        "is_preorder": so.is_preorder,
        "source_by": so.source_by,
        "sourced_at": so.sourced_at,
        "plan": _plan(so),
        "actions": actions,
    }


def order_out(order: Order, window_days: int) -> OrderOut:
    return OrderOut(
        id=order.id,
        reference=order.reference,
        status=order.status,
        total=order.total,
        created_at=order.created_at,
        paid_at=order.paid_at,
        expires_at=order.expires_at,
        shipping_address=ShippingAddress(**order.shipping_address),
        seller_orders=[
            SellerOrderOut(**_fields(so, buyer_actions(so, window_days), window_days))
            for so in order.seller_orders
        ],
    )


def seller_order_detail(order: Order, so: SellerOrder, window_days: int) -> SellerOrderDetail:
    return SellerOrderDetail(
        **_fields(so, seller_actions(so), window_days, with_fees=True),
        created_at=order.paid_at or order.created_at,
        buyer_name=buyer_display_name(order.buyer),
        paid_at=order.paid_at,
        shipping_address=ShippingAddress(**order.shipping_address),
        commission_total=so.commission_total,
        you_receive=so.subtotal - so.commission_total,
        not_received_note=so.not_received_note,
        payouts=[
            SellerPayoutInfo(
                kind=p.kind,
                status=p.status,
                amount=p.amount,
                paid_at=p.paid_at,
                failure_reason=p.failure_reason,
            )
            for p in so.payouts
        ],
    )
