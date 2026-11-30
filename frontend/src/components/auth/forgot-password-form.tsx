"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { MailCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";

const schema = z.object({ email: z.email("Enter a valid email address") });

export function ForgotPasswordForm() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  const onSubmit = form.handleSubmit(async ({ email }) => {
    setError(null);
    try {
      await unwrap(api.POST("/api/v1/auth/forgot-password", { body: { email } }));
      setSentTo(email);
    } catch (e) {
      setError(messageOf(e));
    }
  });

  if (sentTo) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center gap-3 text-center">
          <MailCheck className="text-primary size-10" aria-hidden />
          <h1 className="text-xl font-semibold">Check your email</h1>
          <p className="text-muted text-sm">
            If <strong className="text-foreground">{sentTo}</strong> has a Cartopia account,
            we&apos;ve sent a link to reset your password. It expires in 30 minutes.
          </p>
          <Link href="/login" className="text-primary text-sm font-medium hover:underline">
            Back to sign in
          </Link>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h1" className="text-2xl">
          Forgot your password?
        </CardTitle>
        <CardDescription>Enter your email and we&apos;ll send you a reset link.</CardDescription>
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
          <Field label="Email" error={form.formState.errors.email?.message}>
            <Input type="email" autoComplete="email" {...form.register("email")} />
          </Field>
          <Button type="submit" size="lg" block loading={form.formState.isSubmitting}>
            Send reset link
          </Button>
          <Link
            href="/login"
            className="text-primary text-center text-sm font-medium hover:underline"
          >
            Back to sign in
          </Link>
        </form>
      </CardContent>
    </Card>
  );
}
