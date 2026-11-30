"use client";

import {
  Inbox,
  LayoutDashboard,
  MessageSquareQuote,
  Package,
  Palette,
  Receipt,
  Settings,
  Wallet,
  type LucideIcon,
  Star,
  Undo2,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Logo } from "@/components/brand/logo";
import { BottomTabBar } from "@/components/layout/bottom-tab-bar";
import { PersonaSwitcher } from "@/components/layout/persona-switcher";
import { UserMenu } from "@/components/layout/user-menu";
import { HeaderAlerts } from "@/components/notifications/bell";
import { CountBadge } from "@/components/ui/count-badge";
import { useMe } from "@/lib/auth";
import { useUnread } from "@/lib/chat";
import { setPersona } from "@/lib/persona";
import { cn } from "@/lib/utils";

type NavItem = { href: string; label: string; icon: LucideIcon; soon?: boolean; exact?: boolean };

const NAV: NavItem[] = [
  { href: "/seller", label: "Dashboard", icon: LayoutDashboard, exact: true },
  { href: "/seller/products", label: "Products", icon: Package },
  { href: "/seller/storefront", label: "Storefront", icon: Palette },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/seller/requests", label: "Requests & offers", icon: MessageSquareQuote },
  { href: "/seller/orders", label: "Orders", icon: Receipt },
  { href: "/seller/returns", label: "Returns", icon: Undo2 },
  { href: "/seller/disputes", label: "Problem reports", icon: ShieldAlert },
  { href: "/seller/payouts", label: "Payouts", icon: Wallet },
  { href: "/seller/reviews", label: "Reviews", icon: Star },
  { href: "/seller/store-settings", label: "Store settings", icon: Settings },
];

export function SellerShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { data: me } = useMe();
  const { data: unread } = useUnread(!!me);
  // Entering the seller area means Selling mode, however the seller got here (e.g. a deep link).
  // Only on mount: the Shopping switch must be able to change it while leaving this area.
  useEffect(() => setPersona("seller"), []);
  return (
    <div className="flex min-h-dvh">
      <aside className="border-border bg-surface sticky top-0 hidden h-dvh w-64 shrink-0 flex-col border-r md:flex">
        <Link
          href="/seller"
          className="flex h-16 items-center px-5"
          aria-label="Cartopia seller dashboard"
        >
          <Logo />
        </Link>
        <nav aria-label="Seller" className="flex flex-1 flex-col gap-1 px-3 py-2">
          {NAV.map(({ href, label, icon: Icon, soon, exact }) => {
            const active = exact ? pathname === href : pathname.startsWith(href);
            const cls = cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium",
              active ? "bg-primary-soft text-primary-soft-foreground" : "text-muted",
              soon ? "cursor-default opacity-60" : "hover:bg-surface-muted hover:text-foreground",
            );
            const inner = (
              <>
                <Icon className="size-4" aria-hidden />
                {label}
                {soon && <span className="ml-auto text-[10px] font-semibold uppercase">Soon</span>}
                {href === "/inbox" && (
                  <CountBadge count={unread?.selling ?? 0} className="ml-auto" />
                )}
              </>
            );
            return soon ? (
              <span key={href} className={cls} aria-disabled>
                {inner}
              </span>
            ) : (
              <Link
                key={href}
                href={href}
                className={cls}
                aria-current={active ? "page" : undefined}
              >
                {inner}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-border bg-surface/95 sticky top-0 z-30 flex h-16 items-center gap-3 border-b px-4 backdrop-blur">
          <Link href="/seller" className="md:hidden" aria-label="Cartopia seller dashboard">
            <Logo withText={false} />
          </Link>
          <span className="hidden font-semibold min-[27rem]:inline md:hidden">Seller</span>
          <div className="ml-auto flex items-center gap-1.5 sm:gap-3">
            <PersonaSwitcher />
            <HeaderAlerts side="selling" />
            <UserMenu />
          </div>
        </header>
        <main className="pb-tabbar flex-1 px-4 py-6 sm:px-6">{children}</main>
      </div>
      <BottomTabBar
        tabs={[
          { href: "/seller", label: "Dashboard", icon: LayoutDashboard, exact: true },
          { href: "/seller/orders", label: "Orders", icon: Receipt },
          { href: "/seller/products", label: "Products", icon: Package },
          { href: "/inbox", label: "Inbox", icon: Inbox, badge: unread?.selling },
          { href: "/seller/storefront", label: "Store", icon: Palette },
        ]}
      />
    </div>
  );
}
