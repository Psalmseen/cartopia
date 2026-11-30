import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProductCard } from "@/components/market/product-card";
import { StoreHome, StoreProductGrid } from "@/components/storefront/store-home";
import { StoreSections } from "@/components/storefront/store-sections";
import { PageSpinner } from "@/components/ui/spinner";
import { getStorefront, getStoreLayout, getStoreProducts } from "@/lib/storefront-data";

export async function generateMetadata({ params }: PageProps<"/s/[store]">): Promise<Metadata> {
  const { store: slug } = await params;
  const store = await getStorefront(slug);
  // Absolute: the store's own name, without the marketplace's "· Cartopia" suffix.
  return {
    title: { absolute: store?.store_name ?? "Store not found" },
    alternates: { canonical: "/" },
  };
}

export default function StorefrontHomePage({ params }: PageProps<"/s/[store]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Content params={params} />
    </Suspense>
  );
}

async function Content({ params }: { params: Promise<{ store: string }> }) {
  const { store: slug } = await params;
  const store = await getStorefront(slug);
  if (!store) notFound();
  const { sections } = await getStoreLayout(slug);
  if (sections) return <StoreSections store={store} sections={sections} />;
  const { items } = await getStoreProducts(slug);
  return (
    <StoreHome
      store={store}
      products={
        items.length ? (
          <StoreProductGrid>
            {items.map((p, i) => (
              <ProductCard key={p.id} product={p} showStore={false} priority={i < 2} />
            ))}
          </StoreProductGrid>
        ) : (
          <p className="text-muted py-8 text-center text-sm">New products are coming soon.</p>
        )
      }
    />
  );
}
