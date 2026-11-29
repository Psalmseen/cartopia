/** Public runtime config. `NEXT_PUBLIC_*` values are inlined at build time. */
export const env = {
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
} as const;
