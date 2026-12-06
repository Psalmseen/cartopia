"""In-app notifications, preferences and delivery (plan §5.13)."""

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from pywebpush import WebPushException, webpush
from sqlalchemy import case, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import metrics, queue, realtime
from app.core.config import settings
from app.core.redis import redis_client
from app.models import (
    Conversation,
    Dispute,
    Notification,
    NotificationCategory,
    NotificationPreference,
    Order,
    PushSubscription,
    Return,
    SellerOrder,
    SellerProfile,
    User,
)
from app.services.email_service import send_email

logger = logging.getLogger("cartopia.notifications")

# category -> channel -> default
DEFAULT_PREFERENCES: dict[str, dict[str, bool]] = {
    "chat": {"push": True, "email": False},
    "account": {"push": True},  # account emails are essential and always sent
    "orders": {"push": True, "email": True},
}
# Delay chat pushes briefly: if the recipient has the thread open it's read before we send.
CHAT_PUSH_DELAY = 3
CHAT_EMAIL_COOLDOWN = 15 * 60
# Someone is waiting on these.
URGENT = (NotificationCategory.CHAT, NotificationCategory.ORDERS)

# Web Push endpoints are client-supplied URLs the worker will POST to: only real push services.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "android.googleapis.com",
    "web.push.apple.com",
    ".push.apple.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
)


def endpoint_allowed(endpoint: str) -> bool:
    url = urlsplit(endpoint)
    extra = {h.strip() for h in settings.push_extra_allowed_hosts.split(",") if h.strip()}
    if url.netloc in extra:  # local testing only; rejected in staging/production config
        return url.scheme in ("http", "https")
    host = url.hostname or ""
    if url.scheme != "https" or url.username or url.port not in (None, 443):
        return False
    return any(host.endswith(p) if p.startswith(".") else host == p for p in PUSH_HOSTS)


async def get_preferences(session: AsyncSession, user_id: UUID) -> dict[str, dict[str, bool]]:
    saved = await session.get(NotificationPreference, user_id)
    stored = saved.settings if saved else {}
    return {
        category: {c: bool(stored.get(category, {}).get(c, d)) for c, d in channels.items()}
        for category, channels in DEFAULT_PREFERENCES.items()
    }


async def save_preferences(
    session: AsyncSession, user_id: UUID, changes: dict[str, dict[str, bool]]
) -> dict[str, dict[str, bool]]:
    current = await get_preferences(session, user_id)
    for category, channels in changes.items():
        for channel, value in channels.items():
            if channel in current.get(category, {}):
                current[category][channel] = value
    stmt = insert(NotificationPreference).values(user_id=user_id, settings=current)
    await session.execute(
        stmt.on_conflict_do_update(index_elements=["user_id"], set_={"settings": current})
    )
    return current


async def create(
    session: AsyncSession,
    user_id: UUID,
    category: NotificationCategory,
    type_: str,
    title: str,
    body: str,
    url: str,
    group_key: str | None = None,
    data: dict | None = None,
) -> Notification:
    """Add a notification, or update the one with the same `group_key` (making it unread again;
    `count` is how many arrived since it was last read). Call `dispatch` after committing."""
    values = {
        "user_id": user_id,
        "category": category,
        "type": type_,
        "title": title[:140],
        "body": body[:300],
        "url": url,
        "group_key": group_key,
        "data": data or {},
    }
    stmt = insert(Notification).values(**values)
    if group_key:
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "group_key"],
            index_where=text("group_key IS NOT NULL"),
            set_={
                "title": values["title"],
                "body": values["body"],
                "url": url,
                "data": values["data"],
                "count": case((Notification.read_at.is_(None), Notification.count + 1), else_=1),
                "read_at": None,
                "updated_at": func.clock_timestamp(),
            },
        )
    return await session.scalar(
        stmt.returning(Notification).execution_options(populate_existing=True)
    )


async def unread_count(session: AsyncSession, user_id: UUID) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )


