# Cartopia — Implementation Plan

> Status: **Draft v3** · 2026-11-29 (adds branded seller storefronts)
> Stack: Next.js (App Router, TS, PWA) · Python + FastAPI · PostgreSQL
> Market: Nigeria · NGN · Paystack

---

## 1. Product summary

Cartopia is a **multi-vendor marketplace (think Jumia) where every seller also gets a branded storefront** of their own, delivered as an installable PWA for the Nigerian market. It replaces the way many sellers trade today: a vendor posts goods on social media, a seller re-shares the post, a buyer DMs to confirm it's available and haggles over the price, and then pays. Cartopia turns that into one flow inside the app: **catalogue → chat → confirm availability → negotiate → pay (in full or in 2 instalments) → delivery**, with buyer protection built in.

| Persona | Can do |
|---|---|
| **Buyer** | Browse/search/filter, get personalized suggestions, chat with sellers, ask whether an item is available, make price offers, pay in full or request instalments, review purchases, return items, open disputes |
| **Seller** | Sign up at `/sell` (KYC approved by admin), list in-stock or pre-order products, update prices any time, mark products negotiable, answer chats and offers, approve instalment requests, fulfil orders, handle returns and disputes |

The **Admin** role is internal. Admins approve sellers, settle escalated disputes, and configure commission, early-release % and fee caps.

**Vendors** (the people who actually hold stock for pre-order sellers) **stay off the platform in v1**. A vendor persona could be added later (see §12).

### Core features
1. **Catalogue & navigation**: faceted filters, typo-tolerant search, personalized ordering
2. **Product suggestions**: recommendations based on each user's activity in the app
3. **Pre-order / confirm availability**: products the seller sources on demand
4. **Negotiable pricing**: offers and counter-offers inside the chat; seller-controlled prices that can change often
5. **Instalments**: at most 2 payments, the first ≥ 60%, approved by the seller per purchase
6. **Real-time chat** between buyer and seller
7. **PWA with push notifications** for chats, offers, orders and payments
8. **Return flow**, plus **disputes** that become returns once the fault is confirmed
9. **Post-purchase review modal**
10. **Persona-aware UI** with a buyer/seller switcher
11. **Branded seller storefronts**: each store gets its own site at `{store}.cartopia.ng` (or a custom domain on the premium plan), styled with the seller's logo, colours and font, and built from sections they arrange

---

## 2. Architecture

```
┌──────────────────────────┐  HTTPS (REST)   ┌──────────────────────────────┐
│ Next.js PWA (frontend)   │ ──────────────▶ │ FastAPI  /api/v1             │
│ SSR/ISR storefront       │  WebSocket /ws  │ REST + WebSocket chat gateway│
│ Buyer / Seller / Admin   │ ◀─────────────▶ │                              │
│ Service worker (push,    │                 └──┬────────┬────────┬───────┬─┘
│ offline shell, install)  │                    │        │        │       │
└──────┬───────────────────┘                    ▼        ▼        ▼       ▼
       │ Web Push (VAPID) ◀──────────────── PostgreSQL  Redis   Worker   Paystack
       ▼                                    pg_trgm     pub/sub  (ARQ)   (charge,
 Object storage (S3 / Cloudinary)           pgvector    cache    jobs    transfer,
 images, KYC docs, evidence, chat media                 presence         refund)
```

### Technology choices

| Concern | Choice | Why |
|---|---|---|
| Frontend | Next.js 15 App Router, TypeScript, Tailwind CSS, shadcn/ui | SSR/ISR for SEO, fast UI building |
| PWA | Web App Manifest + **Serwist** service worker | Installable, offline app shell, push notifications |
| Data fetching | TanStack Query + typed client generated from OpenAPI | Caching, optimistic updates, shared types |
| Client state | Zustand (cart, chat UI), URL params (filters) | Shareable filter URLs |
| Forms | React Hook Form + Zod | |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0 async + asyncpg, Alembic | Async, typed, auto docs |
| Real-time | FastAPI WebSockets + **Redis pub/sub** fan-out | Chat, typing, read receipts, live offer updates, horizontally scalable |
| Push | Web Push (VAPID) via `pywebpush`, sent from the worker | Notifies users even when the app is closed |
| Search | Postgres FTS (`tsvector`) + `pg_trgm` behind a `SearchService` | Upgrade path to Meilisearch |
| Recommendations | Event log → heuristics → `pgvector` → collaborative filtering | Grows with data |
| Jobs | Redis + ARQ | Push/email, expiry timers (quotes, offers, instalments), payouts, recommendation builds |
| Payments | **Paystack**: charge to the platform balance, payouts via the Transfers API, refunds via the Refund API | Lets the platform hold funds (escrow), release early and refund (see §5.11) |
| Auth | JWT access + refresh tokens in httpOnly cookies, argon2 | Cookie auth works for both SSR and the WebSocket |
| Testing | pytest + httpx, Vitest, Playwright | |
| Dev/infra | Docker Compose (pg, redis, api, web, worker), GitHub Actions CI | |

---

## 3. Personas & dynamic content

### Account model
- One `users` table with a `roles` set (`buyer`, `seller`, `admin`). **Every account is a buyer.**
- **`/sell`** is the seller landing page and signup wizard. It adds the `seller` role plus a `seller_profiles` row (store name/slug, logo, return policy, instalment settings, cancellation fee, payout bank account → Paystack transfer recipient, KYC documents).
- `verification_status`: `pending → verified | rejected`. **Products stay unpublished until an admin verifies the seller.**
- A **Selling / Shopping persona switcher** in the header. The active persona is stored in a cookie so server components can render the right layout.

### How the UI adapts
| Layer | Mechanism |
|---|---|
| Route protection | `middleware.ts` guards `/seller/*` (seller role), `/admin/*` (admin) and `/account/*` (signed in) |
| Layouts | `(shop)` buyer layout, `seller/` dashboard layout, `admin/` layout. Header, nav and the bottom tab bar (mobile PWA) take `persona` |
| Home `/` | Buyer → personalized storefront. Seller in selling mode → `/seller` dashboard |
| Inbox `/inbox` | A single chat inbox. It shows "Buying" conversations or "Selling" conversations depending on the active persona |
| Backend | `require_role()` dependencies + **ownership checks** on every query |

