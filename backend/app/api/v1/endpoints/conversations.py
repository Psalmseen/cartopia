"""Buyer and seller chat (plan §5.12). Messages are sent over REST (reliable, CSRF-checked);
the WebSocket at /ws pushes them to whoever is online."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.core.rate_limit import enforce_rate_limit
from app.core.storage import UploadRejected, storage
from app.models import (
    Conversation,
    ConversationReport,
    Dispute,
    Message,
    MessageType,
    UserRole,
)
from app.schemas.chat import (
    ConversationDetail,
    ConversationStart,
    ConversationSummary,
    MessageIn,
    MessageOut,
    MessagePage,
    ReadIn,
    ReportIn,
    Side,
)
from app.services import chat_service as chat
from app.services.image_service import process_chat_image

router = APIRouter(prefix="/conversations", tags=["chat"])

SENDS_PER_MINUTE = 40


def _http(e: chat.ChatError) -> HTTPException:
    return HTTPException(e.status, e.detail)


async def _participation(session, user, conversation_id: UUID, lock: bool = False):
    try:
        return await chat.participation(session, user, conversation_id, lock=lock)
    except chat.ChatError as e:
        raise _http(e) from None


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    user: CurrentUser,
    session: SessionDep,
    side: Side = "buying",
    q: Annotated[str | None, Query(max_length=100)] = None,
):
    """The inbox: threads where you're buying, or where your store is selling."""
    return await chat.list_conversations(session, user, side, q)


@router.post("", response_model=ConversationDetail)
async def start_conversation(
    body: ConversationStart, request: Request, user: CurrentUser, session: SessionDep
):
    """Open (or reopen) your thread with a store. It appears in inboxes after the first message."""
    await enforce_rate_limit(request, "chat-start", str(user.id), 30)
    try:
        conversation = await chat.start(session, user, body.seller_slug)
    except chat.ChatError as e:
        raise _http(e) from None
    await session.commit()
    p = await _participation(session, user, conversation.id)
    return await chat.detail(session, user, p)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: UUID, user: CurrentUser, session: SessionDep):
    p = await _participation(session, user, conversation_id)
    return await chat.detail(session, user, p)


@router.get("/{conversation_id}/messages", response_model=MessagePage)
async def get_messages(
    conversation_id: UUID,
    user: CurrentUser,
    session: SessionDep,
    before: Annotated[int | None, Query(ge=1)] = None,
    after: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
):
    p = await _participation(session, user, conversation_id)
    rows, has_more = await chat.messages_page(session, conversation_id, before, after, limit)
    return MessagePage(
        items=[chat.message_out(m, user.id, p.seller_user_id) for m in rows], has_more=has_more
    )


async def _send(session, user, conversation_id: UUID, client_id: UUID, **kwargs) -> MessageOut:
    p = await _participation(session, user, conversation_id, lock=True)
    existing = await chat.find_duplicate(session, user.id, client_id)
    if existing is not None:
        if existing.conversation_id != conversation_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "client_id was already used")
        return chat.message_out(existing, user.id, p.seller_user_id)
    try:
        message = await chat.send(session, user, p, client_id=client_id, **kwargs)
    except chat.ChatError as e:
        raise _http(e) from None
    return chat.message_out(message, user.id, p.seller_user_id)


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=201)
async def send_message(
    conversation_id: UUID,
    body: MessageIn,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
):
    await enforce_rate_limit(request, "chat-send", str(user.id), SENDS_PER_MINUTE)
    return await _send(
        session,
        user,
        conversation_id,
        body.client_id,
        type_=MessageType.TEXT,
        body=body.body,
        product_slug=body.product_slug,
    )


@router.post("/{conversation_id}/images", response_model=MessageOut, status_code=201)
async def send_image(
    conversation_id: UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    client_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
):
    await enforce_rate_limit(request, "chat-send", str(user.id), SENDS_PER_MINUTE)
    # Authorise before touching the file.
    await _participation(session, user, conversation_id)
    try:
        key = await asyncio.to_thread(
            process_chat_image, await file.read(), f"chat/{conversation_id}"
        )
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    try:
        out = await _send(
            session,
            user,
            conversation_id,
            client_id,
            type_=MessageType.IMAGE,
            payload={"key": key},
        )
    except HTTPException:
        await asyncio.to_thread(storage.delete, key)
        raise
    return out


async def _under_review(session, conversation_id: UUID) -> bool:
    reported = await session.scalar(
        select(ConversationReport.id)
        .where(ConversationReport.conversation_id == conversation_id)
        .limit(1)
    )
    disputed = await session.scalar(
        select(Dispute.id)
        .join(
            Conversation,
            (Conversation.buyer_id == Dispute.buyer_id)
            & (Conversation.seller_id == Dispute.seller_id),
        )
        .where(Conversation.id == conversation_id)
        .limit(1)
    )
    return bool(reported or disputed)


@router.get("/{conversation_id}/messages/{message_id}/image", response_class=FileResponse)
async def message_image(
    conversation_id: UUID, message_id: int, user: CurrentUser, session: SessionDep
):
    """Chat photos are private: the two participants, or an admin reviewing a report or a
    dispute between them."""
    try:
        await chat.participation(session, user, conversation_id)
    except chat.ChatError as e:
        if not (user.has_role(UserRole.ADMIN) and await _under_review(session, conversation_id)):
            raise _http(e) from None
    message = await session.get(Message, message_id)
    if (
        message is None
        or message.conversation_id != conversation_id
        or message.type != MessageType.IMAGE
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    path = await asyncio.to_thread(storage.path_for, message.payload["key"])
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    return FileResponse(
        path, media_type="image/webp", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.post("/{conversation_id}/read", status_code=204)
async def mark_read(
    conversation_id: UUID, body: ReadIn, user: CurrentUser, session: SessionDep
) -> None:
    p = await _participation(session, user, conversation_id, lock=True)
    await chat.mark_read(session, user, p, body.last_message_id)


async def _set_block(session, user, conversation_id: UUID, value: bool) -> ConversationDetail:
    p = await _participation(session, user, conversation_id, lock=True)
    if p.side == "buying":
        p.conversation.buyer_blocked = value
    else:
        p.conversation.seller_blocked = value
    await session.commit()
    p = await _participation(session, user, conversation_id)
    return await chat.detail(session, user, p)


@router.post("/{conversation_id}/block", response_model=ConversationDetail)
async def block(conversation_id: UUID, user: CurrentUser, session: SessionDep):
    return await _set_block(session, user, conversation_id, True)


@router.delete("/{conversation_id}/block", response_model=ConversationDetail)
async def unblock(conversation_id: UUID, user: CurrentUser, session: SessionDep):
    return await _set_block(session, user, conversation_id, False)


@router.post("/{conversation_id}/report", status_code=201)
async def report(
    conversation_id: UUID,
    body: ReportIn,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
) -> dict:
    await enforce_rate_limit(request, "chat-report", str(user.id), 5)
    await _participation(session, user, conversation_id)
    session.add(
        ConversationReport(conversation_id=conversation_id, reporter_id=user.id, reason=body.reason)
    )
    await session.commit()
    return {"detail": "Thanks. Our team will review this conversation."}
