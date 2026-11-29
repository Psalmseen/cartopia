import { Search, ShieldCheck, UserRound } from "lucide-react";
import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { SearchBox } from "@/components/market/search-box";
import { SocialLinks } from "@/components/storefront/social-links";
import { STORE_FONTS, type StoreFont } from "@/lib/fonts";
import { marketplaceUrl } from "@/lib/storefront-host";
import type { StoreView } from "@/lib/storefront-types";
import { themeCss, type Brand } from "@/lib/theme";
import { cn } from "@/lib/utils";

export function StoreLogo({ store, className }: { store: StoreView; className?: string }) {
  return store.config.logo_url ? (
    // eslint-disable-next-line @next/next/no-img-element -- seller-uploaded logo from the API
    <img src={store.config.logo_url} alt="" className={cn("size-10 object-contain", className)} />
  ) : (
    <span
      aria-hidden
      className={cn(
        "bg-primary text-primary-foreground flex size-10 items-center justify-center rounded-md text-lg font-bold",
        className,
      )}
    >
      {store.store_name.slice(0, 1).toUpperCase()}
    </span>
  );
}

/** The seller's branded shell: theme tokens, header and footer around every storefront page.
 *  `preview` renders it inside the editor, without live search. */
export function StoreFrame({
  store,
  preview,
  children,
}: {
  store: StoreView;
  preview?: boolean;
  children: ReactNode;
}) {
  const brand = store.config.brand as Brand;
  const { content, social } = store.config;
  const searchPlaceholder = (
    <div className="border-border bg-surface-muted text-muted flex h-10 flex-1 items-center gap-2 rounded-full border px-3 text-sm">
      <Search className="size-4" aria-hidden /> Search this store
    </div>
  );

  return (
    <div
      className={cn(
        "store-theme bg-background text-foreground @container flex flex-col",
        preview ? "min-h-full" : "min-h-dvh",
      )}
      data-theme={brand.mode}
      style={{ fontFamily: STORE_FONTS[brand.font as StoreFont]?.family }}
    >
      {/* Safe: themeCss only emits values validated against a hex pattern or a fixed list. */}
      <style dangerouslySetInnerHTML={{ __html: themeCss(brand) }} />
      {content?.announcement && (
        <p className="bg-accent text-accent-foreground px-4 py-2 text-center text-sm font-medium">
          {content.announcement}
        </p>
      )}
      <header className={cn("border-border bg-surface z-40 border-b", !preview && "sticky top-0")}>
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <Link href="/" className="flex min-w-0 items-center gap-2.5">
            <StoreLogo store={store} />
            <span className="truncate text-lg font-bold">{store.store_name}</span>
          </Link>
          <nav aria-label="Store" className="ml-auto flex items-center gap-1 text-sm font-medium">
            <Link href="/search" className="hover:bg-surface-muted rounded-md px-3 py-2">
              Shop
            </Link>
            <Link href="/about" className="hover:bg-surface-muted rounded-md px-3 py-2">
              About
            </Link>
            <a
              href={marketplaceUrl("/account")}
              aria-label="My Cartopia account"
              className="hover:bg-surface-muted rounded-md p-2"
            >
              <UserRound className="size-5" aria-hidden />
            </a>
          </nav>
          <div className="flex w-full @3xl:order-none @3xl:ml-2 @3xl:w-72">
            {preview ? (
              searchPlaceholder
            ) : (
              <Suspense fallback={searchPlaceholder}>
                <SearchBox store={store.slug} />
              </Suspense>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">{children}</main>

      <footer className="border-border bg-surface mt-10 border-t">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-8">
          <div>
            <p className="font-semibold">{store.store_name}</p>
            <p className="text-muted text-sm">
              {store.city}, {store.state}
            </p>
          </div>
          <SocialLinks social={social} />
          <p className="border-border text-muted flex flex-wrap items-center gap-1.5 border-t pt-4 text-xs">
            <ShieldCheck className="size-4" aria-hidden /> Cartopia Buyer Protection ·
            <a href={marketplaceUrl("/")} className="hover:underline">
              Powered by <strong className="font-semibold">Cartopia</strong>
            </a>
          </p>
        </div>
      </footer>
    </div>
  );
}
