import type { Metadata } from "next";

export const metadata: Metadata = { title: "You're offline" };

export default function OfflinePage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-3 px-6 text-center">
      <h1 className="text-2xl font-semibold">You&apos;re offline</h1>
      <p className="text-muted">
        Check your internet connection. Cartopia will reload when you&apos;re back online.
      </p>
      {/* Inline, because the app's own files aren't available without a connection. */}
      <script
        dangerouslySetInnerHTML={{ __html: "addEventListener('online',()=>location.reload())" }}
      />
    </main>
  );
}
