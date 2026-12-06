# Running the pilot on Railway

Two Railway services (web and API with its worker) and a Redis, in front of the **Neon** database
you already have. It does not sleep, so Paystack's payment reports and the scheduled payouts run
on time. Read [PILOT.md](PILOT.md) for the pilot controls and go-live checks. This replaces the
Render setup in [RENDER_STAGING.md](RENDER_STAGING.md); everything else (invites, pause switch,
two-factor, legal pages) works the same.

Keep every key and password to yourself: type them into Railway's dashboard, never into chat or
the repository.

## Before you start

- **Pay the unpaid Railway invoice** (or replace the card) first. Disconnected services would take
  the shop down. Cartopia shares the existing workspace, so its usage is billed on the same card as
  the other projects, and anyone with access to the workspace can see Cartopia's variables. Keep it
  in its **own project** (step 1), and check who is under **People** in the workspace settings.
- **Stop the Render services** before the first Railway deploy (Render dashboard → each service →
  Suspend). Two copies of the API against the same database would both run the payout and timer
  jobs, and could pay a seller twice. Never leave both running.
- Keep the **same Neon database, `SECRET_KEY`, VAPID keys and storage bucket** you use on Render,
  so users, orders, two-factor codes and uploads carry over. Copy them from Render's environment
  page. (People will have to sign in again, because the site address changes.)
- Railway's Hobby plan bills by usage on top of the $5 subscription. Watch **Usage** in the first
  week.

## 1. Create the project and Redis

1. In Railway: **New Project → Empty Project** in the workspace, named `cartopia`.
2. **+ New → Database → Add Redis**. Leave its name as `Redis`.

## 2. Create the API service

1. **+ New → GitHub Repo →** `Psalmseen/cartopia`. Name the service `api`.
2. **Settings → Source → Root Directory:** `backend`. Railway then reads `backend/railway.json`
   (Dockerfile build, `sh scripts/start_hosted.sh`, health check `/api/v1/health`).
3. **Settings → Networking → Generate Domain.** Do this now: other services refer to it.
4. **Variables.** Add these (use **Raw Editor** to paste several at once). Replace the angle-bracket
   values with your own, typed in the dashboard:

   ```
   ENVIRONMENT=production
   PORT=8000
   SECRET_KEY=<the same value as on Render, or a new: openssl rand -hex 32>
   GATEWAY_SECRET=<openssl rand -hex 32>
   DATABASE_URL=<the Neon string, as on Render>
   REDIS_URL=${{Redis.REDIS_URL}}
   FRONTEND_URL=https://${{web.RAILWAY_PUBLIC_DOMAIN}}
   API_PUBLIC_URL=https://${{web.RAILWAY_PUBLIC_DOMAIN}}
   CORS_ORIGINS=https://${{web.RAILWAY_PUBLIC_DOMAIN}}
   STOREFRONT_ROOT_DOMAIN=${{web.RAILWAY_PUBLIC_DOMAIN}}
   COOKIE_SECURE=true
   EMAIL_BACKEND=brevo
   BREVO_API_KEY=<Brevo API key>
   EMAIL_FROM=Cartopia <the sender address you verified in Brevo>
   STORAGE_BACKEND=s3
   S3_ENDPOINT_URL=<as on Render>
   S3_REGION=<as on Render>
   S3_BUCKET=<as on Render>
   S3_ACCESS_KEY_ID=<as on Render>
   S3_SECRET_ACCESS_KEY=<as on Render>
   PAYSTACK_SECRET_KEY=<your sk_live_ or sk_test_ key>
   VAPID_PUBLIC_KEY=<as on Render>
   VAPID_PRIVATE_KEY=<as on Render>
   ```

   The `${{web.…}}` lines refer to the web service you create next; Railway shows them as unresolved
   until it exists. If one resolves to nothing, the address ends up blank (pictures break, links in
   emails go nowhere): once `web` has its domain, redeploy `api`, or write the address out in full.

   **Email.** Railway blocks outbound SMTP on small plans (a connection to port 465 or 587 simply
   times out), so the pilot sends through Brevo's HTTPS API instead. In Brevo: verify one sender
   address (it becomes `EMAIL_FROM`), then create an API key under **SMTP & API**. The free plan
   allows a few hundred emails a day. Mail from a free Gmail address may land in spam until you have
   your own domain. If email fails, search the api logs for `Brevo refused` (it prints Brevo's
   reason, such as an unverified sender) or `Failed to send email`.

