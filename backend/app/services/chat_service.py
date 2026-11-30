"""Buyer and seller chat (plan §5.12)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import realtime
from app.core.config import settings
from app.core.storage import public_url
from app.models import (
    Conversation,
    EventType,
    Message,
    MessageType,
    NotificationCategory,
    Product,
    ProductStatus,
    SellerProfile,
    Storefront,
    User,
    VerificationStatus,
)
from app.schemas.chat import (
    ConversationDetail,
    ConversationSummary,
    Counterpart,
    MessageOut,
    Side,
)
from app.services import notification_service, safety
from app.services import recommendation_service as recommendations

CARD_TYPES = (MessageType.REQUEST, MessageType.OFFER, MessageType.QUOTE)


class ChatError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class Participation:
    conversation: Conversation
    side: Side  # which side the current user is on

    @property
    def seller_user_id(self) -> UUID:
        return self.conversation.seller.user_id

    @property
    def other_user_id(self) -> UUID:
        return self.seller_user_id if self.side == "buying" else self.conversation.buyer_id

    @property
    def my_last_read(self) -> int:
        c = self.conversation
        return c.buyer_last_read_id if self.side == "buying" else c.seller_last_read_id

    @property
    def their_last_read(self) -> int:
        c = self.conversation
        return c.seller_last_read_id if self.side == "buying" else c.buyer_last_read_id

    @property
    def blocked_by_me(self) -> bool:
        c = self.conversation
        return c.buyer_blocked if self.side == "buying" else c.seller_blocked

    @property
    def blocked(self) -> bool:
        return self.conversation.buyer_blocked or self.conversation.seller_blocked


def _query():
    return select(Conversation).options(
        selectinload(Conversation.buyer), selectinload(Conversation.seller)
    )


async def participation(
    session: AsyncSession, user: User, conversation_id: UUID, lock: bool = False
) -> Participation:
    """The user's place in a conversation. Outsiders get the same 404 as a missing thread."""
    stmt = _query().where(Conversation.id == conversation_id)
    if lock:  # serialises sends so message ids are in commit order within a thread
        stmt = stmt.with_for_update(of=Conversation)
    conversation = await session.scalar(stmt.execution_options(populate_existing=True))
    if conversation is not None:
        if conversation.buyer_id == user.id:
            return Participation(conversation, "buying")
        if conversation.seller.user_id == user.id:
            return Participation(conversation, "selling")
    raise ChatError(404, "Conversation not found")


async def start(session: AsyncSession, buyer: User, seller_slug: str) -> Conversation:
    seller = await session.scalar(
        select(SellerProfile).where(
            SellerProfile.slug == seller_slug,
            SellerProfile.verification_status == VerificationStatus.VERIFIED,
        )
    )
    if seller is None:
        raise ChatError(404, "Store not found")
    if seller.user_id == buyer.id:
        raise ChatError(409, "This is your own store")
    stmt = _query().where(Conversation.buyer_id == buyer.id, Conversation.seller_id == seller.id)
    existing = await session.scalar(stmt)
    if existing:
        return existing
    # Two requests can arrive together (double tap, two tabs): the second keeps the first's thread.
    await session.execute(
        insert(Conversation)
        .values(buyer_id=buyer.id, seller_id=seller.id)
        .on_conflict_do_nothing(constraint="uq_conversations_buyer_seller")
    )
    return await session.scalar(stmt)


async def seller_user_id(session: AsyncSession, seller_id: UUID) -> UUID:
    return await session.scalar(select(SellerProfile.user_id).where(SellerProfile.id == seller_id))


def buyer_display_name(user: User) -> str:
    """Sellers see a buyer's first name and initial, not their full details."""
    parts = user.full_name.split()
    return f"{parts[0]} {parts[-1][0]}." if len(parts) > 1 else parts[0]


async def _logo_urls(session: AsyncSession, seller_ids: set[UUID]) -> dict[UUID, str]:
    if not seller_ids:
        return {}
    rows = await session.execute(
        select(Storefront.seller_id, Storefront.published_config).where(
            Storefront.seller_id.in_(seller_ids)
        )
    )
    return {
        sid: public_url(config["logo_key"])
        for sid, config in rows
        if config and config.get("logo_key")
    }


def preview(message: Message | None) -> str:
    if message is None:
        return ""
    if message.type == MessageType.IMAGE:
        return "📷 Photo"
    if message.type == MessageType.PRODUCT:
        return f"Asking about {message.payload.get('title', 'a product')}"
    if message.type in CARD_TYPES:
        what = {
            MessageType.REQUEST: "Availability request",
            MessageType.OFFER: "Offer",
            MessageType.QUOTE: "Quote",
        }[message.type]
        return f"{what}: {message.payload.get('title', 'a product')}"
    return message.body[:120]


