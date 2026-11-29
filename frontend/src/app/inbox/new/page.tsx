import { Suspense } from "react";

import { StartChat } from "@/components/chat/start-chat";
import { PageSpinner } from "@/components/ui/spinner";

export default function NewChatPage() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <StartChat />
    </Suspense>
  );
}
