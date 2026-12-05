import logging
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

import aiosmtplib
import httpx

from app.core.config import settings

logger = logging.getLogger("cartopia.email")

# The made-up addresses of the demo sellers (scripts/seed_demo.py). On a real server mail to them
# would leave for a domain that may not be ours.
DEMO_DOMAIN = "@demo.cartopia.ng"

BREVO_URL = "https://api.brevo.com/v3/smtp/email"

# Most recent messages, kept for tests and local debugging when EMAIL_BACKEND=console.
outbox: list[EmailMessage] = []


def _from_header(sender_name: str | None) -> str:
    """The sender: Cartopia, or "<store> via Cartopia" for mail about one store's order or chat."""
    if not sender_name:
        return settings.email_from
    _, address = parseaddr(settings.email_from)
    return formataddr((f"{sender_name[:60]} via Cartopia", address))


async def send_email(to: str, subject: str, body: str, sender_name: str | None = None) -> None:
    msg = EmailMessage()
    msg["From"] = _from_header(sender_name)
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    if settings.email_backend == "console":
        outbox.append(msg)
        del outbox[:-50]
        logger.info("Email to %s: %s\n%s", to, subject, body)
        return
    if settings.environment in ("staging", "production") and to.lower().endswith(DEMO_DOMAIN):
        logger.info("Not sending to a demo address: %s", subject)
        return
    if settings.email_backend == "brevo":
        await _send_with_brevo(to, subject, body, msg["From"])
        return
    try:
        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username or None,
            password=settings.smtp_password.get_secret_value() or None,
            use_tls=settings.smtp_security == "tls",
            start_tls=settings.smtp_security == "starttls",
            timeout=20,
        )
    except Exception:
        logger.exception("Failed to send email to %s", to)


async def _send_with_brevo(to: str, subject: str, body: str, sender: str) -> None:
    """Over HTTPS, so it works where the host blocks SMTP. Failures are logged, as with SMTP."""
    name, address = parseaddr(sender)
    sender_data = {"email": address, **({"name": name} if name else {})}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.post(
                BREVO_URL,
                headers={"api-key": settings.brevo_api_key.get_secret_value()},
                json={
                    "sender": sender_data,
                    "to": [{"email": to}],
                    "subject": subject,
                    "textContent": body,
                },
            )
        if res.status_code >= 300:
            # Brevo's message says what is wrong (an unverified sender, a bad key, a limit).
            logger.error("Brevo refused email to %s: %s %s", to, res.status_code, res.text[:300])
    except Exception:
        logger.exception("Failed to send email to %s", to)
