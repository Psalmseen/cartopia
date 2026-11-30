"""Event tracking (plan §5.2, tier T0) and recently viewed products."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status
from sqlalchemy import func, select, update

from app.api.deps import OptionalUser, SessionDep
from app.core.rate_limit import enforce_rate_limit
from app.core.redis import redis_client
from app.models import (
    Category,
    EventType,
    Product,
    ProductStatus,
    SellerProfile,
    UserEvent,
    VerificationStatus,
)
from app.schemas.marketplace import EventBatch, ProductCard
from app.services import handoff_service, product_cards
from app.services import recommendation_service as recommendations

router = APIRouter(tags=["events"])

VIEW_DEDUPE_SECONDS = 6 * 3600


@router.post("/events", status_code=status.HTTP_204_NO_CONTENT)
async def track(body: EventBatch, request: Request, session: SessionDep, user: OptionalUser):
    await enforce_rate_limit(request, "events", str(body.session_id), 120)
    # On a store's own domain the shopper is known by that domain's limited cookie.
    visiting = user is None and await handoff_service.shopper(
        session,
        request.cookies.get(handoff_service.COOKIE),
        request.headers.get("x-storefront-host"),
    )
    user = user or visiting or None
    user_id = user.id if user else None
    remember = user is None or user.personalization_enabled

    product_ids = {e.product_id for e in body.events if e.product_id}
    existing = (
        set(await session.scalars(select(Product.id).where(Product.id.in_(product_ids))))
        if product_ids
        else set()
    )
    category_ids = {e.category_id for e in body.events if e.category_id}
    categories = (
        set(await session.scalars(select(Category.id).where(Category.id.in_(category_ids))))
        if category_ids
        else set()
    )
    for e in body.events:
        if remember:
            session.add(
                UserEvent(
                    user_id=user_id,
                    session_id=body.session_id,
                    event_type=EventType(e.type),
                    product_id=e.product_id if e.product_id in existing else None,
                    category_id=e.category_id if e.category_id in categories else None,
                    query=(e.query or "").strip()[:200] or None,
                    properties={k: v for k, v in list(e.properties.items())[:10]},
                )
            )
        # Count a product view once per visitor per 6 hours (a total, not tied to anyone).
        if e.type == "view_product" and e.product_id in existing:
            key = f"viewed:{body.session_id}:{e.product_id}"
            if await redis_client.set(key, 1, ex=VIEW_DEDUPE_SECONDS, nx=True):
                await session.execute(
                    update(Product)
                    .where(Product.id == e.product_id)
                    # Not an edit of the listing, so leave its "last changed" time alone.
                    .values(view_count=Product.view_count + 1, updated_at=Product.updated_at)
                    .execution_options(synchronize_session=False)
                )

    # Attach this browser's anonymous history to the account the first time we see them signed in.
    # Not from a store's domain: its cookie isn't trusted to claim a browser's past activity.
    if (
        user_id
        and remember
        and not visiting
        and await redis_client.set(f"merged:{body.session_id}:{user_id}", 1, ex=86400, nx=True)
    ):
        await session.execute(
            update(UserEvent)
            .where(UserEvent.session_id == body.session_id, UserEvent.user_id.is_(None))
            .values(user_id=user_id)
        )
    await session.commit()
    if remember:
        await recommendations.touch(user_id, body.session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/recently-viewed", response_model=list[ProductCard])
async def recently_viewed(
    session: SessionDep,
    user: OptionalUser,
    session_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=24)] = 12,
) -> list[ProductCard]:
    mine = recommendations.Visitor(user, session_id).history()
    if mine is None:
        return []
    last_seen = (
        select(UserEvent.product_id, func.max(UserEvent.created_at).label("seen"))
        .where(
            mine,
            UserEvent.event_type == EventType.VIEW_PRODUCT,
            UserEvent.product_id.is_not(None),
        )
        .group_by(UserEvent.product_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(Product, SellerProfile)
            .join(last_seen, last_seen.c.product_id == Product.id)
            .join(SellerProfile, SellerProfile.id == Product.seller_id)
            .where(
                Product.status == ProductStatus.ACTIVE,
                SellerProfile.verification_status == VerificationStatus.VERIFIED,
            )
            .order_by(last_seen.c.seen.desc())
            .limit(limit)
        )
    ).all()
    return await product_cards.cards(session, rows)
