"""Server-side cart with price re-checking (plan §5.10)."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.storage import public_url
from app.models import (
    CartItem,
    FulfilmentType,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductStatus,
    ProductVariant,
    SellerOrder,
    User,
    VerificationStatus,
)
from app.schemas.commerce import CartGroup, CartLine, CartStore, CartView
from app.services.catalog_service import variant_label

MAX_QUANTITY = 100
MAX_LINES = 100


class CartError(Exception):
    def __init__(self, detail: str, status: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status = status


@dataclass
class Wanted:
    variant_id: UUID
    quantity: int
    price_seen: int | None  # None for a signed-out preview without a remembered price
    added_order: int


async def load_variants(session: AsyncSession, ids: list[UUID]) -> dict[UUID, ProductVariant]:
    if not ids:
        return {}
    rows = await session.scalars(
        select(ProductVariant)
        .where(ProductVariant.id.in_(ids))
        .options(
            selectinload(ProductVariant.product).selectinload(Product.seller),
            selectinload(ProductVariant.product).selectinload(Product.images),
            selectinload(ProductVariant.product).selectinload(Product.category),
        )
        .execution_options(populate_existing=True)
    )
    return {v.id: v for v in rows}


async def own_holds(session: AsyncSession, buyer_id: UUID | None) -> dict[UUID, int]:
    """Stock reserved by this buyer's own unpaid checkouts: it's still available to them (a new
    checkout replaces the old one)."""
    if buyer_id is None:
        return {}
    rows = await session.execute(
        select(OrderItem.variant_id, func.sum(OrderItem.quantity))
        .join(SellerOrder, SellerOrder.id == OrderItem.seller_order_id)
        .join(Order, Order.id == SellerOrder.order_id)
        .where(
            Order.buyer_id == buyer_id,
            Order.status == OrderStatus.PENDING_PAYMENT,
            Order.quote_id.is_(None),  # those units belong to a quote, not the cart
        )
        .group_by(OrderItem.variant_id)
    )
    return {variant_id: int(n) for variant_id, n in rows if variant_id}


def problem_with(
    v: ProductVariant, quantity: int, buyer_id: UUID | None, held: int = 0
) -> str | None:
    """Why this line can't be bought right now, if it can't."""
    p = v.product
    if (
        p.status != ProductStatus.ACTIVE
        or p.seller.verification_status != VerificationStatus.VERIFIED
        or not v.is_active
    ):
        return "No longer available"
    if buyer_id and p.seller.user_id == buyer_id:
        return "This is your own product"
    if p.fulfilment_type == FulfilmentType.ON_REQUEST:
        return "Pre-order item: chat with the seller to confirm availability"
    stock = (v.stock_quantity or 0) + held
    if stock == 0:
        return "Out of stock"
    if quantity > stock:
        return f"Only {stock} left"
    return None


async def build_view(
    session: AsyncSession,
    wanted: list[Wanted],
    buyer_id: UUID | None,
    store_slug: str | None = None,
) -> CartView:
    variants = await load_variants(session, [w.variant_id for w in wanted])
    holds = await own_holds(session, buyer_id)
    groups: dict[UUID, CartGroup] = {}
    total = count = 0
    blocked = changed = False
    for w in sorted(wanted, key=lambda w: w.added_order):
        v = variants.get(w.variant_id)
        if v is None:
            continue
        p = v.product
        if store_slug and p.seller.slug != store_slug:
            continue
        held = holds.get(v.id, 0)
        problem = problem_with(v, w.quantity, buyer_id, held)
        price_changed = w.price_seen is not None and w.price_seen != v.price
        line = CartLine(
            variant_id=v.id,
            product_id=p.id,
            product_slug=p.slug,
            title=p.title,
            variant_label=variant_label(v.option_values, p.options),
            thumb_url=public_url(p.images[0].key_thumb) if p.images else None,
            quantity=w.quantity,
            unit_price=v.price,
            previous_price=w.price_seen if price_changed else None,
            stock=None if v.stock_quantity is None else v.stock_quantity + held,
            problem=problem,
            line_total=v.price * w.quantity,
        )
        group = groups.setdefault(
            p.seller_id,
            CartGroup(
                seller=CartStore(slug=p.seller.slug, name=p.seller.store_name),
                lines=[],
                subtotal=0,
            ),
        )
        group.lines.append(line)
        count += w.quantity
        blocked |= problem is not None
        changed |= price_changed
        if problem is None:
            group.subtotal += line.line_total
            total += line.line_total
    return CartView(
        groups=list(groups.values()),
        total=total,
        item_count=count,
        needs_price_confirmation=changed,
        can_checkout=bool(groups) and not blocked and not changed,
    )


async def stored(session: AsyncSession, user_id: UUID) -> list[CartItem]:
    return list(
        await session.scalars(
            select(CartItem)
            .where(CartItem.user_id == user_id)
            .order_by(CartItem.created_at, CartItem.id)
            .execution_options(populate_existing=True)
        )
    )


async def view_for(session: AsyncSession, user: User, store_slug: str | None = None) -> CartView:
    items = await stored(session, user.id)
    return await build_view(
        session,
        [Wanted(i.variant_id, i.quantity, i.price_seen, n) for n, i in enumerate(items)],
        user.id,
        store_slug,
    )


async def set_item(
    session: AsyncSession,
    user: User,
    variant_id: UUID,
    quantity: int,
    *,
    at_least: bool = False,
) -> None:
    """Set a line's quantity (`at_least`: never lower an existing one, for safe retries)."""
    variant = (await load_variants(session, [variant_id])).get(variant_id)
    if variant is None:
        raise CartError("That item no longer exists", 404)
    existing = await session.scalar(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.variant_id == variant_id)
    )
    if at_least and existing:
        quantity = max(quantity, existing.quantity)
    held = (await own_holds(session, user.id)).get(variant_id, 0)
    if problem := problem_with(variant, quantity, user.id, held):
        raise CartError(problem)
    if existing is None and len(await stored(session, user.id)) >= MAX_LINES:
        raise CartError("Your cart is full")
    # Keep the remembered price on an existing line: a change must still be confirmed.
    stmt = insert(CartItem).values(
        user_id=user.id, variant_id=variant_id, quantity=quantity, price_seen=variant.price
    )
    await session.execute(
        stmt.on_conflict_do_update(
            constraint="uq_cart_items_user_variant", set_={"quantity": quantity}
        )
    )


async def remove_item(session: AsyncSession, user_id: UUID, variant_id: UUID) -> None:
    await session.execute(
        delete(CartItem).where(CartItem.user_id == user_id, CartItem.variant_id == variant_id)
    )


async def acknowledge_prices(session: AsyncSession, user_id: UUID) -> None:
    items = await stored(session, user_id)
    variants = await load_variants(session, [i.variant_id for i in items])
    for item in items:
        if v := variants.get(item.variant_id):
            item.price_seen = v.price
