import type { Metadata } from "next";
import { Suspense } from "react";

import { LoginForm } from "@/components/auth/login-form";
import { StoreCentered } from "@/components/storefront/store-page";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

export default function StoreLoginPage() {
  return (
    <StoreCentered>
      <Suspense>
        <LoginForm />
      </Suspense>
    </StoreCentered>
  );
}
