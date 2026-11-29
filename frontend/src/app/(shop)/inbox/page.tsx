import { MessageCircle } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "@/components/layout/coming-soon";

export const metadata: Metadata = { title: "Inbox" };

export default function InboxPage() {
  return (
    <ComingSoon icon={MessageCircle} title="Chats are coming soon">
      Chat with sellers, confirm availability and make offers, all from your inbox.
    </ComingSoon>
  );
}
