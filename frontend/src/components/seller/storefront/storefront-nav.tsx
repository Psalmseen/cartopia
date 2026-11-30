"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const TABS = [
  ["/seller/storefront", "Design"],
  ["/seller/storefront/domain", "Domain"],
  ["/seller/storefront/plan", "Plan & billing"],
] as const;

export function StorefrontNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Storefront" className="border-border flex gap-1 overflow-x-auto border-b">
      {TABS.map(([href, label]) => (
        <Link
          key={href}
          href={href}
          aria-current={pathname === href ? "page" : undefined}
          className={cn(
            "-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium",
            pathname === href
              ? "border-primary text-foreground"
              : "text-muted hover:text-foreground border-transparent",
          )}
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}
