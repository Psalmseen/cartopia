import type { Metadata } from "next";
import type { ReactNode } from "react";

import { StoreSignedIn } from "@/components/storefront/store-signed-in";

export const metadata: Metadata = { title: "Notifications", robots: { index: false } };

export default function StoreNotificationsLayout({ children }: { children: ReactNode }) {
  return <StoreSignedIn>{children}</StoreSignedIn>;
}