---

## 4. Data model (core tables)

```
users ─┬─ seller_profiles          (KYC, verification, return policy, instalment settings,
       │                            cancellation_fee_pct, paystack_recipient_code)
       ├─ addresses
       ├─ wishlists ── wishlist_items
       ├─ carts ── cart_items
       ├─ push_subscriptions       (endpoint, keys, device label, last_seen)
       ├─ notification_preferences
       └─ user_events              (views, searches, clicks, add-to-cart, purchases)

categories (tree)
products     (fulfilment_type: in_stock | on_request, lead_time_days,
              is_negotiable, allow_instalments, status)
  ├─ product_variants  (sku, price, stock, attributes JSONB, min_offer_price [hidden, optional],
  │                     price_updated_at)
  ├─ price_history     (variant_id, old_price, new_price, changed_by, changed_at)
  ├─ product_images
  └─ product_embeddings (pgvector)

conversations   (buyer_id, seller_id, product_id?, order_id?, last_message_at)
  └─ messages   (type: text | image | availability_request | availability_response |
                 offer | counter_offer | offer_response | quote | system,
                 payload JSONB, sender_id, read_at)

quotes          (buyer, seller, variant, qty, unit_price, source: availability | offer,
                 payment_plan: full | instalments, lead_time_days, expires_at,
                 status: active | used | expired | cancelled)
offers          (conversation, variant, amount, parent_offer_id, status, expires_at)

orders (buyer checkout)
  └─ seller_orders (one per seller → fulfilment unit; sourcing_status for on_request)
       └─ order_items (variant, qty, unit_price snapshot, commission snapshot, quote_id?)
payment_plans   (seller_order, type: full | instalments, total, cancellation_fee_pct snapshot)
  └─ instalments (seq 1|2, amount, due_at, status: pending | paid | overdue | refunded,
                  paystack_reference)
payments ── refunds          (original payment method only)
escrow_holds                 (seller_order, held, released_early, released_final, refunded)
payouts                      (Paystack transfer refs → seller)
shipments                    (free-text carrier + tracking, shipped_at, delivered_at, confirmed_by)
commission_rules             (global / category / seller)
platform_settings            (early_release_pct, max_cancellation_fee_pct, SLAs, windows…)
ledger_entries               (sale, commission, early release, payout, refund, fee, reversal)

storefronts      (seller_id, draft_config JSONB, published_config JSONB, published_at,
                  plan: free | premium)
  config = { brand: {logo, favicon, banner, primary, accent, font, radius, mode},
             sections: [{type, id, props}], seo: {title, description, og_image},
             social: {whatsapp, instagram, tiktok, facebook} }
custom_domains   (storefront_id, hostname, status: pending_dns | verifying | active | failed,
                  verification_token, verified_at, last_checked_at)
seller_subscriptions (seller_id, plan, status, current_period_end, paystack_subscription_code)

reviews ── review_prompts
disputes ── dispute_messages ── dispute_evidence
returns  ── return_items (dispute_id nullable)
notifications                (in-app feed: type, payload, read_at)
audit_logs
```

Key rules
- **Prices are editable at any time** without creating a new product. Each change writes a `price_history` row. Orders, quotes and accepted offers keep a **snapshot** of the price, so later changes never affect them.
- Every status change goes through a **state-machine service** and writes an audit log entry.
- Money is stored as integer kobo; `currency` defaults to `NGN`.
- Platform-wide numbers (early release %, fee caps, SLAs, time windows) live in `platform_settings`, so admins can change them without a deploy.

---

## 5. Feature designs

### 5.1 Catalogue, search & filters
- **Listing** `/products`, `/categories/[slug]`: facet sidebar (category tree, price range, brand, rating, seller, availability type **In stock / Confirm availability**, **Negotiable**, **Instalments available**, attribute facets) with counts.
- **Search** `/search?q=`: FTS + trigram matching for typos, autocomplete (~150 ms debounce).
- **Sorting**: Recommended (personalized), Newest, Price ↑↓, Top rated, Best selling.
- **Badges on product cards**: `Negotiable`, `Pre-order · ~N days`, `Pay in 2`, `Price updated today`.
- **Product page** `/products/[slug]` (ISR + client-side price refresh): gallery, variant picker, price with "last updated" time, seller card with typical response time, primary CTA by product type (see 5.9), reviews, "Frequently bought together", "Similar items".
- **Sharing**: a "Share" button (Web Share API → WhatsApp, Instagram, etc.) with Open Graph previews. Sellers keep their social reach, but the sale now happens on Cartopia.

### 5.2 Product suggestions ("For you")
| Tier | Signal | Output |
|---|---|---|
| T0: Tracking (from Phase 3) | `user_events` (view, search, filter, add-to-cart, wishlist, chat started, offer made, purchase, review). Anonymous sessions are merged into the account on login | Raw footprint |
| T1: Heuristics | Recently viewed, trending in your categories, popular, frequently bought together | Works from day one |
| T2: Content-based | Product embeddings in `pgvector`; user vector = recency-weighted engagement | "Because you viewed X" |
| T3: Collaborative | Nightly implicit-feedback ALS | "Shoppers like you also bought" |

Served by `GET /recommendations?context=home|product|cart` and cached in Redis. Excludes purchased items, unavailable items and unverified sellers. Users can turn personalization off in settings.

### 5.3 Product review modal
1. When an order item becomes **DELIVERED**, the worker creates a `review_prompt` (optionally after a delay) and sends a push notification.
2. On app load, `GET /me/review-prompts?status=pending` → the **Review modal** (stars 1–5 required, comment, photos). The buyer can submit, choose **Remind me later** (3 days) or **Don't ask again**. With several pending prompts, the modal steps through them.
3. Reviews get a **Verified purchase** badge. One review per order item, editable for 30 days. The seller can post one public reply. Product ratings are stored pre-computed and updated on each review.

