import type { Metadata } from "next";

import { LegalPage } from "@/components/legal/legal-page";
import { legal } from "@/lib/legal";

export const metadata: Metadata = {
  title: "Privacy policy",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy policy">
      <p>
        {legal.company} respects your privacy and handles personal data in line with the Nigeria
        Data Protection Act 2023. This explains what we collect and why.
      </p>
      <h2>What we collect</h2>
      <ul>
        <li>Account details: name, email, phone number and password (stored only as a hash).</li>
        <li>Delivery addresses and your order history.</li>
        <li>Messages and offers you send through the app.</li>
        <li>
          For sellers: store details, and identity and business documents used to verify you, plus
          payout bank details.
        </li>
        <li>Basic technical data, such as device type and errors, to keep the service working.</li>
      </ul>
      <h2>Why we use it</h2>
      <ul>
        <li>To run your account, take payments, deliver orders and handle disputes.</li>
        <li>To verify sellers and prevent fraud.</li>
        <li>To send order updates and, if you allow, notifications.</li>
        <li>To meet legal duties.</li>
      </ul>
      <h2>Who sees it</h2>
      <p>
        Sellers see what they need to fulfil your order, such as your name, delivery address and
        phone. We share data with service providers who help us run the site, such as Paystack for
        payments and our email, hosting and storage providers. We do not sell your data.
      </p>
      <h2>How long we keep it</h2>
      <p>
        We keep account and order records while your account is open and for as long as the law
        requires for tax and disputes. Seller identity documents are kept only as long as needed to
        verify and protect the marketplace.
      </p>
      <h2>Your rights</h2>
      <p>
        You can ask to see, correct or delete your data, or object to how we use it. Write to{" "}
        <a href={`mailto:${legal.email}`}>{legal.email}</a>. You may also complain to the Nigeria
        Data Protection Commission.
      </p>
      <h2>Security</h2>
      <p>
        We use encrypted connections and limit who can reach personal data. No service is perfectly
        secure, so please use a strong, unique password.
      </p>
      <p>
        {legal.company}, {legal.address}.
      </p>
    </LegalPage>
  );
}
