import { Search } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/brand/logo";
import { PersonaSwitcher } from "@/components/layout/persona-switcher";
import { UserMenu } from "@/components/layout/user-menu";

export function ShopHeader() {
  return (
    <header className="border-border bg-surface/95 sticky top-0 z-40 border-b backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4">
        <Link href="/" aria-label="Cartopia home" className="shrink-0">
          <Logo className="hidden sm:inline-flex" />
          <Logo withText={false} className="sm:hidden" />
        </Link>
        {/* Search becomes functional in Phase 3 (plan §5.1). */}
        <form action="/search" role="search" className="relative flex-1">
          <Search
            className="text-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden
          />
          <input
            name="q"
            type="search"
            placeholder="Search products and stores"
            aria-label="Search"
            className="border-border bg-surface-muted placeholder:text-muted focus-visible:border-ring focus-visible:bg-surface h-10 w-full rounded-full border pr-4 pl-9 text-sm focus-visible:outline-none"
          />
        </form>
        <PersonaSwitcher className="hidden md:inline-flex" />
        <UserMenu />
      </div>
    </header>
  );
}
