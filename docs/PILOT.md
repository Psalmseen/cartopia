# Running the internal pilot with real payments

Staff and their close circle use the real site with real money before it opens to everyone.
Customers can register freely; sellers need an invite link. Read this with
[DEPLOYMENT.md](DEPLOYMENT.md) (the setup) and [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md) (what is
still open before the public launch).

Keep every key and password to yourself: type them into your host's dashboard and GitHub's
secrets page, never into chat, the repository or an issue.

## What the pilot controls do

| Control | Where | What it does |
|---|---|---|
| Seller invite links | Admin → Pilot | Only people with a single-use link can apply to sell. You still approve each one. New sites start locked. |
| Pause new checkouts | Admin → Pilot | Stops new orders at once. Payments already started still finish. Use it if anything looks wrong. |
| Payments banner | Top of every admin page | **LIVE** (real money), **TEST**, or **PAUSED**. Decided by the Paystack key the server holds. |
| Two-factor sign-in | Admin → Security | Admins must enter an authenticator-app code to sign in. Required automatically in production. |
| Terms, privacy, returns | Footer links, sign-up box | Drafts. See "Before real customers" below. |

> Hosting on Railway instead? See [RAILWAY_PILOT.md](RAILWAY_PILOT.md); it replaces the
> Render steps below.

## On Render

`render.yaml` is set up for the pilot with `ENVIRONMENT=production`, on Render's **free** plan.
In the Render dashboard you type the secrets the Blueprint asks for. Steps 1 to 5 below map to
Render like this:

| Step | On Render |
|---|---|
| 1. Fresh database | A new Neon project; paste its connection string (pooling off) as `DATABASE_URL` |
| 2. Production settings | Already in `render.yaml`; the API's startup error names anything missing |
| 3. Live Paystack key | `PAYSTACK_SECRET_KEY` on **cartopia-api**, typed in the dashboard. Set Paystack's webhook to the **API service's own address** plus `/api/v1/payments/webhook`, not the web address |
| 4. Open the customer side | Delete `SITE_PASSWORD` on **cartopia-web** |
| 5. Company details | `NEXT_PUBLIC_COMPANY_NAME`, `NEXT_PUBLIC_SUPPORT_EMAIL`, `NEXT_PUBLIC_COMPANY_ADDRESS` on **cartopia-web** (add them, then redeploy so they are built in) |

### What the free plan means for real money

- **Sleeping.** After 15 minutes without visitors a service stops; the next visit takes a minute or
  two. Tell staff to expect a slow first load.
- **Payment reports.** Paystack calls the API's own address. If the API is asleep, the call wakes
  it and Paystack retries failures for a while, so orders usually still confirm, but they can lag.
  Watch the first real purchases closely.
- **Scheduled jobs** (payouts, expiring offers, auto-confirming deliveries, nightly
  recommendations) only run while the API is awake and are delayed or skipped otherwise.
- **Hours.** Render gives a free workspace about 750 instance hours a month. Keeping one service
  awake around the clock uses nearly all of it, and two cannot both stay awake. If the hours run
  out, Render suspends the free services until the next month, which would stop a live shop.
  Check Render's current free allowance before relying on it.
- **Redis** forgets everything on a restart, so a queued notification can be lost.
- If any of this becomes a problem, put **cartopia-api** (and then **cartopia-web**) on the paid
  Starter plan by changing `plan: free` to `plan: starter` in `render.yaml`.

Email: until you verify a domain, Resend delivers only to its own account's address, so staff
without that address will not receive password resets or order emails.

