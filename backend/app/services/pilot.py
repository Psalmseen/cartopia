"""Switches an admin can flip without a deploy, kept in platform settings: who may apply to sell,
and a pause on new checkouts. Also whether payments are live."""

from typing import Literal
from uuid import UUID, uuid5

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import PlatformSetting
from app.services.platform import audit

# A new site starts locked: nobody can apply to sell without an invitation, and checkout is open.
DEFAULTS = {"seller_invite_only": True, "checkout_paused": False, "manual_payouts": False}
_NAMESPACE = UUID("6f1c2d1e-0b4a-4a53-9a0e-5c0f4b2f7d11")


async def flag(session: AsyncSession, key: str) -> bool:
    row = await session.get(PlatformSetting, key)
    return DEFAULTS[key] if row is None else bool(row.value)


async def set_flag(session: AsyncSession, key: str, value: bool, admin_id: UUID) -> None:
    before = await flag(session, key)
    stmt = insert(PlatformSetting).values(key=key, value=int(value), updated_by_id=admin_id)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["key"], set_={"value": int(value), "updated_by_id": admin_id}
        )
    )
    if before != value:
        audit(session, "platform", uuid5(_NAMESPACE, key), str(before), str(value), admin_id, key)


def payments_mode() -> Literal["live", "test"]:
    """Whether real money moves: decided by the kind of Paystack key the server holds."""
    return "live" if settings.paystack_secret_key.startswith("sk_live_") else "test"
