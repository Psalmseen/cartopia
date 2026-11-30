"""Logs, request ids and error reporting.

Logs never include query strings, headers or bodies: they can carry reset links, one-time codes
and personal details.
"""

import json
import logging
import re
import sys
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import metrics
from app.core.config import settings

request_id: ContextVar[str] = ContextVar("request_id", default="")
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")
_STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}
access_log = logging.getLogger("cartopia.request")


class JsonFormatter(logging.Formatter):
    """One JSON object per line, for log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if current := request_id.get():
            entry["request_id"] = current
        entry.update({k: v for k, v in record.__dict__.items() if k not in _STANDARD})
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def use_json_logs() -> bool:
    if settings.log_format == "auto":
        return settings.environment in ("staging", "production")
    return settings.log_format == "json"


def configure_logging() -> None:
    if not use_json_logs():
        return  # development keeps uvicorn's and arq's readable output
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "arq"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # Replaced by our own request log, which leaves out query strings.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines include full URLs


def _scrub(event: dict, _hint: dict) -> dict:
    request = event.get("request") or {}
    for key in ("query_string", "cookies", "headers", "data", "env"):
        request.pop(key, None)
    if "url" in request:
        request["url"] = str(request["url"]).split("?")[0]
    return event


def init_error_reporting(component: str) -> None:
    if not settings.sentry_dsn:
        return
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        release=settings.release or None,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        send_default_pii=False,
        include_local_variables=False,  # locals can hold passwords and bank details
        max_request_body_size="never",
        max_breadcrumbs=0,  # breadcrumbs repeat log lines and outgoing URLs
        before_send=_scrub,
        before_send_transaction=_scrub,
    )
    sentry_sdk.set_tag("component", component)


def report_error(error: BaseException) -> None:
    if settings.sentry_dsn:
        import sentry_sdk

        sentry_sdk.capture_exception(error)


class RequestContextMiddleware:
    """Gives each request an id (echoed as `X-Request-ID`), logs it and measures it."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        given = Headers(scope=scope).get("x-request-id", "")
        current = given if _SAFE_ID.fullmatch(given) else uuid4().hex
        token = request_id.set(current)
        started = time.perf_counter()
        status = 500

        async def tagged(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = current
            await send(message)

        try:
            await self.app(scope, receive, tagged)
        finally:
            seconds = time.perf_counter() - started
            route = metrics.route_of(scope)
            metrics.observe_request(scope["method"], route, status, seconds)
            if use_json_logs() and not scope["path"].endswith(("/health", "/health/ready")):
                access_log.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round(seconds * 1000, 1),
                    },
                )
            request_id.reset(token)
