/** Server only: how this web server identifies itself to an API that has a public address
 *  (docs/RENDER_STAGING.md). Without GATEWAY_SECRET, nothing is added. */
export const GATEWAY_HEADER = "x-gateway-secret";
export const CLIENT_IP_HEADER = "x-client-ip";

export function withGatewaySecret(init?: HeadersInit): Headers {
  const headers = new Headers(init);
  const secret = process.env.GATEWAY_SECRET;
  if (secret) headers.set(GATEWAY_HEADER, secret);
  return headers;
}

/** The headers to forward a browser's request with. Only we set the gateway headers and the
 *  storefront host; whatever the browser sent under those names is dropped. */
export function forwardedHeaders(incoming: Headers, domain?: string): Headers {
  const headers = new Headers(incoming);
  headers.delete(GATEWAY_HEADER);
  headers.delete(CLIENT_IP_HEADER);
  headers.delete("x-storefront-host");
  if (domain) headers.set("x-storefront-host", domain);
  if (process.env.GATEWAY_SECRET) {
    const visitor = incoming.get("x-forwarded-for")?.split(",")[0].trim();
    if (visitor) headers.set(CLIENT_IP_HEADER, visitor);
  }
  return withGatewaySecret(headers);
}
