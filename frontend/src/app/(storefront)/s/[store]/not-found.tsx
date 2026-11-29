import { SearchX } from "lucide-react";
import Link from "next/link";

import { ComingSoon } from "@/components/layout/coming-soon";

export default function StorePageNotFound() {
  return (
    <ComingSoon icon={SearchX} title="We couldn't find that">
      It may have been sold out or removed.{" "}
      <Link href="/search" className="text-primary font-medium underline">
        See everything in this store
      </Link>
    </ComingSoon>
  );
}
