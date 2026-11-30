import Link from "next/link";
import type { ReactNode } from "react";

import { ProductCard } from "@/components/market/product-card";
import { Stars } from "@/components/reviews/stars";
import { Contact, Hero, StoreProductGrid } from "@/components/storefront/store-home";
import type { Schemas } from "@/lib/api/client";
import type { StoreView } from "@/lib/storefront-types";
import { cn } from "@/lib/utils";

export type ResolvedSection = Schemas["ResolvedSection"];

/** Why a section has nothing to show. Visitors don't see it; the seller's preview explains. */
export function emptyReason({ section, products, reviews, rating_count }: ResolvedSection) {
  switch (section.type) {
    case "announcement":
      return section.text?.trim() ? null : "Write the announcement.";
    case "featured":
      return products?.length ? null : "Choose products to feature.";
    case "collection":
      return products?.length ? null : "Pick a category or tag that has listed products.";
    case "products":
      return products?.length ? null : "List a product to fill this.";
    case "reviews":
      return reviews?.length || rating_count ? null : "Appears once buyers have reviewed you.";
    case "faq":
      return section.items?.some((i) => i.question.trim() && i.answer.trim())
        ? null
        : "Add a question and its answer.";
    default:
      return null;
  }
}

/** A premium store's home page: the seller's own sections, in their order (plan §5.14). */
export function StoreSections({
  store,
  sections,
  preview,
}: {
  store: StoreView;
  sections: ResolvedSection[];
  preview?: boolean;
}) {
  const shown = preview ? sections : sections.filter((s) => !emptyReason(s));
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-5">
      {!shown.some((s) => s.section.type === "hero") && (
        <h1 className="sr-only">{store.store_name}</h1>
      )}
      {shown.map((s) => {
        const reason = emptyReason(s);
        return reason ? (
          <p
            key={s.section.id}
            className="border-border text-muted rounded-lg border border-dashed p-4 text-center text-sm"
          >
            {reason}
          </p>
        ) : (
          <SectionView key={s.section.id} store={store} resolved={s} />
        );
      })}
    </div>
  );
}

function Titled({
  id,
  title,
  more,
  children,
}: {
  id: string;
  title: string;
  more?: string;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-3">
        <h2 id={id} className="text-lg font-semibold">
          {title}
        </h2>
        {more && (
          <Link href={more} className="text-primary shrink-0 text-sm font-medium hover:underline">
            See all<span className="sr-only">: {title}</span>
          </Link>
        )}
      </div>
      {children}
    </section>
  );
}

function SectionView({ store, resolved }: { store: StoreView; resolved: ResolvedSection }) {
  const { section, products = [], reviews = [] } = resolved;
  const id = `section-${section.id}`;
  const grid = (
    <StoreProductGrid>
      {products.map((p) => (
        <ProductCard key={p.id} product={p} showStore={false} />
      ))}
    </StoreProductGrid>
  );

  switch (section.type) {
    case "hero":
      return (
        <Hero
          store={store}
          title={section.title}
          subtitle={section.subtitle}
          button={section.button_label}
        />
      );
    case "announcement":
      return (
        <p className="bg-accent text-accent-foreground rounded-lg px-4 py-3 text-center font-medium">
          {section.text}
        </p>
      );
    case "featured":
      return (
        <Titled id={id} title={section.title || "Featured"}>
          {grid}
        </Titled>
      );
    case "collection":
      return (
        <Titled id={id} title={section.title || "Collection"} more={`/collections/${section.id}`}>
          {grid}
        </Titled>
      );
    case "products":
      return (
        <Titled id={id} title={section.title || "Our products"} more="/search">
          {grid}
        </Titled>
      );
    case "about":
      return (
        <section aria-labelledby={id} className="bg-primary-soft rounded-xl p-6">
          <h2 id={id} className="mb-2 text-lg font-semibold">
            {section.title || `About ${store.store_name}`}
          </h2>
          <p className="text-sm leading-relaxed whitespace-pre-line">
            {section.body || store.config.content?.about || "A verified seller on Cartopia."}
          </p>
        </section>
      );
    case "reviews":
      return (
        <Titled id={id} title={section.title || "What buyers say"}>
          <p className="flex items-center gap-1.5 text-sm font-medium">
            <Stars rating={resolved.rating_average ?? 0} />
            {resolved.rating_average} out of 5 from {resolved.rating_count} review
            {resolved.rating_count === 1 ? "" : "s"}
          </p>
          <ul className={cn("grid gap-3", reviews.length > 1 && "@2xl:grid-cols-2")}>
            {reviews.map((r, i) => (
              <li key={i} className="border-border bg-surface rounded-lg border p-4">
                <Stars rating={r.rating} />
                <p className="mt-2 line-clamp-5 text-sm leading-relaxed">{r.comment}</p>
                <p className="text-muted mt-2 text-xs">
                  {r.reviewer} on{" "}
                  <Link href={`/products/${r.product_slug}`} className="hover:underline">
                    {r.product_title}
                  </Link>
                </p>
              </li>
            ))}
          </ul>
        </Titled>
      );
    case "contact":
      return (
        <Titled id={id} title={section.title || "Get in touch"}>
          <Contact store={store} />
        </Titled>
      );
    case "faq":
      return (
        <Titled id={id} title={section.title || "Questions"}>
          <div className="flex flex-col gap-2">
            {section.items
              ?.filter((i) => i.question.trim() && i.answer.trim())
              .map((item, i) => (
                <details key={i} className="border-border bg-surface rounded-lg border">
                  <summary className="cursor-pointer px-4 py-3 text-sm font-medium">
                    {item.question}
                  </summary>
                  <p className="px-4 pb-4 text-sm leading-relaxed whitespace-pre-line">
                    {item.answer}
                  </p>
                </details>
              ))}
          </div>
        </Titled>
      );
  }
}
