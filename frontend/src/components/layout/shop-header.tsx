import Link from "next/link";
import { Suspense } from "react";

import { Logo } from "@/components/brand/logo";
import { CartLink } from "@/components/cart/cart-link";
import { PersonaSwitcher } from "@/components/layout/persona-switcher";
import { SearchBox } from "@/components/market/search-box";
import { HeaderAlerts } from "@/components/notifications/bell";
import { UserMenu } from "@/components/layout/user-menu";

export function ShopHeader() {
  return (
    <header className="border-border bg-surface/95 sticky top-0 z-40 border-b backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4">
        <Link href="/" aria-label="Cartopia home" className="shrink-0">
          <Logo className="hidden sm:inline-flex" />
          <Logo withText={false} className="sm:hidden" />
        </Link>
        <Suspense fallback={<div className="bg-surface-muted h-10 flex-1 rounded-full" />}>
          <SearchBox />
        </Suspense>
        <PersonaSwitcher className="hidden md:inline-flex" />
        <CartLink />
        <HeaderAlerts side="buying" />
        <UserMenu />
      </div>
    </header>
  );
}
