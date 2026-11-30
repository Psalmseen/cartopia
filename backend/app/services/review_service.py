"""Reviews and review prompts (plan §5.3). Only a delivered purchase can be reviewed."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.storage import public_url
from app.models import (
    EventType,
    FulfilmentStatus,
    Order,
    OrderItem,
    Product,
    PromptStatus,
    Review,
    ReviewPrompt,
    SellerOrder,
    SellerProfile,
    User,
    UserEvent,
)
from app.schemas.review import ReviewedItem, ReviewOut, ReviewPhoto
from app.services.chat_service import buyer_display_name
from app.services.errors import OrderError
from app.services.platform import Outbox, audit

EDIT_DAYS = 30
REMIND_DAYS = 3
MAX_PHOTOS = 4
RECEIVED = (FulfilmentStatus.DELIVERED, FulfilmentStatus.COMPLETED)


def _received() -> list:
    """The buyer has the goods and isn't saying otherwise."""
    return [
        SellerOrder.status.in_(RECEIVED),
        SellerOrder.not_received_at.is_(None),
        OrderItem.product_id.is_not(None),
    ]


async def prompt_for(session: AsyncSession, so: SellerOrder, outbox: Outbox) -> None:
    """An order was delivered: ask the buyer about each item, once."""
    items = [i for i in so.items if i.product_id]
    if not items:
        return
    buyer_id = so.order.buyer_id
    created = await session.execute(
        insert(ReviewPrompt)
        .values([{"id": uuid4(), "user_id": buyer_id, "order_item_id": i.id} for i in items])
        .on_conflict_do_nothing(index_elements=["order_item_id"])
    )
    if not created.rowcount:
        return
    what = items[0].title if len(items) == 1 else f"your {len(items)} items"
    await outbox.add(
        session,
        buyer_id,
        "review_prompt",
        "How was it?",
        f"Rate {what} from {so.seller.store_name}.",
        "/account/reviews",
        group_key=f"review:{so.id}",
    )


# ---------- reading ----------


def _item_query():
    return (
        select(OrderItem, SellerOrder, SellerProfile.store_name)
        .join(SellerOrder, SellerOrder.id == OrderItem.seller_order_id)
        .join(Order, Order.id == SellerOrder.order_id)
        .join(SellerProfile, SellerProfile.id == SellerOrder.seller_id)
    )


def reviewed_item(item: OrderItem, so: SellerOrder, store_name: str) -> ReviewedItem:
    return ReviewedItem(
        order_id=so.order_id,
        order_item_id=item.id,
        title=item.title,
        variant_label=item.variant_label,
        product_slug=item.product_slug,
        thumb_url=public_url(item.thumb_key) if item.thumb_key else None,
        store_name=store_name,
        delivered_at=so.delivered_at,
    )


async def items_by_id(session: AsyncSession, ids: list[UUID]) -> dict[UUID, ReviewedItem]:
    rows = await session.execute(_item_query().where(OrderItem.id.in_(ids)))
    return {item.id: reviewed_item(item, so, name) for item, so, name in rows}


async def waiting(session: AsyncSession, buyer_id: UUID) -> list[ReviewedItem]:
    """Everything this buyer received and hasn't reviewed."""
    rows = await session.execute(
        _item_query()
        .where(
            Order.buyer_id == buyer_id,
            *_received(),
            OrderItem.id.not_in(select(Review.order_item_id).where(Review.buyer_id == buyer_id)),
        )
        .order_by(SellerOrder.delivered_at.desc())
        .limit(50)
    )
    return [reviewed_item(item, so, name) for item, so, name in rows]


async def due_prompts(session: AsyncSession, buyer_id: UUID):
    """Prompts to show now, oldest delivery first."""
    rows = await session.execute(
        _item_query()
        .add_columns(ReviewPrompt.id)
        .join(ReviewPrompt, ReviewPrompt.order_item_id == OrderItem.id)
        .where(
            ReviewPrompt.user_id == buyer_id,
            ReviewPrompt.status == PromptStatus.PENDING,
            (ReviewPrompt.remind_after.is_(None))
            | (ReviewPrompt.remind_after <= datetime.now(UTC)),
            *_received(),
        )
        .order_by(SellerOrder.delivered_at, OrderItem.title)
        .limit(10)
    )
    return [(prompt_id, reviewed_item(item, so, name)) for item, so, name, prompt_id in rows]


def review_query():
    return select(Review).options(selectinload(Review.buyer), selectinload(Review.item))


def review_out(review: Review) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        comment=review.comment,
        photos=[
            ReviewPhoto(
                id=p["id"], url=public_url(p["key_full"]), thumb_url=public_url(p["key_thumb"])
            )
            for p in review.photos
        ],
        reviewer=buyer_display_name(review.buyer),
        variant_label=review.item.variant_label,
        created_at=review.created_at,
        edited_at=review.edited_at,
        seller_reply=review.seller_reply,
        replied_at=review.replied_at,
    )


def editable(review: Review) -> bool:
    return review.hidden_at is None and datetime.now(UTC) < review.created_at + timedelta(
        days=EDIT_DAYS
    )


