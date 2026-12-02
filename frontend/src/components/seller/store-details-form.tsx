"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "@/lib/zod";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { NIGERIAN_STATES } from "@/constants/nigeria";
import { applyServerErrors } from "@/lib/forms";
import { checkSlug, slugify, useSaveSellerProfile, type SellerProfile } from "@/lib/seller";
import { cn } from "@/lib/utils";
import { ngPhone } from "@/lib/validation";

const schema = z
  .object({
    store_name: z.string().trim().min(2, "Enter your store name").max(80),
    slug: z
      .string()
      .regex(
        /^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$/,
        "Use 3-40 lowercase letters, numbers or hyphens",
      ),
    description: z.string().max(1000).optional(),
    phone: ngPhone,
    business_type: z.enum(["individual", "registered_business"]),
    cac_number: z.string().trim().max(20).optional(),
    state: z.string().min(1, "Choose a state"),
    city: z.string().trim().min(2, "Enter your city or area").max(60),
    address: z.string().trim().min(5, "Enter your pickup or business address").max(255),
  })
  .refine((v) => v.business_type === "individual" || !!v.cac_number, {
    path: ["cac_number"],
    message: "Enter your CAC registration number",
  });
type Values = z.infer<typeof schema>;
const FIELDS = [
  "store_name", "slug", "description", "phone", "business_type", "cac_number", "state", "city", "address",
] as const; // prettier-ignore

type SlugState = "idle" | "checking" | "available" | "taken";

