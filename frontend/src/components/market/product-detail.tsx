"use client";

import {
  BadgeCheck,
  ChevronRight,
  Clock,
  HandCoins,
  MapPin,
  MessageCircle,
  Share2,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";

import { AddToCartButton } from "@/components/cart/add-button";
import { ProductDeals } from "@/components/offers/product-deals";
import { RecommendationRails } from "@/components/recommendations/recommendation-rails";
import { ProductReviews } from "@/components/reviews/product-reviews";
import { Stars } from "@/components/reviews/stars";
import { isUpdatedToday } from "@/components/market/product-card";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import type { Schemas } from "@/lib/api/client";
import { usePublicProduct } from "@/lib/marketplace";
import { formatNaira } from "@/lib/money";
import { useRecommendations } from "@/lib/recommendations";
import { marketplaceUrl, storefrontUrl } from "@/lib/storefront-host";
import { useHostStore } from "@/lib/host-store";
import { track } from "@/lib/track";
import { cn } from "@/lib/utils";

type Product = Schemas["PublicProductOut"];

export function ProductDetail({
  initial,
  storefront,
  storefrontShareUrl,
}: {
  initial: Product;
  /** Store slug when shown on that seller's own site: links and suggestions stay in the store. */
  storefront?: string;
  /** The product's address on the store's main site (its own domain, if it has one). */
  storefrontShareUrl?: string;
}) {
  const { data: p } = usePublicProduct(initial.slug, initial);
  const hostStore = useHostStore();
  const [imageIndex, setImageIndex] = useState(0);
  const [chosen, setChosen] = useState<Record<string, string> | null>(null);
  // Until the buyer picks, show an option that's in stock according to the latest data (the
  // server-rendered copy can be a little old).
  const selected = useMemo<Record<string, string>>(
    () => chosen ?? (p.variants.find((v) => v.in_stock) ?? p.variants[0])?.option_values ?? {},
    [chosen, p],
  );
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    track({ type: "view_product", product_id: initial.id, category_id: initial.category.id });
  }, [initial.id, initial.category.id]);

  const variant = useMemo(
    () =>
      p.variants.find((v) =>
        p.options.every((o) => v.option_values[o.name] === selected[o.name]),
      ) ?? (p.options.length ? undefined : p.variants[0]),
    [p, selected],
  );
  const onRequest = p.fulfilment_type === "on_request";
  const image = p.images[imageIndex] ?? p.images[0];
  const discount =
    variant?.compare_at_price && variant.compare_at_price > variant.price
      ? Math.round((1 - variant.price / variant.compare_at_price) * 100)
      : 0;

  const available = (name: string, value: string) =>
    p.variants.some(
      (v) =>
        v.option_values[name] === value &&
        v.in_stock &&
        p.options.every((o) => o.name === name || v.option_values[o.name] === selected[o.name]),
    );

  const share = async () => {
    const url = window.location.href;
    track({ type: "share_product", product_id: p.id });
    if (navigator.share) {
      await navigator
        .share({ title: p.title, text: `${p.title} on Cartopia`, url })
        .catch(() => {});
    } else {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };
  // Built from the product, not window.location, so server and browser render the same link.
  const shareUrl = storefront
    ? (storefrontShareUrl ?? storefrontUrl(storefront, `/products/${p.slug}`))
    : marketplaceUrl(`/products/${p.slug}`);
  const chatPath = `/inbox/new?seller=${p.seller.slug}&product=${p.slug}`;
  const chatClass = buttonVariants({ size: "lg", variant: "secondary" });
  const whatsapp = `https://wa.me/?text=${encodeURIComponent(`${p.title}: ${shareUrl}`)}`;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-5">
      <nav aria-label="Breadcrumb" className="text-muted flex items-center gap-1 text-sm">
        <Link href="/" className="hover:text-foreground">
          Home
        </Link>
        <ChevronRight className="size-3.5" aria-hidden />
        <Link
          href={
            storefront ? `/search?category=${p.category.slug}` : `/categories/${p.category.slug}`
          }
          className="hover:text-foreground"
        >
          {p.category.name}
        </Link>
      </nav>

      <div className="grid gap-6 md:grid-cols-2 lg:gap-10">
        {/* Gallery */}
        <div className="flex flex-col gap-3">
          <div className="border-border bg-surface-muted relative aspect-square overflow-hidden rounded-lg border">
            {image && (
              // eslint-disable-next-line @next/next/no-img-element -- API-served WebP
              <img
                src={image.url}
                alt={image.alt ?? p.title}
                fetchPriority="high"
                className="size-full object-contain"
              />
            )}
            {discount >= 5 && (
              <span className="bg-danger text-danger-foreground absolute top-3 left-3 rounded px-2 py-1 text-xs font-bold">
                -{discount}%
              </span>
            )}
          </div>
          {p.images.length > 1 && (
            <div className="flex gap-2 overflow-x-auto">
              {p.images.map((img, i) => (
                <button
                  key={img.id}
                  onClick={() => setImageIndex(i)}
                  aria-label={`Show photo ${i + 1}`}
                  aria-current={i === imageIndex}
                  className={cn(
                    "size-16 shrink-0 overflow-hidden rounded-md border-2",
                    i === imageIndex ? "border-primary" : "border-transparent",
                  )}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element -- thumbnail */}
                  <img src={img.thumb_url} alt="" className="size-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Buy box */}
        <div className="flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap gap-1.5">
              {onRequest && (
                <Badge tone="info">
                  <Clock aria-hidden /> Pre-order
                  {p.lead_time_days ? ` · ships in ~${p.lead_time_days} days` : ""}
                </Badge>
              )}
              {p.is_negotiable && (
                <Badge tone="accent">
                  <HandCoins aria-hidden /> Negotiable
                </Badge>
              )}
              {p.allow_instalments && (
                <Badge tone="brand">
                  <Wallet aria-hidden /> Pay in 2
                </Badge>
              )}
              {p.condition !== "new" && (
                <Badge>{p.condition === "used" ? "Used (Tokunbo)" : "Refurbished"}</Badge>
              )}
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-balance">{p.title}</h1>
            {p.brand && <p className="text-muted text-sm">Brand: {p.brand}</p>}
            {p.rating_count > 0 && (
              <a href="#reviews" className="flex items-center gap-2 text-sm hover:underline">
                <Stars rating={p.rating_avg ?? 0} />
                <span className="font-semibold">{p.rating_avg?.toFixed(1)}</span>
                <span className="text-muted">
                  ({p.rating_count} review{p.rating_count > 1 ? "s" : ""})
                </span>
              </a>
            )}
          </div>

          <div>
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="text-3xl font-bold tabular-nums">
                {variant ? formatNaira(variant.price) : "—"}
              </span>
              {discount >= 5 && (
                <span className="text-muted tabular-nums line-through">
                  {formatNaira(variant!.compare_at_price)}
                </span>
              )}
            </div>
            {variant && isUpdatedToday(variant.price_updated_at) && (
              <p className="text-muted mt-1 text-xs">Price updated today</p>
            )}
            {onRequest && (
              <p className="text-muted mt-1 text-sm">
                The seller confirms the final price and availability before you pay.
              </p>
            )}
          </div>

          {p.options.map((o) => (
            <fieldset key={o.name} className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">
                {o.name}: <span className="text-muted">{selected[o.name]}</span>
              </legend>
              <div className="flex flex-wrap gap-2">
                {o.values.map((value) => {
                  const on = selected[o.name] === value;
                  const ok = available(o.name, value);
                  return (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={on}
                      onClick={() => setChosen({ ...selected, [o.name]: value })}
                      className={cn(
                        "rounded-md border px-3 py-2 text-sm font-medium transition-colors",
                        on
                          ? "border-primary bg-primary-soft text-primary-soft-foreground"
                          : "border-border hover:bg-surface-muted",
                        !ok && "text-muted line-through decoration-1",
                      )}
                    >
                      {value}
                    </button>
                  );
                })}
              </div>
            </fieldset>
          ))}

          {variant && !variant.in_stock && (
            <p className="text-danger text-sm font-medium">This option is out of stock.</p>
          )}

          <div className="flex flex-col gap-2">
            {!onRequest && (
              <AddToCartButton
                productId={p.id}
                productSlug={p.slug}
                variant={variant}
                storefront={storefront}
              />
            )}
            <Suspense>
              <ProductDeals product={p} variant={variant} storefront={storefront} />
            </Suspense>
            {storefront && !hostStore ? (
              // A seller's own domain sends the buyer to the marketplace, where they are signed in.
              <a href={marketplaceUrl(chatPath)} className={chatClass}>
                <MessageCircle aria-hidden /> Chat with seller
              </a>
            ) : (
              <Link href={chatPath} className={chatClass}>
                <MessageCircle aria-hidden /> Chat with seller
              </Link>
            )}
            <p className="text-muted text-center text-xs">
              Questions about size or delivery? Chat with the seller.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={share}>
              <Share2 aria-hidden /> {copied ? "Link copied" : "Share"}
            </Button>
            <a
              href={whatsapp}
              target="_blank"
              rel="noreferrer"
              onClick={() =>
                track({ type: "share_product", product_id: p.id, properties: { via: "whatsapp" } })
              }
              className="text-primary text-sm font-medium hover:underline"
            >
              Share on WhatsApp
            </a>
          </div>

          <div className="border-border bg-surface flex items-start gap-3 rounded-lg border p-4">
            <span className="bg-primary-soft text-primary-soft-foreground flex size-10 shrink-0 items-center justify-center rounded-full font-semibold">
              {p.seller.store_name.slice(0, 1)}
            </span>
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-1 font-semibold">
                {p.seller.store_name}
                <BadgeCheck className="text-primary size-4" aria-label="Verified seller" />
              </p>
              <p className="text-muted flex items-center gap-1 text-sm">
                <MapPin className="size-3.5" aria-hidden /> {p.seller.city}, {p.seller.state}
              </p>
              {storefront ? (
                <Link href="/about" className="text-primary text-sm font-medium hover:underline">
                  About this store
                </Link>
              ) : (
                <div className="flex flex-wrap gap-x-3 text-sm font-medium">
                  <a href={storefrontUrl(p.seller.slug)} className="text-primary hover:underline">
                    Visit store
                  </a>
                  <Link
                    href={`/search?store=${p.seller.slug}`}
                    className="text-primary hover:underline"
                  >
                    See all products from this store
                  </Link>
                </div>
              )}
            </div>
          </div>

          <p className="text-muted flex items-start gap-2 text-sm">
            <ShieldCheck className="text-success mt-0.5 size-4 shrink-0" aria-hidden />
            Cartopia Buyer Protection: your payment is held until you confirm you&apos;ve received
            your order.{" "}
            {p.is_returnable
              ? "You can request a return after delivery."
              : "This item can't be returned if you change your mind."}
          </p>
        </div>
      </div>

      <section aria-labelledby="desc" className="max-w-3xl">
        <h2 id="desc" className="mb-2 text-lg font-semibold">
          Description
        </h2>
        <p className="text-sm leading-relaxed whitespace-pre-line">{p.description}</p>
      </section>

      <ProductReviews slug={p.slug} />
      <Suggestions product={p.id} category={p.category.slug} storefront={storefront} />
    </div>
  );
}

/** "Frequently bought together" and "Similar items", or the rest of a seller's own store. */
function Suggestions({
  product,
  category,
  storefront,
}: {
  product: string;
  category: string;
  storefront?: string;
}) {
  const { data } = useRecommendations("product", { products: [product], store: storefront });
  return (
    <RecommendationRails
      rails={data?.rails}
      showStore={!storefront}
      hrefs={{ similar: storefront ? "/search" : `/categories/${category}` }}
    />
  );
}

export function ProductDetailSkeleton() {
  return (
    <div className="mx-auto grid max-w-6xl gap-6 px-4 py-10 md:grid-cols-2">
      <div className="bg-surface-muted aspect-square animate-pulse rounded-lg" />
      <div className="flex flex-col gap-3">
        <div className="bg-surface-muted h-5 w-1/3 animate-pulse rounded" />
        <div className="bg-surface-muted h-8 w-3/4 animate-pulse rounded" />
        <div className="bg-surface-muted h-10 w-1/3 animate-pulse rounded" />
        <div className="bg-surface-muted h-12 animate-pulse rounded" />
      </div>
    </div>
  );
}
