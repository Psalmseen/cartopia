"""Turn off two-factor sign-in for an account whose authenticator and recovery codes are lost.

Usage (from backend/, on the server):
    uv run python -m scripts.reset_mfa --email ops@cartopia.ng
They sign in with their password, then set two-factor up again. All their sessions are ended.
"""

import argparse
import asyncio
from datetime import UTC, datetime

from sqlalchemy import update

from app.crud.user import get_user_by_email
from app.db.session import SessionLocal, engine
from app.models import RefreshToken
from app.services import mfa


async def main(email: str) -> None:
    async with SessionLocal() as session:
        user = await get_user_by_email(session, email)
        if user is None:
            raise SystemExit(f"No account for {email}")
        mfa.disable(user)
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        await session.commit()
    await engine.dispose()
    print(f"Two-factor sign-in reset for {email}. They can set it up again after signing in.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    asyncio.run(main(parser.parse_args().email))
