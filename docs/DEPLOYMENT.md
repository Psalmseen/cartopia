# Deploying Cartopia

One server running Docker Compose: Caddy (TLS), the web app, the API, the background worker,
PostgreSQL and Redis. Only Caddy accepts connections from outside.

For a free, private test site for your team instead, see [RENDER_STAGING.md](RENDER_STAGING.md).

## What you need

- A Linux server with Docker and the Compose plugin. Start with 4 GB of memory and 2 CPUs; building
  the web image is the hungriest step.
- A domain (the examples use `cartopia.ng`) with these records pointing at the server:

  | Name | Used for |
  |---|---|
  | `cartopia.ng`, `www.cartopia.ng` | The marketplace |
  | `api.cartopia.ng` | The API and uploaded images |
  | `stores.cartopia.ng` | What sellers point their own domain at (CNAME) |
  | `*.cartopia.ng` | Store addresses |

- Ports 80 and 443 open (and 443/udp for HTTP/3). Block everything else except SSH.
- A Paystack account, an SMTP provider and, optionally, a Sentry project.

## First deployment

```bash
git clone https://github.com/Psalmseen/cartopia.git /srv/cartopia && cd /srv/cartopia
cp infra/.env.production.example infra/.env.production
chmod 600 infra/.env.production
```

Fill in `infra/.env.production`. Generate each secret with `openssl rand -hex 32`. Web push keys:

```bash
docker compose -f infra/compose.prod.yml --env-file infra/.env.production run --rm --no-deps api python -m scripts.generate_vapid_keys
```

(That command needs the other values filled in first.) Then start everything:

```bash
docker compose -f infra/compose.prod.yml --env-file infra/.env.production up -d --build
```

Database migrations run before the API starts. Create the first admin (the password is prompted
for):

```bash
docker compose -f infra/compose.prod.yml --env-file infra/.env.production exec api python -m scripts.create_admin --email you@cartopia.ng --name "Your Name"
```

In the Paystack dashboard set the webhook to `https://api.cartopia.ng/api/v1/payments/webhook`,
and turn off OTP for transfers so automatic payouts can run. Then sign in as the admin and review
**Settings** and **Commission**.

The API refuses to start in production with development settings left on (debug mode, plain-http
addresses, insecure cookies, unencrypted email, the test payment gateway, a weak secret). The
error names what to change.

## Updating

```bash
cd /srv/cartopia && sh infra/scripts/backup.sh
git pull
RELEASE=$(git rev-parse --short HEAD) docker compose -f infra/compose.prod.yml --env-file infra/.env.production up -d --build
```

Images are tagged with `RELEASE`. Expect a short interruption while containers restart.

**Rolling back:** check out the previous commit and run the same `up` command. If the release you
are leaving added a database migration, run its downgrade *before* switching code
(`... run --rm migrate alembic downgrade -1`), or restore the backup you took.

## Backups

`sh infra/scripts/backup.sh` writes the database and uploaded files (including identity documents)
to `backups/`, keeping 14 days. Run it daily from cron **and copy the files to another machine**:
a backup on the same disk is lost with the server. Also keep a copy of `infra/.env.production`
somewhere safe.

Restore with `sh infra/scripts/restore.sh <db dump> <media archive>`; it asks for confirmation.
Rehearse a restore before launch and every few months.

## Monitoring

| What | How |
|---|---|
| Up? | An outside uptime monitor on `https://api.cartopia.ng/api/v1/health/ready` (503 if the database or Redis is unreachable) and on `https://cartopia.ng/healthz` |
| Errors | `SENTRY_DSN` (API and worker) and `WEB_SENTRY_DSN` (web server and browser). Reports leave out cookies, headers, bodies, query strings and variables |
| Logs | `docker compose ... logs -f api worker web caddy`. API and worker logs are one JSON object per line; every response carries `X-Request-ID`, which appears on its log lines |
| Metrics | Prometheus format at `http://api:8000/api/v1/internal/metrics`, reachable only inside the private network |
| Containers | `docker compose ... ps` shows health checks for every service |

Metrics worth alerting on:

- `cartopia_http_requests_total{status=~"5.."}` rising
- `cartopia_jobs_total{outcome="failed"}` rising (payouts, refunds, timers)
- `cartopia_worker_heartbeat_age_seconds` above 1200 (the worker has stopped)
- `cartopia_queue_waiting` growing
- `cartopia_push_total{outcome="failed"}` rising

To look by hand:

```bash
docker compose -f infra/compose.prod.yml --env-file infra/.env.production exec api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/internal/metrics').read().decode())"
```

## Limits and visitor addresses

The API counts rate limits by visitor address. It takes that address only from containers on the
private network (`DOCKER_SUBNET`). If you put a CDN or load balancer in front of Caddy, configure
Caddy's `trusted_proxies` for it, or every visitor will appear to come from the CDN.

The limits: 1,200 API calls a minute per address overall; search 120; sign-in 10 a minute per
email, 60 per address, and 50 failures an hour per account; plus per-action limits on chat,
offers, checkout, reviews, returns and disputes. Nigerian mobile carriers put many people behind
one address, so watch for 429 responses after launch.

## Rehearsing locally

The live setup runs on a laptop with Caddy's own certificate authority instead of Let's Encrypt.
Use a separate env file with `ROOT_DOMAIN=cartopia.test`, `ENVIRONMENT=staging`,
`CADDY_GLOBAL_OPTIONS=local_certs`, `HTTP_PORT=8180`, `HTTPS_PORT=8443`, and a project name of its
own (`docker compose -p cartopia_rehearsal ...`). Browse with Chrome started with
`--ignore-certificate-errors --host-resolver-rules="MAP *.cartopia.test:443 127.0.0.1:8443, MAP cartopia.test:443 127.0.0.1:8443"`
and a throwaway profile.

## A private test server

The same setup on a small server is the way to test **everything** before launch, including
sellers' own domains. In the env file use a test domain, `ENVIRONMENT=staging`, a Paystack test
key and a long `SITE_PASSWORD`. The password covers the web app only; the API at `api.<domain>`
stays reachable and relies on its own sign-in checks. Testing a seller's own domain needs a second
domain name pointed at the server.

## Not covered here

One server is a single point of failure. When traffic justifies it: managed PostgreSQL with
point-in-time recovery, object storage and a CDN for uploads (`app/core/storage.py` is the seam),
and more than one API container.
