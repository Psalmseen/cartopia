"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Archive, ArrowLeft, Eye, EyeOff, PackageCheck, Share2, Store, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Controller, FormProvider, useForm, useWatch } from "react-hook-form";

import { FormError } from "@/components/auth/form-error";
import { CategorySelect } from "@/components/seller/products/category-select";
import { ChipsInput } from "@/components/seller/products/chips-input";
import { ImageManager } from "@/components/seller/products/image-manager";
import { ShareDialog } from "@/components/seller/products/share-dialog";
import { StatusBadge } from "@/components/seller/products/product-badges";
import { LeadTimeField, VariantsEditor } from "@/components/seller/products/variants-editor";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { useDeleteProduct, useProductStatus, useSaveProduct, type Product } from "@/lib/catalog";
import { applyServerErrors } from "@/lib/forms";
import { productSchema, toFormValues, toPayload, type ProductFormValues } from "@/lib/product-form";
import { cn } from "@/lib/utils";

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">{children}</CardContent>
    </Card>
  );
}

function ToggleCard({
  checked,
  onChange,
  title,
  body,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  title: string;
  body: string;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer gap-3 rounded-md border p-3",
        checked ? "border-primary bg-primary-soft" : "border-border",
      )}
    >
      <input
        type="checkbox"
        className="mt-1 size-4 accent-[var(--primary)]"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="block text-sm font-medium">{title}</span>
        <span className="text-muted block text-xs">{body}</span>
      </span>
    </label>
  );
}

