import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { StoreClient } from "@/components/storefront/store-client";
import { StoreFrame } from "@/components/storefront/store-frame";
import { PageSpinner } from "@/components/ui/spinner";
import { getStorefront } from "@/lib/storefront-data";
import { storefrontUrl } from "@/lib/storefront-host";
import { buildTheme, type Brand } from "@/lib/theme";

export async function generateMetadata({ params }: LayoutProps<"/s/[store]">): Promise<Metadata> {
  const { store: slug } = await params;
  const store = await getStorefront(slug);
  if (!store) return { title: "Store not found", robots: { index: false } };
  const { content, banner_url } = store.config;
  const description = (
    content?.tagline ||
    content?.about ||
    `Shop ${store.store_name} in ${store.city}, ${store.state}.`
  ).slice(0, 200);
  const icon = (size: number) => `/api/v1/storefronts/${slug}/icon/${size}.png`;
  const image = banner_url ?? storefrontUrl(slug, icon(512));
  return {
    metadataBase: new URL(storefrontUrl(slug)),
    title: { default: store.store_name, template: `%s · ${store.store_name}` },
    description,
    applicationName: store.store_name,
    appleWebApp: { capable: true, title: store.store_name },
    icons: { icon: icon(192), apple: icon(180) },
    openGraph: {
      type: "website",
      siteName: store.store_name,
      title: store.store_name,
      description,
      images: [image],
    },
  };
}

export default function StoreLayout({ children, params }: LayoutProps<"/s/[store]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Shell params={params}>{children}</Shell>
    </Suspense>
  );
}

async function Shell({
  params,
  children,
}: {
  params: Promise<{ store: string }>;
  children: ReactNode;
}) {
  const { store: slug } = await params;
  const store = await getStorefront(slug);
  if (!store) notFound();
  const theme = buildTheme(store.config.brand as Brand);
  const dark = store.config.brand?.mode === "dark";
  return (
    <StoreFrame store={store}>
      <StoreClient slug={slug} themeColor={(dark ? theme.dark : theme.light).primary} />
      {children}
    </StoreFrame>
  );
}
