import type { Metadata } from "next";
import { Suspense } from "react";

import { RegisterCard } from "@/components/auth/register-card";
import { StoreCentered } from "@/components/storefront/store-page";

export const metadata: Metadata = { title: "Create account", robots: { index: false } };

export default function StoreRegisterPage() {
  return (
    <StoreCentered>
      <Suspense>
        <RegisterCard />
      </Suspense>
    </StoreCentered>
  );
}
