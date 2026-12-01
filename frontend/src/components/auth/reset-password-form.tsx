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
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { password } from "@/lib/validation";

const schema = z
  .object({ password, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords don't match" });

export function ResetPasswordForm() {
  const token = useSearchParams().get("token");
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const { errors } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      await unwrap(
        api.POST("/api/v1/auth/reset-password", {
          body: { token: token!, password: values.password },
        }),
      );
      router.replace("/login?reset=1");
    } catch (e) {
      setError(messageOf(e));
    }
  });

  if (!token) {
    return (
      <Alert tone="danger" title="This reset link is incomplete">
        <Link href="/forgot-password" className="underline">
          Request a new link
        </Link>
      </Alert>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h1" className="text-2xl">
          Choose a new password
        </CardTitle>
        <CardDescription>You&apos;ll be signed out of other devices.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          // If it's sent before the page's script is ready, the details must not go in the URL.
          method="post"
          onSubmit={onSubmit}
          className="flex flex-col gap-4"
          noValidate
        >
          <FormError message={error} />
          <Field
            label="New password"
            error={errors.password?.message}
            hint="At least 8 characters, with a letter and a number"
          >
            <PasswordInput autoComplete="new-password" {...form.register("password")} />
          </Field>
          <Field label="Confirm password" error={errors.confirm?.message}>
            <PasswordInput autoComplete="new-password" {...form.register("confirm")} />
          </Field>
          <Button type="submit" size="lg" block loading={form.formState.isSubmitting}>
            Update password
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
