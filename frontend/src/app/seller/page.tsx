"use client";

import {
  ArrowRight,
  MessageSquareQuote,
  Package,
  Palette,
  Receipt,
  Wallet,
  Settings,
  Star,
  Undo2,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";

import { VerificationBadge } from "@/components/seller/verification-badge";
import { Alert } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { useSellerProducts } from "@/lib/catalog";
import { useUnread } from "@/lib/chat";
import { formatNaira } from "@/lib/money";
import { useSales } from "@/lib/orders";
import { usePayouts } from "@/lib/payouts";
import { useMySellerProfile } from "@/lib/seller";
import { storefrontUrl } from "@/lib/storefront-host";

const stats = [
  { key: "products", label: "Live products", icon: Package },
  { key: "messages", label: "Unread messages", icon: MessageSquareQuote },
  { key: "orders", label: "Orders to fulfil", icon: Receipt },
  { key: "paid", label: "Paid out", icon: Wallet },
] as const;

const MORE = [
  ["/seller/requests", "Requests & offers", MessageSquareQuote],
  ["/seller/returns", "Returns", Undo2],
  ["/seller/disputes", "Problem reports", ShieldAlert],
  ["/seller/payouts", "Payouts", Wallet],
  ["/seller/reviews", "Reviews", Star],
  ["/seller/store-settings", "Store settings", Settings],
] as const;

export default function SellerDashboard() {
  const { data: profile, isPending } = useMySellerProfile();
  const { data: products } = useSellerProducts(null, "");
  const { data: sales } = useSales(null);
  const { data: payouts } = usePayouts();
  const { data: unread } = useUnread(true);
  const counts = products?.counts;
  const totalProducts = counts ? counts.active + counts.draft + counts.archived : 0;
  if (isPending) return <PageSpinner />;
  if (!profile) {
    return (
      <Alert tone="info" title="Finish setting up your store">
        <Link href="/sell/apply" className="underline">
          Continue your seller application
        </Link>
      </Alert>
    );
  }
  const status = profile.verification_status;
  const values: Record<(typeof stats)[number]["key"], string | number> = {
    products: counts?.active ?? 0,
    messages: unread?.selling ?? 0,
    orders:
      sales?.filter((o) => ["paid", "sourcing", "sourced", "processing"].includes(o.status))
        .length ?? 0,
    paid: formatNaira(payouts?.paid ?? 0),
  };

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">{profile.store_name}</h1>
        <VerificationBadge status={status} />
      </div>

      {status === "draft" && (
        <Alert tone="info" title="Your application isn't submitted yet">
          Add your store details and ID so we can verify you.{" "}
          <Link href="/sell/apply" className="font-medium underline">
            Continue application
          </Link>
        </Alert>
      )}
      {status === "pending" && (
        <Alert tone="warning" title="We're reviewing your application">
          This usually takes 1-2 working days. You can prepare your products in the meantime;
          they&apos;ll go live once you&apos;re verified.
        </Alert>
      )}
      {status === "rejected" && (
        <Alert tone="danger" title="Your application needs changes">
          <p>{profile.rejection_reason}</p>
          <Link href="/sell/apply" className="mt-1 inline-block font-medium underline">
            Update and resubmit
          </Link>
        </Alert>
      )}

      {/* These have no tab on a phone: the side menu only exists on wider screens. */}
      <nav aria-label="More" className="grid grid-cols-2 gap-2 md:hidden">
        {MORE.map(([href, label, Icon]) => (
          <Link
            key={href}
            href={href}
            className="border-border bg-surface flex items-center gap-2 rounded-lg border p-3 text-sm font-medium"
          >
            <Icon className="text-primary size-5 shrink-0" aria-hidden /> {label}
          </Link>
        ))}
      </nav>

      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {stats.map(({ key, label, icon: Icon }) => (
          <li key={label} className="border-border bg-surface shadow-card rounded-lg border p-4">
            <Icon className="text-muted size-5" aria-hidden />
            <p className="mt-3 text-2xl font-semibold tabular-nums">{values[key]}</p>
            <p className="text-muted text-sm">{label}</p>
          </li>
        ))}
      </ul>

      <Card>
        <CardHeader>
          <CardTitle>Your store website</CardTitle>
          <CardDescription className="break-all">
            {storefrontUrl(profile.slug).replace(/\/$/, "")}
            {status !== "verified" && " · goes live once you're verified"}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Link href="/seller/storefront" className={buttonVariants()}>
            <Palette aria-hidden /> Customise
          </Link>
          {status === "verified" && (
            <a
              href={storefrontUrl(profile.slug)}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants({ variant: "secondary" })}
            >
              Visit store
            </a>
          )}
        </CardContent>
      </Card>

      {totalProducts === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Next: add your first product</CardTitle>
            <CardDescription>
              List items you have in stock, or pre-order items buyers can request from you.
              {status !== "verified" && " Drafts go live once your store is verified."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Link href="/seller/products/new" className={buttonVariants()}>
              Add product <ArrowRight aria-hidden />
            </Link>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Your catalogue</CardTitle>
            <CardDescription>
              {counts?.active ?? 0} live · {counts?.draft ?? 0} drafts · {counts?.archived ?? 0}{" "}
              archived
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Link href="/seller/products" className={buttonVariants({ variant: "secondary" })}>
              Manage products
            </Link>
            <Link href="/seller/products/new" className={buttonVariants()}>
              Add product <ArrowRight aria-hidden />
            </Link>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
