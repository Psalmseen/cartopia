import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProductCard } from "@/components/market/product-card";
import { StoreProductGrid } from "@/components/storefront/store-home";
import { PageSpinner } from "@/components/ui/spinner";
import { getStoreCollection } from "@/lib/storefront-data";

type Params = PageProps<"/s/[store]/collections/[id]">["params"];

export async function generateMetadata({
  params,
}: PageProps<"/s/[store]/collections/[id]">): Promise<Metadata> {
  const { store, id } = await params;
  const collection = await getStoreCollection(store, id);
  if (!collection) return { title: "Collection not found", robots: { index: false } };
  return { title: collection.title, alternates: { canonical: `/collections/${id}` } };
}

export default function StoreCollectionPage({ params }: PageProps<"/s/[store]/collections/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Content params={params} />
    </Suspense>
  );
}

async function Content({ params }: { params: Params }) {
  const { store, id } = await params;
  const collection = await getStoreCollection(store, id);
  if (!collection) notFound();
  return (
    // The grid sizes itself from the store frame's width.
    <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-6">
      <h1 className="text-2xl font-bold">{collection.title}</h1>
      {collection.products.length ? (
        <StoreProductGrid>
          {collection.products.map((p, i) => (
            <ProductCard key={p.id} product={p} showStore={false} priority={i < 2} />
          ))}
        </StoreProductGrid>
      ) : (
        <p className="text-muted py-8 text-center text-sm">Nothing here just now.</p>
      )}
    </div>
  );
}
