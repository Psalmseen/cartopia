import type { Metadata } from "next";
import { Suspense } from "react";

import { ResetPasswordForm } from "@/components/auth/reset-password-form";
import { StoreCentered } from "@/components/storefront/store-page";

export const metadata: Metadata = { title: "Reset password", robots: { index: false } };

export default function StoreResetPasswordPage() {
  return (
    <StoreCentered>
      <Suspense>
        <ResetPasswordForm />
      </Suspense>
    </StoreCentered>
  );
}
