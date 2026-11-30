"use client";

import { Check, Copy, ExternalLink, Sparkles } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState, type ReactNode } from "react";

import { FormError } from "@/components/auth/form-error";
import { AssetUpload } from "@/components/seller/storefront/asset-upload";
import { ColorField } from "@/components/seller/storefront/color-field";
import { SectionBuilder } from "@/components/seller/storefront/section-builder";
import { StorePreview } from "@/components/seller/storefront/store-preview";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { ApiError, messageOf } from "@/lib/api/errors";
import { STORE_FONTS, type StoreFont } from "@/lib/fonts";
import {
  usePublishStorefront,
  useSaveStorefront,
  useSectionOptions,
  useSectionPreview,
  type Section as PageSection,
  type SellerStorefront,
  type StorefrontInput,
} from "@/lib/storefront";
import { storeUrl } from "@/lib/storefront-host";
import { buildTheme, type Brand } from "@/lib/theme";
import { cn } from "@/lib/utils";

type Form = {
  brand: Brand;
  content: { tagline: string; announcement: string; about: string };
  social: { whatsapp: string; instagram: string; tiktok: string; facebook: string };
  sections: PageSection[];
};

function toForm({ draft }: SellerStorefront): Form {
  return {
    brand: draft.brand as Brand,
    content: {
      tagline: draft.content?.tagline ?? "",
      announcement: draft.content?.announcement ?? "",
      about: draft.content?.about ?? "",
    },
    social: {
      whatsapp: draft.social?.whatsapp ?? "",
      instagram: draft.social?.instagram ?? "",
      tiktok: draft.social?.tiktok ?? "",
      facebook: draft.social?.facebook ?? "",
    },
    sections: draft.sections ?? [],
  };
}

/** Sections are only sent while premium; leaving them out keeps what's saved. */
const toInput = (f: Form, premium: boolean): StorefrontInput => ({
  ...(premium ? { sections: f.sections } : {}),
  brand: f.brand as StorefrontInput["brand"],
  content: f.content,
  social: {
    whatsapp: f.social.whatsapp || null,
    instagram: f.social.instagram || null,
    tiktok: f.social.tiktok || null,
    facebook: f.social.facebook || null,
  },
});

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">{children}</CardContent>
    </Card>
  );
}

