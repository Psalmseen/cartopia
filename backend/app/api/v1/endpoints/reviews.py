"""Reviews: what buyers write, what everyone reads, seller replies and moderation."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import AdminUser, CurrentUser, SellerUser, SessionDep
from app.api.v1.endpoints.deals_common import finish, run
from app.core.rate_limit import enforce_rate_limit
from app.core.storage import UploadRejected
from app.models import (
    Product,
    ProductStatus,
    PromptStatus,
    Review,
    ReviewPrompt,
    SellerProfile,
    VerificationStatus,
)
from app.schemas.review import (
    AdminReview,
    HideIn,
    MyReview,
    MyReviews,
    ProductReviews,
    PromptAction,
    RatingSummary,
    ReplyIn,
    ReviewBody,
    ReviewIn,
    ReviewPromptOut,
    SellerReview,
)
from app.services import review_service as reviews
from app.services import safety
from app.services.image_service import delete_product_image, process_product_image
from app.services.platform import Outbox

router = APIRouter(tags=["reviews"])

PAGE = 10


async def _mine(session, review: Review) -> MyReview:
    items = await reviews.items_by_id(session, [review.order_item_id])
    return MyReview(
        **reviews.review_out(review).model_dump(),
        item=items[review.order_item_id],
        editable=reviews.editable(review),
        hidden_reason=review.hidden_reason,
    )


# ---------- everyone ----------


@router.get("/products/{slug}/reviews", response_model=ProductReviews)
async def product_reviews(
    slug: str,
    session: SessionDep,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
):
    product = await session.scalar(
        select(Product)
        .join(SellerProfile, SellerProfile.id == Product.seller_id)
        .where(
            Product.slug == slug,
            Product.status == ProductStatus.ACTIVE,
            SellerProfile.verification_status == VerificationStatus.VERIFIED,
        )
    )
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    where = [Review.product_id == product.id, Review.hidden_at.is_(None)]
    if rating:
        where.append(Review.rating == rating)
    total = await session.scalar(select(func.count()).select_from(Review).where(*where))
    rows = await session.scalars(
        reviews.review_query()
        .where(*where)
        .order_by(Review.created_at.desc(), Review.id)
        .limit(PAGE)
        .offset((page - 1) * PAGE)
    )
    return ProductReviews(
        summary=RatingSummary(
            average=float(product.rating_avg) if product.rating_avg is not None else None,
            count=product.rating_count,
            distribution=await reviews.distribution(session, product.id),
        ),
        items=[reviews.review_out(r) for r in rows],
        total=total,
        page=page,
        pages=max(1, -(-total // PAGE)),
    )


# ---------- buyer ----------


@router.get("/me/review-prompts", response_model=list[ReviewPromptOut])
async def prompts(user: CurrentUser, session: SessionDep):
    """Items to ask about now (delivered, not yet answered or put off)."""
    return [
        ReviewPromptOut(id=prompt_id, **item.model_dump())
        for prompt_id, item in await reviews.due_prompts(session, user.id)
    ]


@router.patch("/me/review-prompts/{prompt_id}", status_code=204)
async def answer_prompt(
    prompt_id: UUID, body: PromptAction, user: CurrentUser, session: SessionDep
) -> None:
    """Remind me later (3 days), or don't ask again."""
    prompt = await session.get(ReviewPrompt, prompt_id, with_for_update=True)
    if prompt is None or prompt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prompt not found")
    if prompt.status == PromptStatus.PENDING:
        if body.action == "later":
            prompt.remind_after = datetime.now(UTC) + timedelta(days=reviews.REMIND_DAYS)
        else:
            prompt.status = PromptStatus.DISMISSED
    await session.commit()


@router.get("/me/reviews", response_model=MyReviews)
async def my_reviews(user: CurrentUser, session: SessionDep):
    rows = list(
        await session.scalars(
            reviews.review_query()
            .where(Review.buyer_id == user.id)
            .order_by(Review.created_at.desc())
            .limit(100)
        )
    )
    items = await reviews.items_by_id(session, [r.order_item_id for r in rows])
    return MyReviews(
        waiting=await reviews.waiting(session, user.id),
        written=[
            MyReview(
                **reviews.review_out(r).model_dump(),
                item=items[r.order_item_id],
                editable=reviews.editable(r),
                hidden_reason=r.hidden_reason,
            )
            for r in rows
        ],
    )


@router.post("/reviews", response_model=MyReview, status_code=201)
async def write(body: ReviewIn, request: Request, user: CurrentUser, session: SessionDep):
    await enforce_rate_limit(request, "review", str(user.id), 20)
    outbox = Outbox()
    review = await run(
        reviews.create(session, outbox, user, body.order_item_id, body.rating, body.comment)
    )
    await finish(session, outbox)
    return await _mine(session, review)


