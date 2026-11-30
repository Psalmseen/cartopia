"use client";

import { useRouter, useSearchParams } from "next/navigation";

import { RegisterForm } from "@/components/auth/register-form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { safeNext } from "@/lib/validation";

export function RegisterCard() {
  const router = useRouter();
  const next = useSearchParams().get("next");
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h1" className="text-2xl">
          Create your account
        </CardTitle>
        <CardDescription>Shop from trusted sellers across Nigeria.</CardDescription>
      </CardHeader>
      <CardContent>
        <RegisterForm
          onRegistered={() => router.replace(safeNext(next))}
          loginHref={next ? `/login?next=${encodeURIComponent(next)}` : "/login"}
        />
      </CardContent>
    </Card>
  );
}
