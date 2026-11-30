"""Paystack API client (https://paystack.com/docs/api). All amounts are kobo.

`PaymentError.ambiguous` means we don't know whether the request took effect (network error,
timeout or 5xx). Callers must then check before retrying anything that moves money.
"""

import hashlib
import hmac
import logging
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import settings

logger = logging.getLogger("cartopia.paystack")


class PaymentError(Exception):
    def __init__(self, message: str, *, ambiguous: bool = False, status: int | None = None):
        super().__init__(message)
        self.ambiguous = ambiguous
        self.status = status


def configured() -> bool:
    return bool(settings.paystack_secret_key)


async def _request(method: str, path: str, **kwargs: Any) -> Any:
    if not configured():
        raise PaymentError("Payments aren't set up on this server yet.")
    try:
        async with httpx.AsyncClient(base_url=settings.paystack_url, timeout=20) as client:
            res = await client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {settings.paystack_secret_key}"},
                **kwargs,
            )
    except httpx.HTTPError as e:
        logger.warning("Paystack %s %s failed: %s", method, path, type(e).__name__)
        raise PaymentError("The payment service didn't respond.", ambiguous=True) from None
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 500:
        raise PaymentError(
            "The payment service had an error.", ambiguous=True, status=res.status_code
        )
    if res.status_code >= 400 or not body.get("status"):
        message = str(body.get("message") or "The payment service rejected the request.")
        logger.warning("Paystack %s %s -> %s %s", method, path, res.status_code, message)
        raise PaymentError(message, status=res.status_code)
    return body.get("data")


async def initialize(
    email: str,
    amount: int,
    reference: str,
    callback_url: str,
    metadata: dict,
    plan: str | None = None,
) -> str:
    body = {
        "email": email,
        "amount": amount,
        "reference": reference,
        "currency": settings.currency,
        "callback_url": callback_url,
        "metadata": metadata,
    }
    if plan:  # paying this also starts a subscription; only cards can be charged again
        body |= {"plan": plan, "channels": ["card"]}
    data = await _request("POST", "/transaction/initialize", json=body)
    return data["authorization_url"]


# ---------- subscriptions ----------


async def create_plan(name: str, amount: int) -> dict:
    return await _request(
        "POST",
        "/plan",
        json={
            "name": name,
            "amount": amount,
            "interval": "monthly",
            "currency": settings.currency,
        },
    )


async def subscription(code: str) -> dict:
    return await _request("GET", f"/subscription/{quote(code, safe='')}")


async def subscriptions(customer_id: str, plan_id: str) -> list[dict]:
    params = {"customer": customer_id, "plan": plan_id}
    return await _request("GET", "/subscription", params=params) or []


async def set_subscription(code: str, email_token: str, *, enabled: bool) -> None:
    action = "enable" if enabled else "disable"
    await _request("POST", f"/subscription/{action}", json={"code": code, "token": email_token})


async def subscription_manage_link(code: str) -> str:
    """The provider's page where the subscriber can change the card being charged."""
    data = await _request("GET", f"/subscription/{quote(code, safe='')}/manage/link")
    return data["link"]


async def verify(reference: str) -> dict:
    return await _request("GET", f"/transaction/verify/{quote(reference, safe='')}")


async def create_refund(transaction: str, amount: int, note: str) -> dict:
    return await _request(
        "POST",
        "/refund",
        json={"transaction": transaction, "amount": amount, "merchant_note": note[:200]},
    )


async def list_refunds(transaction_id: str) -> list[dict]:
    return await _request("GET", "/refund", params={"transaction": transaction_id}) or []


async def banks() -> list[dict]:
    data = await _request("GET", "/bank", params={"currency": settings.currency, "perPage": 200})
    return data or []


async def resolve_account(account_number: str, bank_code: str) -> str:
    data = await _request(
        "GET",
        "/bank/resolve",
        params={"account_number": account_number, "bank_code": bank_code},
    )
    return data["account_name"]


async def create_recipient(name: str, account_number: str, bank_code: str) -> str:
    data = await _request(
        "POST",
        "/transferrecipient",
        json={
            "type": "nuban",
            "name": name,
            "account_number": account_number,
            "bank_code": bank_code,
            "currency": settings.currency,
        },
    )
    return data["recipient_code"]


async def transfer(amount: int, recipient: str, reference: str, reason: str) -> dict:
    return await _request(
        "POST",
        "/transfer",
        json={
            "source": "balance",
            "amount": amount,
            "recipient": recipient,
            "reference": reference,
            "reason": reason[:100],
            "currency": settings.currency,
        },
    )


async def find_transfer(reference: str) -> dict | None:
    """None when Paystack has no transfer with this reference (so it's safe to send it)."""
    try:
        return await _request("GET", f"/transfer/verify/{quote(reference, safe='')}")
    except PaymentError as e:
        if not e.ambiguous and (e.status == 404 or "not found" in str(e).lower()):
            return None
        raise


def valid_signature(body: bytes, signature: str | None) -> bool:
    """Webhooks are signed with HMAC-SHA512 of the raw body using the secret key."""
    if not signature or not configured():
        return False
    expected = hmac.new(settings.paystack_secret_key.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)
