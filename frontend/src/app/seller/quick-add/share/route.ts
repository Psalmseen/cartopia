/** Where Android posts photos shared to the app. The service worker normally answers this on the
 *  device; if it isn't running yet, the photos can't be kept, so say so on the next page. */
export function POST() {
  return new Response(null, {
    status: 303,
    headers: { location: "/seller/quick-add?shared=missed" },
  });
}