def message_out(m: Message, viewer_id: UUID | None, seller_user_id: UUID) -> MessageOut:
    return MessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        type=m.type,
        mine=m.sender_id is not None and m.sender_id == viewer_id,
        from_seller=m.sender_id == seller_user_id,
        body=m.body,
        product=m.payload if m.type == MessageType.PRODUCT else None,
        card=m.payload if m.type in CARD_TYPES else None,
        image_url=(
            f"{settings.api_public_url}{settings.api_v1_prefix}/conversations/"
            f"{m.conversation_id}/messages/{m.id}/image"
            if m.type == MessageType.IMAGE
            else None
        ),
        flagged=m.flagged,
        client_id=m.client_id,
        created_at=m.created_at,
    )


async def summaries(
    session: AsyncSession, user: User, conversations: list[Participation]
) -> list[ConversationSummary]:
    if not conversations:
        return []
    last_ids = [p.conversation.last_message_id for p in conversations]
    lasts = {
        m.id: m
        for m in await session.scalars(
            select(Message).where(Message.id.in_(filter(None, last_ids)))
        )
    }
    unread_filters = [
        and_(Message.conversation_id == p.conversation.id, Message.id > p.my_last_read)
        for p in conversations
    ]
    unread = dict(
        (
            await session.execute(
                select(Message.conversation_id, func.count())
                .where(or_(*unread_filters), Message.sender_id != user.id)
                .group_by(Message.conversation_id)
            )
        ).all()
    )
    logos = await _logo_urls(
        session, {p.conversation.seller_id for p in conversations if p.side == "buying"}
    )
    out = []
    for p in conversations:
        c = p.conversation
        last = lasts.get(c.last_message_id)
        counterpart = (
            Counterpart(
                name=c.seller.store_name, slug=c.seller.slug, logo_url=logos.get(c.seller_id)
            )
            if p.side == "buying"
            else Counterpart(name=buyer_display_name(c.buyer), slug=None)
        )
        out.append(
            ConversationSummary(
                id=c.id,
                side=p.side,
                counterpart=counterpart,
                last_message_preview=preview(last),
                last_message_at=c.last_message_at,
                last_message_mine=bool(last and last.sender_id == user.id),
                unread_count=unread.get(c.id, 0),
            )
        )
    return out


