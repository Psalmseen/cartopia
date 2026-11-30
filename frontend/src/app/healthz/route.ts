/** "Is the web server up?" for the container health check. Doesn't call the API. */
export function GET() {
  return new Response("ok", {
    headers: { "content-type": "text/plain", "cache-control": "no-store" },
  });
}
