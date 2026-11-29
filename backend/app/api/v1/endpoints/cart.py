"""Cart (plan §5.10). Signed-out visitors keep theirs in the browser and price it with
`/cart/preview`; it merges into the account at sign-in."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CurrentUser, OptionalUser, SessionDep
from app.models import EventType, UserEvent
from app.schemas.commerce import CartItemsIn, CartMergeResult, CartSetIn, CartView
from app.services import cart_service as cart

router = APIRouter(prefix="/cart", tags=["cart"])

Store = Annotated[str | None, Query(max_length=40, description="Only this store's items")]


def _http(e: cart.CartError) -> HTTPException:
    return HTTPException(e.status, e.detail)


@router.get("", response_model=CartView)
async def get_cart(user: CurrentUser, session: SessionDep, store: Store = None):
    return await cart.view_for(session, user, store)


@router.post("/preview", response_model=CartView)
async def preview(body: CartItemsIn, user: OptionalUser, session: SessionDep, store: Store = None):
    wanted = [
        cart.Wanted(i.variant_id, i.quantity, i.price_seen, n) for n, i in enumerate(body.items)
    ]
    return await cart.build_view(session, wanted, user.id if user else None, store)


@router.put("/items", response_model=CartView)
async def set_item(body: CartSetIn, user: CurrentUser, session: SessionDep, store: Store = None):
    try:
        await cart.set_item(session, user, body.variant_id, body.quantity, at_least=body.at_least)
    except cart.CartError as e:
        raise _http(e) from None
    variant = (await cart.load_variants(session, [body.variant_id]))[body.variant_id]
    session.add(
        UserEvent(
            user_id=user.id,
            session_id=user.id,
            event_type=EventType.ADD_TO_CART,
            product_id=variant.product_id,
            category_id=variant.product.category_id,
        )
    )
    await session.commit()
    return await cart.view_for(session, user, store)


@router.delete("/items/{variant_id}", response_model=CartView)
async def remove_item(
    variant_id: UUID, user: CurrentUser, session: SessionDep, store: Store = None
):
    await cart.remove_item(session, user.id, variant_id)
    await session.commit()
    return await cart.view_for(session, user, store)


@router.post("/merge", response_model=CartMergeResult)
async def merge(body: CartItemsIn, user: CurrentUser, session: SessionDep):
    """Add the items a visitor picked before signing in."""
    skipped = []
    for item in body.items:
        try:
            await cart.set_item(session, user, item.variant_id, item.quantity, at_least=True)
        except cart.CartError as e:
            skipped.append(e.detail)
    await session.commit()
    return CartMergeResult(cart=await cart.view_for(session, user), skipped=skipped)


@router.post("/acknowledge", response_model=CartView)
async def acknowledge(user: CurrentUser, session: SessionDep, store: Store = None):
    """The buyer has seen the new prices."""
    await cart.acknowledge_prices(session, user.id)
    await session.commit()
    return await cart.view_for(session, user, store)
