from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    CommissionScope,
    DisputeStatus,
    FulfilmentStatus,
    OrderStatus,
    PaymentPurpose,
    PayoutKind,
    PayoutStatus,
    PlanStatus,
    RefundStatus,
    ReturnStatus,
)
from app.utils.phone import normalize_ng_phone

# ---------- cart ----------


class CartItemIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=100)


class CartSetIn(CartItemIn):
    at_least: bool = Field(default=False, description="Never lower an existing quantity")


class CartPreviewItem(CartItemIn):
    price_seen: int | None = None


class CartItemsIn(BaseModel):
    items: list[CartPreviewItem] = Field(max_length=100)


class CartStore(BaseModel):
    slug: str
    name: str


class CartLine(BaseModel):
    variant_id: UUID
    product_id: UUID
    product_slug: str
    title: str
    variant_label: str
    thumb_url: str | None
    quantity: int
    unit_price: int
    previous_price: int | None = Field(description="Set when the price changed since last seen")
    stock: int | None
    problem: str | None
    line_total: int


class CartGroup(BaseModel):
    seller: CartStore
    lines: list[CartLine]
    subtotal: int


class CartView(BaseModel):
    groups: list[CartGroup]
    total: int = Field(description="kobo, purchasable lines only")
    item_count: int
    needs_price_confirmation: bool
    can_checkout: bool


class CartMergeResult(BaseModel):
    cart: CartView
    skipped: list[str] = Field(description="Why some items couldn't be added")


# ---------- addresses ----------


class AddressIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str
    state: str = Field(min_length=2, max_length=40)
    city: str = Field(min_length=2, max_length=60)
    street: str = Field(min_length=5, max_length=255)
    note: str | None = Field(default=None, max_length=255)
    is_default: bool = False

    @field_validator("full_name", "city", "street")
    @classmethod
    def _squash(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return normalize_ng_phone(v)


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    phone: str
    state: str
    city: str
    street: str
    note: str | None
    is_default: bool


# ---------- checkout and orders ----------


class CheckoutIn(BaseModel):
    address_id: UUID
    expected_total: int = Field(gt=0, description="The total the buyer saw, in kobo")
    store_slug: str | None = Field(default=None, max_length=40)


class CheckoutOut(BaseModel):
    order_id: UUID
    reference: str
    payment_url: str


class PaymentStatusOut(BaseModel):
    reference: str
    status: str
    order_id: UUID
    order_reference: str
    order_status: OrderStatus
    purpose: PaymentPurpose
    store_slug: str | None


class OrderItemOut(BaseModel):
    id: UUID
    title: str
    variant_label: str
    product_slug: str
    thumb_url: str | None
    unit_price: int
    quantity: int
    line_total: int
    commission_amount: int | None = None


class ShippingAddress(BaseModel):
    full_name: str
    phone: str
    state: str
    city: str
    street: str
    note: str | None = None


class PlanOut(BaseModel):
    status: PlanStatus
    total: int
    first_amount: int
    balance_amount: int
    fee_amount: int
    fee_percent: int
    due_at: datetime | None


class OrderReturn(BaseModel):
    id: UUID
    reference: str
    status: ReturnStatus


class OrderDispute(BaseModel):
    id: UUID
    reference: str
    status: DisputeStatus


class SellerOrderOut(BaseModel):
    id: UUID
    order_id: UUID
    number: str
    status: FulfilmentStatus
    store: CartStore
    subtotal: int
    items: list[OrderItemOut]
    carrier: str | None
    tracking_number: str | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    delivery_confirmed_by: str | None
    not_received_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    refund_status: RefundStatus | None
    refunded_amount: int
    return_by: datetime | None = Field(description="The last moment a return can be started")
    returns: list[OrderReturn]
    disputes: list[OrderDispute]
    is_preorder: bool
    source_by: datetime | None
    sourced_at: datetime | None
    plan: PlanOut | None
    actions: list[str]


class OrderOut(BaseModel):
    id: UUID
    reference: str
    status: OrderStatus
    total: int
    created_at: datetime
    paid_at: datetime | None
    expires_at: datetime
    shipping_address: ShippingAddress
    seller_orders: list[SellerOrderOut]


class SellerPayoutInfo(BaseModel):
    kind: PayoutKind
    status: PayoutStatus
    amount: int
    paid_at: datetime | None
    failure_reason: str | None


class SellerOrderDetail(SellerOrderOut):
    created_at: datetime
    buyer_name: str
    paid_at: datetime | None
    shipping_address: ShippingAddress
    commission_total: int
    you_receive: int
    not_received_note: str | None
    payouts: list[SellerPayoutInfo]


class ShipIn(BaseModel):
    carrier: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=80)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


# ---------- payouts ----------


class Bank(BaseModel):
    name: str
    code: str


class AccountIn(BaseModel):
    bank_code: str = Field(min_length=2, max_length=10)
    account_number: str = Field(pattern=r"^\d{10}$", description="10-digit NUBAN")


class ResolvedAccount(BaseModel):
    account_name: str


class SaveAccountIn(AccountIn):
    password: str = Field(min_length=1, max_length=128, description="Your sign-in password")


class PayoutAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    bank_name: str
    account_name: str
    account_last4: str
    updated_at: datetime


class PayoutRow(BaseModel):
    seller_order_id: UUID
    number: str
    gross: int
    commission: int
    net: int = Field(description="Your share of the sale (0 if refunded without a fee)")
    early: int = Field(description="Released early, when you bought the item")
    status: str = Field(description="held | refunded | or the latest payout's status")
    paid_at: datetime | None


class PayoutSummary(BaseModel):
    account: PayoutAccountOut | None
    held: int = Field(description="Your share still held until orders complete")
    on_the_way: int
    paid: int
    owed: int = Field(description="To repay from future payouts, after refunds")
    rows: list[PayoutRow]


class FeePreview(BaseModel):
    percent: Decimal
    flat_fee: int
    commission: int
    you_receive: int


# ---------- admin ----------


class CommissionRuleIn(BaseModel):
    scope: CommissionScope
    target_id: UUID | None = None
    percent: Decimal = Field(ge=0, le=50, max_digits=5, decimal_places=2)
    flat_fee: int = Field(default=0, ge=0, le=10_000_000)

    @model_validator(mode="after")
    def _target(self) -> "CommissionRuleIn":
        if (self.scope == CommissionScope.GLOBAL) != (self.target_id is None):
            raise ValueError("Choose a category or seller for this rule (none for the default)")
        return self


class CommissionRuleOut(BaseModel):
    id: UUID
    scope: CommissionScope
    target_id: UUID | None
    target_name: str
    percent: Decimal
    flat_fee: int
    created_at: datetime
    ended_at: datetime | None


class CommissionTarget(BaseModel):
    id: UUID
    name: str


class SettingsIO(BaseModel):
    auto_confirm_days: int
    return_window_days: int
    payment_expiry_minutes: int
    availability_response_hours: int
    offer_hours: int
    quote_hours: int
    sourcing_grace_days: int
    early_release_pct: int
    manual_initial_pct: int
    max_balance_days: int
    instalment_grace_hours: int
    max_cancellation_fee_pct: int
    return_response_hours: int
    return_ship_days: int
    return_receive_days: int
    return_inspect_days: int
    return_appeal_days: int
    dispute_response_hours: int
    dispute_buyer_days: int
    replacement_days: int
    premium_price_naira: int
    premium_grace_days: int


class AttentionItem(BaseModel):
    kind: str = Field(description="not_received | dispute | return | payout | refund | payment")
    id: UUID
    title: str
    detail: str
    amount: int
    created_at: datetime
