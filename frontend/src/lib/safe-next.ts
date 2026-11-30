const HERE = "http://same.site";

/** Only allow same-site relative redirects. Browsers read a backslash as a slash and drop tabs
 *  and line breaks, so `/\evil.com` would otherwise leave the site. */
export function safeNext(next: string | null | undefined, fallback = "/") {
  if (!next || !next.startsWith("/") || /[\\\u0000-\u001f\u007f]/.test(next)) return fallback;
  return new URL(next, HERE).origin === HERE ? next : fallback;
}
