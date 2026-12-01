"""The chat thread a deal happens in."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, User
from app.services import chat_service
from app.services.errors import OrderError


async def open_thread(session: AsyncSession, buyer: User, seller_slug: str) -> Conversation:
    """The buyer's thread with the store, locked, and not blocked."""
    try:
        conversation = await chat_service.start(session, buyer, seller_slug)
        p = await chat_service.participation(session, buyer, conversation.id, lock=True)
    except chat_service.ChatError as e:
        raise OrderError(e.detail, e.status) from None
    if p.blocked:
        raise OrderError("You can't send messages in this conversation.", 403)
    return p.conversation


async def lock_thread(session: AsyncSession, conversation_id: UUID) -> Conversation:
    """Deals in one thread change one at a time."""
    return await session.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
