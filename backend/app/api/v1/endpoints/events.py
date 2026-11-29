"""Event tracking (plan §5.2, tier T0) and recently viewed products."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status
from sqlalchemy import func, or_, select, update

from app.api.deps import OptionalUser, SessionDep
from app.core.rate_limit import enforce_rate_limit
from app.core.redis import redis_client
from app.models import (
    EventType,
    Product,
    ProductStatus,
    SellerProfile,
    UserEvent,
    VerificationStatus,
)
from app.schemas.marketplace import EventBatch, ProductCard
from app.services.search_service import _cards

router = APIRouter(tags=["events"])

VIEW_DEDUPE_SECONDS = 6 * 3600


@router.post("/events", status_code=status.HTTP_204_NO_CONTENT)
async def track(body: EventBatch, request: Request, session: SessionDep, user: OptionalUser):
    await enforce_rate_limit(request, "events", str(body.session_id), 120)
    user_id = user.id if user else None

    product_ids = {e.product_id for e in body.events if e.product_id}
    existing = (
        set(await session.scalars(select(Product.id).where(Product.id.in_(product_ids))))
        if product_ids
        else set()
    )
    for e in body.events:
        session.add(
            UserEvent(
                user_id=user_id,
                session_id=body.session_id,
                event_type=e.type,
                product_id=e.product_id if e.product_id in existing else None,
                category_id=e.category_id,
                query=(e.query or "").strip()[:200] or None,
                properties={k: v for k, v in list(e.properties.items())[:10]},
            )
        )
        # Count a product view once per visitor per 6 hours.
        if e.type == EventType.VIEW_PRODUCT and e.product_id in existing:
            key = f"viewed:{body.session_id}:{e.product_id}"
            if await redis_client.set(key, 1, ex=VIEW_DEDUPE_SECONDS, nx=True):
                await session.execute(
                    update(Product)
                    .where(Product.id == e.product_id)
                    .values(view_count=Product.view_count + 1)
                    .execution_options(synchronize_session=False)
                )

    # Attach this browser's anonymous history to the account the first time we see them signed in.
    if user_id and await redis_client.set(
        f"merged:{body.session_id}:{user_id}", 1, ex=86400, nx=True
    ):
        await session.execute(
            update(UserEvent)
            .where(UserEvent.session_id == body.session_id, UserEvent.user_id.is_(None))
            .values(user_id=user_id)
        )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/recently-viewed", response_model=list[ProductCard])
async def recently_viewed(
    session: SessionDep,
    user: OptionalUser,
    session_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=24)] = 12,
) -> list[ProductCard]:
    who = []
    if user:
        who.append(UserEvent.user_id == user.id)
    if session_id:
        who.append(UserEvent.session_id == session_id)
    if not who:
        return []
    last_seen = (
        select(UserEvent.product_id, func.max(UserEvent.created_at).label("seen"))
        .where(
            or_(*who),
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
    return await _cards(session, rows)
