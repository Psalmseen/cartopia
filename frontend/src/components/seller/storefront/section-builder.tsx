"use client";

import { ArrowDown, ArrowUp, ChevronDown, Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import type { Section, SectionOptions, SectionType } from "@/lib/storefront";
import { cn } from "@/lib/utils";

export const MAX_SECTIONS = 20;

const KINDS: Record<SectionType, string> = {
  hero: "Banner",
  announcement: "Announcement",
  featured: "Featured products",
  collection: "Collection",
  products: "All products",
  about: "About your store",
  reviews: "Buyer reviews",
  contact: "Contact and social media",
  faq: "Questions and answers",
};

const newId = () => crypto.randomUUID();

export function newSection(type: SectionType): Section {
  const base = { id: newId(), hidden: false };
  switch (type) {
    case "hero":
      return { ...base, type, title: "", subtitle: "", button_label: "" };
    case "announcement":
      return { ...base, type, text: "" };
    case "featured":
      return { ...base, type, title: "Featured", product_ids: [] };
    case "collection":
      return { ...base, type, title: "Collection", category: null, tag: null, limit: 8 };
    case "products":
      return { ...base, type, title: "Our products", limit: 12 };
    case "about":
      return { ...base, type, title: "", body: "" };
    case "reviews":
      return { ...base, type, title: "What buyers say", limit: 3 };
    case "contact":
      return { ...base, type, title: "Get in touch" };
    case "faq":
      return { ...base, type, title: "Questions", items: [{ question: "", answer: "" }] };
  }
}

/** The standard layout, as sections a seller can then rearrange. */
export const standardSections = () =>
  (["hero", "products", "about", "contact"] as const).map(newSection);

export function SectionBuilder({
  sections,
  options,
  onChange,
}: {
  sections: Section[];
  options?: SectionOptions;
  onChange: (sections: Section[]) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState<SectionType>("featured");

  const replace = (next: Section) => onChange(sections.map((s) => (s.id === next.id ? next : s)));
  const move = (from: number, to: number) => {
    const next = [...sections];
    next.splice(to, 0, ...next.splice(from, 1));
    onChange(next);
  };

  if (!sections.length) {
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-muted text-sm">
          Your store uses the standard layout. Customise it to choose what appears, and in what
          order.
        </p>
        <Button variant="secondary" onClick={() => onChange(standardSections())}>
          Customise the layout
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <ol className="flex flex-col gap-2" aria-label="Page sections, top to bottom">
        {sections.map((s, i) => {
          const name = `${KINDS[s.type]}, section ${i + 1}`;
          const expanded = open === s.id;
          return (
            <li key={s.id} className="border-border rounded-lg border" data-section={s.type}>
              <div className="flex items-center gap-1 p-1.5">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => setOpen(expanded ? null : s.id)}
                  className={cn(
                    "hover:bg-surface-muted flex min-w-0 flex-1 items-center gap-2 rounded-md p-2 text-left text-sm font-medium",
                    s.hidden && "text-muted line-through",
                  )}
                >
                  <ChevronDown
                    className={cn("size-4 shrink-0 transition-transform", expanded && "rotate-180")}
                    aria-hidden
                  />
                  <span className="truncate">
                    {KINDS[s.type]}
                    {"title" in s && s.title && s.title !== KINDS[s.type] ? `: ${s.title}` : ""}
                  </span>
                </button>
                <IconButton
                  label={`Move up: ${name}`}
                  disabled={i === 0}
                  onClick={() => move(i, i - 1)}
                >
                  <ArrowUp />
                </IconButton>
                <IconButton
                  label={`Move down: ${name}`}
                  disabled={i === sections.length - 1}
                  onClick={() => move(i, i + 1)}
                >
                  <ArrowDown />
                </IconButton>
                <IconButton
                  label={`${s.hidden ? "Show" : "Hide"}: ${name}`}
                  onClick={() => replace({ ...s, hidden: !s.hidden })}
                >
                  {s.hidden ? <EyeOff /> : <Eye />}
                </IconButton>
                <IconButton
                  label={`Remove: ${name}`}
                  onClick={() => onChange(sections.filter((x) => x.id !== s.id))}
                >
                  <Trash2 />
                </IconButton>
              </div>
              {expanded && (
                <div className="border-border flex flex-col gap-3 border-t p-3">
                  <Fields section={s} options={options} onChange={replace} />
                </div>
              )}
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Add a section" className="min-w-52 flex-1">
          <Select value={adding} onChange={(e) => setAdding(e.target.value as SectionType)}>
            {(Object.keys(KINDS) as SectionType[]).map((k) => (
              <option key={k} value={k}>
                {KINDS[k]}
              </option>
            ))}
          </Select>
        </Field>
        <Button
          variant="secondary"
          disabled={sections.length >= MAX_SECTIONS}
          onClick={() => {
            const section = newSection(adding);
            onChange([...sections, section]);
            setOpen(section.id);
          }}
        >
          <Plus aria-hidden /> Add
        </Button>
      </div>
      <Button variant="ghost" size="sm" className="self-start" onClick={() => onChange([])}>
        Go back to the standard layout
      </Button>
    </div>
  );
}

function IconButton({
  label,
  disabled,
  onClick,
  children,
}: {
  label: string;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="text-muted hover:bg-surface-muted hover:text-foreground shrink-0 rounded-md p-2 disabled:opacity-30 [&_svg]:size-4"
    >
      {children}
    </button>
  );
}

function Fields({
  section: s,
  options,
  onChange,
}: {
  section: Section;
  options?: SectionOptions;
  onChange: (s: Section) => void;
}) {
  const heading = (value: string, change: (title: string) => Section) => (
    <Field label="Heading" optional>
      <Input maxLength={60} value={value} onChange={(e) => onChange(change(e.target.value))} />
    </Field>
  );
  const howMany = (value: number, values: number[], change: (limit: number) => Section) => (
    <Field label="How many to show">
      <Select value={value} onChange={(e) => onChange(change(Number(e.target.value)))}>
        {[...new Set([...values, value])]
          .sort((a, b) => a - b)
          .map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
      </Select>
    </Field>
  );

  switch (s.type) {
    case "hero":
      return (
        <>
          <p className="text-muted text-sm">Uses your banner picture or main colour.</p>
          <Field label="Banner heading" optional hint="Your store name if left empty">
            <Input
              maxLength={80}
              value={s.title}
              onChange={(e) => onChange({ ...s, title: e.target.value })}
            />
          </Field>
          <Field label="Line under it" optional hint="Your tagline if left empty">
            <Input
              maxLength={160}
              value={s.subtitle}
              onChange={(e) => onChange({ ...s, subtitle: e.target.value })}
            />
          </Field>
          <Field label="Button text" optional hint="“Shop now” if left empty">
            <Input
              maxLength={30}
              value={s.button_label}
              onChange={(e) => onChange({ ...s, button_label: e.target.value })}
            />
          </Field>
        </>
      );
    case "announcement":
      return (
        <Field label="Announcement text">
          <Input
            maxLength={160}
            value={s.text}
            onChange={(e) => onChange({ ...s, text: e.target.value })}
          />
        </Field>
      );
    case "featured": {
      const chosen = s.product_ids ?? [];
      const toggle = (id: string) =>
        onChange({
          ...s,
          product_ids: chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id],
        });
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">
              Products ({chosen.length} of 12, shown in the order you tick them)
            </legend>
            <div className="border-border max-h-60 overflow-y-auto rounded-md border">
              {options?.products.map((p) => (
                <label
                  key={p.id}
                  className="hover:bg-surface-muted flex items-center gap-3 px-3 py-2 text-sm"
                >
                  <input
                    type="checkbox"
                    className="accent-primary size-4"
                    checked={chosen.includes(p.id)}
                    disabled={!chosen.includes(p.id) && chosen.length >= 12}
                    onChange={() => toggle(p.id)}
                  />
                  {p.thumb_url && (
                    // eslint-disable-next-line @next/next/no-img-element -- thumbnail
                    <img src={p.thumb_url} alt="" className="size-8 rounded object-cover" />
                  )}
                  <span className="min-w-0 truncate">{p.title}</span>
                </label>
              ))}
              {options && !options.products.length && (
                <p className="text-muted p-3 text-sm">You have no listed products yet.</p>
              )}
            </div>
          </fieldset>
        </>
      );
    }
    case "collection": {
      const value = s.category ? `category:${s.category}` : s.tag ? `tag:${s.tag}` : "";
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          <Field label="Show products from" hint="A category, or a tag you gave your products">
            <Select
              value={value}
              onChange={(e) => {
                const [kind, ...rest] = e.target.value.split(":");
                const picked = rest.join(":");
                onChange({
                  ...s,
                  category: kind === "category" ? picked : null,
                  tag: kind === "tag" ? picked : null,
                });
              }}
            >
              <option value="">Choose…</option>
              <optgroup label="Categories">
                {options?.categories.map((c) => (
                  <option key={c.slug} value={`category:${c.slug}`}>
                    {c.name} ({c.count})
                  </option>
                ))}
              </optgroup>
              <optgroup label="Tags">
                {options?.tags.map((t) => (
                  <option key={t} value={`tag:${t}`}>
                    {t}
                  </option>
                ))}
              </optgroup>
            </Select>
          </Field>
          {howMany(s.limit, [4, 8, 12], (limit) => ({ ...s, limit }))}
        </>
      );
    }
    case "products":
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          {howMany(s.limit, [4, 8, 12, 24], (limit) => ({ ...s, limit }))}
        </>
      );
    case "about":
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          <Field label="Text" optional hint="Your “About your store” words if left empty">
            <Textarea
              rows={4}
              maxLength={2000}
              value={s.body}
              onChange={(e) => onChange({ ...s, body: e.target.value })}
            />
          </Field>
        </>
      );
    case "reviews":
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          <p className="text-muted text-sm">
            Your latest written reviews, whatever their rating, with your average.
          </p>
          {howMany(s.limit, [2, 3, 4, 6], (limit) => ({ ...s, limit }))}
        </>
      );
    case "contact":
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          <p className="text-muted text-sm">
            Shows your city and the contacts added under “Contact and social media”.
          </p>
        </>
      );
    case "faq": {
      const items = s.items ?? [];
      const set = (i: number, patch: Partial<(typeof items)[number]>) =>
        onChange({ ...s, items: items.map((x, n) => (n === i ? { ...x, ...patch } : x)) });
      return (
        <>
          {heading(s.title, (title) => ({ ...s, title }))}
          {items.map((item, i) => (
            <fieldset key={i} className="border-border flex flex-col gap-2 rounded-md border p-3">
              <legend className="px-1 text-sm font-medium">Question {i + 1}</legend>
              <Input
                aria-label={`Question ${i + 1}`}
                placeholder="Do you deliver outside Lagos?"
                maxLength={120}
                value={item.question}
                onChange={(e) => set(i, { question: e.target.value })}
              />
              <Textarea
                aria-label={`Answer ${i + 1}`}
                placeholder="Answer"
                rows={2}
                maxLength={600}
                value={item.answer}
                onChange={(e) => set(i, { answer: e.target.value })}
              />
              <Button
                variant="ghost"
                size="sm"
                className="self-start"
                onClick={() => onChange({ ...s, items: items.filter((_, n) => n !== i) })}
              >
                Remove question {i + 1}
              </Button>
            </fieldset>
          ))}
          <Button
            variant="secondary"
            size="sm"
            className="self-start"
            disabled={items.length >= 12}
            onClick={() => onChange({ ...s, items: [...items, { question: "", answer: "" }] })}
          >
            <Plus aria-hidden /> Add a question
          </Button>
        </>
      );
    }
  }
}
