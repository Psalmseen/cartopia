import type { Metadata } from "next";

import { InboxArea } from "@/components/chat/inbox-area";

export const metadata: Metadata = { title: "Inbox" };

export default function Layout({ children }: LayoutProps<"/inbox">) {
  return <InboxArea>{children}</InboxArea>;
}
