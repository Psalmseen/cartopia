import logging
from email.message import EmailMessage

import aiosmtplib

from app.core.config import settings

logger = logging.getLogger("cartopia.email")

# Most recent messages, kept for tests and local debugging when EMAIL_BACKEND=console.
outbox: list[EmailMessage] = []


async def send_email(to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    if settings.email_backend == "console":
        outbox.append(msg)
        del outbox[:-50]
        logger.info("Email to %s: %s\n%s", to, subject, body)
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
