# Launch checklist

The code side of Phase 13 is done. The unticked items need you: accounts, decisions, real
services or real devices. **Do not open to the public until every item under "Blockers" is ticked.**

## Blockers

Legal and policy
- [ ] Terms of use, privacy notice and returns pages are in the app as **drafts**: have a lawyer
      review them, write a seller policy, then set `NEXT_PUBLIC_LEGAL_DRAFT=off`.
- [ ] Nigeria Data Protection Act: confirm whether you must register with the NDPC, how people ask
      for a copy or deletion of their data (**the app has no self-service export or account
      deletion**), and how long identity documents are kept.

Payments (never tested against real Paystack)
- [ ] Paystack business account approved for live payments and transfers.
- [ ] Full run in Paystack **test mode** on a staging deployment: checkout, declined card, webhook,
      refund, partial refund, payout to a bank account, instalment, premium subscription and a
      renewal.
- [ ] Live webhook set, transfer OTP off, one small real purchase and refund.

Infrastructure
- [ ] Server, domain and DNS set up ([DEPLOYMENT.md](DEPLOYMENT.md)); the stack deploys from a
      clean checkout.
- [ ] SMTP provider with SPF, DKIM and DMARC; a password-reset email arrives in Gmail and Yahoo.
- [ ] Daily backups running ([PILOT.md](PILOT.md) has the GitHub workflow), copied off the server, and
      **one restore rehearsed**.
- [ ] Uptime monitor and error reporting receiving data; someone is told when they fire.
- [ ] Real certificates issued for the marketplace, a store address and a seller's own domain.

Operations
- [ ] Admin accounts with long unique passwords. Two-factor sign-in is built and required in
      production; each admin sets it up on first sign-in and keeps their recovery codes safe.
- [ ] Someone assigned to approve sellers, handle disputes and reports, and answer support email.
- [ ] Commission, premium price and other admin settings reviewed.

## Before or soon after launch

- [ ] Re-run Lighthouse against the live site.
- [ ] Test on real phones (Android Chrome and iPhone Safari): install, push notifications, camera
      uploads, payment redirect, slow mobile data.
- [ ] Load test with the expected traffic; watch memory, database connections and 429 responses.
- [ ] **Email addresses are not verified at sign-up.** Add verification if fake accounts appear.
- [ ] Independent security test.
- [ ] Not built, from the plan: wishlists, offline browsing of recently viewed products and inbox,
      marketplace "featured slots", per-store search and sharing-image settings, favicon upload.

## Done in the code

Security
- [x] Rate limits overall, on search, sign-in (per email, per address, per account), password
      reset and every sensitive action; counted by real visitor address behind the proxy.
- [x] Request size limit; security headers and a content security policy; HSTS.
- [x] Production refuses to start with development settings.
- [x] Fixed: open redirect through the sign-in `next` address.
- [x] Password-reset requests take the same time whether or not the account exists.
- [x] Authenticated, encrypted SMTP.
- [x] No known vulnerable dependencies (checked in CI).
- [x] Server-to-server endpoints unreachable from outside.

Operations
- [x] Production images (non-root), Compose, Caddy, health checks, backup and restore scripts.
- [x] Structured logs with request ids and no query strings; metrics; optional Sentry without
      personal data.
- [x] CI builds the production images and checks the configuration.

Search, accessibility and performance
- [x] Marketplace sitemap and robots file; page titles, canonical addresses and sharing previews.
- [x] Error and "not found" pages.
- [x] Automated accessibility check (axe, WCAG 2.1 A and AA rules) on 53 pages in light and dark:
      no findings. Automated checks catch only part of what a person would.
- [x] Lighthouse on a local copy of the production build, simulated mid-range phone on slow 4G:
      accessibility 100, best practices 100, SEO 92 to 100, performance mostly 85 to 93 with some
      runs far lower (blocking time swung widely between runs on the test machine). Largest paint
      was 3 to 4.5 seconds: **measure again on the real server and a real phone.** The SEO points
      lost are the page description, which streams in after the first bytes for ordinary browsers;
      link-preview bots such as WhatsApp receive it up front.
- [x] Installable: manifest, service worker and offline page. (Lighthouse no longer scores this.)

Rehearsed locally
- [x] The production stack from a clean build: TLS (Caddy's own authority), store addresses,
      hidden internal endpoints, real visitor addresses behind the proxy, logs without query
      strings, and a backup followed by a restore.
- [x] Browser walkthroughs of Phases 1 to 12 against a throwaway development setup (not all in
      one run; some were rerun after test timeouts on a busy machine and a renamed button label).
      They found one older chat bug, now fixed: a thread could open short of the newest message
      when a photo loaded late.

## Known limits

- The content security policy allows inline scripts, because per-request nonces would stop pages
  being served from cache.
- Identity documents are stored unencrypted on the server's disk (private, admin-only access).
- One server: any failure of it takes the site down.
