import type { Metadata } from "next";

import { LegalPage } from "@/components/legal/legal-page";
import { legal } from "@/lib/legal";

export const metadata: Metadata = {
  title: "Returns and refunds",
  alternates: { canonical: "/returns" },
};

export default function ReturnsPage() {
  return (
    <LegalPage title="Returns and refunds">
      <p>
        Buying from independent sellers should feel safe. This is how returns and refunds work on{" "}
        {legal.company}.
      </p>
      <h2>If it does not arrive or is not as described</h2>
      <ul>
        <li>Message the seller first from your order. Many problems are fixed quickly this way.</li>
        <li>
          If you cannot agree, open a dispute from the order. We hold the seller&apos;s payout while
          we look into it.
        </li>
        <li>If you are right, you get a refund to your original payment method.</li>
      </ul>
      <h2>Returns</h2>
      <ul>
        <li>
          Ask for a return from your order within the time the seller allows, and keep the item
          unused and in its packaging.
        </li>
        <li>The seller approves the return, or you can ask us to decide.</li>
        <li>Items that are damaged, wrong or faulty are returned at the seller&apos;s cost.</li>
      </ul>
      <h2>Cancelling</h2>
      <ul>
        <li>Orders can be cancelled before the seller ships them.</li>
        <li>
          Pre-order items can be cancelled until the seller confirms they have bought the stock.
          After that, the seller may keep a fair part for costs already spent.
        </li>
      </ul>
      <h2>How long refunds take</h2>
      <p>
        Once a refund is approved, it is sent through Paystack. Banks usually take a few working
        days to show it.
      </p>
      <p>
        Need help? <a href={`mailto:${legal.email}`}>{legal.email}</a>
      </p>
    </LegalPage>
  );
}
