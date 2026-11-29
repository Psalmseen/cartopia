/* Cartopia service worker (Phase 0 shell).
 * - Offline fallback page for navigations
 * - Web Push display + click-through (wired to the backend in Phase 4)
 * Full runtime caching (Serwist) arrives with the offline catalogue/inbox work.
 */
const CACHE = "cartopia-shell-v1";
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
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(
    fetch(event.request).catch(async () => {
      const cache = await caches.open(CACHE);
      return (await cache.match(OFFLINE_URL)) ?? Response.error();
    }),
  );
});

// Payload shape (sent by the backend worker): { title, body, url?, tag?, icon? }
self.addEventListener("push", (event) => {
  if (!event.data) return;
  const data = event.data.json();
  event.waitUntil(
    self.registration.showNotification(data.title ?? "Cartopia", {
      body: data.body,
      icon: data.icon ?? "/icons/icon-192.png",
      badge: "/icons/badge-96.png",
      tag: data.tag, // e.g. "chat:<conversationId>" so chat pushes group per thread
      renotify: Boolean(data.tag),
      data: { url: data.url ?? "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url ?? "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      const existing = wins.find((w) => w.url === url);
      if (existing) return existing.focus();
      return self.clients.openWindow(url);
    }),
  );
});
