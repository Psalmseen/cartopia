import { BadgeCheck, HandCoins, MessagesSquare, PackageSearch, Share2, Wallet } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";

export const metadata: Metadata = {
  title: "Sell on Cartopia",
  description:
    "Turn your social media hustle into a proper store with chat, offers and protected payments.",
  alternates: { canonical: "/sell" },
};

const benefits = [
  { icon: PackageSearch, title: "List in-stock or pre-order", body: "Selling goods you source from a vendor? Let buyers request availability before they pay." },
  { icon: MessagesSquare, title: "Chat and negotiate", body: "Answer questions and accept, counter or decline offers without leaving the app." },
  { icon: Wallet, title: "Instalments that sell", body: "Approve 2-part payments so more buyers can afford your products." },
  { icon: HandCoins, title: "Get paid reliably", body: "Payments go through Paystack. Pre-order sellers get part of the money early to buy stock." },
  { icon: Share2, title: "Keep your social reach", body: "Share product links to WhatsApp and Instagram, then let the sale happen on Cartopia." },
  { icon: BadgeCheck, title: "Verified badge", body: "Verification builds trust with buyers who've never met you." },
]; // prettier-ignore

export default function SellLandingPage() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-12 px-4 py-10">
      <section className="flex flex-col items-start gap-5 sm:items-center sm:text-center">
        <span className="bg-accent-soft text-accent-soft-foreground rounded-full px-3 py-1 text-xs font-semibold">
          For sellers
        </span>
        <h1 className="max-w-2xl text-3xl font-bold tracking-tight text-balance sm:text-5xl">
          Turn your WhatsApp and Instagram sales into a real store
        </h1>
        <p className="text-muted max-w-xl text-lg">
          Stop losing buyers in DMs. Cartopia gives you a storefront, chat, price offers and
          protected payments, free to join.
        </p>
        <div className="flex flex-wrap gap-3">
          <Link href="/sell/apply" className={buttonVariants({ size: "lg" })}>
            Start selling
          </Link>
          <Link
            href="/login?next=/sell/apply"
            className={buttonVariants({ variant: "secondary", size: "lg" })}
          >
            I already have an account
          </Link>
        </div>
      </section>

      <section aria-labelledby="benefits">
        <h2 id="benefits" className="sr-only">
          Why sell on Cartopia
        </h2>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {benefits.map(({ icon: Icon, title, body }) => (
            <li key={title} className="border-border bg-surface shadow-card rounded-lg border p-5">
              <Icon className="text-primary mb-3 size-6" aria-hidden />
              <h3 className="font-semibold">{title}</h3>
              <p className="text-muted mt-1 text-sm">{body}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="bg-primary-soft rounded-xl p-6 sm:p-8">
        <h2 className="text-xl font-semibold">How it works</h2>
        <ol className="mt-4 grid gap-4 sm:grid-cols-3">
          {[
            ["Create your account", "Takes about a minute."],
            ["Add your store details and ID", "We verify every seller to keep buyers safe."],
            ["Get approved and list products", "Usually within 1-2 working days."],
          ].map(([title, body], i) => (
            <li key={title} className="flex gap-3">
              <span className="bg-primary text-primary-foreground flex size-8 shrink-0 items-center justify-center rounded-full font-semibold">
                {i + 1}
              </span>
              <span>
                <span className="block font-medium">{title}</span>
                <span className="text-muted block text-sm">{body}</span>
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