async def distribution(session: AsyncSession, product_id: UUID) -> dict[int, int]:
    rows = await session.execute(
        select(Review.rating, func.count())
        .where(Review.product_id == product_id, Review.hidden_at.is_(None))
        .group_by(Review.rating)
    )
    found = dict(rows.all())
    return {stars: found.get(stars, 0) for stars in range(5, 0, -1)}


# ---------- writing ----------


async def update_rating(session: AsyncSession, product_id: UUID | None) -> None:
    """Keep the product's stored average and count right. The product row is locked first, so
    two reviews saved together are both counted."""
    if product_id is None:
        return
    product = await session.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    count, average = (
        await session.execute(
            select(func.count(), func.avg(Review.rating)).where(
                Review.product_id == product_id, Review.hidden_at.is_(None)
            )
        )
    ).one()
    product.rating_count = count
    product.rating_avg = round(average, 2) if average is not None else None


async def create(
    session: AsyncSession,
    outbox: Outbox,
    buyer: User,
    order_item_id: UUID,
    rating: int,
    comment: str,
) -> Review:
    row = (
        await session.execute(
            _item_query().where(
                OrderItem.id == order_item_id, Order.buyer_id == buyer.id, *_received()
            )
        )
    ).first()
    if row is None:
        raise OrderError("You can review an item once it has been delivered to you", 404)
    item, so, _ = row
    review_id = uuid4()
    saved = await session.execute(
        insert(Review)
        .values(
            id=review_id,
            order_item_id=item.id,
            product_id=item.product_id,
            seller_id=so.seller_id,
            buyer_id=buyer.id,
            rating=rating,
            comment=comment,
        )
        .on_conflict_do_nothing(index_elements=["order_item_id"])
    )
    if not saved.rowcount:
        raise OrderError("You've already reviewed this item. You can edit your review.")
    await update_rating(session, item.product_id)
    prompt = await session.scalar(
        select(ReviewPrompt).where(ReviewPrompt.order_item_id == item.id).with_for_update()
    )
    if prompt:
        prompt.status = PromptStatus.SUBMITTED
    session.add(
        UserEvent(
            user_id=buyer.id,
            session_id=buyer.id,
            event_type=EventType.REVIEW,
            product_id=item.product_id,
            properties={"rating": rating},
        )
    )
    seller = await session.get(SellerProfile, so.seller_id)
    await outbox.add(
        session,
        seller.user_id,
        "review_posted",
        f"New {rating}-star review",
        f"{buyer_display_name(buyer)} reviewed {item.title}.",
        "/seller/reviews",
        group_key=f"reviewed:{review_id}",
    )
    await session.flush()
    return await session.scalar(review_query().where(Review.id == review_id))


async def locked(session: AsyncSession, review_id: UUID) -> Review | None:
    return await session.scalar(
        review_query()
        .where(Review.id == review_id)
        .with_for_update(of=Review)
        .execution_options(populate_existing=True)
    )


async def own(session: AsyncSession, buyer: User, review_id: UUID) -> Review:
    """The buyer's review, locked, if it can still be changed."""
    review = await locked(session, review_id)
    if review is None or review.buyer_id != buyer.id:
        raise OrderError("Review not found", 404)
    if not editable(review):
        raise OrderError(
            "This review was removed"
            if review.hidden_at
            else f"Reviews can be edited for {EDIT_DAYS} days"
        )
    return review


async def edit(
    session: AsyncSession, buyer: User, review_id: UUID, rating: int, comment: str
) -> Review:
    review = await own(session, buyer, review_id)
    if (review.rating, review.comment) != (rating, comment):
        review.rating, review.comment = rating, comment
        review.edited_at = datetime.now(UTC)
        await session.flush()
        await update_rating(session, review.product_id)
    return review


async def reply(
    session: AsyncSession, outbox: Outbox, seller: User, review_id: UUID, body: str
) -> Review:
    """The seller's one public answer."""
    review = await locked(session, review_id)
    if (
        review is None
        or seller.seller_profile is None
        or review.seller_id != seller.seller_profile.id
        or review.hidden_at
    ):
        raise OrderError("Review not found", 404)
    if review.seller_reply:
        raise OrderError("You've already replied to this review")
    review.seller_reply = body
    review.replied_at = datetime.now(UTC)
    await outbox.add(
        session,
        review.buyer_id,
        "review_reply",
        f"{seller.seller_profile.store_name} replied to your review",
        body[:200],
        "/account/reviews",
        group_key=f"reply:{review.id}",
    )
    return review


async def set_hidden(
    session: AsyncSession, admin: User, review_id: UUID, reason: str | None
) -> Review:
    """Admin moderation: a reason hides the review, none restores it."""
    review = await locked(session, review_id)
    if review is None:
        raise OrderError("Review not found", 404)
    if bool(review.hidden_at) == bool(reason):
        raise OrderError("This review is already " + ("hidden" if reason else "visible"))
    review.hidden_at = datetime.now(UTC) if reason else None
    review.hidden_reason = reason
    audit(
        session,
        "review",
        review.id,
        "visible" if reason else "hidden",
        "hidden" if reason else "visible",
        admin.id,
        reason,
    )
    await session.flush()
    await update_rating(session, review.product_id)
    return review
