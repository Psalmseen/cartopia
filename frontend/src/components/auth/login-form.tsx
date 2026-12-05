"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { PasswordInput } from "@/components/ui/password-input";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { hasRole, useLogin } from "@/lib/auth";
import { useHostStore } from "@/lib/host-store";
import { applyServerErrors } from "@/lib/forms";
import { setPersona } from "@/lib/persona";
import { safeNext } from "@/lib/validation";

const schema = z.object({
  email: z.email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
  code: z.string().optional(),
});
type Values = z.infer<typeof schema>;

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const login = useLogin();
  const hostStore = useHostStore(); // signing in on a store's own address
  const [formError, setFormError] = useState<string | null>(null);
  const [needsCode, setNeedsCode] = useState(false);
  const form = useForm<Values>({ resolver: zodResolver(schema) });
  const { errors } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      const me = await login.mutateAsync(values);
      const next = params.get("next");
      const seller = !hostStore && hasRole(me, "seller"); // the seller area lives on the marketplace
      if (!next && seller) setPersona("seller");
      router.replace(safeNext(next, seller ? "/seller" : "/"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 428) {
        setNeedsCode(true);
        return;
      }
      setFormError(applyServerErrors(e, form.setError, ["email", "password"]));
    }
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h1" className="text-2xl">
          Welcome back
        </CardTitle>
        <CardDescription>Sign in to shop, chat with sellers and track orders.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          // If it's sent before the page's script is ready, the details must not go in the URL.
          method="post"
          onSubmit={onSubmit}
          className="flex flex-col gap-4"
          noValidate
        >
          {params.get("reset") && !formError && (
            <Alert tone="success">Password updated. Sign in with your new password.</Alert>
          )}
          <FormError message={formError} />
          <Field label="Email" error={errors.email?.message}>
            <Input
              type="email"
              autoComplete="email"
              inputMode="email"
              {...form.register("email")}
            />
          </Field>
          <Field
            label="Password"
            error={errors.password?.message}
            hint={
              <Link href="/forgot-password" className="text-primary hover:underline">
                Forgot password?
              </Link>
            }
          >
            <PasswordInput autoComplete="current-password" {...form.register("password")} />
          </Field>
          {needsCode && (
            <Field label="Two-factor code" hint="From your authenticator app, or a recovery code">
              <Input
                autoFocus
                autoComplete="one-time-code"
                inputMode="text"
                {...form.register("code")}
              />
            </Field>
          )}
          <Button type="submit" size="lg" block loading={login.isPending}>
            Sign in
          </Button>
          <p className="text-muted text-center text-sm">
            New to Cartopia?{" "}
            <Link
              href={`/register${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}
              className="text-primary font-medium hover:underline"
            >
              Create an account
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
