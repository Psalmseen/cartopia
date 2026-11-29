import type { Metadata } from "next";

import { SellerWizard } from "@/components/seller/seller-wizard";

export const metadata: Metadata = { title: "Become a seller" };

export default function SellerApplyPage() {
  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-8">
      <SellerWizard />
    </div>
  );
}