export function ProductEditor({ product }: { product?: Product }) {
  const router = useRouter();
  const save = useSaveProduct(product?.id);
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const form = useForm<ProductFormValues>({
    resolver: zodResolver(productSchema),
    defaultValues: toFormValues(product),
  });
  const { register, control, formState, handleSubmit, reset } = form;
  const { errors, isDirty } = formState;
  const fulfilment = useWatch({ control, name: "fulfilment_type" });

  // Warn before leaving with unsaved edits.
  useEffect(() => {
    if (!isDirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isDirty]);

  const onSubmit = handleSubmit(
    async (values) => {
      setFormError(null);
      setSaved(false);
      try {
        const result = await save.mutateAsync(toPayload(values));
        if (!product) {
          router.replace(`/seller/products/${result.id}?created=1`);
          return;
        }
        reset(toFormValues(result));
        setSaved(true);
      } catch (e) {
        setFormError(
          applyServerErrors(e, form.setError, [
            "title",
            "category_id",
            "description",
            "brand",
            "lead_time_days",
          ]),
        );
      }
    },
    () => setFormError("Please fix the highlighted fields."),
  );

  return (
    <FormProvider {...form}>
      <form onSubmit={onSubmit} noValidate className="mx-auto flex max-w-3xl flex-col gap-5 pb-24">
        <Link
          href="/seller/products"
          className="text-muted hover:text-foreground inline-flex items-center gap-1 text-sm"
        >
          <ArrowLeft className="size-4" aria-hidden /> Products
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">
            {product ? "Edit product" : "Add product"}
          </h1>
          {product && <StatusBadge status={product.status} />}
        </div>

        {product && <StatusPanel product={product} dirty={isDirty} />}
        <FormError message={formError} />
        {saved && !isDirty && <Alert tone="success">Changes saved.</Alert>}

        <Section title="Basics">
          <Field
            label="Title"
            error={errors.title?.message}
            hint="Say what it is, e.g. “Ankara wrap dress, 100% cotton”"
          >
            <Input {...register("title")} />
          </Field>
          <Field label="Category" error={errors.category_id?.message}>
            <Controller
              control={control}
              name="category_id"
              render={({ field }) => (
                <CategorySelect
                  value={field.value}
                  onChange={field.onChange}
                  invalid={!!errors.category_id}
                />
              )}
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Brand" optional error={errors.brand?.message}>
              <Input {...register("brand")} />
            </Field>
            <Field label="Condition">
              <Select {...register("condition")}>
                <option value="new">Brand new</option>
                <option value="used">Used (Tokunbo)</option>
                <option value="refurbished">Refurbished</option>
              </Select>
            </Field>
          </div>
          <Field
            label="Description"
            error={errors.description?.message}
            hint="Materials, sizes, what's included, care instructions. At least 20 characters to go live."
          >
            <Textarea rows={6} {...register("description")} />
          </Field>
          <Field label="Search tags" optional hint="Up to 10 words buyers might search for">
            <Controller
              control={control}
              name="tags"
              render={({ field }) => (
                <ChipsInput
                  label="Tags"
                  placeholder="e.g. owambe, aso-ebi"
                  values={field.value}
                  onChange={field.onChange}
                  max={10}
                />
              )}
            />
          </Field>
        </Section>

        <Section title="Photos">
          {product ? (
            <ImageManager product={product} />
          ) : (
            <p className="text-muted text-sm">
              Save the product as a draft first, then add photos.
            </p>
          )}
        </Section>

        <Section title="How you sell it">
          <Controller
            control={control}
            name="fulfilment_type"
            render={({ field }) => (
              <div className="grid gap-2 sm:grid-cols-2">
                <ToggleCard
                  checked={field.value === "in_stock"}
                  onChange={() => field.onChange("in_stock")}
                  title="I have it in stock"
                  body="Buyers can add it to their cart and pay straight away."
                />
                <ToggleCard
                  checked={field.value === "on_request"}
                  onChange={() => field.onChange("on_request")}
                  title="Pre-order (confirm availability)"
                  body="I get it from my vendor when a buyer asks. Buyers request it, I confirm price and availability."
                />
              </div>
            )}
          />
          {fulfilment === "on_request" && <LeadTimeField />}
          <div className="grid gap-2 sm:grid-cols-2">
            <Controller
              control={control}
              name="is_negotiable"
              render={({ field }) => (
                <ToggleCard
                  checked={field.value}
                  onChange={field.onChange}
                  title="Price is negotiable"
                  body="Buyers can make offers in the chat. You accept, counter or decline."
                />
              )}
            />
            <Controller
              control={control}
              name="allow_instalments"
              render={({ field }) => (
                <ToggleCard
                  checked={field.value}
                  onChange={field.onChange}
                  title="Allow instalment requests"
                  body="Buyers can ask to pay in 2 parts (60%+ first). You approve each request."
                />
              )}
            />
            <Controller
              control={control}
              name="is_returnable"
              render={({ field }) => (
                <ToggleCard
                  checked={field.value}
                  onChange={field.onChange}
                  title="Accept returns"
                  body="Buyers may send it back within the return window if they're not satisfied. Turn off for items that can't be resold, like underwear or opened cosmetics."
                />
              )}
            />
          </div>
        </Section>

        <Section
          title="Price, variants & stock"
          description="Prices are in naira. Add options if the product comes in different sizes, colours, etc."
        >
          <VariantsEditor />
        </Section>

        <div className="border-border bg-surface/95 shadow-card sticky bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-20 flex items-center justify-end gap-3 rounded-lg border p-3 backdrop-blur md:bottom-4">
          {isDirty && <span className="text-muted mr-auto text-sm">Unsaved changes</span>}
          <Button type="submit" loading={save.isPending} disabled={!!product && !isDirty}>
            {product ? "Save changes" : "Save draft"}
          </Button>
        </div>
      </form>
    </FormProvider>
  );
}

function StatusPanel({ product, dirty }: { product: Product; dirty: boolean }) {
  const action = useProductStatus(product.id);
  const del = useDeleteProduct();
  const router = useRouter();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [sharing, setSharing] = useState(false);
  const blockers = product.publish_blockers;
  const unverified = blockers.some((b) => b.includes("verified"));

  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        {action.error && <Alert tone="danger">{messageOf(action.error)}</Alert>}
        {product.status === "active" ? (
          <div className="flex flex-wrap items-center gap-3">
            <PackageCheck className="text-success size-5" aria-hidden />
            <p className="flex-1 text-sm">
              <strong>Live.</strong> Buyers can find this product.
            </p>
            <Button size="sm" onClick={() => setSharing(true)}>
              <Share2 aria-hidden /> Share
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={action.isPending}
              onClick={() => action.mutate("unpublish")}
            >
              <EyeOff aria-hidden /> Unpublish
            </Button>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {blockers.length > 0 ? (
              <Alert tone={unverified ? "info" : "warning"} title="Before this can go live">
                <ul className="list-disc pl-4">
                  {blockers.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              </Alert>
            ) : (
              <p className="flex items-center gap-2 text-sm">
                <Store className="text-primary size-4" aria-hidden />
                Ready to publish{dirty ? " (save your changes first)" : ""}.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={blockers.length > 0 || dirty}
                loading={action.isPending}
                onClick={() => action.mutate("publish", { onSuccess: () => setSharing(true) })}
              >
                <Eye aria-hidden /> Publish
              </Button>
              {product.status === "draft" && (
                <>
                  <Button size="sm" variant="ghost" onClick={() => action.mutate("archive")}>
                    <Archive aria-hidden /> Archive
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="text-danger"
                    onClick={() => setConfirmDelete(true)}
                  >
                    <Trash2 aria-hidden /> Delete
                  </Button>
                </>
              )}
            </div>
          </div>
        )}
      </CardContent>
      {sharing && <ShareDialog productId={product.id} onClose={() => setSharing(false)} />}
      <Dialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        title="Delete this draft?"
        description="The product and its photos will be permanently deleted. This can't be undone."
      >
        {del.error && <Alert tone="danger">{messageOf(del.error)}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            Keep it
          </Button>
          <Button
            variant="danger"
            loading={del.isPending}
            onClick={() =>
              del.mutate(product.id, { onSuccess: () => router.replace("/seller/products") })
            }
          >
            Delete draft
          </Button>
        </div>
      </Dialog>
    </Card>
  );
}