On a host that blocks SMTP ports (Railway's smaller plans do), set `EMAIL_BACKEND=brevo` and
`BREVO_API_KEY` to send over HTTPS instead; see [RAILWAY_PILOT.md](RAILWAY_PILOT.md).

Rate limits trust the visitor address Render reports. That is fine for a staff pilot; watch for
people being blocked together, and revisit before a public launch.

## Go-live steps

1. **A fresh database.** Create a new, empty database (do not reuse test data). The API creates the
   tables when it starts.
2. **Production settings** on the API: `ENVIRONMENT=production`, https addresses for
   `FRONTEND_URL`, `API_PUBLIC_URL` and `CORS_ORIGINS`, `COOKIE_SECURE=true`, a real SMTP
   provider with `SMTP_SECURITY=starttls` or `tls`, and a random `SECRET_KEY` of 32+ characters.
   The API refuses to start if any of these is wrong, and says which.
3. **Live Paystack key.** In your host's dashboard set `PAYSTACK_SECRET_KEY` to your `sk_live_…`
   key. Live keys are refused unless `ENVIRONMENT=production`. In Paystack (live mode) set the
   webhook to `https://<your site>/api/v1/payments/webhook`, and turn transfer OTP off so payouts
   can run.
4. **Open the customer side.** Remove `SITE_PASSWORD` from the web service so anyone with the link
   can reach it.
5. **Company details on the legal pages.** Set these on the **web** service *before it builds*
   (they are built into the pages): `NEXT_PUBLIC_COMPANY_NAME`, `NEXT_PUBLIC_SUPPORT_EMAIL`,
   `NEXT_PUBLIC_COMPANY_ADDRESS`.
6. **Create your admin** (`python -m scripts.create_admin`), sign in, and you are sent straight to
   set up two-factor sign-in. Scan the QR code and **store the 8 recovery codes** somewhere safe.
   Lost both? Run `python -m scripts.reset_mfa --email you@…` on the server.
7. **Backups** (below), then do one restore rehearsal.
8. **Invite sellers**: Admin → Pilot → create a link per person, send it privately, approve them in
   Seller verification.
9. **First real purchase.** Buy something small yourself with a real card, check the order, payout
   and email, then refund it. Only then tell staff to start.
10. Tell staff: it is live money; report problems to you; you can pause checkout at any time.

## Daily database backup

> On a single server with its own database (see [ORACLE_PILOT.md](ORACLE_PILOT.md)), use
> `infra/scripts/backup_offsite.sh` from cron instead of the GitHub workflow below, which needs a
> database reachable from the internet. The restore steps are the same.

`.github/workflows/backup.yml` runs every night (and on demand from the Actions tab). It dumps the
database, encrypts it with your passphrase, copies it to a private bucket and removes copies older
than 30 days. A failed run emails you from GitHub.

Add these under **GitHub → Settings → Secrets and variables → Actions**:

| Secret | Value |
|---|---|
| `BACKUP_DATABASE_URL` | The database address, starting `postgresql://`, with `?sslmode=require` for Neon. Use a read-only database user if you can. |
| `BACKUP_PASSPHRASE` | A long random passphrase. **Keep a copy in your password manager: without it a backup cannot be read.** |
| `BACKUP_S3_ENDPOINT`, `BACKUP_S3_REGION`, `BACKUP_S3_BUCKET` | A private bucket, **separate from the uploads bucket** |
| `BACKUP_S3_KEY_ID`, `BACKUP_S3_KEY` | A key limited to that bucket |

If your database is not PostgreSQL 17, add a repository **variable** `PG_VERSION` (for example
`18`); the dump tool must be at least the database's version.

On Backblaze, also set the bucket's lifecycle rule to **Keep only the last version of the file**, or
deleted backups are kept (and billed) as hidden versions.

The uploaded photos and documents are **not** in this backup. Turn on versioning or a second copy
at your storage provider.

### Restore

1. Download the newest file from the bucket's `backups/` folder.
2. Create a new empty database and run:

```bash
BACKUP_PASSPHRASE='…' infra/scripts/restore_backup.sh cartopia-2026-12-03T0217Z.dump.enc 'postgresql://user:pass@host/newdb'
```

3. Point the API's `DATABASE_URL` at it and restart. Do this once **before launch** to prove it
   works.

## Before real customers

- **Have a lawyer review** the terms, privacy and returns pages. Then set
  `NEXT_PUBLIC_LEGAL_DRAFT=off` on the web service to remove the "draft" notice.
- **Customer emails** (order updates, password resets) reach only your own address until you verify
  a sending domain with your email provider.
- **Paystack:** the business account must be approved for live payments and transfers.
- Check whether you must register with the Nigeria Data Protection Commission.
- Free hosts that sleep (including Render's free plan) are not suited to real money: a sleeping
  site misses payment webhooks and scheduled payouts. Use an always-on plan or host for the pilot.