export function StoreDetailsForm({
  profile,
  defaultPhone,
  inviteCode,
  onSaved,
}: {
  profile: SellerProfile | null;
  defaultPhone?: string | null;
  inviteCode?: string | null;
  onSaved: () => void;
}) {
  const save = useSaveSellerProfile(!!profile);
  const [formError, setFormError] = useState<string | null>(null);
  const [slugTouched, setSlugTouched] = useState(!!profile);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      store_name: profile?.store_name ?? "",
      slug: profile?.slug ?? "",
      description: profile?.description ?? "",
      phone: profile?.phone ?? defaultPhone ?? "",
      business_type: profile?.business_type ?? "individual",
      cac_number: profile?.cac_number ?? "",
      state: profile?.state ?? "",
      city: profile?.city ?? "",
      address: profile?.address ?? "",
    },
  });
  const { errors } = form.formState;
  const [storeName, slug, businessType] = useWatch({
    control: form.control,
    name: ["store_name", "slug", "business_type"],
  });

  // Suggest a store link from the name until the seller edits it themselves.
  useEffect(() => {
    if (!slugTouched) form.setValue("slug", slugify(storeName ?? ""));
  }, [storeName, slugTouched, form]);

  // Debounced availability check. Status is derived, so the effect only sets state async.
  const [checked, setChecked] = useState<{ slug: string; available: boolean } | null>(null);
  const needsCheck = !!slug && slug.length >= 3 && slug !== profile?.slug;
  useEffect(() => {
    if (!needsCheck) return;
    let cancelled = false;
    const t = setTimeout(async () => {
      if (await checkSlug(slug)) {
        if (!cancelled) setChecked({ slug, available: true });
        return;
      }
      // Auto-suggested link is taken: quietly offer the next free one (name-2, name-3, ...).
      if (!slugTouched) {
        const base = slug.replace(/-\d+$/, "").slice(0, 36);
        for (let n = 2; n <= 9 && !cancelled; n++) {
          const candidate = `${base}-${n}`;
          if (await checkSlug(candidate)) {
            if (cancelled) return;
            setChecked({ slug: candidate, available: true });
            form.setValue("slug", candidate);
            return;
          }
        }
      }
      if (!cancelled) setChecked({ slug, available: false });
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [slug, needsCheck, slugTouched, form]);
  const slugState: SlugState = !needsCheck
    ? "idle"
    : checked?.slug !== slug
      ? "checking"
      : checked.available
        ? "available"
        : "taken";

  const onSubmit = form.handleSubmit(async (values) => {
    if (slugState === "taken") {
      form.setError("slug", { message: "That store link is taken" });
      return;
    }
    setFormError(null);
    try {
      await save.mutateAsync({
        ...values,
        invite_code: inviteCode || null,
        description: values.description || null,
        cac_number:
          values.business_type === "registered_business" ? values.cac_number || null : null,
      });
      onSaved();
    } catch (e) {
      setFormError(applyServerErrors(e, form.setError, FIELDS));
    }
  });

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-5" noValidate>
      <FormError message={formError} />
      <Field label="Store name" error={errors.store_name?.message}>
        <Input placeholder="e.g. Mama Nkechi Fabrics" {...form.register("store_name")} />
      </Field>
      <Field
        label="Store link"
        error={errors.slug?.message}
        hint={
          slugState === "available" ? (
            <span className="text-success inline-flex items-center gap-1">
              <CheckCircle2 className="size-3.5" aria-hidden /> Available
            </span>
          ) : slugState === "taken" ? (
            <span className="text-danger inline-flex items-center gap-1">
              <XCircle className="size-3.5" aria-hidden /> Already taken, try another
            </span>
          ) : (
            "Your own store website. You can connect a custom domain later."
          )
        }
      >
        <div className="border-input bg-surface focus-within:border-ring focus-within:ring-ring/30 flex items-stretch overflow-hidden rounded-md border focus-within:ring-2">
          <input
            aria-label="Store link"
            className="h-11 min-w-0 flex-1 bg-transparent px-3 text-right text-base outline-none md:text-sm"
            {...form.register("slug", { onChange: () => setSlugTouched(true) })}
          />
          <span className="bg-surface-muted text-muted flex items-center px-3 text-sm">
            .cartopia.ng
          </span>
        </div>
      </Field>
      <Field label="About your store" optional error={errors.description?.message}>
        <Textarea
          placeholder="What do you sell? What makes your store special?"
          {...form.register("description")}
        />
      </Field>

      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1.5 text-sm font-medium">Business type</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {(
            [
              ["individual", "Individual", "You sell in your own name"],
              ["registered_business", "Registered business", "Registered with the CAC"],
            ] as const
          ).map(([value, title, sub]) => (
            <label
              key={value}
              className={cn(
                "flex cursor-pointer gap-3 rounded-md border p-3 transition-colors",
                businessType === value
                  ? "border-primary bg-primary-soft"
                  : "border-border bg-surface",
              )}
            >
              <input
                type="radio"
                value={value}
                className="mt-1 accent-[var(--primary)]"
                {...form.register("business_type")}
              />
              <span>
                <span className="block text-sm font-medium">{title}</span>
                <span className="text-muted block text-xs">{sub}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {businessType === "registered_business" && (
        <Field
          label="CAC registration number"
          error={errors.cac_number?.message}
          hint="e.g. RC1234567 or BN1234567"
        >
          <Input {...form.register("cac_number")} />
        </Field>
      )}

      <Field
        label="Business phone"
        error={errors.phone?.message}
        hint="Buyers won't see this. We use it to reach you."
      >
        <Input type="tel" inputMode="tel" autoComplete="tel" {...form.register("phone")} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="State" error={errors.state?.message}>
          <Select {...form.register("state")}>
            <option value="">Select state</option>
            {NIGERIAN_STATES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </Select>
        </Field>
        <Field label="City / area" error={errors.city?.message}>
          <Input placeholder="e.g. Ikeja" {...form.register("city")} />
        </Field>
      </div>
      <Field label="Business address" error={errors.address?.message}>
        <Input autoComplete="street-address" {...form.register("address")} />
      </Field>
      <Button type="submit" size="lg" loading={save.isPending} className="self-end">
        Save and continue
      </Button>
    </form>
  );
}