## 3. Create the web service

1. **+ New → GitHub Repo →** `Psalmseen/cartopia` again. Name the service `web`.
2. **Root Directory:** `frontend`. It reads `frontend/railway.json` (Dockerfile build, health
   check `/healthz`).
3. **Networking → Generate Domain.**
4. **Variables:**

   ```
   ENVIRONMENT=production
   NEXT_PUBLIC_API_URL=same-origin
   NEXT_PUBLIC_STOREFRONTS=off
   NEXT_PUBLIC_ROOT_DOMAIN=${{RAILWAY_PUBLIC_DOMAIN}}
   GATEWAY_SECRET=${{api.GATEWAY_SECRET}}
   API_INTERNAL_URL=https://${{api.RAILWAY_PUBLIC_DOMAIN}}
   NEXT_PUBLIC_COMPANY_NAME=<your company name>
   NEXT_PUBLIC_SUPPORT_EMAIL=<support email>
   NEXT_PUBLIC_COMPANY_ADDRESS=<address>
   ```

   Do **not** set `SITE_PASSWORD`: its absence is what lets customers register. The `NEXT_PUBLIC_*`
   values are built into the app, so change them and redeploy together.
5. Deploy both services (**Deploy** or push to `main`). The API creates the database tables on its
   first start only if they are missing; with your existing Neon database nothing changes.

## 4. Point Paystack at the new address

In Paystack (live mode) → Settings → API Keys & Webhooks, set the webhook to
`https://<the api service's domain>/api/v1/payments/webhook`. Use the **API's own address**, not
the web address.

## 5. Check it

1. Open the web service's address and sign in with your admin account and its authenticator code.
2. The admin banner should say **LIVE** (or TEST with a test key).
3. Use "Forgot password" for the Resend account's address: the email should arrive. Railway may
   block some outbound mail ports on small plans; if it does not arrive, read the `api` service's
   **Logs**, then tell me what they say (without keys).
4. Make the small real purchase and refund from [PILOT.md](PILOT.md).
5. Only then delete the Render services.

## Store addresses (`<store>.yourdomain`)

A store can have its own address, and shoppers can sign up, sign in, use the cart and ask the
seller without leaving it. Their accounts are ordinary Cartopia accounts.

1. **Wildcard domain.** In Railway, add `*.yourdomain` to the **web** service (it also covers
   `www`, so a separate `www` domain is not needed). Add the records Railway shows at your DNS
   provider: a CNAME named `*`, the verification TXT, and anything it asks for to issue the
   certificate. Proxy (orange cloud) off. If Railway says you are at your plan's custom-domain
   limit, drop the separate `www` domain, or upgrade.
2. **API variables:** `STOREFRONT_ROOT_DOMAIN=yourdomain`, and `COOKIE_DOMAIN=.yourdomain` (leading
   dot) so one sign-in works on the marketplace and every store.
3. **Web variable:** delete `NEXT_PUBLIC_STOREFRONTS` (it is `off` on a host with no wildcard
   domain). It is built into the site, so rebuild (**Deploy latest commit**).
4. On a store's own address (not a seller's own custom domain) the shopper signs up, signs in,
   uses the cart, asks the seller, pays, follows orders, returns and problem reports, and chats,
   all inside the store's frame. After paying, Paystack sends the buyer back to the same store
   address. Emails about a chat with a store or an order from a single store link to that store's
   address and show "<store> via Cartopia" as the sender name.
   The store's header has a bell for messages and order updates about that store only, and a
   notifications page that lists just those.
5. These stay on the marketplace address: the seller area and admin, and profile, password,
   privacy and email/push settings. Paystack's own payment page is Paystack's and cannot be
   themed.

## Limits to know

- **Payouts** still need Paystack to allow transfers (a registered business account) and transfer
  OTP turned off.
- **Email** to people other than the Resend account owner needs a verified domain.
- **Store addresses** (`store.yourdomain`) need your own domain, added in each service's
  **Networking → Custom Domain**. Until then "Visit store" shows the store inside the marketplace.
- Redis restarts clear queued notifications.
- Update by merging to `main`; Railway redeploys. Each service's **Deployments** tab lets you
  roll back.
