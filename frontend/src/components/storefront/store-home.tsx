import { MapPin } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { SocialLinks } from "@/components/storefront/social-links";
import { buttonVariants } from "@/components/ui/button";
import type { StoreView } from "@/lib/storefront-types";
import { cn } from "@/lib/utils";

/** The free-plan storefront home: hero, products, about and contact (plan §5.14).
 *  Uses container queries so the editor's mobile preview lays out like a phone. */
export function StoreHome({ store, products }: { store: StoreView; products: ReactNode }) {
  const { content, banner_url, social } = store.config;
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-5">
      <section
        className={cn(
          "relative flex min-h-48 flex-col justify-end overflow-hidden rounded-xl @3xl:min-h-72",
          banner_url ? "text-white" : "bg-primary text-primary-foreground",
        )}
      >
        {banner_url && (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element -- seller banner from the API */}
            <img src={banner_url} alt="" className="absolute inset-0 size-full object-cover" />
            <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/45 to-black/10" />
          </>
        )}
        <div className="relative flex max-w-xl flex-col items-start gap-3 p-6 @3xl:p-10">
          <h1 className="text-2xl font-bold text-balance @3xl:text-4xl">{store.store_name}</h1>
          {content?.tagline && <p className="text-base @3xl:text-lg">{content.tagline}</p>}
          <Link href="/search" className={buttonVariants({ variant: "accent" })}>
            Shop now
          </Link>
        </div>
      </section>

      {(store.categories?.length ?? 0) > 1 && (
        <nav aria-label="Categories" className="flex gap-2 overflow-x-auto">
          {store.categories!.map((c) => (
            <Link
              key={c.slug}
              href={`/search?category=${c.slug}`}
              className="border-border bg-surface hover:bg-surface-muted shrink-0 rounded-full border px-4 py-2 text-sm font-medium"
            >
              {c.name} <span className="text-muted">{c.count}</span>
            </Link>
          ))}
        </nav>
      )}

      <section aria-labelledby="products" className="flex flex-col gap-3">
        <div className="flex items-end justify-between">
          <h2 id="products" className="text-lg font-semibold">
            Our products
          </h2>
          <Link href="/search" className="text-primary text-sm font-medium hover:underline">
            See all
          </Link>
        </div>
        {products}
      </section>

      <section
        aria-labelledby="about"
        className="bg-primary-soft grid gap-6 rounded-xl p-6 @3xl:grid-cols-[2fr_1fr]"
      >
        <div>
          <h2 id="about" className="mb-2 text-lg font-semibold">
            About {store.store_name}
          </h2>
          <p className="text-sm leading-relaxed whitespace-pre-line">
            {content?.about || "A verified seller on Cartopia."}
          </p>
        </div>
        <div className="flex flex-col gap-3">
          <p className="flex items-center gap-1.5 text-sm font-medium">
            <MapPin className="text-primary size-4" aria-hidden /> {store.city}, {store.state}
          </p>
          <SocialLinks social={social} />
        </div>
      </section>
    </div>
  );
}

export function StoreProductGrid({ children }: { children: ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-3 @2xl:grid-cols-3 @4xl:grid-cols-4 @4xl:gap-4">
      {children}
    </div>
  );
}
