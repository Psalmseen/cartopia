"use client";

import { MapPin, Package, ShieldAlert, Star, UserCog, Undo2 } from "lucide-react";
import Link from "next/link";

import { Card } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { useMe } from "@/lib/auth";
import { marketplaceUrl } from "@/lib/storefront-host";

/** "My account" on a store's own address: orders and what goes with them. Profile, password and
 *  privacy settings stay on Cartopia, where the account lives. */
export function StoreAccountHome() {
  const { data: me } = useMe();
  if (!me) return <PageSpinner />;
  const tiles = [
    ["/account/orders", "My orders", Package],
    ["/account/reviews", "My reviews", Star],
    ["/account/returns", "My returns", Undo2],
    ["/account/disputes", "Problem reports", ShieldAlert],
    ["/account/addresses", "Addresses", MapPin],
  ] as const;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">My account</h1>
        <p className="text-muted text-sm">{me.full_name}</p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {tiles.map(([href, label, Icon]) => (
          <Link key={href} href={href}>
            <Card className="hover:bg-surface-muted flex items-center gap-3 p-4 font-medium">
              <Icon className="text-primary size-5" aria-hidden /> {label}
            </Card>
          </Link>
        ))}
      </div>
      <a
        href={marketplaceUrl("/account/settings")}
        className="text-muted hover:text-foreground flex items-center gap-2 text-sm underline"
      >
        <UserCog className="size-4" aria-hidden /> Profile, password and privacy settings
      </a>
    </div>
  );
}