### 5.4 Return flow
```
A) "Not satisfied" (no fault)          B) Dispute where fault is confirmed (5.5)
   REQUESTED ─seller rejects─▶ REJECTED        │
       │ seller approves / auto-approve 48h    ▼
       ▼                                    APPROVED (linked dispute_id)
   APPROVED ─▶ AWAITING_SHIPMENT ─▶ IN_TRANSIT ─▶ RECEIVED ─▶ inspect
                                                    ├─▶ REFUNDED / REPLACED ─▶ CLOSED
                                                    └─▶ INSPECTION_FAILED (buyer may dispute)
```
- **Window: 7 days from DELIVERED.** Items the seller marked non-returnable are excluded.
- **Return shipping happens outside the app.** The buyer pays for no-fault returns and the seller pays for confirmed faults. The buyer marks the item sent (optional tracking) and the seller marks it RECEIVED. If the seller doesn't mark it received within N days, the return is escalated to admin.
- **Refunds go to the original payment method** (Paystack Refund API, idempotent). For instalment orders, each paid instalment is refunded against its own transaction.
- Buyer: `/account/orders/[id]` → Return wizard → `/account/returns/[id]` timeline. Seller: `/seller/returns` queue.

### 5.5 Dispute flow
For damage, wrong item, missing parts, not as described, and **not received**.
```
OPEN (reason + photo/video evidence)
  ▼
AWAITING_SELLER ──no response 72h──▶ ESCALATED
  ├─ seller ACCEPTS ─▶ RESOLVED_BUYER ─▶ Return (APPROVED) or partial refund
  └─ seller REJECTS ─▶ buyer accepts ─▶ CLOSED
                    └─ buyer escalates ─▶ ESCALATED ─admin rules─▶ RESOLVED_BUYER | RESOLVED_SELLER ─▶ CLOSED
```
- Dispute pages `/account/disputes/[id]` and `/seller/disputes/[id]`: deadline countdown, thread, evidence gallery, and actions that depend on persona and status. The seller can propose a return, replacement or partial refund.
- **Open disputes freeze the remaining escrow** for that seller order (see 5.11).
- Admin `/admin/disputes`: escalated queue. The admin sees the dispute thread **and the related buyer–seller chat** (read-only) before ruling.

### 5.6 Shipping & delivery confirmation (off-platform logistics)
```
seller_order: PAID ─▶ [SOURCING ─▶ SOURCED]* ─▶ PROCESSING ─▶ SHIPPED ─▶ DELIVERED ─▶ COMPLETED
                         * on_request products only (5.9)
SHIPPED → DELIVERED: buyer taps "I've received it", or auto after 7 days.
DELIVERED → COMPLETED: return/dispute window closes with nothing open → final escrow release.
```
- When marking an order shipped, the seller can enter a carrier name and tracking number as free text.
- **For instalment orders, the seller can't mark the order SHIPPED until the plan is fully paid** (5.10).
- "Not received" opens a dispute with reason `NOT_DELIVERED`, and auto-confirmation is paused.

### 5.7 Platform commission (admin-configurable)
- `commission_rules`: scope `global | category | seller`, `percent`, optional `flat_fee`, effective dates. **The seller rule wins, then the category rule, then the global rule.** The rate used is saved on each `order_item`.
- Commission is deducted from the seller's escrow at payout time and recorded in `ledger_entries`. When an item is refunded, the commission on it is reversed proportionally.
- `/admin/commission`: edit rules, with change history. The seller's product form shows *"You'll receive ₦X after fees"*. `/seller/payouts` shows gross, fee, early release, final release and net.

### 5.8 Design system (no existing brand)
Phase 1 sets up design tokens (palette, type scale, spacing, radius, light/dark themes) as a Tailwind theme + CSS variables, plus a simple **Cartopia** wordmark, an app icon set for the PWA manifest, and a splash screen. shadcn/ui components are restyled from the tokens, so a later rebrand only means editing the tokens.

### 5.9 Pre-order / "Confirm availability" products
For sellers who source from an off-platform vendor only when a buyer asks.

**Seller listing fields**: `fulfilment_type = on_request`, estimated `lead_time_days`, and optionally negotiable / instalments allowed.

**Buyer flow**
```
Product page CTA: "Check availability"  (instead of "Add to cart")
   │  buyer picks variant + qty, optionally ticks "Request instalments" or makes an offer
   ▼
Chat opens with a structured AVAILABILITY_REQUEST message ──push──▶ seller
   │
   ├─ Seller: "Available" → confirms unit price (can differ from the listed price because prices
   │                         move), lead time, and instalment approval
   │        └─▶ creates a QUOTE (price locked, valid 24h, configurable) ──push──▶ buyer
   │                 └─ buyer taps "Pay now" → checkout using the quote
   │
   ├─ Seller: "Not available" (+ optional alternative product link) → request closed
   └─ No reply in X hours → reminder push to seller; at the deadline, buyer told + "similar items"
```
**After payment** the seller order goes through `SOURCING → SOURCED` before `PROCESSING`.
- When the seller marks **"Purchased from vendor"** (SOURCED), the **early release** goes to the seller (5.11), giving them the cash to pay their vendor.
- If the seller can't source the item before the lead time plus a grace period runs out, the buyer can cancel for a **full refund**. The fee doesn't apply when the seller is at fault.
- In-stock products also show a "Chat with seller" button, but their main CTA stays "Add to cart".

### 5.10 Negotiation, dynamic pricing & instalments

**Dynamic pricing**
- Sellers edit a variant's price at any time from `/seller/products` (inline quick-edit and bulk edit). The product itself stays the same; the change is written to `price_history`.
- **Cart and checkout re-check prices.** If a price changed, the buyer sees *"Price changed from ₦A to ₦B"* and must confirm before paying.
- Active quotes and accepted offers **lock** their price until they expire.
- Optional extras: a "Price drop" push to buyers who wishlisted the item, and a small price-history line on the product page.

**Negotiation (offers inside the chat)**
- Only for products the seller marked `is_negotiable`. They show a **"Make an offer"** button.
- The buyer sends an OFFER message (amount per unit, qty). The seller can **Accept / Counter / Decline**, and the buyer can do the same with a counter. Each offer expires after 24h. Only one offer per thread can be open at a time, and there's a cap on rounds (e.g. 5).
- An optional hidden **`min_offer_price`** auto-declines offers below the seller's floor (with a polite system message), so sellers aren't spammed.
- **Accept → creates a QUOTE** at the agreed price, the same object as availability quotes. The buyer checks out from the quote. In-stock items are reserved while the quote is active.

