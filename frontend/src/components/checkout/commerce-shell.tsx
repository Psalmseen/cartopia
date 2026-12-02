"use client";

import { SiteFooter } from "@/components/layout/site-footer";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { MergeCart } from "@/components/cart/cart-link";
import { BuyerTabBar } from "@/components/layout/buyer-tab-bar";
import { ShopHeader } from "@/components/layout/shop-header";
import { StoreLogo } from "@/components/storefront/store-frame";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { STORE_FONTS, type StoreFont } from "@/lib/fonts";
import { storeUrl } from "@/lib/storefront-host";
import { themeCss, type Brand } from "@/lib/theme";

/**
 * Cart and checkout live on the marketplace, where the buyer is signed in, so seller subdomains
 * never handle sessions or payments. With `?store=` they wear that store's brand (plan §5.14).
 */
function Branded({ slug, children }: { slug: string; children: ReactNode }) {
  const { data: store, isError } = useQuery({
    queryKey: ["storefront", slug],
    queryFn: () => unwrap(api.GET("/api/v1/storefronts/{slug}", { params: { path: { slug } } })),
  });
  if (isError) return <Marketplace>{children}</Marketplace>;
  if (!store) return <PageSpinner />;
  const brand = store.config.brand as Brand;
  return (
    <div
      className="store-theme bg-background text-foreground flex min-h-dvh flex-col"
      data-theme={brand.mode}
      data-testid="branded-checkout"
      style={{ fontFamily: STORE_FONTS[brand.font as StoreFont]?.family }}
    >
      {/* Safe: themeCss only emits validated colours and fixed values. */}
      <style dangerouslySetInnerHTML={{ __html: themeCss(brand) }} />
      <header className="border-border bg-surface border-b">
        <div className="mx-auto flex h-16 max-w-4xl items-center gap-3 px-4">
          <a href={storeUrl(store)} className="flex min-w-0 items-center gap-2.5">
            <ArrowLeft className="text-muted size-4" aria-hidden />
            <StoreLogo store={store} />
            <span className="truncate font-bold">{store.store_name}</span>
          </a>
          <MergeCart />
          <span className="text-muted ml-auto flex items-center gap-1.5 text-xs">
            <ShieldCheck className="text-success size-4" aria-hidden />
            Cartopia Buyer Protection
          </span>
        </div>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="text-muted border-border border-t py-4 text-center text-xs">
        Powered by <strong>Cartopia</strong>
      </footer>
    </div>
  );
}

function Marketplace({ children }: { children: ReactNode }) {
  return (
    <>
      <ShopHeader />
      <main className="flex-1">{children}</main>
      <SiteFooter />
      <Suspense>
        <BuyerTabBar />
      </Suspense>
    </>
  );
}

function Chooser({ children }: { children: ReactNode }) {
  const store = useSearchParams().get("store");
  return store ? <Branded slug={store}>{children}</Branded> : <Marketplace>{children}</Marketplace>;
}

export function CommerceShell({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Chooser>{children}</Chooser>
    </Suspense>
  );
}
