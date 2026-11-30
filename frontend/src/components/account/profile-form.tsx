"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { meKey, type Me } from "@/lib/auth";
import { applyServerErrors } from "@/lib/forms";
import { optionalNgPhone } from "@/lib/validation";

const schema = z.object({
  full_name: z.string().trim().min(2, "Enter your full name").max(120),
  phone: optionalNgPhone,
});
type Values = z.infer<typeof schema>;

export function ProfileForm({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: me.full_name, phone: me.phone ?? "" },
  });
  const save = useMutation({
    mutationFn: (v: Values) =>
      unwrap(api.PATCH("/api/v1/me", { body: { full_name: v.full_name, phone: v.phone || null } })),
    onSuccess: (updated) => {
      qc.setQueryData(meKey, updated);
      form.reset({ full_name: updated.full_name, phone: updated.phone ?? "" });
    },
  });
  const { errors, isDirty } = form.formState;

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={form.handleSubmit(async (v) => {
        setError(null);
        try {
          await save.mutateAsync(v);
        } catch (e) {
          setError(applyServerErrors(e, form.setError, ["full_name", "phone"]));
        }
      })}
    >
      <FormError message={error} />
      {save.isSuccess && !isDirty && <Alert tone="success">Your details were saved.</Alert>}
      <Field label="Email" hint="Contact support to change your email address.">
        <Input value={me.email} disabled readOnly />
      </Field>
      <Field label="Full name" error={errors.full_name?.message}>
        <Input autoComplete="name" {...form.register("full_name")} />
      </Field>
      <Field label="Phone number" optional error={errors.phone?.message}>
        <Input type="tel" inputMode="tel" autoComplete="tel" {...form.register("phone")} />
      </Field>
      <Button type="submit" loading={save.isPending} disabled={!isDirty} className="self-start">
        Save changes
      </Button>
    </form>
  );
}
