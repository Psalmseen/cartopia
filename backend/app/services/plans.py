"""Instalment arithmetic and terms (plan §5.10)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SellerProfile
from app.services.platform import get_settings

MIN_FIRST_PERCENT = 60
MAX_FIRST_PERCENT = 90
DEFAULT_BALANCE_DAYS = 14


def first_bounds(min_first: int | None) -> tuple[int, int]:
    """The first payment a buyer may choose: from the seller's minimum (never below the
    platform's) up to the platform's maximum."""
    low = max(MIN_FIRST_PERCENT, min(min_first or MIN_FIRST_PERCENT, MAX_FIRST_PERCENT))
    return low, MAX_FIRST_PERCENT


def first_amount(total: int, percent: int) -> int:
    """Rounded up to the kobo, so the first payment is never below the chosen share."""
    return -(-total * percent // 100)


def fee_amount(total: int, percent: int) -> int:
    return total * percent // 100


async def fee_percent(session: AsyncSession, seller: SellerProfile) -> int:
    """The seller's declared cancellation fee, never above the platform's cap."""
    cap = (await get_settings(session))["max_cancellation_fee_pct"]
    return min(seller.cancellation_fee_pct, cap)


def balance_days(requested: int | None, cap: int) -> int:
    return max(1, min(requested or DEFAULT_BALANCE_DAYS, cap))
