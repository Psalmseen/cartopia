/** A shared team password in front of a test site (SITE_PASSWORD, server only). Unset, the site
 *  is open. Used by proxy.ts. */
import { createHash, createHmac, timingSafeEqual } from "node:crypto";

import { safeNext } from "@/lib/safe-next";
import { ROOT_DOMAIN, storeFromHost } from "@/lib/storefront-host";

export const GATE_COOKIE = "cartopia_gate";
export const GATE_PATH = "/gate";
const THIRTY_DAYS = 30 * 24 * 60 * 60;

// Browsers fetch the manifest without cookies; the health check comes from the host.
const ALWAYS_OPEN = new Set(["/healthz", "/manifest.webmanifest"]);

/** Link previews: WhatsApp, Facebook and the like open a shared product link without the team
 *  password, so without this a pasted link would show nothing. Only the product page, its short
 *  link and its share picture are opened, and only to these crawlers. */
const PREVIEW_BOTS =
  /whatsapp|facebookexternalhit|facebot|twitterbot|telegrambot|linkedinbot|slackbot|discordbot/i;
const PREVIEW_PATHS = [
  /^\/products\/[^/]+$/,
  /^\/p\/[a-z0-9]+$/i,
  /^\/api\/v1\/products\/[^/]+\/share-image$/,
  /^\/api\/v1\/products\/short\/[a-z0-9]+$/i,
];
const isPreview = (request: Request, pathname: string) =>
  (request.method === "GET" || request.method === "HEAD") &&
  PREVIEW_BOTS.test(request.headers.get("user-agent") ?? "") &&
  PREVIEW_PATHS.some((pattern) => pattern.test(pathname));

/** Product photos have unguessable names, and a seller's own domain loads them from the main
 *  address without its cookie. Private files are under /api and stay behind the gate. */
const isPublicPhoto = (request: Request, pathname: string) =>
  pathname.startsWith("/media/") && (request.method === "GET" || request.method === "HEAD");

/** Wrong guesses are limited for everyone together: one process serves the test site. */
const WINDOW_MS = 10 * 60 * 1000;
const MAX_FAILURES = 30;
let failures: number[] = [];

/** The cookie's value: proves the password was entered, and expires when it's changed. */
export const gateToken = (password: string) =>
  createHmac("sha256", password).update("cartopia-gate").digest("hex");

const digest = (value: string) => createHash("sha256").update(value).digest();
const same = (a: string, b: string) => timingSafeEqual(digest(a), digest(b));

const escape = (value: string) => value.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function page(next: string, message: string, status: number) {
  const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Cartopia test site</title>
<style>
body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;padding:16px;background:Canvas;color:CanvasText}
:root{color-scheme:light dark}
form{width:100%;max-width:320px;display:grid;gap:12px}
input,button{font:inherit;padding:10px 12px;border-radius:8px;border:1px solid GrayText}
button{background:#0d6e4f;color:#fff;border-color:#0d6e4f;cursor:pointer}
p{margin:0}
.show{display:flex;gap:8px;align-items:center}
.show input{width:auto}
</style>
</head>
<body>
<form method="post" action="${GATE_PATH}">
<h1>Cartopia test site</h1>
<p>This site isn't public yet. Enter the team password.</p>
${message ? `<p role="alert"><strong>${escape(message)}</strong></p>` : ""}
<input type="hidden" name="next" value="${escape(next)}">
<label for="password">Team password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus>
<label class="show"><input type="checkbox" onchange="document.getElementById('password').type=this.checked?'text':'password'"> Show password</label>
<button type="submit">Open the site</button>
</form>
</body>
</html>`;
  return new Response(html, {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

const text = (body: string, status = 200) =>
  new Response(body, {
    status,
    headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
  });

/** With store subdomains, entering the password once covers all of them. */
function sharedDomain(host: string | null, root: string) {
  const name = host?.toLowerCase().split(":")[0];
  const ours = root.toLowerCase().split(":")[0];
  if (!name || !ours.includes(".")) return "";
  return name === ours || storeFromHost(name, ours) ? `; Domain=${ours}` : "";
}

async function enter(request: Request, password: string, root: string) {
  const now = Date.now();
  failures = failures.filter((at) => at > now - WINDOW_MS);
  if (failures.length >= MAX_FAILURES) {
    return page("/", "Too many wrong passwords. Wait ten minutes.", 429);
  }
  const form = await request.formData().catch(() => null);
  const next = safeNext(String(form?.get("next") ?? "/"));
  if (!same(String(form?.get("password") ?? ""), password)) {
    failures.push(now);
    return page(next, "That password isn't right.", 401);
  }
  const secure = process.env.NODE_ENV === "production" ? "; Secure" : "";
  const domain = sharedDomain(request.headers.get("host"), root);
  // Next needs a full address here and sends the browser the relative one, so it doesn't matter
  // that behind a host's proxy this server doesn't know its public name.
  return new Response(null, {
    status: 303,
    headers: {
      location: new URL(next, request.url).toString(),
      "set-cookie": `${GATE_COOKIE}=${gateToken(password)}; Path=/; Max-Age=${THIRTY_DAYS}; HttpOnly; SameSite=Lax${secure}${domain}`,
    },
  });
}

function cookie(request: Request, name: string) {
  for (const part of (request.headers.get("cookie") ?? "").split(";")) {
    const [key, ...value] = part.trim().split("=");
    if (key === name) return value.join("=");
  }
  return "";
}

/** The gate's answer to a request, or null to let it through. */
export async function siteGate(
  request: Request,
  password = process.env.SITE_PASSWORD,
  root = ROOT_DOMAIN,
): Promise<Response | null> {
  if (!password) return null;
  const { pathname, search } = new URL(request.url);
  if (pathname === "/robots.txt") return text("User-agent: *\nDisallow: /\n");
  if (ALWAYS_OPEN.has(pathname) || isPublicPhoto(request, pathname)) return null;
  if (isPreview(request, pathname)) return null;
  if (pathname === GATE_PATH && request.method === "POST") return enter(request, password, root);
  if (same(cookie(request, GATE_COOKIE), gateToken(password))) return null;
  if (pathname.startsWith("/api/") || pathname.startsWith("/media/")) {
    return text("This site isn't public yet.", 401);
  }
  return page(safeNext(pathname === GATE_PATH ? "/" : `${pathname}${search}`), "", 401);
}
