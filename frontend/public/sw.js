/* Cartopia service worker.
 * - Offline fallback page for navigations
 * - Web Push: show notifications (grouped per chat), badge the app icon, open on tap
 * Full runtime caching (Serwist) arrives with the offline catalogue/inbox work.
 */
const CACHE = "cartopia-shell-v4";
// Photos shared into the app, waiting for the quick add page (src/lib/share-inbox.ts).
const SHARE_CACHE = "cartopia-shared-v1";
const SHARE_PATH = "/seller/quick-add/share";
const OFFLINE_URL = "/offline";
const PRECACHE = [OFFLINE_URL, "/icons/icon-192.png", "/icons/badge-96.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PRECACHE)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k !== CACHE && k !== SHARE_CACHE).map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

/** Keeps what another app shared on this device, then opens quick add. */
async function receiveShare(request) {
  const from = request.referrer;
  // Android's share sheet sends no referrer; a form on someone else's site would.
  if (from && new URL(from).origin !== self.location.origin) {
    return Response.redirect("/seller/quick-add", 303);
  }
  const form = await request.formData();
  await caches.delete(SHARE_CACHE);
  const cache = await caches.open(SHARE_CACHE);
  const photos = form.getAll("photos").filter((f) => f.type?.startsWith("image/"));
  await Promise.all(
    photos.slice(0, 30).map((file, i) =>
      cache.put(
        `/__shared/${String(i).padStart(2, "0")}`,
        new Response(file, {
          headers: { "content-type": file.type, "x-file-name": encodeURIComponent(file.name) },
        }),
      ),
    ),
  );
  const text = ["title", "text"]
    .map((k) => form.get(k))
    .filter(Boolean)
    .join("\n");
  if (text) await cache.put("/__shared/text", new Response(text.slice(0, 4000)));
  return Response.redirect("/seller/quick-add?shared=1", 303);
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method === "POST" && url.pathname === SHARE_PATH) {
    event.respondWith(
      receiveShare(event.request).catch(() =>
        Response.redirect("/seller/quick-add?shared=missed", 303),
      ),
    );
    return;
  }
  if (event.request.mode !== "navigate") return;
  event.respondWith(
    fetch(event.request).catch(async () => {
      const cache = await caches.open(CACHE);
      return (await cache.match(OFFLINE_URL)) ?? Response.error();
    }),
  );
});

/** Only ever open pages on this site, whatever a payload says. */
function sameOrigin(path) {
  const url = new URL(path ?? "/", self.location.origin);
  return url.origin === self.location.origin ? url : new URL("/", self.location.origin);
}

// Payload (from the worker): { title, body, url, tag, badge_count }
self.addEventListener("push", (event) => {
  if (!event.data) return;
  const data = event.data.json();
  const url = sameOrigin(data.url);
  event.waitUntil(
    (async () => {
      if (typeof data.badge_count === "number" && self.navigator.setAppBadge) {
        await self.navigator.setAppBadge(data.badge_count).catch(() => {});
      }
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      // Already looking at it: no banner needed.
      if (windows.some((w) => w.focused && new URL(w.url).pathname === url.pathname)) return;
      await self.registration.showNotification(data.title ?? "Cartopia", {
        body: data.body,
        icon: "/icons/icon-192.png",
        badge: "/icons/badge-96.png",
        tag: data.tag, // "chat:<id>": one banner per conversation
        renotify: Boolean(data.tag),
        data: { url: url.href },
      });
    })(),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = sameOrigin(event.notification.data?.url);
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const open = windows.find((w) => new URL(w.url).pathname === url.pathname) ?? windows[0];
      if (!open) return self.clients.openWindow(url.href);
      await open.focus();
      if (new URL(open.url).pathname !== url.pathname) {
        await open.navigate(url.href).catch(() => self.clients.openWindow(url.href));
      }
    })(),
  );
});
