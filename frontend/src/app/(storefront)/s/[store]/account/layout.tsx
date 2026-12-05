import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AccountArea } from "@/components/account/account-area";

export const metadata: Metadata = { title: "My account", robots: { index: false } };

export default function StoreAccountLayout({ children }: { children: ReactNode }) {
  return <AccountArea>{children}</AccountArea>;
}
