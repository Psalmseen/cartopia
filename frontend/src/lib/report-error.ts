/** Browser error reporting. Nothing is loaded or sent unless a Sentry DSN is configured. */
import { NO_PERSONAL_DATA } from "@/lib/error-privacy";

const DSN = process.env.NEXT_PUBLIC_SENTRY_DSN;

let client: Promise<typeof import("@sentry/browser")> | null = null;

export function startErrorReporting() {
  if (!DSN || client || typeof window === "undefined") return;
  client = import("@sentry/browser").then((sentry) => {
    sentry.init({
      dsn: DSN,
      dataCollection: { ...NO_PERSONAL_DATA, httpBodies: [] },
      // Breadcrumbs record clicks, console lines and addresses, which can hold personal details.
      maxBreadcrumbs: 0,
      beforeSend(event) {
        if (event.request) {
          event.request = { url: event.request.url?.split(/[?#]/)[0] };
        }
        return event;
      },
    });
    return sentry;
  });
  client.catch(() => {});
}

/** For errors a React boundary caught, which never reach the browser's own error handler. */
export function reportError(error: unknown) {
  startErrorReporting();
  client?.then((sentry) => sentry.captureException(error)).catch(() => {});
}
