import { BadgePercent, MessageCircle, ShieldCheck, Wallet } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { DepartmentStrip } from "@/components/market/department-strip";
import { HomeRails } from "@/components/market/home-rails";

import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const features = [
  {
    icon: MessageCircle,
    title: "Chat before you buy",
    body: "Ask the seller questions and confirm the item is available.",
  },
  {
    icon: BadgePercent,
    title: "Make an offer",
    body: "Negotiate prices on items marked negotiable, right in the chat.",
  },
  {
    icon: Wallet,
    title: "Pay in two",
    body: "Pay at least 60% now and the rest later, if the seller approves.",
  },
  {
    icon: ShieldCheck,
    title: "Protected payments",
    body: "Your money is held until you confirm you've received your order.",
  },
];

export const metadata: Metadata = { alternates: { canonical: "/" } };

export default function Home() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:py-8">
      <section className="bg-primary text-primary-foreground relative overflow-hidden rounded-xl px-6 py-10 sm:px-10 sm:py-14">
        <div className="relative z-10 flex max-w-xl flex-col gap-4">
          <h1 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">
            Shop from sellers you can chat with
          </h1>
          <p className="text-primary-foreground/85 text-base sm:text-lg">
            Confirm availability, negotiate the price and pay in instalments, all with your money
            protected until delivery.
          </p>
          <div className="flex flex-wrap gap-3 pt-2">
            <Link href="/search" className={buttonVariants({ variant: "accent", size: "lg" })}>
              Start shopping
            </Link>
            <Link
              href="/sell"
              className={cn(
                buttonVariants({ size: "lg" }),
                "border-primary-foreground/30 hover:bg-primary-foreground/10 border bg-transparent",
              )}
            >
              Sell on Cartopia
            </Link>
          </div>
        </div>
        <div
          aria-hidden
          className="bg-primary-foreground/10 absolute -top-16 -right-16 size-72 rounded-full"
        />
        <div
          aria-hidden
          className="bg-accent/30 absolute -right-4 -bottom-24 size-56 rounded-full"
        />
      </section>

      <DepartmentStrip />
      <HomeRails />

      <section aria-labelledby="why" className="flex flex-col gap-4">
        <h2 id="why" className="text-xl font-semibold">
          Why Cartopia
        </h2>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {features.map(({ icon: Icon, title, body }) => (
            <li key={title} className="border-border bg-surface shadow-card rounded-lg border p-5">
              <Icon className="text-primary mb-3 size-6" aria-hidden />
              <h3 className="font-semibold">{title}</h3>
              <p className="text-muted mt-1 text-sm">{body}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
