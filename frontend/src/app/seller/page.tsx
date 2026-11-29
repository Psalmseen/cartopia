"use client";

import { ArrowRight, MessageSquareQuote, Package, Receipt, Wallet } from "lucide-react";
import Link from "next/link";

import { VerificationBadge } from "@/components/seller/verification-badge";
import { Alert } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { useMySellerProfile } from "@/lib/seller";

const stats = [
  { label: "Products", icon: Package },
  { label: "Open requests", icon: MessageSquareQuote },
  { label: "Orders", icon: Receipt },
  { label: "Paid out", icon: Wallet },
];

export default function SellerDashboard() {
  const { data: profile, isPending } = useMySellerProfile();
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

      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {stats.map(({ label, icon: Icon }) => (
          <li key={label} className="border-border bg-surface shadow-card rounded-lg border p-4">
            <Icon className="text-muted size-5" aria-hidden />
            <p className="mt-3 text-2xl font-semibold">0</p>
            <p className="text-muted text-sm">{label}</p>
          </li>
        ))}
      </ul>

      <Card>
        <CardHeader>
          <CardTitle>Next: add your first product</CardTitle>
          <CardDescription>
            List in-stock items or pre-order items buyers can request. Product listing arrives in
            the next update.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <span
            className={buttonVariants({ variant: "secondary" }) + " cursor-not-allowed opacity-60"}
          >
            Add product <ArrowRight aria-hidden />
          </span>
        </CardContent>
      </Card>
    </div>
  );
}