_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ABOUT = {
    "chat": re.compile(rf"/inbox/({_UUID})"),
    "order": re.compile(rf"/account/orders/({_UUID})"),
    "return": re.compile(rf"/account/returns/({_UUID})"),
    "dispute": re.compile(rf"/account/disputes/({_UUID})"),
}
SCAN = 300  # how far back a store's view of the notifications looks


async def about_store(
    session: AsyncSession, user_id: UUID, store_slug: str, limit: int = 30
) -> tuple[list[Notification], int]:
    """A shopper's own notifications about one store, newest first, and how many are unread: the
    chat with that store, and orders, returns and problem reports with it. Nothing about other
    stores, and nothing from the shopper's own selling side."""
    store_id = await session.scalar(
        select(SellerProfile.id).where(SellerProfile.slug == store_slug)
    )
    if store_id is None:
        return [], 0
    recent = list(
        await session.scalars(
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.updated_at.desc())
            .limit(SCAN)
        )
    )
    wanted: dict[str, dict[UUID, list[UUID]]] = {kind: {} for kind in _ABOUT}
    for n in recent:
        for kind, pattern in _ABOUT.items():
            if m := pattern.fullmatch(n.url):
                wanted[kind].setdefault(UUID(m.group(1)), []).append(n.id)
    mine: set[UUID] = set()

    async def keep(kind: str, ids_with_this_store) -> None:
        for found in ids_with_this_store:
            mine.update(wanted[kind].get(found, []))

    if wanted["chat"]:
        await keep(
            "chat",
            await session.scalars(
                select(Conversation.id).where(
                    Conversation.id.in_(wanted["chat"]),
                    Conversation.buyer_id == user_id,
                    Conversation.seller_id == store_id,
                )
            ),
        )
    if wanted["order"]:
        await keep(
            "order",
            await session.scalars(
                select(SellerOrder.order_id)
                .join(Order, Order.id == SellerOrder.order_id)
                .where(
                    SellerOrder.order_id.in_(wanted["order"]),
                    SellerOrder.seller_id == store_id,
                    Order.buyer_id == user_id,
                )
            ),
        )
    for kind, model in (("return", Return), ("dispute", Dispute)):
        if wanted[kind]:
            await keep(
                kind,
                await session.scalars(
                    select(model.id).where(
                        model.id.in_(wanted[kind]),
                        model.buyer_id == user_id,
                        model.seller_id == store_id,
                    )
                ),
            )
    ours = [n for n in recent if n.id in mine]
    return ours[:limit], sum(1 for n in ours if n.read_at is None)


def to_event(n: Notification) -> dict:
    return {
        "id": str(n.id),
        "category": n.category.value,
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "url": n.url,
        "count": n.count,
        "read": n.read_at is not None,
        "updated_at": n.updated_at.isoformat(),
    }


async def dispatch(n: Notification) -> None:
    """Live update for open apps, then push/email from the worker."""
    await realtime.publish([n.user_id], {"type": "notification", "notification": to_event(n)})
    delay = CHAT_PUSH_DELAY if n.category == NotificationCategory.CHAT else 0
    await queue.enqueue("deliver_notification", str(n.id), defer_seconds=delay)


async def mark_read(
    session: AsyncSession,
    user_id: UUID,
    ids: list[UUID] | None = None,
    group_key: str | None = None,
) -> None:
    stmt = update(Notification).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)
    )
    if ids is not None:
        stmt = stmt.where(Notification.id.in_(ids))
    if group_key is not None:
        stmt = stmt.where(Notification.group_key == group_key)
    await session.execute(stmt.values(read_at=datetime.now(UTC)))


# ---------- delivery (runs in the worker) ----------


def _send_push(subscription: dict, payload: str, urgency: str) -> None:
    webpush(
        subscription_info=subscription,
        data=payload,
        vapid_private_key=settings.vapid_private_key,
        vapid_claims={"sub": settings.vapid_subject},  # a fresh dict: the library mutates it
        ttl=24 * 3600,
        # "high" wakes a dozing phone, so it arrives (and sounds) now rather than later.
        headers={"Urgency": urgency},
        timeout=10,
    )


