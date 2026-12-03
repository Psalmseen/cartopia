import json
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.services import email_service


@pytest.fixture
def brevo(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    sent: list[httpx.Request] = []
    monkeypatch.setattr(settings, "email_backend", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("xkeysib-test"))
    monkeypatch.setattr(settings, "email_from", "Cartopia <shop@example.com>")
    return sent


def _client_with(
    monkeypatch: pytest.MonkeyPatch, sent: list[httpx.Request], status: int, text: str
):
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(status, text=text)

    real = httpx.AsyncClient

    def factory(**kwargs):
        return real(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(email_service.httpx, "AsyncClient", factory)


async def test_posts_the_message_to_brevo(brevo, monkeypatch) -> None:
    _client_with(monkeypatch, brevo, 201, '{"messageId": "x"}')
    await email_service.send_email("buyer@gmail.com", "Hello", "Body text")
    (request,) = brevo
    assert str(request.url) == email_service.BREVO_URL
    assert request.headers["api-key"] == "xkeysib-test"
    payload = json.loads(request.content)
    assert payload == {
        "sender": {"email": "shop@example.com", "name": "Cartopia"},
        "to": [{"email": "buyer@gmail.com"}],
        "subject": "Hello",
        "textContent": "Body text",
    }


async def test_a_refusal_is_logged_with_brevos_reason_and_does_not_raise(
    brevo, monkeypatch
) -> None:
    _client_with(monkeypatch, brevo, 400, '{"message": "Sender is not valid"}')
    with patch.object(email_service.logger, "error") as error:
        await email_service.send_email("buyer@gmail.com", "Hello", "Body")
    args = error.call_args.args
    assert 400 in args and "Sender is not valid" in args[-1]


async def test_a_network_failure_is_logged_and_does_not_raise(brevo, monkeypatch) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no route", request=request)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        email_service.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(boom), **kw),
    )
    with patch.object(email_service.logger, "exception") as logged:
        await email_service.send_email("buyer@gmail.com", "Hello", "Body")
    assert logged.call_args.args[-1] == "buyer@gmail.com"
