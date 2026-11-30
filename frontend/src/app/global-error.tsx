"use client";

import { ErrorView } from "@/components/layout/error-view";

import "./globals.css";

/** Replaces the whole page when the root layout itself fails. */
export default function GlobalError(props: { error: unknown; retry: () => void }) {
  return (
    <html lang="en-NG">
      <body className="flex min-h-dvh flex-col justify-center">
        <title>Something went wrong · Cartopia</title>
        <main>
          <ErrorView {...props} />
        </main>
      </body>
    </html>
  );
}
