import type { Metadata } from "next";
import type { ReactNode } from "react";

import { StoreInboxArea } from "@/components/storefront/store-inbox-area";

export const metadata: Metadata = { title: "Messages", robots: { index: false } };

export default function StoreInboxLayout({ children }: { children: ReactNode }) {
  return <StoreInboxArea>{children}</StoreInboxArea>;
}
