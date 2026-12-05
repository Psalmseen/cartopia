import type { Metadata } from "next";

import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { StoreCentered } from "@/components/storefront/store-page";

export const metadata: Metadata = { title: "Forgot password", robots: { index: false } };

export default function StoreForgotPasswordPage() {
  return (
    <StoreCentered>
      <ForgotPasswordForm />
    </StoreCentered>
  );
}
