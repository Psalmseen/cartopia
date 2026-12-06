"""Notification centre, preferences, Web Push subscriptions and unread badges (plan §5.13)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import CurrentUser, SessionDep
from app.core import realtime
from app.core.config import settings
from app.models import Notification, PushSubscription
from app.schemas.chat import UnreadOut
from app.schemas.notification import (
    MarkReadIn,
    NotificationOut,
    NotificationPage,
    Preferences,
    PushPublicKey,
    PushSubscriptionIn,
    PushUnsubscribeIn,
)
from app.services import chat_service, notification_service

router = APIRouter(tags=["notifications"])

MAX_DEVICES = 10


@router.get("/me/unread", response_model=UnreadOut)
async def unread(user: CurrentUser, session: SessionDep):
    return await chat_service.unread_totals(session, user)


@router.get("/me/notifications", response_model=NotificationPage)
async def list_notifications(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    store: Annotated[str | None, Query(max_length=60)] = None,
):
    """All of the signed-in person's notifications, or with `store`, only those about that store
    (what a store's own address shows)."""
    if store:
        rows, unread = await notification_service.about_store(session, user.id, store, limit)
        return NotificationPage(
            items=[NotificationOut(**notification_service.to_event(n)) for n in rows],
            unread=unread,
        )
    rows = await session.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.updated_at.desc())
        .limit(limit)
    )
    return NotificationPage(
        items=[NotificationOut(**notification_service.to_event(n)) for n in rows],
        unread=await notification_service.unread_count(session, user.id),
    )


@router.post("/me/notifications/read", status_code=204)
async def mark_read(body: MarkReadIn, user: CurrentUser, session: SessionDep) -> None:
    ids = body.ids
    if ids is None and body.store:
        about, _ = await notification_service.about_store(
            session, user.id, body.store, notification_service.SCAN
        )
        ids = [n.id for n in about]
    await notification_service.mark_read(session, user.id, ids=ids)
    await session.commit()
    await realtime.publish([user.id], {"type": "notifications_read"})


@router.get("/me/notification-preferences", response_model=Preferences)
async def get_preferences(user: CurrentUser, session: SessionDep):
    return Preferences(preferences=await notification_service.get_preferences(session, user.id))


@router.put("/me/notification-preferences", response_model=Preferences)
async def put_preferences(body: Preferences, user: CurrentUser, session: SessionDep):
    saved = await notification_service.save_preferences(session, user.id, body.preferences)
    await session.commit()
    return Preferences(preferences=saved)


@router.get("/push/public-key", response_model=PushPublicKey)
async def push_public_key() -> PushPublicKey:
    """Null when push isn't configured on this server."""
    configured = settings.vapid_public_key and settings.vapid_private_key
    return PushPublicKey(public_key=settings.vapid_public_key if configured else None)


@router.post("/me/push-subscriptions", status_code=204)
async def subscribe(
    body: PushSubscriptionIn, request: Request, user: CurrentUser, session: SessionDep
) -> None:
    if not notification_service.endpoint_allowed(body.endpoint):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Unsupported push service for this browser"
        )
    values = {
        "user_id": user.id,
        "p256dh": body.keys.p256dh,
        "auth": body.keys.auth,
        "user_agent": request.headers.get("user-agent", "")[:255] or None,
        "failure_count": 0,
    }
    # A device belongs to whoever signed in on it most recently.
    await session.execute(
        insert(PushSubscription)
        .values(endpoint=body.endpoint, **values)
        .on_conflict_do_update(index_elements=["endpoint"], set_=values)
    )
    # Keep the newest devices only.
    stale = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.updated_at.desc(), PushSubscription.created_at.desc())
        .offset(MAX_DEVICES)
    )
    await session.execute(delete(PushSubscription).where(PushSubscription.id.in_(stale)))
    await session.commit()


@router.post("/me/push-subscriptions/remove", status_code=204)
async def unsubscribe(body: PushUnsubscribeIn, user: CurrentUser, session: SessionDep) -> None:
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id
        )
    )
    await session.commit()
