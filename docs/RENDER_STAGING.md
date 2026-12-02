# A free test site on Render

For your team to try Cartopia before it's public. **Not for real customers or real money.** For
the live site see [DEPLOYMENT.md](DEPLOYMENT.md).

## What you get

| Part | Where | Cost |
|---|---|---|
| Web app | Render free web service | Free |
| API and background worker (together) | Render free web service | Free |
| Redis | Render free Key Value | Free |
| Database | Neon free Postgres | Free |
| Uploaded files | A private bucket, e.g. Backblaze B2 | Free up to 10 GB |
| Email | Resend free plan | Free: 3,000 a month, 100 a day |
| Payments | Paystack test mode | Free |
| Push notifications | Keys you generate | Free |
| A domain (optional) | Any registrar | The only paid item, yearly |

**What a domain adds:** email to anyone (without one, Resend only delivers to your own address) and
store subdomains.

Everything is reached at one address, `https://cartopia-web.onrender.com` (Render adds letters if
the name is taken), behind a team password. The API has its own address but refuses everyone
except the web app, apart from health checks and Paystack's signed payment reports.

## Limits to tell your testers

- **It sleeps.** After 15 minutes without visitors the services stop. The next visit takes a
  minute or two. Open it a few minutes before a test session.
- **Scheduled jobs only run while it's awake**: expiring offers, auto-confirming deliveries,
  payouts and nightly recommendations are delayed or skipped while it sleeps.
- **No store addresses without a domain.** "Visit store" shows the store's products in the
  marketplace instead. See [adding a domain](#optional-add-a-domain-to-test-storefronts).
- **Email without a domain reaches only you** (the address of your Resend account). Testers can't
  receive password resets or notification emails until you add one.
- Free allowances are shared and limited (instance hours, bandwidth, build minutes). Don't keep
  the site awake around the clock: it uses up the month's hours.
- Redis forgets everything on a restart; queued notifications can be lost.
- **Link previews:** WhatsApp, Facebook and similar crawlers are let past the team password for
  product pages, short links and share pictures only, so a pasted product link shows a preview.
  Anyone can fake the crawler name, so the product titles, prices and photos on a test site are
  readable by a determined stranger who has the link.
- Rate limits trust the visitor address the host reports, which is fine for a password-protected
  test and not for a public site.

## Set it up (about 30 minutes)

Keep every key and password to yourself: type them into Render and into files on your computer,
not into chat or the repository.

### 1. Database (Neon)

1. Create a free project at neon.com in a **Europe (Frankfurt)** region.
2. Copy the connection string with **connection pooling off** (the host has no `-pooler`). Paste
   it as it is; the app adapts it.

### 2. File storage (Backblaze B2, or any S3-compatible service)

1. Create a **private** bucket.
2. In the bucket's **Lifecycle Settings** choose **Keep only the last version of the file**, so
   deleted files don't stay behind as hidden, billed versions.
3. Create an application key limited to that bucket, with read and write access.
4. Note the bucket name, the S3 endpoint (such as `https://s3.eu-central-003.backblazeb2.com`),
   the region in it (`eu-central-003`), the key ID and the key.

### 3. Payments (Paystack test mode)

Copy your **test** secret key (`sk_test_…`). The app refuses live keys outside production.

### 4. Push notifications

```bash
docker compose exec api python -m scripts.generate_vapid_keys
```

Use a new pair for this site, not your development one.

### 5. Email

Pick one. The Blueprint asks for `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` and
`EMAIL_FROM`.

**Resend (free plan, reaches only you until you verify a domain)**

1. Create a free account at resend.com with the email address you'll test with.
2. Create an API key with sending access. It is the `SMTP_PASSWORD`.
3. `SMTP_HOST` = `smtp.resend.com`, `SMTP_PORT` = `2587`, `SMTP_USERNAME` = `resend`.
4. `EMAIL_FROM` = `Cartopia <onboarding@resend.dev>` until you have a domain.

**Gmail (reaches anyone, until you have a domain; needs a paid Render plan)**

Gmail only accepts mail on ports 465 and 587, which Render **blocks on free services**. Put the
API service on a paid plan first, or sending fails.

1. Use a Google account made for this (not your personal one) and turn on 2-Step Verification.
2. At myaccount.google.com/apppasswords create an **app password**. It is the `SMTP_PASSWORD`;
   your normal Google password never goes anywhere.
3. `SMTP_HOST` = `smtp.gmail.com`, `SMTP_PORT` = `587`, `SMTP_USERNAME` = the full Gmail address.
4. `EMAIL_FROM` = `Cartopia <that same Gmail address>`. Gmail replaces any other sender address.

Limits to expect: about 500 recipients a day, mail shows the Gmail address as the sender, and some
messages may land in spam. It is a stopgap. When you have a domain, verify it with Resend and
change these five values back (see "add a domain" below); no code changes.

### 6. Create the services

1. Merge the code to `main` on GitHub.
2. In Render: **New → Blueprint**, connect the repository. It reads `render.yaml`.
3. Fill in what it asks for: the database string, the five storage values, the Paystack key, the
   two email values, the VAPID keys, and `SITE_PASSWORD`: a long team password you make up.
4. Apply. The first build takes several minutes. The API creates the database tables as it starts.

If Render gave a service a different name, nothing needs changing: the addresses are filled in
automatically.

### 7. Tell Paystack where to report

In Paystack (test mode) → Settings → API Keys & Webhooks, set the webhook URL to your **API**
service's address plus `/api/v1/payments/webhook`.

### 8. Create your admin and demo data

There's no shell on free services, so run these on your computer (Docker running):

```bash
cp infra/.env.staging.example infra/.env.staging
```

Fill in that file with the same database and storage values, then:

```bash
infra/scripts/staging.sh admin you@example.com "Your Name"
```

```bash
infra/scripts/staging.sh seed
```

Demo sellers sign in as `<store>@demo.cartopia.ng` (for example
`mama-nkechi@demo.cartopia.ng`) with the password you chose. Those addresses are made up, so the
site never emails them: test seller emails with a seller you register yourself. Delete `infra/.env.staging` when
you're done, or keep it private.

## Optional: add a domain to test storefronts

With a domain of your own (for example a `.com.ng`), store subdomains such as
`mama-nkechi.yourname.com.ng` work, and email can go to anyone.

1. In Render, open **cartopia-web → Settings → Custom Domains** and add `yourname.com.ng` and
   `*.yourname.com.ng`. Add the DNS records Render shows at your registrar. If its DNS can't hold
   a wildcard record, move the domain's DNS to a service that can (Cloudflare's free plan, with
   proxying off).