async def list_conversations(
    session: AsyncSession, user: User, side: Side, q: str | None
) -> list[ConversationSummary]:
    stmt = _query().where(Conversation.last_message_at.is_not(None))
    if side == "buying":
        stmt = stmt.where(Conversation.buyer_id == user.id)
    else:
        if user.seller_profile is None:
            return []
        stmt = stmt.where(Conversation.seller_id == user.seller_profile.id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        in_messages = select(Message.conversation_id).where(Message.body.ilike(like))
        if side == "buying":
            name_match = Conversation.seller.has(SellerProfile.store_name.ilike(like))
        else:
            name_match = Conversation.buyer.has(User.full_name.ilike(like))
        stmt = stmt.where(or_(name_match, Conversation.id.in_(in_messages)))
    rows = await session.scalars(stmt.order_by(Conversation.last_message_at.desc()).limit(100))
    return await summaries(session, user, [Participation(c, side) for c in rows])


async def detail(session: AsyncSession, user: User, p: Participation) -> ConversationDetail:
    base = (await summaries(session, user, [p]))[0]
    online, last_seen = await realtime.presence_of(p.other_user_id)
    return ConversationDetail(
        **base.model_dump(),
        online=online,
        last_seen_at=last_seen,
        their_last_read_id=p.their_last_read,
        my_last_read_id=p.my_last_read,
        blocked_by_me=p.blocked_by_me,
        blocked=p.blocked,
    )


async def messages_page(
    session: AsyncSession,
    conversation_id: UUID,
    before: int | None,
    after: int | None,
    limit: int,
) -> tuple[list[Message], bool]:
    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if after is not None:  # catching up after a reconnect: oldest first from the cursor
        rows = list(
            await session.scalars(stmt.where(Message.id > after).order_by(Message.id).limit(limit))
        )
        return rows, False
    if before is not None:
        stmt = stmt.where(Message.id < before)
    rows = list(await session.scalars(stmt.order_by(Message.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    return list(reversed(rows[:limit])), has_more


async def _product_card(session: AsyncSession, seller_id: UUID, slug: str) -> dict | None:
    product = await session.scalar(
        select(Product)
        .where(
            Product.slug == slug,
            Product.seller_id == seller_id,
            Product.status == ProductStatus.ACTIVE,
        )
        .options(selectinload(Product.images))
    )
    if product is None:
        return None
    return {
        "product_id": str(product.id),
        "slug": product.slug,
        "title": product.title,
        # A snapshot: what the buyer saw when asking, even if the price changes later.
        "price": product.price_min,
        "thumb_url": public_url(product.images[0].key_thumb) if product.images else None,
    }


async def find_duplicate(session: AsyncSession, user_id: UUID, client_id: UUID) -> Message | None:
    return await session.scalar(
        select(Message).where(Message.sender_id == user_id, Message.client_id == client_id)
    )


async def publish_message(m: Message, buyer_id: UUID, seller_user_id: UUID) -> None:
    """Show a new or updated message to both people, each from their own side."""
    for viewer in (buyer_id, seller_user_id):
        await realtime.publish(
            [viewer],
            {
                "type": "message",
                "conversation_id": str(m.conversation_id),
                "message": message_out(m, viewer, seller_user_id).model_dump(mode="json"),
            },
        )


async def send(
    session: AsyncSession,
    user: User,
    p: Participation,
    *,
    type_: MessageType,
    client_id: UUID,
    body: str = "",
    payload: dict | None = None,
    product_slug: str | None = None,
) -> Message:
    """Store a message, commit, then notify both sides. `p` must have been loaded with
    `lock=True`."""
    if p.blocked:
        raise ChatError(403, "You can't send messages in this conversation.")
    c = p.conversation
    new: list[Message] = []

    if product_slug and p.side == "buying":
        card = await _product_card(session, c.seller_id, product_slug)
        previous_card = await session.scalar(
            select(Message.payload)
            .where(Message.conversation_id == c.id, Message.type == MessageType.PRODUCT)
            .order_by(Message.id.desc())
            .limit(1)
        )
        # Only add a card when the subject changes.
        if card and (previous_card or {}).get("product_id") != card["product_id"]:
            new.append(
                Message(
                    conversation_id=c.id, sender_id=user.id, type=MessageType.PRODUCT, payload=card
                )
            )
            session.add(new[-1])
            await session.flush()
            await recommendations.record(
                session,
                user.id,
                EventType.CHAT_STARTED,
                product_id=UUID(card["product_id"]),
            )

    message = Message(
        conversation_id=c.id,
        sender_id=user.id,
        type=type_,
        body=body,
        payload=payload or {},
        flagged=safety.looks_off_platform(body),
        client_id=client_id,
    )
    session.add(message)
    await session.flush()
    await session.refresh(message)
    new.append(message)

    c.last_message_id = message.id
    c.last_message_at = datetime.now(UTC)
    # Sending implies you've read the thread.
    if p.side == "buying":
        c.buyer_last_read_id = message.id
        sender_name = buyer_display_name(c.buyer)
    else:
        c.seller_last_read_id = message.id
        sender_name = c.seller.store_name
    notification = await notification_service.create(
        session,
        p.other_user_id,
        NotificationCategory.CHAT,
        "chat_message",
        sender_name,
        preview(message),
        f"/inbox/{c.id}",
        group_key=f"chat:{c.id}",
        data={"conversation_id": str(c.id)},
    )
    await session.commit()

    for m in new:
        await session.refresh(m)
        await publish_message(m, c.buyer_id, p.seller_user_id)
    await notification_service.dispatch(notification)
    return message


async def mark_read(session: AsyncSession, user: User, p: Participation, up_to: int) -> int:
    c = p.conversation
    newest = c.last_message_id or 0
    value = max(p.my_last_read, min(up_to, newest))
    changed = value != p.my_last_read
    if p.side == "buying":
        c.buyer_last_read_id = value
    else:
        c.seller_last_read_id = value
    if value >= newest:
        await notification_service.mark_read(session, user.id, group_key=f"chat:{c.id}")
    await session.commit()
    if changed:
        await realtime.publish(
            [user.id, p.other_user_id],
            {
                "type": "read",
                "conversation_id": str(c.id),
                "side": p.side,
                "last_read_id": value,
            },
        )
    return value


async def unread_totals(session: AsyncSession, user: User) -> dict[str, int]:
    async def count(where, last_read) -> int:
        return await session.scalar(
            select(func.count())
            .select_from(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(where, Message.id > last_read, Message.sender_id != user.id)
        )

    selling = 0
    if user.seller_profile:
        selling = await count(
            Conversation.seller_id == user.seller_profile.id, Conversation.seller_last_read_id
        )
    return {
        "buying": await count(Conversation.buyer_id == user.id, Conversation.buyer_last_read_id),
        "selling": selling,
        "notifications": await notification_service.unread_count(session, user.id),
    }
