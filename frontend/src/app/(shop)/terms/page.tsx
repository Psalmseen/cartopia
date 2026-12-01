import type { Metadata } from "next";

import { LegalPage } from "@/components/legal/legal-page";
import { legal } from "@/lib/legal";

export const metadata: Metadata = { title: "Terms of use", alternates: { canonical: "/terms" } };

export default function TermsPage() {
  return (
    <LegalPage title="Terms of use">
      <p>
        These terms apply when you use {legal.company} (&quot;we&quot;, &quot;us&quot;), a
        marketplace where independent sellers sell to buyers in Nigeria. By creating an account or
        placing an order you agree to them.
      </p>
      <h2>What we are</h2>
      <p>
        We provide the platform. Each product is sold by an independent seller, who is responsible
        for it, for describing it honestly and for delivering it. We help with payment, chat and
        resolving problems.
      </p>
      <h2>Your account</h2>
      <ul>
        <li>Give true details and keep your password private.</li>
        <li>You are responsible for what happens under your account.</li>
        <li>You must be at least 18, or use the site with a parent or guardian.</li>
      </ul>
      <h2>Buying</h2>
      <ul>
        <li>Prices are in naira. The total you see at checkout is what you pay.</li>
        <li>
          Payments are handled by Paystack. We do not see or store your card details. Money is held
          and released to the seller as the order progresses.
        </li>
        <li>
          Pre-order items are sourced after you pay. The seller will say how long they take, and you
          can cancel under our <a href="/returns">returns and refunds</a> rules.
        </li>
        <li>Orders can be paused or refused if we suspect fraud or abuse.</li>
      </ul>
      <h2>Selling</h2>
      <ul>
        <li>Sellers are approved by us and may be asked for identity and business documents.</li>
        <li>You may only list goods you are allowed to sell, and describe them truthfully.</li>
        <li>We charge a commission on completed sales, shown in your seller dashboard.</li>
        <li>
          We may suspend sellers who break these terms, sell prohibited goods or mislead buyers.
        </li>
      </ul>
      <h2>What you must not do</h2>
      <ul>
        <li>Sell counterfeit, stolen, illegal or unsafe goods.</li>
        <li>Take a sale off the platform to avoid paying fees, or harass other users.</li>
        <li>Try to break, overload or misuse the service.</li>
      </ul>
      <h2>Problems and disputes</h2>
      <p>
        If something goes wrong, first talk to the seller in chat, then open a dispute from your
        order. We will look at both sides and decide fairly.
      </p>
      <h2>Our responsibility</h2>
      <p>
        We work to keep the service running but cannot promise it will never be interrupted. To the
        extent the law allows, we are not liable for losses caused by a seller, a delivery company
        or a payment provider. Nothing here limits rights you have under Nigerian consumer law.
      </p>
      <h2>Changes and contact</h2>
      <p>
        We may update these terms and will tell you about important changes. Questions:{" "}
        <a href={`mailto:${legal.email}`}>{legal.email}</a>. {legal.company}, {legal.address}.
      </p>
    </LegalPage>
  );
}
