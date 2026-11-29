"""Platform settings, audit trail, commission rates and the notification outbox."""

from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AuditLog,
    CommissionRule,
    CommissionScope,
    Notification,
    NotificationCategory,
    PlatformSetting,
)
from app.services import notification_service

# key -> (default, minimum, maximum). Admins change these without a deploy (plan §4).
SETTINGS: dict[str, tuple[int, int, int]] = {
    "auto_confirm_days": (7, 3, 30),  # shipped -> delivered if the buyer says nothing
    "return_window_days": (7, 7, 30),  # delivered -> completed (seller paid)
    "payment_expiry_minutes": (30, 10, 1440),  # unpaid checkout holds stock this long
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


# ---------- notifications created inside a transaction, sent after it commits ----------


class Outbox:
    def __init__(self) -> None:
        self.items: list[Notification] = []

    async def add(
        self,
        session: AsyncSession,
        user_id: UUID,
        type_: str,
        title: str,
        body: str,
        url: str,
        group_key: str | None = None,
    ) -> None:
        self.items.append(
            await notification_service.create(
                session,
                user_id,
                NotificationCategory.ORDERS,
                type_,
                title,
                body,
                url,
                group_key=group_key,
            )
        )

    async def send(self) -> None:
        """Call after commit."""
        items, self.items = self.items, []
        for n in items:
            await notification_service.dispatch(n)


def naira(kobo: int) -> str:
    return f"₦{kobo / 100:,.2f}".removesuffix(".00")
