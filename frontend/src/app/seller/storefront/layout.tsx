import type { ReactNode } from "react";
import { Suspense } from "react";

import { StorefrontNav } from "@/components/seller/storefront/storefront-nav";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      <Suspense>
        <StorefrontNav />
      </Suspense>
      {children}
    </div>
  );
}
