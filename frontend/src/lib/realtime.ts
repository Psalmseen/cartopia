"use client";

import { useSyncExternalStore } from "react";

/** Shared handle on the live connection, and who is typing right now. */
let socket: WebSocket | null = null;
export const setSocket = (next: WebSocket | null) => {
  socket = next;
};

let lastTypingSent = 0;
export function sendTyping(conversationId: string) {
  if (socket?.readyState !== WebSocket.OPEN || Date.now() - lastTypingSent < 2000) return;
  lastTypingSent = Date.now();
  socket.send(JSON.stringify({ type: "typing", conversation_id: conversationId }));
}

const typing = new Map<string, ReturnType<typeof setTimeout>>();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function setTyping(conversationId: string, on: boolean) {
  clearTimeout(typing.get(conversationId));
  if (on) {
    typing.set(
      conversationId,
      setTimeout(() => setTyping(conversationId, false), 4000),
    );
  } else {
    typing.delete(conversationId);
  }
  emit();
}

export function useIsTyping(conversationId: string) {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => typing.has(conversationId),
    () => false,
  );
}
