"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { NIGERIAN_STATES } from "@/constants/nigeria";
import { applyServerErrors } from "@/lib/forms";
import { useSaveAddress, type Address } from "@/lib/orders";
import { ngPhone } from "@/lib/validation";

const schema = z.object({
  full_name: z.string().trim().min(2, "Who should receive it?").max(120),
  phone: ngPhone,
  state: z.string().min(1, "Choose a state"),
  city: z.string().trim().min(2, "Enter the city or area").max(60),
  street: z.string().trim().min(5, "Enter the street address").max(255),
  note: z.string().max(255),
  is_default: z.boolean(),
});
type Values = z.infer<typeof schema>;

export function AddressForm({
  address,
  defaults,
  onSaved,
  onCancel,
}: {
  address?: Address;
  defaults?: { full_name?: string; phone?: string | null };
  onSaved: (a: Address) => void;
  onCancel?: () => void;
}) {
  const save = useSaveAddress();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      full_name: address?.full_name ?? defaults?.full_name ?? "",
      phone: address?.phone ?? defaults?.phone ?? "",
      state: address?.state ?? "",
      city: address?.city ?? "",
      street: address?.street ?? "",
      note: address?.note ?? "",
      is_default: address?.is_default ?? false,
    },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      onSaved(await save.mutateAsync({ id: address?.id, body: { ...v, note: v.note || null } }));
    } catch (e) {
      setError(
        applyServerErrors(e, form.setError, ["full_name", "phone", "state", "city", "street"]),
      );
    }
  });

  return (
    <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
      <div className="sm:col-span-2">
        <FormError message={error} />
      </div>
      <Field label="Recipient name" error={errors.full_name?.message}>
        <Input autoComplete="name" {...form.register("full_name")} />
      </Field>
      <Field label="Phone number" error={errors.phone?.message}>
        <Input type="tel" inputMode="tel" autoComplete="tel" {...form.register("phone")} />
      </Field>
      <Field label="State" error={errors.state?.message}>
        <Select {...form.register("state")}>
          <option value="">Select state</option>
          {NIGERIAN_STATES.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </Select>
      </Field>
      <Field label="City / area" error={errors.city?.message}>
        <Input {...form.register("city")} />
      </Field>
      <Field label="Street address" error={errors.street?.message} className="sm:col-span-2">
        <Input autoComplete="street-address" {...form.register("street")} />
      </Field>
      <Field label="Delivery note" optional className="sm:col-span-2">
        <Input placeholder="e.g. call when at the gate" {...form.register("note")} />
      </Field>
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input
          type="checkbox"
          className="size-4 accent-[var(--primary)]"
          {...form.register("is_default")}
        />
        Use as my default address
      </label>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" loading={save.isPending}>
          Save address
        </Button>
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}