async def _push_all(session: AsyncSession, n: Notification) -> int:
    if not (settings.vapid_private_key and settings.vapid_public_key):
        logger.warning("Web push is not configured (VAPID keys missing)")
        return 0
    subscriptions = list(
        await session.scalars(select(PushSubscription).where(PushSubscription.user_id == n.user_id))
    )
    unread = await unread_count(session, n.user_id)
    payload = json.dumps(
        {
            "title": n.title,
            "body": n.body if n.count == 1 else f"{n.body}  (+{n.count - 1} more)",
            "url": n.url,
            "tag": n.group_key or str(n.id),
            "badge_count": unread,
        }
    )
    urgency = "high" if n.category in URGENT else "normal"
    sent = 0
    for sub in subscriptions:
        if not endpoint_allowed(sub.endpoint):
            continue
        info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
        try:
            await asyncio.to_thread(_send_push, info, payload, urgency)
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):  # the browser unsubscribed: forget it
                await metrics.record_outcome("push", "web", "expired")
                await session.execute(delete(PushSubscription).where(PushSubscription.id == sub.id))
            else:
                await metrics.record_outcome("push", "web", "failed")
                sub.failure_count += 1
                logger.warning("Push failed (%s) for subscription %s", status, sub.id)
        except Exception:
            await metrics.record_outcome("push", "web", "failed")
            sub.failure_count += 1
            logger.exception("Push failed for subscription %s", sub.id)
        else:
            sub.last_success_at = datetime.now(UTC)
            sub.failure_count = 0
            sent += 1
    await metrics.record_outcome("push", "web", "sent", sent)
    return sent


_INBOX = re.compile(r"/inbox/([0-9a-f-]{36})")
_ORDER = re.compile(r"/account/orders/([0-9a-f-]{36})")


async def _store_for(session: AsyncSession, n: Notification) -> SellerProfile | None:
    """The store a shopper's notification is about, so its email can link to that store's own
    address and carry its name. Only for the buyer's side, and only when one store is clearly
    meant: a chat with a store, or an order placed with a single store."""
    if m := _INBOX.fullmatch(n.url):
        conversation = await session.get(Conversation, UUID(m.group(1)))
        if conversation is not None and conversation.buyer_id == n.user_id:
            return await session.get(SellerProfile, conversation.seller_id)
    elif m := _ORDER.fullmatch(n.url):
        order = await session.get(
            Order, UUID(m.group(1)), options=[selectinload(Order.seller_orders)]
        )
        if order is not None and order.buyer_id == n.user_id and len(order.seller_orders) == 1:
            return await session.get(SellerProfile, order.seller_orders[0].seller_id)
    return None


async def deliver(session: AsyncSession, notification_id: UUID) -> dict:
    n = await session.get(Notification, notification_id)
    if n is None or n.read_at is not None:
        return {"skipped": True}
    prefs = (await get_preferences(session, n.user_id)).get(n.category.value, {})
    result = {"skipped": False, "pushed": 0, "emailed": False}
    if prefs.get("push"):
        result["pushed"] = await _push_all(session, n)
    if prefs.get("email"):
        # At most one email per conversation every 15 minutes.
        # Chat is chatty: one email per thread per 15 minutes. Order updates always send.
        key = f"mail:{n.user_id}:{n.group_key or n.id}"
        if n.category != NotificationCategory.CHAT or await redis_client.set(
            key, "1", ex=CHAT_EMAIL_COOLDOWN, nx=True
        ):
            user = await session.get(User, n.user_id)
            store = await _store_for(session, n)
            base = settings.store_url(store.slug) if store else settings.frontend_url
            await send_email(
                user.email,
                n.title,
                f"{n.body}\n\nOpen {store.store_name if store else 'Cartopia'}:\n{base}{n.url}\n\n"
                f"Manage these emails: {settings.frontend_url}/notifications\n\n— Cartopia",
                sender_name=store.store_name if store else None,
            )
            result["emailed"] = True
    await session.commit()
    return result
