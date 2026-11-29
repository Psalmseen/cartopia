"""A LOCAL STAND-IN for the Paystack API, so checkout and payouts work without an account.

Development and tests only: the app refuses to use it in staging or production. No money is
involved. It implements just the endpoints Cartopia calls, keeps everything in memory, serves a
plain "test payment" page, and sends signed webhooks like the real service.

    python -m scripts.fake_paystack        # port 8027

Test behaviour: bank account 0000000000 can't be resolved; transfers to accounts ending 9999
fail.
"""

import hashlib
import hmac
import html
import json
import os
import secrets
import threading
import time
import urllib.request
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

BANKS = [
    {"name": "Access Bank", "code": "044"},
    {"name": "Guaranty Trust Bank", "code": "058"},
    {"name": "Zenith Bank", "code": "057"},
    {"name": "OPay", "code": "999992"},
    {"name": "Kuda Microfinance Bank", "code": "50211"},
]


class FakeGateway:
    def __init__(self, secret: str, public_url: str, webhook_url: str | None = None):
        self.secret = secret
        self.public_url = public_url.rstrip("/")
        self.webhook_url = webhook_url
        self.transactions: dict[str, dict] = {}
        self.refunds: list[dict] = []
        self.recipients: dict[str, dict] = {}
        self.transfers: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_next: dict[str, int] = {}  # path prefix -> HTTP status, for tests
        self.lose_next: set[str] = set()  # act on the request, then lose the response
        self.lock = threading.Lock()

    # ----- webhooks -----

    def sign(self, body: bytes) -> str:
        return hmac.new(self.secret.encode(), body, hashlib.sha512).hexdigest()

    def emit(self, event: str, data: dict, delay: float = 0.5) -> None:
        if not self.webhook_url:
            return
        body = json.dumps({"event": event, "data": data}).encode()

        def send() -> None:
            time.sleep(delay)
            for attempt in range(5):
                try:
                    request = urllib.request.Request(
                        self.webhook_url,
                        data=body,
                        headers={
                            "content-type": "application/json",
                            "x-paystack-signature": self.sign(body),
                        },
                    )
                    urllib.request.urlopen(request, timeout=10)
                    return
                except Exception as e:  # retry like the real service
                    print(f"webhook {event} failed: {e}", flush=True)
                    time.sleep(2**attempt)

        threading.Thread(target=send, daemon=True).start()

    def complete_payment(self, reference: str, status: str = "success") -> None:
        tx = self.transactions[reference]
        tx["status"] = status
        tx["paid_at"] = datetime.now(UTC).isoformat()
        if status == "success":
            self.emit("charge.success", {"reference": reference, "amount": tx["amount"]})

    # ----- API -----

    def api(self, method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
        def ok(data, message="ok"):
            return 200, {"status": True, "message": message, "data": data}

        def error(code, message):
            return code, {"status": False, "message": message}

        if method == "POST" and path == "/transaction/initialize":
            ref = body["reference"]
            if ref in self.transactions:
                return error(400, "Duplicate Transaction Reference")
            self.transactions[ref] = {
                **body,
                "id": len(self.transactions) + 1000,
                "status": "abandoned",
            }
            return ok({"authorization_url": f"{self.public_url}/pay/{ref}", "reference": ref})
        if method == "GET" and path.startswith("/transaction/verify/"):
            tx = self.transactions.get(unquote(path.rsplit("/", 1)[1]))
            if not tx:
                return error(404, "Transaction reference not found")
            return ok(
                {
                    "id": tx["id"],
                    "reference": tx["reference"],
                    "status": tx["status"],
                    "amount": tx["amount"],
                    "currency": tx["currency"],
                    "channel": "card",
                }
            )
        if method == "POST" and path == "/refund":
            tx = self.transactions.get(body["transaction"])
            if not tx or tx["status"] != "success":
                return error(400, "Transaction cannot be refunded")
            done = sum(r["amount"] for r in self.refunds if r["reference"] == tx["reference"])
            if done + body["amount"] > tx["amount"]:
                return error(400, "Refund amount exceeds the transaction amount")
            refund = {
                "id": len(self.refunds) + 500,
                "reference": tx["reference"],
                "transaction": tx["id"],
                "amount": body["amount"],
                "status": "pending",
            }
            self.refunds.append(refund)
            self.emit(
                "refund.processed",
                {
                    "id": refund["id"],
                    "transaction_reference": tx["reference"],
                    "amount": str(refund["amount"]),
                    "status": "processed",
                },
                delay=1.0,
            )
            return ok(refund, "Refund has been queued for processing")
        if method == "GET" and path == "/refund":
            wanted = query.get("transaction", [""])[0]
            return ok([r for r in self.refunds if str(r["transaction"]) == wanted])
        if method == "GET" and path == "/bank":
            return ok(BANKS)
        if method == "GET" and path == "/bank/resolve":
            number = query.get("account_number", [""])[0]
            if number == "0000000000" or not number.isdigit() or len(number) != 10:
                return error(422, "Could not resolve account name. Check parameters")
            return ok({"account_number": number, "account_name": f"TEST ACCOUNT {number[-4:]}"})
        if method == "POST" and path == "/transferrecipient":
            code = f"RCP_{secrets.token_hex(6)}"
            self.recipients[code] = body
            return ok({"recipient_code": code})
        if method == "POST" and path == "/transfer":
            ref = body["reference"]
            if ref in self.transfers:
                return error(400, "Duplicate Transfer Reference")
            recipient = self.recipients.get(body["recipient"])
            if not recipient:
                return error(400, "Recipient not found")
            fails = recipient["account_number"].endswith("9999")
            record = {**body, "transfer_code": f"TRF_{secrets.token_hex(6)}", "status": "pending"}
            self.transfers[ref] = record
            final = "failed" if fails else "success"

            def settle() -> None:
                time.sleep(0.8)
                record["status"] = final
                self.emit(f"transfer.{final}", {"reference": ref, "status": final}, delay=0)

            if self.webhook_url:
                threading.Thread(target=settle, daemon=True).start()
            return ok(dict(record), "Transfer has been queued")
        if method == "GET" and path.startswith("/transfer/verify/"):
            record = self.transfers.get(unquote(path.rsplit("/", 1)[1]))
            return ok(record) if record else error(404, "Transfer not found")
        return error(404, "Unknown endpoint")

    # ----- HTTP -----

    def server(self, host: str, port: int) -> ThreadingHTTPServer:
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def _send(self, code, payload, content_type="application/json", headers=None):
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method):
                url = urlsplit(self.path)
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length) if length else b""
                if url.path.startswith("/pay/"):
                    return self._checkout(method, url.path.rsplit("/", 1)[1], raw)
                if url.path == "/health":
                    return self._send(200, {"ok": True})
                if self.headers.get("authorization") != f"Bearer {gateway.secret}":
                    return self._send(401, {"status": False, "message": "Invalid key"})
                with gateway.lock:
                    gateway.calls.append((method, url.path))
                    for prefix, code in list(gateway.fail_next.items()):
                        if url.path.startswith(prefix):
                            del gateway.fail_next[prefix]
                            return self._send(code, {"status": False, "message": "Simulated"})
                    code, payload = gateway.api(
                        method, url.path, parse_qs(url.query), json.loads(raw or b"{}")
                    )
                    for prefix in list(gateway.lose_next):
                        if url.path.startswith(prefix):
                            gateway.lose_next.discard(prefix)
                            code, payload = 502, {"status": False, "message": "Lost response"}
                self._send(code, payload)

            def _checkout(self, method, reference, raw):
                tx = gateway.transactions.get(reference)
                if not tx:
                    return self._send(404, b"Unknown payment", "text/plain")
                if method == "POST":
                    action = parse_qs(raw.decode()).get("action", [""])[0]
                    if tx["status"] != "success":
                        gateway.complete_payment(
                            reference, "success" if action == "pay" else "failed"
                        )
                    back = f"{tx['callback_url']}?{urlencode({'reference': reference})}"
                    return self._send(303, b"", "text/plain", {"location": back})
                naira = f"{tx['amount'] / 100:,.2f}"
                page = f"""<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Test payment</title>
<body style="font-family:system-ui;max-width:26rem;margin:3rem auto;padding:0 1rem">
<p style="background:#fef3c7;padding:.75rem;border-radius:.5rem">
<strong>TEST payment page.</strong> Local development stand-in. No money moves.</p>
<h1>Pay NGN {naira}</h1><p>{html.escape(tx["email"])}<br>
<small>{html.escape(reference)}</small></p>
<form method="post" style="display:flex;gap:.75rem">
<button name="action" value="pay" style="padding:.75rem 1.25rem">Pay (test)</button>
<button name="action" value="decline" style="padding:.75rem 1.25rem">Decline</button>
</form>"""
                self._send(200, page.encode(), "text/html; charset=utf-8")

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8027"))
    gateway = FakeGateway(
        secret=os.environ.get("PAYSTACK_SECRET_KEY", "sk_test_local_fake_gateway"),
        public_url=os.environ.get("PUBLIC_URL", f"http://localhost:{port}"),
        webhook_url=os.environ.get("WEBHOOK_URL", "http://localhost:8000/api/v1/payments/webhook"),
    )
    print(f"Fake payment gateway (TEST ONLY) on :{port}", flush=True)
    gateway.server("0.0.0.0", port).serve_forever()
