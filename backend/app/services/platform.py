"""Platform settings, audit trail, commission rates and the outbox."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    AuditLog,
    CommissionRule,
    CommissionScope,
    Conversation,
    FulfilmentStatus,
    Message,
    MessageType,
    Notification,
    NotificationCategory,
    PlatformSetting,
    SellerOrder,
    SellerProfile,
    User,
    UserRole,
)
from app.services import chat_service, notification_service

# key -> (default, minimum, maximum). Admins change these without a deploy (plan §4).
SETTINGS: dict[str, tuple[int, int, int]] = {
    "auto_confirm_days": (7, 3, 30),  # shipped -> delivered if the buyer says nothing
    "return_window_days": (7, 7, 30),  # delivered -> completed (seller paid)
    "payment_expiry_minutes": (30, 10, 1440),  # unpaid checkout holds stock this long
    # Deals and pre-orders (plan §5.9, §5.10)
    "availability_response_hours": (24, 1, 168),
    "offer_hours": (24, 1, 168),
    "quote_hours": (24, 1, 168),
    "sourcing_grace_days": (3, 0, 14),  # after the lead time, the buyer may cancel for free
    "early_release_pct": (50, 0, 80),  # paid to a pre-order seller once the item is bought
    # With manual payouts: paid up front when the buyer pays, unless set for that seller.
    "manual_initial_pct": (80, 0, 100),
    # Disputes (plan §5.5)
    "dispute_response_hours": (72, 24, 168),  # the seller answers, or an admin steps in
    "dispute_buyer_days": (3, 1, 14),  # the buyer answers a proposal or a "no"
    "replacement_days": (7, 3, 30),  # to send a replacement, and to confirm it arrived
    # Returns (plan §5.4): each waiting step has a limit
    "return_response_hours": (48, 12, 168),  # the seller answers, or it's approved
    "return_ship_days": (5, 1, 14),  # the buyer sends it, or it's cancelled
    "return_receive_days": (7, 3, 30),  # the seller confirms arrival, or an admin steps in
    "return_inspect_days": (3, 1, 14),
    "return_appeal_days": (3, 1, 14),  # the buyer may dispute a failed inspection
    # Instalments
    "max_balance_days": (30, 7, 30),
    "instalment_grace_hours": (48, 0, 168),
    "max_cancellation_fee_pct": (10, 0, 20),
    # Premium storefronts (plan §5.14)
    "premium_price_naira": (5000, 500, 500_000),  # per month, for new subscriptions
    "premium_grace_days": (3, 0, 14),  # after a failed renewal, before premium switches off
}


async def get_settings(session: AsyncSession) -> dict[str, int]:
    saved = dict((await session.execute(select(PlatformSetting.key, PlatformSetting.value))).all())
    return {key: saved.get(key, default) for key, (default, _, _) in SETTINGS.items()}


async def save_settings(session: AsyncSession, values: dict[str, int], admin_id: UUID) -> None:
    for key, value in values.items():
        if key not in SETTINGS:
            raise ValueError(f"Unknown setting: {key}")
        _, low, high = SETTINGS[key]
        if not low <= value <= high:
            raise ValueError(f"{key.replace('_', ' ')} must be between {low} and {high}")
        stmt = insert(PlatformSetting).values(key=key, value=value, updated_by_id=admin_id)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["key"], set_={"value": value, "updated_by_id": admin_id}
            )
        )


def audit(
    session: AsyncSession,
    entity: str,
    entity_id: UUID,
    from_status: str | None,
    to_status: str,
    actor_id: UUID | None = None,
    note: str | None = None,
) -> None:
    session.add(
        AuditLog(
            entity=entity,
            entity_id=entity_id,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            note=(note or "")[:500] or None,
        )
    )


def set_status(
    session: AsyncSession,
    so: SellerOrder,
    status: FulfilmentStatus,
    actor_id: UUID | None,
    note: str | None = None,
) -> None:
    audit(session, "seller_order", so.id, so.status.value, status.value, actor_id, note)
    so.status = status


# ---------- commission (plan §5.7) ----------


async def commission_rate(
    session: AsyncSession, seller_id: UUID, category_id: UUID, parent_id: UUID | None = None
) -> tuple[Decimal, int]:
    """Most specific active rule wins: seller, then category, then its department, then global.
    Returns (percent, flat fee in kobo). No rule means no commission."""
    rules = list(
        await session.scalars(select(CommissionRule).where(CommissionRule.ended_at.is_(None)))
    )
    by_target = {(r.scope, r.target_id): r for r in rules}
    for key in (
        (CommissionScope.SELLER, seller_id),
        (CommissionScope.CATEGORY, category_id),
        (CommissionScope.CATEGORY, parent_id),
        (CommissionScope.GLOBAL, None),
    ):
        if rule := by_target.get(key):
            return rule.percent, rule.flat_fee
    return Decimal(0), 0


def commission_amount(line_total: int, percent: Decimal, flat: int) -> int:
    """Rounded to the kobo, and never more than the line itself."""
    share = (Decimal(line_total) * percent / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return min(line_total, int(share) + flat)


# ---------- messages created inside a transaction, sent after it commits ----------


class Outbox:
    """Notifications and chat cards. Everything is saved with the caller's transaction and
    only pushed to people once it has committed (`send`)."""

    def __init__(self) -> None:
        self.items: list[Notification] = []
        self.cards: list[tuple[Message, UUID, UUID]] = []  # (message, buyer, seller's user)

    async def add(
        self,
        session: AsyncSession,
        user_id: UUID,
        type_: str,
        title: str,
        body: str,
        url: str,
        group_key: str | None = None,
        category: NotificationCategory = NotificationCategory.ORDERS,
    ) -> None:
        self.items.append(
            await notification_service.create(
                session, user_id, category, type_, title, body, url, group_key=group_key
            )
        )

    async def chat(
        self,
        session: AsyncSession,
        user_id: UUID,
        conversation_id: UUID,
        title: str,
        body: str,
    ) -> None:
        """A deal update: shares the thread's notification, like a new message."""
        self.items.append(
            await notification_service.create(
                session,
                user_id,
                NotificationCategory.CHAT,
                "deal",
                title,
                body,
                f"/inbox/{conversation_id}",
                group_key=f"chat:{conversation_id}",
                data={"conversation_id": str(conversation_id)},
            )
        )

    async def post_card(
        self,
        session: AsyncSession,
        conversation_id: UUID,
        sender_id: UUID | None,
        type_: MessageType,
        payload: dict,
    ) -> Message:
        """Add a card to a thread. Locks the thread so message ids stay in order."""
        conversation = await session.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.seller))
            .with_for_update(of=Conversation)
        )
        message = Message(
            conversation_id=conversation_id, sender_id=sender_id, type=type_, payload=payload
        )
        session.add(message)
        await session.flush()
        await session.refresh(message)
        conversation.last_message_id = message.id
        conversation.last_message_at = datetime.now(UTC)
        if sender_id == conversation.buyer_id:
            conversation.buyer_last_read_id = message.id
        elif sender_id == conversation.seller.user_id:
            conversation.seller_last_read_id = message.id
        self.cards.append((message, conversation.buyer_id, conversation.seller.user_id))
        return message

    async def update_card(self, session: AsyncSession, message_id: int | None, **changes) -> None:
        """Keep a card showing the current state of its request, offer or quote."""
        if message_id is None:
            return
        message = await session.get(Message, message_id, with_for_update=True)
        if message is None:
            return
        message.payload = {**message.payload, **changes}
        row = (
            await session.execute(
                select(Conversation.buyer_id, SellerProfile.user_id)
                .join(SellerProfile, SellerProfile.id == Conversation.seller_id)
                .where(Conversation.id == message.conversation_id)
            )
        ).one()
        self.cards.append((message, row.buyer_id, row.user_id))

    async def send(self) -> None:
        """Call after commit."""
        cards, self.cards = self.cards, []
        for message, buyer_id, seller_user_id in cards:
            await chat_service.publish_message(message, buyer_id, seller_user_id)
        items, self.items = self.items, []
        for n in items:
            await notification_service.dispatch(n)


async def notify_admins(
    session: AsyncSession,
    outbox: Outbox,
    title: str,
    body: str,
    key: str,
    link: str = "/admin/orders",
) -> None:
    admins = await session.scalars(
        select(User.id).where(User.roles.contains([UserRole.ADMIN.value]), User.is_active)
    )
    for admin_id in list(admins):
        await outbox.add(session, admin_id, "admin_attention", title, body, link, key)


def naira(kobo: int) -> str:
    return f"₦{kobo / 100:,.2f}".removesuffix(".00")