function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: [T, string][];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([v, text]) => (
          <label
            key={v}
            className={cn(
              "has-[:focus-visible]:ring-ring cursor-pointer rounded-md border px-3 py-2 text-sm font-medium has-[:focus-visible]:ring-2",
              value === v ? "border-primary bg-primary-soft" : "border-border",
            )}
          >
            <input
              type="radio"
              name={label}
              className="sr-only"
              checked={value === v}
              onChange={() => onChange(v)}
            />
            {text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function StorefrontEditor({ data }: { data: SellerStorefront }) {
  const save = useSaveStorefront();
  const publish = usePublishStorefront();
  const [form, setForm] = useState(() => toForm(data));
  const [saved, setSaved] = useState(() => JSON.stringify(toForm(data)));
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const dirty = JSON.stringify(form) !== saved;
  const url = storeUrl(data);
  const options = useSectionOptions(data.premium);
  const custom = data.premium && form.sections.length > 0;
  // Deferred, so typing stays quick while the preview catches up.
  const preview = useSectionPreview(useDeferredValue(form.sections), custom);
  const warnings = buildTheme(form.brand).warnings;
  const canPublish = dirty || data.has_unpublished_changes;

  const setBrand = (patch: Partial<Brand>) =>
    setForm((f) => ({ ...f, brand: { ...f.brand, ...patch } }));
  const setContent = (patch: Partial<Form["content"]>) =>
    setForm((f) => ({ ...f, content: { ...f.content, ...patch } }));
  const setSocial = (patch: Partial<Form["social"]>) =>
    setForm((f) => ({ ...f, social: { ...f.social, ...patch } }));

  const run = async (action: "save" | "publish") => {
    setError(null);
    setNotice(null);
    try {
      const mutation = action === "save" ? save : publish;
      const result = await mutation.mutateAsync(toInput(form, data.premium));
      const next = toForm(result);
      setForm(next);
      setSaved(JSON.stringify(next));
      setNotice(
        action === "save"
          ? "Draft saved. Visitors still see the published version."
          : result.verified
            ? "Published. Your store is up to date."
            : "Published. Your store opens as soon as it's verified.",
      );
    } catch (e) {
      const fields = e instanceof ApiError ? Object.entries(e.fieldErrors) : [];
      setError(fields.length ? fields.map(([f, m]) => `${f}: ${m}`).join(" · ") : messageOf(e));
    }
  };

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Your storefront</h1>
          <p className="text-muted text-sm break-all">{url.replace(/\/$/, "")}</p>
        </div>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={async () => {
              await navigator.clipboard.writeText(url);
              setCopied(true);
              setTimeout(() => setCopied(false), 2000);
            }}
          >
            {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
            {copied ? "Copied" : "Share my store"}
          </Button>
          {data.verified && (
            <a
              href={url}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants({ variant: "secondary", size: "sm" })}
            >
              Visit store <ExternalLink aria-hidden />
            </a>
          )}
        </div>
      </div>

      {!data.verified && (
        <Alert tone="info">
          Design your store now. It goes live once your seller verification is approved.
        </Alert>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
        <div className="flex flex-col gap-5">
          <Section title="Page layout">
            {data.premium ? (
              <SectionBuilder
                sections={form.sections}
                options={options.data}
                onChange={(sections) => setForm((f) => ({ ...f, sections }))}
              />
            ) : (
              <div className="flex flex-col items-start gap-3">
                <p className="text-muted text-sm">
                  With Premium you choose your store&apos;s sections (featured products,
                  collections, reviews, questions and more) and connect your own domain.
                  {form.sections.length > 0 && " The layout you made before is saved."}
                </p>
                <Link
                  href="/seller/storefront/plan"
                  className={buttonVariants({ variant: "secondary" })}
                >
                  <Sparkles aria-hidden /> See Premium
                </Link>
              </div>
            )}
          </Section>

          <Section title="Logo and banner">
            <AssetUpload kind="logo" url={data.draft.logo_url} />
            <AssetUpload kind="banner" url={data.draft.banner_url} />
          </Section>

          <Section title="Colours and style">
            <div className="grid gap-4 sm:grid-cols-2">
              <ColorField
                label="Main colour"
                value={form.brand.primary}
                onChange={(primary) => setBrand({ primary })}
              />
              <ColorField
                label="Accent colour"
                value={form.brand.accent}
                onChange={(accent) => setBrand({ accent })}
              />
            </div>
            {warnings.length > 0 && (
              <Alert tone="warning" title="We adjusted your main colour so text stays readable">
                <ul>
                  {warnings.map((w) => (
                    <li key={w.mode} className="flex items-center gap-2">
                      In {w.mode} mode it shows as
                      <span
                        aria-hidden
                        className="border-border inline-block size-4 rounded border"
                        style={{ background: w.to }}
                      />
                      <code>{w.to}</code>
                    </li>
                  ))}
                </ul>
              </Alert>
            )}
            <Field label="Font">
              <Select value={form.brand.font} onChange={(e) => setBrand({ font: e.target.value })}>
                {(Object.keys(STORE_FONTS) as StoreFont[]).map((f) => (
                  <option key={f} value={f}>
                    {STORE_FONTS[f].label}
                  </option>
                ))}
              </Select>
            </Field>
            <Choice
              label="Corners"
              value={form.brand.corners}
              onChange={(corners) => setBrand({ corners })}
              options={[
                ["sharp", "Sharp"],
                ["rounded", "Rounded"],
                ["pill", "Extra round"],
              ]}
            />
            <Choice
              label="Appearance"
              value={form.brand.mode}
              onChange={(mode) => setBrand({ mode })}
              options={[
                ["auto", "Match visitor's device"],
                ["light", "Always light"],
                ["dark", "Always dark"],
              ]}
            />
          </Section>

          <Section title="Words">
            <Field label="Tagline" optional hint="One line under your store name">
              <Input
                maxLength={120}
                value={form.content.tagline}
                onChange={(e) => setContent({ tagline: e.target.value })}
              />
            </Field>
            <Field label="Announcement" optional hint="A strip across the top, e.g. a sale">
              <Input
                maxLength={140}
                value={form.content.announcement}
                onChange={(e) => setContent({ announcement: e.target.value })}
              />
            </Field>
            <Field label="About your store" optional>
              <Textarea
                rows={5}
                maxLength={2000}
                value={form.content.about}
                onChange={(e) => setContent({ about: e.target.value })}
              />
            </Field>
          </Section>

          <Section title="Contact and social media">
            <p className="text-muted text-sm">
              Only what you add here is shown on your store. Enter usernames, not links.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="WhatsApp number" optional>
                <Input
                  type="tel"
                  inputMode="tel"
                  placeholder="0803 123 4567"
                  value={form.social.whatsapp}
                  onChange={(e) => setSocial({ whatsapp: e.target.value })}
                />
              </Field>
              {(["instagram", "tiktok", "facebook"] as const).map((k) => (
                <Field
                  key={k}
                  label={{ instagram: "Instagram", tiktok: "TikTok", facebook: "Facebook" }[k]}
                  optional
                >
                  <Input
                    placeholder="username"
                    autoCapitalize="none"
                    value={form.social[k]}
                    onChange={(e) => setSocial({ [k]: e.target.value })}
                  />
                </Field>
              ))}
            </div>
          </Section>
        </div>

        <div className="xl:sticky xl:top-20">
          <StorePreview
            sections={custom ? (preview.data?.sections ?? null) : null}
            store={{
              slug: data.slug,
              store_name: data.store_name,
              city: "Your city",
              state: "Your state",
              categories: [],
              config: {
                ...form,
                social: toInput(form, data.premium).social,
                logo_url: data.draft.logo_url,
                banner_url: data.draft.banner_url,
              } as never,
            }}
          />
        </div>
      </div>

      <div className="border-border bg-surface/95 shadow-card sticky bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 flex flex-col gap-3 rounded-lg border p-3 backdrop-blur md:bottom-4">
        <FormError message={error} />
        {notice && !dirty && <Alert tone="success">{notice}</Alert>}
        <div className="flex items-center justify-end gap-2">
          <span className="text-muted mr-auto text-sm">
            {dirty
              ? "Unsaved changes"
              : data.has_unpublished_changes
                ? "Draft not published yet"
                : "Everything is published"}
          </span>
          <Button
            variant="secondary"
            disabled={!dirty}
            loading={save.isPending}
            onClick={() => run("save")}
          >
            Save draft
          </Button>
          <Button disabled={!canPublish} loading={publish.isPending} onClick={() => run("publish")}>
            Publish
          </Button>
        </div>
      </div>
    </div>
  );
}
