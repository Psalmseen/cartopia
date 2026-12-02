"""Two-factor sign-in with an authenticator app (TOTP, RFC 6238) plus one-time recovery codes.

The secret is stored encrypted with a key derived from SECRET_KEY; recovery codes only as hashes.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

import segno
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.models import User, UserRole

REQUIRED_MESSAGE = "Two-factor sign-in required"
STEP_SECONDS = 30
DIGITS = 6
RECOVERY_CODES = 8


def required_for_admins() -> bool:
    flag = settings.admin_2fa_required
    return flag if flag is not None else settings.environment == "production"


def needed(user: User) -> bool:
    """Whether this person's admin session must have passed the two-factor check."""
    if user.totp_enabled_at is not None:
        return True
    return user.has_role(UserRole.ADMIN) and required_for_admins()


def _fernet() -> Fernet:
    digest = hashlib.sha256(f"cartopia-2fa:{settings.secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _secret_of(user: User) -> str | None:
    if not user.totp_secret:
        return None
    try:
        return _fernet().decrypt(user.totp_secret.encode()).decode()
    except InvalidToken:
        return None


def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def _step(now: float | None = None) -> int:
    return int((now if now is not None else time.time()) // STEP_SECONDS)


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace("-", "").encode()).hexdigest()


def check(user: User, code: str) -> bool:
    """A current authenticator code (each only once) or an unused recovery code."""
    code = code.strip().replace(" ", "")
    secret = _secret_of(user)
    if secret and code.isdigit() and len(code) == DIGITS:
        now = _step()
        for step in (now, now - 1, now + 1):
            if (user.totp_last_step or 0) < step and hmac.compare_digest(
                code_at(secret, step), code
            ):
                user.totp_last_step = step
                return True
        return False
    digest = _hash_recovery(code)
    left = user.recovery_hashes or []
    for known in left:
        if hmac.compare_digest(known, digest):
            user.recovery_hashes = [h for h in left if h != known]
            return True
    return False


def begin_setup(user: User) -> tuple[str, str, str]:
    """A new, not-yet-active secret: (secret, otpauth link, QR code as SVG)."""
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    user.totp_secret = _fernet().encrypt(secret.encode()).decode()
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.recovery_hashes = None
    issuer = "Cartopia"
    uri = (
        f"otpauth://totp/{quote(issuer)}:{quote(user.email)}"
        f"?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP_SECONDS}"
    )
    svg = segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#000", light="#fff")
    return secret, uri, svg


def new_recovery_codes(user: User) -> list[str]:
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(RECOVERY_CODES)]
    user.recovery_hashes = [_hash_recovery(c) for c in codes]
    return codes


def disable(user: User) -> None:
    user.totp_secret = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.recovery_hashes = None
