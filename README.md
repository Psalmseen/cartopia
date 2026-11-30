# Cartopia 🛒

A multi-vendor marketplace PWA for the Nigerian market. Buyers chat with sellers, confirm availability for pre-order items, negotiate prices and pay in full or in two instalments.

| Layer    | Tech |
|----------|------|
| Frontend | Next.js 16 (App Router, TypeScript, Tailwind v4), installable PWA |
| Backend  | Python 3.13, FastAPI, SQLAlchemy 2 (async), Alembic, ARQ worker |
| Data     | PostgreSQL 17 (+ pgvector, pg_trgm), Redis 7 |
| Payments | Paystack (NGN) |

The plan, decisions log and phases are in [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).

## Quick start (Docker)

```bash
make up          # db, redis, migrate, api, worker, web
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| API docs (Swagger) | http://localhost:8000/api/v1/docs |
| Health check | http://localhost:8000/api/v1/health/ready |
| Dev email inbox (Mailpit) | http://localhost:8026 |
| Test payment gateway (`fakepay`) | http://localhost:8027 (payment pages open from checkout) |
| A seller's storefront | `http://<store>.localhost:3000`, e.g. http://mama-nkechi.localhost:3000 |

Storefronts use `*.localhost`, which Chrome, Edge and Firefox resolve to your machine without any setup. In production set `STOREFRONT_ROOT_DOMAIN` / `NEXT_PUBLIC_ROOT_DOMAIN` to your domain and point a wildcard DNS record (`*.cartopia.ng`) at the web app.

Turn on push notifications (optional) by generating a key pair into the gitignored `.env`, then restart:

```bash
(cd backend && uv run python -m scripts.generate_vapid_keys) >> .env && make up
```

Push needs a service worker and either `localhost` or HTTPS; on iPhones the app must first be added to the home screen. The worker only sends to the browsers' own push services (Google, Apple, Mozilla, Microsoft).

Create an admin (needed to approve sellers). The password is prompted for, never passed as an argument:

```bash
docker compose exec api python -m scripts.create_admin --email you@cartopia.ng --name "Your Name"
```

Load demo stores and products (4 verified sellers, 17 products with photos). Pick any password for the demo accounts (`<store>@demo.cartopia.ng`):

```bash
docker compose exec -e SEED_PASSWORD=choose-one api python -m scripts.seed_demo
```

Keep local dev logins in `*.local.md` files, which are gitignored.

## Payments in development

With no Paystack key configured, checkout, refunds and payouts go to `fakepay`, a local stand-in with a test payment page. No money moves. To use Paystack's test mode instead, add your test secret key to the gitignored `.env` and run `make up`:

```
PAYSTACK_SECRET_KEY=sk_test_...
```

- Live keys (`sk_live_...`) are refused unless `ENVIRONMENT=production`.
- Point the Paystack dashboard's webhook at `<API URL>/api/v1/payments/webhook`. Paystack can't reach `localhost`, so use a tunnel; without one, the scheduled reconcile job still picks payments up.
- Turn off OTP for transfers in the Paystack dashboard, or automatic payouts will stall.

Scheduled jobs (payment reconciliation, order expiry, auto-confirm, order completion, payouts, refunds, recommendation builds, subscription sync, domain checks) run in the worker. To run them all once:

```bash
docker compose exec api python -m scripts.run_jobs
```

## Premium storefronts

Verified sellers subscribe under **Storefront → Plan & billing** (price and grace period are admin settings). Premium adds page sections and a custom domain.

Try it locally with `fakepay` and pretend DNS:

1. Subscribe as a demo seller and pay on the test page. A renewal or a failed charge can be played with `curl -X POST localhost:8027/test/subscriptions/<code>/renew` (or `/fail`); codes are in the `seller_subscriptions` table.
2. Under **Domain**, connect a made-up name such as `shop.mamankechi.test`, then add its records:
   ```bash
   docker compose exec api python -m scripts.fake_dns shop.mamankechi.test
   ```
3. Add `127.0.0.1 shop.mamankechi.test` to your hosts file, press **Check now**, and open http://shop.mamankechi.test:3000.

In production:

- Run Caddy with [`infra/caddy/Caddyfile`](infra/caddy/Caddyfile). It gets certificates for store addresses on first visit, only for names the API approves.
- Point `stores.<root>` at the same server; sellers add a CNAME to it plus a TXT record proving ownership.
- Add the subscription events to the Paystack webhook (the same URL receives them).
- The web app treats any other host name (not `<root>` or under it) as a seller's own domain and answers 404 if no store has connected it, so health checks and preview addresses must use the root domain or an IP address.

## Production

Deploying, backups, monitoring and how to rehearse the live setup locally are in
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). What must be done before opening to the public is in
[`docs/LAUNCH_CHECKLIST.md`](docs/LAUNCH_CHECKLIST.md). A free, private test site on Render is
described in [`docs/RENDER_STAGING.md`](docs/RENDER_STAGING.md).

## Local development without Docker for the apps

Run only the databases in Docker:

```bash
docker compose up -d db redis
cd backend && cp .env.example .env && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload          # API on :8000
uv run arq app.workers.settings.WorkerSettings # background worker
cd frontend && cp .env.example .env.local && npm install && npm run dev
```

## Common tasks

| Command | What it does |
|---|---|
| `make test` | Backend tests (needs db + redis running) |
| `cd frontend && npm test` | Frontend unit tests (theme contrast, store hostnames) |
| `make lint` / `make format` | Ruff, ESLint, Prettier, TypeScript |
| `make revision m="add users"` | New Alembic migration (autogenerate) |
| `make migrate` | Apply migrations |
| `make gen-api` | Regenerate the frontend's typed API client from FastAPI's OpenAPI schema |

## Repository layout

```
backend/    FastAPI app (api/v1, models, schemas, crud, services, ws, workers), Alembic, tests
frontend/   Next.js app (App Router routes per persona, components, typed API client, PWA)
infra/      Production Compose, Caddy (TLS), backup scripts, Postgres init
docs/       Implementation plan
.github/    CI (lint, typecheck, migrations, tests, build)
```
