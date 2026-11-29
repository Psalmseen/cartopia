import { BadgeCheck, MapPin } from "lucide-react";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { SocialLinks } from "@/components/storefront/social-links";
import { PageSpinner } from "@/components/ui/spinner";
import { getStorefront } from "@/lib/storefront-data";

export const metadata: Metadata = { title: "About", alternates: { canonical: "/about" } };

export default function StoreAboutPage({ params }: PageProps<"/s/[store]/about">) {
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
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5 px-4 py-10">
      <h1 className="text-2xl font-bold">About {store.store_name}</h1>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm font-medium">
        <span className="flex items-center gap-1.5">
          <BadgeCheck className="text-primary size-4" aria-hidden /> Verified seller
        </span>
        <span className="flex items-center gap-1.5">
          <MapPin className="text-primary size-4" aria-hidden /> {store.city}, {store.state}
        </span>
      </p>
      <p className="leading-relaxed whitespace-pre-line">
        {store.config.content?.about || "This seller hasn't added a description yet."}
      </p>
      <h2 className="mt-3 font-semibold">Get in touch</h2>
      <SocialLinks social={store.config.social} />
    </div>
  );
}