2. Change these on **cartopia-api** (they replace the values filled in automatically):

   | Name | Value |
   |---|---|
   | `FRONTEND_URL`, `API_PUBLIC_URL`, `CORS_ORIGINS` | `https://yourname.com.ng` |
   | `STOREFRONT_ROOT_DOMAIN` | `yourname.com.ng` |
   | `COOKIE_DOMAIN` (new) | `.yourname.com.ng` |
   | `CUSTOM_DOMAIN_IPS` (new) | `216.24.57.1` |
   | `EMAIL_FROM` | `Cartopia <no-reply@yourname.com.ng>` |

3. On **cartopia-web**, set `NEXT_PUBLIC_ROOT_DOMAIN` to `yourname.com.ng` and
   `NEXT_PUBLIC_STOREFRONTS` to `on`.
4. Make the same changes in `render.yaml`, or the next Blueprint sync puts the old values back.
5. Redeploy both services (the web app must rebuild). Use the new address from then on: the old
   `onrender.com` web address stops showing the marketplace. The Paystack webhook is on the API's
   address, which doesn't change.
6. In Resend, add the domain, put the records it shows at your registrar and wait until it says
   verified.

### Testing a seller's own domain

Render doesn't connect sellers' domains by itself, so one step is done by hand. **This route
hasn't been tried yet.**

1. As a premium seller, add the domain in the app and create the DNS records it shows. You need a
   second domain, or a subdomain of one you already own.
2. In Render, add the same name under **cartopia-web → Settings → Custom Domains**. Domains beyond
   the two included cost about $0.25 a month each.
3. When Render shows it as verified, press the check button in the app.

## Scheduled jobs while testing

Jobs run only while the API is awake, which it is whenever someone has the site open. To keep it
running through a working day without anyone on it, point a free uptime monitor at
`<api address>/api/v1/health` **during test hours only**: both services share 750 free hours a
month, and running out suspends them until the next month.

## Check it works

- [ ] The address asks for the team password, then shows demo products with photos.
- [ ] Register a buyer; upload a profile for a new seller, with identity documents.
- [ ] Sign in as admin and approve the seller; open the uploaded documents.
- [ ] Chat between two browsers: messages and photos arrive without reloading.
- [ ] Pay for an order with a Paystack test card; the order shows as paid.
- [ ] Wait 20 minutes, return: the photos are still there.
- [ ] "Forgot password" delivers an email (to your own address until you add a domain).
- [ ] On a phone: install the app from the browser menu; allow notifications.

## Updating

Render redeploys when `main` changes and its checks pass.

## Taking it down

Delete the Blueprint's services in Render, the Neon project and the bucket.

## If something fails

| Symptom | Look at |
|---|---|
| API deploy fails at start | Its logs: a missing or mistyped value is named there |
| "This site isn't public yet" on API calls | The password cookie expired: reload the page |
| Pages error after a quiet spell | The API was waking; reload in a minute |
| Photos missing | The storage values; the key must allow reading and writing the bucket |
| Payment stays "pending" | The webhook URL; the API also checks every few minutes while awake |