@router.patch("/reviews/{review_id}", response_model=MyReview)
async def edit(review_id: UUID, body: ReviewBody, user: CurrentUser, session: SessionDep):
    review = await run(reviews.edit(session, user, review_id, body.rating, body.comment))
    await session.commit()
    return await _mine(session, review)


@router.post("/reviews/{review_id}/photos", response_model=MyReview, status_code=201)
async def add_photo(
    review_id: UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
):
    await enforce_rate_limit(request, "review-photo", str(user.id), 20)
    review = await run(reviews.own(session, user, review_id))
    if len(review.photos) >= reviews.MAX_PHOTOS:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A review can have {reviews.MAX_PHOTOS} photos"
        )
    try:
        image = await asyncio.to_thread(
            process_product_image, await file.read(), f"reviews/{review.id}"
        )
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    review.photos = [
        *review.photos,
        {"id": uuid4().hex, "key_full": image.key_full, "key_thumb": image.key_thumb},
    ]
    await session.commit()
    return await _mine(session, await reviews.locked(session, review_id))


@router.delete("/reviews/{review_id}/photos/{photo_id}", response_model=MyReview)
async def remove_photo(review_id: UUID, photo_id: str, user: CurrentUser, session: SessionDep):
    review = await run(reviews.own(session, user, review_id))
    photo = next((p for p in review.photos if p["id"] == photo_id), None)
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found")
    review.photos = [p for p in review.photos if p["id"] != photo_id]
    await session.commit()
    await asyncio.to_thread(delete_product_image, photo["key_full"], photo["key_thumb"])
    return await _mine(session, await reviews.locked(session, review_id))


# ---------- seller ----------


async def _with_product(session, rows: list[Review]) -> list[dict]:
    items = await reviews.items_by_id(session, [r.order_item_id for r in rows])
    return [
        {
            **reviews.review_out(r).model_dump(),
            "product_title": items[r.order_item_id].title,
            "product_slug": items[r.order_item_id].product_slug,
        }
        for r in rows
    ]


@router.get("/seller/reviews", response_model=list[SellerReview])
async def seller_reviews(user: SellerUser, session: SessionDep, unanswered: bool = False):
    if user.seller_profile is None:
        return []
    where = [Review.seller_id == user.seller_profile.id, Review.hidden_at.is_(None)]
    if unanswered:
        where.append(Review.seller_reply.is_(None))
    rows = list(
        await session.scalars(
            reviews.review_query().where(*where).order_by(Review.created_at.desc()).limit(100)
        )
    )
    return await _with_product(session, rows)


@router.post("/seller/reviews/{review_id}/reply", response_model=SellerReview)
async def reply(review_id: UUID, body: ReplyIn, user: SellerUser, session: SessionDep):
    outbox = Outbox()
    review = await run(reviews.reply(session, outbox, user, review_id, body.body))
    await finish(session, outbox)
    return (await _with_product(session, [await reviews.locked(session, review.id)]))[0]


# ---------- admin ----------


async def _admin(session, rows: list[Review]) -> list[AdminReview]:
    stores = dict(
        (
            await session.execute(
                select(SellerProfile.id, SellerProfile.store_name).where(
                    SellerProfile.id.in_([r.seller_id for r in rows])
                )
            )
        ).all()
    )
    return [
        AdminReview(
            **base,
            store_name=stores[r.seller_id],
            hidden_at=r.hidden_at,
            hidden_reason=r.hidden_reason,
            flagged=safety.looks_off_platform(f"{r.comment} {r.seller_reply or ''}"),
        )
        for r, base in zip(rows, await _with_product(session, rows), strict=True)
    ]


@router.get("/admin/reviews", response_model=list[AdminReview])
async def moderation(_: AdminUser, session: SessionDep, hidden: bool = False):
    rows = list(
        await session.scalars(
            reviews.review_query()
            .where(Review.hidden_at.is_not(None) if hidden else Review.hidden_at.is_(None))
            .order_by(Review.created_at.desc())
            .limit(100)
        )
    )
    return await _admin(session, rows)


@router.post("/admin/reviews/{review_id}/hide", status_code=204)
async def hide(review_id: UUID, body: HideIn, admin: AdminUser, session: SessionDep) -> None:
    await run(reviews.set_hidden(session, admin, review_id, body.reason))
    await session.commit()


@router.post("/admin/reviews/{review_id}/restore", status_code=204)
async def restore(review_id: UUID, admin: AdminUser, session: SessionDep) -> None:
    await run(reviews.set_hidden(session, admin, review_id, None))
    await session.commit()
