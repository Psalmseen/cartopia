"use client";

import { use } from "react";

import { Thread } from "@/components/chat/thread";

export function ThreadRoute({ params }: { params: Promise<{ conversationId: string }> }) {
  const { conversationId } = use(params);
  return <Thread key={conversationId} id={conversationId} />;
}
