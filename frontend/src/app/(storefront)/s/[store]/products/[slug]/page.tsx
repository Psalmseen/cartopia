import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProductDetail, ProductDetailSkeleton } from "@/components/market/product-detail";
import { formatNaira } from "@/lib/money";
import { getProduct } from "@/lib/product-data";
import { getStorefront } from "@/lib/storefront-data";
import { storeUrl } from "@/lib/storefront-host";

type Params = PageProps<"/s/[store]/products/[slug]">["params"];

/** Only this store's products exist on its site. */
async function storeProduct(params: Params) {
  const { store, slug } = await params;
  const product = await getProduct(slug);
  return product && product.seller.slug === store ? { store, product } : null;
}

export async function generateMetadata({
  params,
}: PageProps<"/s/[store]/products/[slug]">): Promise<Metadata> {
  const found = await storeProduct(params);
  if (!found) return { title: "Product not found", robots: { index: false } };
  const p = found.product;
  const price = p.variants.length ? formatNaira(Math.min(...p.variants.map((v) => v.price))) : "";
  const description = `${price} · ${p.description}`.slice(0, 200);
  return {
    title: p.title,
    description,
    alternates: { canonical: `/products/${p.slug}` },
    openGraph: {
      title: `${p.title} · ${price}`,
      description,
      siteName: p.seller.store_name,
      images: p.images[0] ? [p.images[0].url] : [],
    },
  };
}

export default function StoreProductPage({ params }: PageProps<"/s/[store]/products/[slug]">) {
  return (
    <Suspense fallback={<ProductDetailSkeleton />}>
      <Content params={params} />
    </Suspense>
  );
}

async function Content({ params }: { params: Params }) {
  const found = await storeProduct(params);
  const store = found && (await getStorefront(found.store));
  if (!found || !store) notFound();
  return (
    <ProductDetail
      initial={found.product}
      storefront={found.store}
      storefrontShareUrl={storeUrl(store, `/products/${found.product.slug}`)}
    />
  );
}
