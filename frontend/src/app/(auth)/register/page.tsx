import type { Metadata } from "next";
import { Suspense } from "react";

import { RegisterCard } from "@/components/auth/register-card";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <Suspense>
      <RegisterCard />
    </Suspense>
  );
}
