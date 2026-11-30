"use client";

import { MapPin, Package, ShieldAlert, SlidersHorizontal, Star, Store, Undo2 } from "lucide-react";
import Link from "next/link";

import { ProfileForm } from "@/components/account/profile-form";
import { VerificationBadge } from "@/components/seller/verification-badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { useMe } from "@/lib/auth";

export default function AccountPage() {
  const { data: me } = useMe();
  if (!me) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold tracking-tight">My account</h1>
      <div className="grid grid-cols-2 gap-3">
        {(
          [
            ["/account/orders", "My orders", Package],
            ["/account/reviews", "My reviews", Star],
            ["/account/returns", "My returns", Undo2],
            ["/account/disputes", "Problem reports", ShieldAlert],
            ["/account/addresses", "Addresses", MapPin],
            ["/account/settings", "Privacy & suggestions", SlidersHorizontal],
          ] as const
        ).map(([href, label, Icon]) => (
          <Link key={href} href={href}>
            <Card className="hover:bg-surface-muted flex items-center gap-3 p-4 font-medium">
              <Icon className="text-primary size-5" aria-hidden /> {label}
            </Card>
          </Link>
        ))}
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Profile</CardTitle>
        </CardHeader>
        <CardContent>
          <ProfileForm me={me} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Store className="text-primary size-5" aria-hidden /> Selling
          </CardTitle>
          <CardDescription>
            {me.seller
              ? `Your store: ${me.seller.store_name}`
              : "Have something to sell? Open a store in a few minutes."}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          {me.seller ? (
            <>
              <VerificationBadge status={me.seller.verification_status} />
              <Link href="/seller" className={buttonVariants({ variant: "secondary" })}>
                Seller dashboard
              </Link>
            </>
          ) : (
            <Link href="/sell" className={buttonVariants()}>
              Start selling
            </Link>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
