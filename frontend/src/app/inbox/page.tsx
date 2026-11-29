import { MessageCircle } from "lucide-react";

import { ComingSoon } from "@/components/layout/coming-soon";

export default function InboxPage() {
  return (
    <ComingSoon icon={MessageCircle} title="Your messages">
      Choose a conversation to read and reply.
    </ComingSoon>
  );
}
