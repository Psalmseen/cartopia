import { afterEach, describe, expect, it, vi } from "vitest";

async function headersFor(env: Record<string, string>) {
  vi.resetModules();
  for (const [name, value] of Object.entries(env)) vi.stubEnv(name, value);
  const { default: config } = await import("../next.config");
  const rules = await config.headers!();
  return Object.fromEntries(rules[0].headers.map((h) => [h.key, h.value]));
}

const directive = (csp: string, name: string) =>
  csp
    .split("; ")
    .find((d) => d.startsWith(`${name} `))
    ?.split(" ")
    .slice(1);

afterEach(() => vi.unstubAllEnvs());

describe("security headers", () => {
  it("limits the live site to itself and the API", async () => {
    const headers = await headersFor({
      NODE_ENV: "production",
      NEXT_PUBLIC_API_URL: "https://api.cartopia.ng/",
      NEXT_PUBLIC_SENTRY_DSN: "",
    });
    const csp = headers["Content-Security-Policy"];
    expect(directive(csp, "connect-src")).toEqual([
      "'self'",
      "https://api.cartopia.ng",
      "wss://api.cartopia.ng",
    ]);
    expect(directive(csp, "script-src")).toEqual(["'self'", "'unsafe-inline'"]);
    expect(directive(csp, "img-src")).toContain("https://api.cartopia.ng");
    expect(directive(csp, "frame-ancestors")).toEqual(["'none'"]);
    expect(directive(csp, "object-src")).toEqual(["'none'"]);
    expect(headers["X-Frame-Options"]).toBe("DENY");
    expect(headers["Permissions-Policy"]).toContain("geolocation=()");
  });

  it("allows error reports only to the configured service", async () => {
    const headers = await headersFor({
      NODE_ENV: "production",
      NEXT_PUBLIC_SENTRY_DSN: "https://key@o1.ingest.sentry.io/2",
    });
    expect(directive(headers["Content-Security-Policy"], "connect-src")).toContain(
      "https://o1.ingest.sentry.io",
    );
  });
});
