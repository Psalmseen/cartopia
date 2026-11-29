import { Suspense } from "react";

import { ThreadRoute } from "@/components/chat/thread-route";
import { PageSpinner } from "@/components/ui/spinner";

export default function ConversationPage({ params }: PageProps<"/inbox/[conversationId]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <ThreadRoute params={params} />
    </Suspense>
  );
}
