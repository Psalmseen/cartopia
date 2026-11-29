"""Serialise orders for buyers and sellers, including what each may do next."""

from app.core.storage import public_url
from app.models import FulfilmentStatus as F
from app.models import Order, SellerOrder
from app.schemas.commerce import (
    CartStore,
    OrderItemOut,
    OrderOut,
    SellerOrderDetail,
    SellerOrderOut,
    SellerPayoutInfo,
    ShippingAddress,
)
from app.services.chat_service import buyer_display_name


def buyer_actions(so: SellerOrder) -> list[str]:
    actions = []
    if so.status == F.PAID:
        actions.append("cancel")
    if so.status == F.SHIPPED:
        actions.append("confirm_received")
        if not so.not_received_at:
            actions.append("report_not_received")
    if so.status == F.DELIVERED and so.delivery_confirmed_by == "auto":
        actions.append("confirm_received")
        if not so.not_received_at:
            actions.append("report_not_received")
    return actions


def seller_actions(so: SellerOrder) -> list[str]:
    if so.status == F.PAID:
        return ["process", "ship", "cancel"]
    if so.status == F.PROCESSING:
        return ["ship", "cancel"]
    return []


def _items(so: SellerOrder, with_fees: bool) -> list[OrderItemOut]:
    return [
        OrderItemOut(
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


def _fields(so: SellerOrder, actions: list[str], with_fees: bool = False) -> dict:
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
        "refund_status": so.refund.status if so.refund else None,
        "actions": actions,
    }


def order_out(order: Order) -> OrderOut:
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
            SellerOrderOut(**_fields(so, buyer_actions(so))) for so in order.seller_orders
        ],
    )


def seller_order_detail(order: Order, so: SellerOrder) -> SellerOrderDetail:
    payout = so.payout
    return SellerOrderDetail(
        **_fields(so, seller_actions(so), with_fees=True),
        created_at=order.paid_at or order.created_at,
        buyer_name=buyer_display_name(order.buyer),
        paid_at=order.paid_at,
        shipping_address=ShippingAddress(**order.shipping_address),
        commission_total=so.commission_total,
        you_receive=so.subtotal - so.commission_total,
        not_received_note=so.not_received_note,
        payout=SellerPayoutInfo(
            status=payout.status,
            amount=payout.amount,
            paid_at=payout.paid_at,
            failure_reason=payout.failure_reason,
        )
        if payout
        else None,
    )
