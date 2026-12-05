import type { ReactNode } from "react";

/** A page of the marketplace shown inside a store's own frame: sign-in, sign-up, cart. */
export function StoreCentered({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-md px-4 py-10">{children}</div>;
}

export function StoreWide({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-4xl px-4 py-6">{children}</div>;
}
