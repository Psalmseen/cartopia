import { Store } from "lucide-react";

import { ComingSoon } from "@/components/layout/coming-soon";
import { marketplaceUrl } from "@/lib/storefront-host";

export default function StoreNotFound() {
  return (
    <ComingSoon icon={Store} title="This page isn't available">
      The store or product may not exist, or the store isn&apos;t open yet.{" "}
      <a href={marketplaceUrl("/")} className="text-primary font-medium underline">
        Browse Cartopia
      </a>
    </ComingSoon>
  );
}
