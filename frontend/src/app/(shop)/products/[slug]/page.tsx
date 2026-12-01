import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProductDetail, ProductDetailSkeleton } from "@/components/market/product-detail";
import { SAME_ORIGIN_API } from "@/lib/env";
import { formatNaira } from "@/lib/money";
import { getProduct } from "@/lib/product-data";

export async function generateMetadata({
  params,
}: PageProps<"/products/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const p = await getProduct(slug);
  if (!p) return { title: "Product not found" };
  const prices = p.variants.map((v) => v.price);
  const price = prices.length ? formatNaira(Math.min(...prices)) : "";
  const description =
    `${price} · ${p.seller.store_name}, ${p.seller.state}. ${p.description}`.slice(0, 200);
  return {
    title: p.title,
    description,
    alternates: { canonical: `/products/${p.slug}` },
    openGraph: {
      title: `${p.title} · ${price}`,
      description,
      type: "website",
      url: `/products/${p.slug}`,
      // The picture drawn for sharing: product, price and store, small enough for WhatsApp.
      images: p.images[0]
        ? [
            {
              url: `${SAME_ORIGIN_API ? "" : (process.env.NEXT_PUBLIC_API_URL ?? "")}/api/v1/products/${encodeURIComponent(p.slug)}/share-image?format=link`,
              width: 1200,
              height: 630,
              alt: p.title,
            },
          ]
        : [],
    },
    twitter: { card: "summary_large_image" },
  };
}

export default function ProductPage({ params }: PageProps<"/products/[slug]">) {
  return (
    <Suspense fallback={<ProductDetailSkeleton />}>
      <ProductContent params={params} />
    </Suspense>
  );
}

async function ProductContent({ params }: { params: PageProps<"/products/[slug]">["params"] }) {
  const { slug } = await params;
  const product = await getProduct(slug);
  if (!product) notFound();

  const prices = product.variants.map((v) => v.price / 100);
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: product.title,
    description: product.description,
    image: product.images.map((i) => i.url),
    brand: product.brand ? { "@type": "Brand", name: product.brand } : undefined,
    itemCondition: `https://schema.org/${product.condition === "new" ? "NewCondition" : product.condition === "used" ? "UsedCondition" : "RefurbishedCondition"}`,
    offers: {
      "@type": "AggregateOffer",
      priceCurrency: "NGN",
      lowPrice: Math.min(...prices),
      highPrice: Math.max(...prices),
      availability: product.variants.some((v) => v.in_stock)
        ? product.fulfilment_type === "on_request"
          ? "https://schema.org/PreOrder"
          : "https://schema.org/InStock"
        : "https://schema.org/OutOfStock",
      seller: { "@type": "Organization", name: product.seller.store_name },
    },
  };

  return (
    <>
      <script
        type="application/ld+json"
        // JSON-LD for search engines; `<` escaped so user text can't break out of the script tag.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }}
      />
      <ProductDetail initial={product} />
    </>
  );
}
