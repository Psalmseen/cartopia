import type { Metadata } from "next";

import { CommerceShell } from "@/components/checkout/commerce-shell";

export const metadata: Metadata = { title: "Cart" };

export default function Layout({ children }: LayoutProps<"/cart">) {
  return <CommerceShell>{children}</CommerceShell>;
}
