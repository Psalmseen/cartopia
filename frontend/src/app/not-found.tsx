import { SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { ComingSoon } from "@/components/layout/coming-soon";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <main className="flex flex-1 flex-col justify-center">
      <ComingSoon icon={SearchX} title="We couldn't find that page">
        It may have been moved or removed.{" "}
        <Link href="/search" className="text-primary font-medium underline">
          Browse the marketplace
        </Link>
      </ComingSoon>
    </main>
  );
}
