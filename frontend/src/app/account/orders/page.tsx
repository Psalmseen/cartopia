import type { Metadata } from "next";

import { OrderList } from "@/components/orders/order-list";

export const metadata: Metadata = { title: "My orders" };

export default function Page() {
  return <OrderList />;
}
