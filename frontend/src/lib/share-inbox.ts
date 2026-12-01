/** Photos shared into the app from another one (Android). The service worker puts them here
 *  (see public/sw.js); quick add takes them out. They never leave the device on the way. */
const SHARE_CACHE = "cartopia-shared-v1";

export async function takeShared(): Promise<{ photos: File[]; text: string }> {
  const empty = { photos: [] as File[], text: "" };
  if (typeof caches === "undefined") return empty;
  const cache = await caches.open(SHARE_CACHE);
  const found = empty;
  for (const request of await cache.keys()) {
    const response = await cache.match(request);
    if (!response) continue;
    if (new URL(request.url).pathname === "/__shared/text") {
      found.text = await response.text();
    } else {
      const blob = await response.blob();
      const name = decodeURIComponent(response.headers.get("x-file-name") ?? "photo.jpg");
      found.photos.push(new File([blob], name, { type: blob.type }));
    }
  }
  await caches.delete(SHARE_CACHE);
  return found;
}
