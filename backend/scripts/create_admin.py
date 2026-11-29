"""Create an admin account, or grant the admin role to an existing account.

Usage (from backend/):
    uv run python -m scripts.create_admin --email ops@cartopia.ng --name "Ops Team"
The password is prompted for (or read from ADMIN_PASSWORD) and never passed on the command line.
"""

import argparse
import asyncio
import getpass
import os

from pydantic import TypeAdapter, ValidationError
from pydantic.networks import EmailStr

from app.core.security import hash_password
from app.crud.user import get_user_by_email
from app.db.session import SessionLocal, engine
from app.models import User, UserRole


def validated_email(raw: str) -> str:
    """Same rules as the API, so we never create an account that can't sign in."""
    try:
        return TypeAdapter(EmailStr).validate_python(raw)
    except ValidationError as e:
        raise SystemExit(f"Invalid email: {e.errors()[0]['msg']}") from None


async def main(email: str, name: str) -> None:
    email = validated_email(email)
    async with SessionLocal() as session:
        user = await get_user_by_email(session, email)
        if user:
            if not user.has_role(UserRole.ADMIN):
                user.roles = [*user.roles, UserRole.ADMIN.value]
            print(f"Granted admin role to existing account {email}")
        else:
            password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
            if len(password) < 12:
                raise SystemExit("Admin passwords must be at least 12 characters.")
            session.add(
                User(
                    email=email,
                    full_name=name,
                    password_hash=hash_password(password),
                    roles=[UserRole.BUYER.value, UserRole.ADMIN.value],
                )
            )
            print(f"Created admin {email}")
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Cartopia Admin")
    args = parser.parse_args()
    asyncio.run(main(args.email, args.name))
