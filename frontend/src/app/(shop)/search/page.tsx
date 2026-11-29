import { Search } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "@/components/layout/coming-soon";

export const metadata: Metadata = { title: "Search" };

export default function SearchPage() {
  return (
    <ComingSoon icon={Search} title="Search is on its way">
      Soon you&apos;ll be able to search every store on Cartopia and filter by price, location and
      more.
    </ComingSoon>
  );
}
