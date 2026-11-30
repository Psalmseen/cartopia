import type { Instrumentation } from "next";

import { NO_PERSONAL_DATA } from "@/lib/error-privacy";

const sentryOn = () => process.env.NEXT_RUNTIME === "nodejs" && !!process.env.SENTRY_DSN;

export async function register() {
  if (!sentryOn()) return;
  const sentry = await import("@sentry/node");
  sentry.init({
    dsn: process.env.SENTRY_DSN,
    environment: process.env.ENVIRONMENT,
    release: process.env.RELEASE || undefined,
    dataCollection: { ...NO_PERSONAL_DATA, httpBodies: [] },
    maxBreadcrumbs: 0,
    beforeSend(event) {
      if (event.request) event.request = { url: event.request.url?.split("?")[0] };
      return event;
    },
  });
}

/** Server rendering errors: one JSON log line each (without query strings), and Sentry. */
export const onRequestError: Instrumentation.onRequestError = async (error, request, context) => {
  console.error(
    JSON.stringify({
      level: "error",
      message: error instanceof Error ? error.message : String(error),
      digest: (error as { digest?: string }).digest,
      method: request.method,
      path: request.path.split("?")[0],
      route: context.routePath,
    }),
  );
  if (!sentryOn()) return;
  const sentry = await import("@sentry/node");
  sentry.captureException(error, { tags: { route: context.routePath } });
};
