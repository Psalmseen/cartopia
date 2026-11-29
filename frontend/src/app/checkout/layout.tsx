import type { Metadata } from "next";

import { CheckoutArea } from "@/components/checkout/checkout-area";

export const metadata: Metadata = { title: "Checkout" };

export default function Layout({ children }: LayoutProps<"/checkout">) {
  return <CheckoutArea>{children}</CheckoutArea>;
}