**Instalments (max 2, first ≥ 60%)**
- Available on **any product** where the seller hasn't turned `allow_instalments` off. The **seller approves each request** (in the chat, or as part of the availability confirmation).
- The buyer chooses a first-instalment percentage from **60% to 90%**. The seller sets the **balance due date** (default 14 days, max 30, admin-capped). Both are shown before the buyer agrees.
- **The seller's cancellation fee** (declared on their profile, **capped by admin, e.g. ≤ 10%**) is shown, and the buyer must accept it before paying.
- Lifecycle:
  ```
  INSTALMENT_1_PAID ──balance paid──▶ FULLY_PAID ─▶ seller may ship
        │
        ├─ reminders: push + email at D-3, D-1, due date
        └─ due date + grace (48h) unpaid ─▶ DEFAULTED
              ─▶ order cancelled, stock released,
                 buyer refunded first instalment − seller cancellation fee
                 (fee → seller; platform commission applies to the fee only)
  ```
- **Pre-order + instalments**: the seller can source after instalment 1. Early release is calculated on the amount paid so far.
- **Seller-at-fault cancellation** (can't source, can't ship) → **full refund**, no fee.
- Paystack: each instalment is a separate charge (the buyer can save their card through Paystack's authorization for one-tap balance payment). Refunds are made against each charge.

### 5.11 Payment holding (escrow) & payouts
- The buyer pays into the **platform's Paystack balance**. Funds are recorded in `escrow_holds` per seller order.
- **Early release (pre-order sellers)**: once a **verified** seller marks an on_request order SOURCED, `early_release_pct` (admin-configurable, e.g. 50%) of the amount paid so far (minus commission) is sent via **Paystack Transfer**.
- **Final release**: when the seller order is COMPLETED (return/dispute window closed with nothing open), the remainder minus commission is transferred.
- **An open dispute or return freezes** the remaining escrow. If a refund is larger than what's still held (because part was released early), the shortfall becomes a **negative seller balance** that is deducted from future payouts. Admins can suspend sellers who keep running negative balances.
- `/seller/payouts` shows held, released and upcoming amounts per order. All movements go to `ledger_entries`.

### 5.12 Real-time chat
- **Conversations** are between one buyer and one seller, usually linked to a product. They can also be linked to an order (so "Message seller" on an order opens the same thread).
- **Messages**: text, images, and structured cards (availability request/response, offer/counter/response, quote with a "Pay now" button, system events like "Price updated" or "Order shipped").
- **Transport**: WebSocket `/ws` authenticated with the session cookie. The server publishes through Redis pub/sub so any API instance can deliver. If the socket drops, the client catches up with `GET /conversations/{id}/messages?after=`.
- **Features**: unread counts, read receipts, typing indicator, online/last-seen, image upload (presigned), search inside the inbox, block/report.
- **Off-platform warning**: phone numbers, bank details and "pay me directly" phrases are detected and trigger a warning banner (*"Payments outside Cartopia aren't protected"*). This protects buyers and the platform's business.
- **Moderation**: reported conversations go to the admin queue. Admins also see the chat as evidence in disputes.

### 5.13 PWA & notifications
- **PWA**: manifest (name, icons, theme colour, `display: standalone`), a Serwist service worker with an **offline app shell**, cached recently viewed products and inbox, a custom **"Install Cartopia"** prompt (Android/desktop), and an **iOS add-to-home-screen guide**. Web push on iOS (16.4+) only works once the app is installed to the home screen.
- **Web Push**: on login the user is asked for permission (at a helpful moment, not on first visit). The subscription is saved in `push_subscriptions` per device. The worker sends pushes; expired subscriptions are removed.
- **In-app notification centre** (bell icon + `/notifications`) plus an unread badge on the app icon (Badging API) and a live socket update when the app is open.
- **Events that notify**:

| Recipient | Events |
|---|---|
| Seller | New chat message, availability request, offer/counter, instalment request, new order, balance paid, return/dispute opened, review posted, payout sent, KYC result |
| Buyer | New chat message, availability confirmed/declined, offer accepted/countered, quote expiring, order status changes, instalment due reminders, refund issued, review prompt, price drop on wishlist |

- **Preferences**: per-category toggles (chat, orders, promotions) per channel (push, email). Chat pushes are grouped per conversation so they don't flood the user.

### 5.14 Branded seller storefronts (marketplace + "my own website")
Every product lives in **one catalogue** and appears in two places: the Cartopia **marketplace** (all stores) and the seller's **storefront** (only their products, in their brand). Buyers use the same account, cart, chat, buyer protection and order history in both.

**Where storefronts live**
| Host | Serves | Plan |
|---|---|---|
| `cartopia.ng` | Marketplace | — |
| `{slug}.cartopia.ng` | Seller storefront | Free (every verified seller) |
| `shop.mamankechi.com` (seller's own domain) | Same storefront | Premium |

- **Routing**: `proxy.ts` reads the `Host` header and rewrites storefront hosts to an internal `app/(storefront)/s/[slug]/…` route group. The marketplace and storefronts are one Next.js deployment. Custom hostnames are resolved to a slug through a cached API lookup.
- **Custom domains** (premium): the seller adds a CNAME → `stores.cartopia.ng` plus a TXT verification record. The worker checks DNS, and certificates are issued automatically with **Caddy on-demand TLS**, whose "ask" endpoint only approves verified, active domains.
- **Sign-in across hosts**: `*.cartopia.ng` share the session cookie (`COOKIE_DOMAIN=.cartopia.ng`). Custom domains can't share cookies, so they use a one-time-code handoff (redirect to the marketplace → the shopper agrees → back with a code → a **limited** cookie set on the custom domain). It is never a full session: the seller controls that domain's DNS. On storefront hosts the API is reached at `/api/*` on the same domain (a rewrite), which keeps cookies first-party.

**Brand kit (free)**
- Logo, favicon, banner image, **primary + accent colours**, font (a curated list of web fonts), corner style (sharp/rounded) and light/dark preference.
- The brand is applied by **overriding the design tokens** (§5.8) on the storefront's root element. Every component already uses tokens, so the whole store re-skins without component changes.
- **Accessibility guard**: text colours on brand backgrounds are chosen automatically to pass WCAG AA contrast. Colours that are too light or too dark are adjusted, and the seller sees a warning.
- The storefront's **PWA manifest is generated per host** (store name, icon, theme colour), so buyers can install a seller's store like its own app.

**Section builder (premium)**
- The storefront home page is an **ordered list of typed sections**: announcement bar, hero/banner, featured products, collection (by category or tag), all products, about us, reviews/testimonials, contact & social links (WhatsApp, Instagram, TikTok), FAQ.
- Each section type has a validated props schema (Pydantic on the API, Zod in the editor). Sellers add, reorder, hide and edit sections with a **live preview** (desktop/mobile toggle).
- **Draft vs published**: edits save to `draft_config`; **Publish** copies it to `published_config`. Seller-uploaded content is rendered as data, never as raw HTML.
- Free plan: a good default layout (hero + all products + about + contact) with brand-kit styling.

**Storefront pages**: home, product (same product page with brand styling), collection, search within the store, about/contact, cart, checkout. Chat buttons open the same buyer–seller conversation as in the marketplace.

**Cart & checkout on a storefront**: the cart is shared across the platform but **scoped to that seller** when viewed on their storefront, and checkout there is branded with the store's name and colours. A **"Cartopia Buyer Protection"** badge at checkout and a small **"Powered by Cartopia"** footer mark always show; they're what make buyers trust a store they've never heard of.

**SEO & sharing**: each store has its own metadata, sitemap, canonical URLs (the custom domain when there is one) and Open Graph images in its brand. The seller's "Share my store" link replaces their social media catalogue posts.

**Plans & billing**
- **Free**: subdomain, brand kit, default layout.
- **Premium** (price set by admin in `platform_settings`): custom domain, section builder, more collections and featured slots.
- Billed monthly through **Paystack Subscriptions**. When a subscription lapses, the store falls back to the free layout and the subdomain (the custom domain keeps redirecting for 30 days). Nothing is deleted.

---

## 6. API surface (v1, summary)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `/auth/register-seller`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/forgot-password`, `/auth/reset-password`, `GET /me`, `POST /me/persona` |
| Catalogue | `GET /products`, `GET /products/{slug}`, `GET /products/{id}/price-history`, `GET /categories`, `GET /search`, `GET /search/suggest` |
| Seller catalogue | `GET/POST /seller/products`, `PATCH/DELETE /seller/products/{id}`, `PATCH /seller/variants/{id}/price`, `PATCH /seller/variants/bulk-price`, `PATCH /seller/variants/{id}/stock`, `POST /seller/products/{id}/images` |
| Chat | `WS /ws`, `GET/POST /conversations`, `GET /conversations/{id}/messages`, `POST /conversations/{id}/messages`, `POST /conversations/{id}/read`, `POST /conversations/{id}/report` |
| Availability | `POST /availability-requests`, `POST /seller/availability-requests/{id}/{confirm\|decline}` |
| Offers | `POST /offers`, `POST /offers/{id}/{accept\|counter\|decline}` |
| Quotes | `GET /quotes/{id}`, `POST /quotes/{id}/checkout` |
| Cart & checkout | `GET/POST/PATCH/DELETE /cart/items`, `POST /checkout` (cart or quote; full or instalment plan), `POST /payments/webhook` |
| Instalments | `POST /payment-plans/{id}/request`, `POST /seller/payment-plans/{id}/{approve\|decline}`, `POST /payment-plans/{id}/instalments/2/pay` |
| Orders | `GET /me/orders`, `GET /me/orders/{id}`, `POST /me/orders/{id}/{confirm-received\|not-received\|cancel}`, `GET /seller/orders`, `POST /seller/orders/{id}/{sourced\|processing\|ship}` |
| Payouts & commission | `GET /seller/payouts`, `GET /seller/fee-preview`, `GET/POST/PATCH /admin/commission-rules`, `GET/PATCH /admin/settings` |
| Reviews | `GET /products/{id}/reviews`, `GET /me/review-prompts`, `PATCH /me/review-prompts/{id}`, `POST /reviews`, `PATCH /reviews/{id}`, `POST /seller/reviews/{id}/reply` |
| Returns | `POST /returns`, `GET /me/returns`, `GET /returns/{id}`, `GET /seller/returns`, `POST /seller/returns/{id}/{approve\|reject\|receive\|inspect}` |
| Disputes | `POST /disputes`, `GET /disputes/{id}`, `POST /disputes/{id}/{messages\|evidence}`, `POST /disputes/{id}/{accept\|reject\|propose\|escalate}`, `POST /admin/disputes/{id}/resolve` |
| Notifications | `GET /me/notifications`, `POST /me/notifications/read`, `POST/DELETE /me/push-subscriptions`, `GET/PATCH /me/notification-preferences` |
| Personalization | `POST /events` (batched), `GET /recommendations?context=` |
| Storefronts | `GET /storefronts/{slug}` (published config + store info), `GET /storefronts/resolve?host=` (custom domain → slug, cached), `GET/PUT /seller/storefront/draft`, `POST /seller/storefront/publish`, `POST /seller/storefront/assets` (logo/banner), `POST/DELETE /seller/storefront/domain`, `POST /seller/storefront/domain/verify`, `GET /internal/tls/ask?domain=` (Caddy) |
| Plans | `GET /plans`, `POST /seller/subscription` (Paystack), `POST /seller/subscription/cancel`, `POST /payments/webhook` (subscription events) |
| Admin | `GET /admin/sellers?status=pending`, `POST /admin/sellers/{id}/{verify\|reject}`, `GET /admin/reports` |
| Misc | `/me/addresses`, `/me/wishlist`, `POST /uploads/presign` |

---

## 7. Frontend route map

```
/                         Persona-aware home
/products, /products/[slug], /categories/[slug], /search
/cart, /checkout, /checkout/quote/[id], /checkout/success
/inbox, /inbox/[conversationId]          Chat (buying or selling view by persona)
/notifications
/login, /register, /forgot-password
/sell                     Seller landing + signup/KYC wizard
/account                  orders, orders/[id] (incl. instalment status + pay balance),
                          returns, returns/[id], disputes, disputes/[id], reviews,
                          wishlist, addresses, settings (personalization, notifications, devices)
/seller                   dashboard, products, products/new, products/[id] (price quick-edit),
                          requests (availability + offers + instalment approvals),
                          orders, orders/[id], returns, disputes, disputes/[id],
                          reviews, payouts, store-settings (policies, instalments, cancellation fee)
/admin                    sellers (KYC), disputes, reports (chat moderation),
                          reviews, commission, settings
/offline                  Offline fallback page (service worker)

Storefront hosts ({slug}.cartopia.ng / custom domains), rewritten by proxy.ts to app/(storefront)/s/[slug]:
/                         Store home (sections)
/products/[slug], /collections/[slug], /search, /about, /cart, /checkout
/seller/storefront        (on the marketplace host) Brand kit + section builder with live preview,
                          domain settings, plan & billing
```

Global components: `PersonaSwitcher`, `BottomTabBar` (mobile), `InstallPrompt`, `NotificationBell`, `ReviewPromptModal`, `FacetSidebar`, `ProductCard`, `PriceTag` (with "updated" indicator), `RecommendationRail`, `ChatThread`, `ChatCard` (availability/offer/quote variants), `OfferComposer`, `InstalmentPlanPicker`, `StatusTimeline`, `DisputeThread`, `EvidenceUploader`.

---

## 8. Delivery phases

| # | Phase | Main deliverables | Done when |
|---|---|---|---|
| 0 | **Foundations** ✅ | Docker Compose (pg, redis, api, web, worker), config, async DB, Alembic, linting, CI, OpenAPI → TS client, **PWA manifest + service worker shell** | `docker compose up` works, the app is installable, CI is green |
| 1 | **Auth, personas & design system** ✅ | Design tokens + base components, auth, roles, `/sell` wizard with KYC, admin seller approval, proxy guards, persona switcher, layouts, bottom tab bar | A buyer and a verified seller each see their own shell |
| 2 | **Seller catalogue & pricing** ✅ | Categories, products, variants, images, `fulfilment_type`, negotiable / instalment flags, price quick/bulk edit + `price_history`, seed data | A seller lists in-stock and pre-order products and changes prices |
| 3 | **Marketplace, search & tracking** ✅ | Listing + facets, search + autocomplete, product page, badges, share links, **event tracking (T0)** | A buyer finds a product in ≤ 3 interactions; events are recorded |
| 4 | **Branded storefronts (free tier)** ✅ | Subdomain routing in `proxy.ts`, storefront route group, brand kit editor + token theming + contrast guard, default storefront layout, per-store manifest/SEO/OG, "Powered by Cartopia" | `mamanke.cartopia.ng` shows only that seller's products in their brand, and a buyer can install it |
| 5 | **Chat & notifications** ✅ | WebSocket gateway + Redis pub/sub, conversations/messages, inbox UI, images, read receipts, Web Push, notification centre, preferences, off-platform warning | A buyer messages a seller and the seller gets a push with the app closed |
| 6 | **Cart, checkout, escrow & orders** ✅ | Cart with price re-check (seller-scoped on storefronts), branded storefront checkout, Paystack charge + webhooks, escrow + ledger, commission rules, payouts via Transfer, shipping/delivery statuses, auto-confirm job | A full in-stock purchase from a storefront ends in payout to the seller |
| 7 | **Availability, offers & instalments** ✅ | Availability requests → quotes, offers/counters → quotes, `min_offer_price`, sourcing statuses + early release, instalment plans, reminders, default handling, cancellation fee | A pre-order item that was negotiated and paid in 2 instalments is delivered and paid out correctly |
| 8 | **Reviews** ✅ | Review prompts + modal, reviews, seller replies | A delivered item triggers the modal |
| 9 | **Returns** ✅ | Return state machine, wizard, seller queue, refunds (incl. per-instalment), escrow freeze | A no-fault return is refunded correctly |
| 10 | **Disputes** ✅ | Dispute state machine, thread/evidence, escalation, admin console with chat view, dispute → return | A dent claim → accepted → return → refund |
| 11 | **Recommendations** ✅ | T1 rails + personalized sort → T2 pgvector → T3 collaborative filtering | "For you" differs meaningfully between users |
| 12 | **Premium storefronts** ✅ | Section builder with live preview + draft/publish, plans + Paystack Subscriptions, custom domains (DNS verification, Caddy on-demand TLS, cross-domain sign-in handoff), lapse handling | A premium seller's store runs on their own domain with a custom layout |
| 13 | **Hardening & launch** (code done; [checklist](LAUNCH_CHECKLIST.md) open) | Rate limits, security review, perf, SEO, accessibility, observability (Sentry, logs, metrics), Lighthouse PWA audit, production deploy | Launch checklist complete |

Phase 5 can run alongside Phases 2–4. Phase 7 needs Phases 5 and 6. Phase 12 needs Phase 6 (billing goes through Paystack). Phase 11's T1 can start once Phase 3 has collected events.

---

## 9. Cross-cutting concerns
- **Security**: RBAC + ownership checks, CSRF protection for cookie auth (REST and the WS origin check), rate limits (auth, search, chat send, offers), upload validation, verified Paystack webhook signatures, idempotency keys on checkout/refund/transfer, KYC docs in a private bucket.
- **Money correctness**: all amounts in kobo, double-entry style `ledger_entries`, reconciliation job against Paystack, and every escrow/payout/refund path covered by tests.
- **Timers**: quote expiry, offer expiry, availability SLA, instalment due/grace, delivery auto-confirm and escrow release all run as scheduled ARQ jobs that are idempotent and safe to retry.
- **Performance**: indexes on FTS vectors, trigram GIN, `(category_id, price)`, `(seller_id, status)`, `(conversation_id, created_at)`; Redis caching for facets and recommendations; ISR product pages with client-side price refresh.
- **Testing**: unit tests for every state machine, API tests, WebSocket tests, Playwright E2E for: buy → review, return, dispute → return, availability → offer → instalments → delivery.
- **Observability**: request ids, Sentry (web, api, worker), job metrics, push delivery rate.

---

## 10. Skeleton changes needed (done at the start of Phase 0)
- **Backend**: models/schemas/endpoints for `seller_profile`, `conversation`, `message`, `offer`, `quote`, `payment_plan`, `instalment`, `escrow`, `payout`, `ledger`, `commission_rule`, `platform_setting`, `price_history`, `return`, `dispute`, `review_prompt`, `event`, `notification`, `push_subscription`, `wishlist`; `app/ws/` (WebSocket gateway); `services/{chat, offer, quote, availability, instalment, escrow, payout, pricing, return, dispute, recommendation, search, notification, push, state_machine}`; `app/workers/`.
- **Frontend**: `src/app/{sell, seller/*, inbox, notifications, offline}`, `account/{returns, disputes, reviews}`, `admin/{sellers, disputes, reports, commission, settings}`; components `chat/`, `offers/`, `instalments/`, `returns/`, `disputes/`, `reviews/`, `recommendations/`, `pwa/`; `src/middleware.ts`, `public/manifest.webmanifest`, `src/sw.ts`.

---

## 11. Decisions log

| Date | Topic | Decision |
|---|---|---|
| 2026-11-29 | Market & payments | Nigeria, NGN, Paystack |
| 2026-11-29 | Dual persona | One account. Everyone is a buyer, `/sell` adds the seller role, and a persona switcher toggles between them |
| 2026-11-29 | Returns | 7-day window from delivery. The buyer pays no-fault return shipping; the seller pays for confirmed faults |
| 2026-11-29 | Seller verification | Admin approves KYC before products go live |
| 2026-11-29 | Refunds | Original payment method only |
| 2026-11-29 | Logistics | Sellers ship outside the app; the app only tracks status |
| 2026-11-29 | Commission | Admin-configurable (global / category / seller) |
| 2026-11-29 | Branding | None yet; token-based design system in Phase 1 |
| 2026-11-29 | Vendors | Off-platform in v1; sellers list pre-order products themselves |
| 2026-11-29 | Pre-order payment | Decided per purchase: full payment, or 2 instalments with the first ≥ 60%, approved by the seller |
| 2026-11-29 | Instalment scope | Any product (the seller can turn it off per product); the seller approves each request |
| 2026-11-29 | Missed 2nd instalment | Order cancelled; first instalment refunded minus the seller's declared cancellation fee (admin-capped) |
| 2026-11-29 | Seller cash flow | Payments held until delivery; verified pre-order sellers get an admin-configurable early release when they mark the item sourced |
| 2026-11-29 | Negotiation | Offers inside the chat (accept / counter / decline), with an optional hidden minimum price; an accepted offer becomes a price-locked quote |
| 2026-11-29 | Pricing | Sellers can change prices at any time without changing the product; price history is kept; quotes and orders lock their price |
| 2026-11-29 | Platform | Installable PWA with web push for chat and all key events, for buyers and sellers |
| 2026-11-29 | Marketplace + storefronts | One catalogue shown in the marketplace and in each seller's branded storefront |
| 2026-11-29 | Storefront address | Free `{slug}.cartopia.ng` subdomain for every verified seller; custom domain on the premium plan |
| 2026-11-29 | Storefront customisation | Brand kit (logo, banner, colours, font) for all; section builder for premium |
| 2026-11-29 | Cartopia branding | Subtle "Powered by Cartopia" footer and a Buyer Protection badge at checkout on every storefront |
| 2026-11-29 | Storefront pricing | Free basics, paid premium plan (admin-set price, Paystack Subscriptions) |

### Choices made while building Phase 7 (open to change)

| Topic | What the app does |
|---|---|
| Where instalments apply | Only to quotes (a confirmed request or accepted offer), one item per quote; a cart is paid in full |
| Cancellation fee | A percentage of the order total, fixed and agreed at checkout, never more than the first payment |
| Buyer cancels before paying the balance | Same as a missed balance: refund less the fee |
| Seller is overdue on a pre-order | No fee and no automatic default; the buyer can cancel for a full refund |
| Early release | 50% by default, admin-set (0 to 80%), once, when the seller marks the item bought |
| Refund after an early release | The seller owes the shortfall; it is taken from their next payouts |
| Low offers | Declined automatically below the hidden minimum; three per item per day |

### Choices made while building Phase 9 (open to change)

| Topic | What the app does |
|---|---|
| Refund on a no-fault return | The price of the returned items; commission on them is given back to the seller |
| Declined return | Final for those items (faults will go through disputes in Phase 10) |
| Failed inspection | The buyer has 3 days to ask Cartopia to review; otherwise it closes without a refund |
| Silence | Seller: approved after 48h. Buyer: cancelled if not sent in 5 days. Seller not confirming receipt (7 days) or not inspecting (3 days): escalated to an admin. All admin-set |
| One at a time | One open return per seller order; the payout waits while it is open |
| Non-returnable | Sellers switch returns off per product; the setting is fixed on each order |
| Stock | Returned items aren't put back on sale automatically; the seller adjusts stock |

### Choices made while building Phase 10 (open to change)

| Topic | What the app does |
|---|---|
| Evidence | Required for problems with delivered items (not for "never arrived"). Photos are re-encoded; videos (MP4, MOV, WebM up to 30 MB) are stored as uploaded, including any location data in them |
| Window | The same as returns: within the return window after delivery |
| Seller accepts | Delivered items: an approved return the seller pays delivery for, refunded after inspection. Never arrived: refunded at once |
| Offers | A partial refund or a replacement. The buyer accepts or asks Cartopia to decide |
| Silence | Seller (72h): escalated. Buyer on a refusal: closed. Buyer on an offer: escalated. Replacement not sent: escalated; sent and unanswered: treated as received. All admin-set |
| Admin ruling | For the buyer: return and refund, refund without return, or partial refund. For the seller: closed |
| "Not received" | Now opens a report the seller answers first; admins see it if it's contested or ignored |

### Choices made while building Phase 11 (open to change)

| Topic | What the app does |
|---|---|
| Product vectors (T2) | Built locally from category, brand, tags, title and description words (feature hashing, 1,024 dimensions). No AI model, download or outside service; one function to swap if a model is wanted later |
| Freshness | New and edited products are described within 5 minutes; "shoppers like you" is rebuilt nightly (03:30 Nigeria time); suggestions are cached for 5 minutes and re-checked for stock and seller status on every read |
| Signals | Views, shares, searches, category visits, cart adds, questions to sellers, availability requests, offers, purchases and 4–5★ reviews. Recent activity counts more (half as much after 14 days; 90 days kept in the calculation) |
| Never suggested | Unlisted or out-of-stock items, unverified sellers, the shopper's own products, things they've bought |
| Shared signals | "Frequently bought together" needs 2 different buyers; "shoppers like you" needs at least 3 shoppers and never rests on one other person's product alone |
| Turning it off | Stops recording and using activity (anonymous view totals still count). Existing history is kept until the shopper clears it |
| Sign-out | The browser gets a new visitor id; account history is never shown to a signed-out visitor |
| Purchases and reviews | Recorded only by the server; browsers can't report them |
| Not built | Wishlists (listed in the route map but in no phase), automatic deletion of old activity, a switch for signed-out visitors |

### Choices made while building Phase 12 (open to change)

| Topic | What the app does |
|---|---|
| Price | ₦5,000 a month by default (admin setting). A change applies to new subscriptions only |
| Billing | Paystack plan + subscription, cards only. A failed renewal leaves Premium on for 3 days (admin setting); cancelling keeps it to the end of the paid month and can be undone. Refunds and duplicate payments are handled by an admin at Paystack; subscription money isn't in the order ledger |
| Sections | Banner, announcement, featured, collection (category or tag), all products, about, reviews, contact, questions; up to 20. Saved but not shown without Premium |
| Reviews section | The latest written reviews whatever their rating, with the store average (no hand-picking) |
| Custom domains | One per store. CNAME (or A record to configured addresses) plus a TXT proof. Checked every 10 minutes while waiting (given up after 14 days), then daily; switched off after 3 failed daily checks |
| Lapse | The store returns to the standard layout; the domain redirects for 30 days, then stops. Sections and domain are kept |
| Sign-in on a domain | With consent; the domain learns the first name and browsing there counts towards suggestions. No access to orders, addresses, chats or payments; ends when the shopper signs out of Cartopia. Cart and checkout stay on the marketplace |
| Not built | "Featured slots" on the marketplace, per-store SEO text and social share image settings, a favicon upload |

### Choices made while building Phase 13 (open to change)

| Topic | What the app does |
|---|---|
| Hosting | One server with Docker Compose and Caddy ([DEPLOYMENT.md](DEPLOYMENT.md)). Nothing is deployed yet |
| Rate limits | 1,200 calls a minute per public address; search 120; sign-in 10 per email and 60 per address a minute, 50 failures per account an hour (someone could lock an account out for up to an hour by guessing); password reset 20 per address and 5 per email an hour |
| Content security policy | Inline scripts allowed, so pages can still be cached |
| Error reporting | Sentry, off until a DSN is set; no cookies, headers, bodies, query strings or variables |
| Metrics | Prometheus format on a private endpoint; no dashboard is bundled |
| Production guards | The API won't start in production with debug on, plain-http addresses, insecure cookies, unencrypted email, a missing or test-gateway payment setup, or a weak secret |
| Not built | Legal pages, data export and account deletion, email verification, two-factor sign-in (see the checklist) |

### Changes after Phase 13, from testing (2026-12-01)

| Topic | What the app does |
|---|---|
| Pre-order that is negotiable | "Check availability" takes an optional price; the product page has no separate offer button. After the seller confirms, the buyer may offer less than that price from the chat, until they start paying |
| Price below the seller's floor | The availability question is still sent, without the price; it counts towards the daily limit on low offers |
| Offer waiting at payment | Withdrawn when the buyer starts paying the confirmed price |
| Notifications | Chat and order pushes are sent as urgent. The sound is the device's own; a custom one needs a native app |
| Open pages | Reports, returns and orders refresh when their notification arrives |
| Passwords | A show/hide button; hidden by default |

### Selling from WhatsApp and social media (agreed 2026-12-01)

| Step | What | State |
|---|---|---|
| 1. Size ranges | "38-42" or "S-XL" makes separate sizes; ready-made sets; fill price and stock for all, or per size or colour; over 100 combinations is refused instead of silently cut | Built |
| 2. Quick add | "Add from photos": up to 30 products at once, one per photo (up to 10 photos can be merged into one), shared settings, a pasted vendor message fills name, price, sizes and colours (never published as written), a starter description, photos shrunk before upload; saves drafts, then publish all. Android "share to Cartopia" for the installed app | Built; sharing from WhatsApp not tried on a phone |
| 3. Sharing | Seller's **Share** (also offered right after publishing, and for live items in quick add): a tall Status picture or a square one with the product, price, store, short link `/p/abc123` and a QR code, sent through the phone's share menu, with copy link and a text-Status link. Each product has a 6-letter short code. The product page's link preview uses a 1200×630 picture under 250 KB. Link-preview crawlers (WhatsApp, Facebook and similar) may read product pages through the test site's password | Built; not tried on real WhatsApp or phones |
| 3b. Bulk sharing, step 1 | Tick several products on the Products page, or press "Share all" after "Publish all" in quick add: up to 10 pictures sent together through the phone's share menu, and one editable message listing every name, price and short link (up to 30). Drafts are left out | Built; not tried on real WhatsApp |
| 3b. Bulk sharing, step 2 | One catalogue link `/l/<code>` showing the chosen products, one grid picture per six items, a preview card for the link; the seller can switch it off. Needs a new table | Not built |
| Later | Suggested title and category from a photo (paid service) | Not decided |

---

## 12. Future (post-v1) ideas
- **Vendor persona**: vendors post stock once; sellers re-list it with a markup; availability checks go automatically to the vendor; payouts split three ways.
- Logistics partner integration (GIG, Sendbox) for labels and tracking.
- A native wrapper (Capacitor/TWA) for app-store presence if PWA limitations on iOS become a problem.
- Seller analytics (conversion from chat to order, offer acceptance rate).
