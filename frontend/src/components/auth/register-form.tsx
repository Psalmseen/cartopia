"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { PasswordInput } from "@/components/ui/password-input";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useRegister, type Me } from "@/lib/auth";
import { applyServerErrors } from "@/lib/forms";
import { optionalNgPhone, password } from "@/lib/validation";

const schema = z.object({
  full_name: z.string().trim().min(2, "Enter your full name").max(120),
  email: z.email("Enter a valid email address"),
  phone: optionalNgPhone,
  password,
});
type Values = z.infer<typeof schema>;

/** Used by /register and as step 1 of the seller wizard. */
export function RegisterForm({
  onRegistered,
  submitLabel = "Create account",
  loginHref = "/login",
}: {
  onRegistered: (me: Me) => void;
  submitLabel?: string;
  loginHref?: string;
}) {
  const register = useRegister();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", phone: "", password: "" },
  });
  const { errors } = form.formState;

  const onSubmit = form.handleSubmit(async ({ phone, ...values }) => {
    setFormError(null);
    try {
      onRegistered(await register.mutateAsync({ ...values, phone: phone || null }));
    } catch (e) {
      setFormError(
        applyServerErrors(e, form.setError, ["full_name", "email", "phone", "password"]),
      );
    }
  });

  return (
    <form
      // If it's sent before the page's script is ready, the details must not go in the URL.
      method="post"
      onSubmit={onSubmit}
      className="flex flex-col gap-4"
      noValidate
    >
      <FormError message={formError} />
      <Field label="Full name" error={errors.full_name?.message}>
        <Input autoComplete="name" {...form.register("full_name")} />
      </Field>
      <Field label="Email" error={errors.email?.message}>
        <Input type="email" autoComplete="email" inputMode="email" {...form.register("email")} />
      </Field>
      <Field label="Phone number" optional error={errors.phone?.message} hint="e.g. 0803 123 4567">
        <Input type="tel" autoComplete="tel" inputMode="tel" {...form.register("phone")} />
      </Field>
      <Field
        label="Password"
        error={errors.password?.message}
        hint="At least 8 characters, with a letter and a number"
      >
        <PasswordInput autoComplete="new-password" {...form.register("password")} />
      </Field>
      <Button type="submit" size="lg" block loading={register.isPending}>
        {submitLabel}
      </Button>
      <p className="text-muted text-center text-sm">
        Already have an account?{" "}
        <Link href={loginHref} className="text-primary font-medium hover:underline">
          Sign in
        </Link>
      </p>
    </form>
  );
}
