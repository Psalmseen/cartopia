"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { refreshSession } from "@/lib/api/client";
import { meKey, useMe } from "@/lib/auth";
import { addMessage, chatKeys, unreadKey, useUnread, type Message } from "@/lib/chat";
import { env } from "@/lib/env";
import { changedBy } from "@/lib/live-updates";
import { syncPush } from "@/lib/push";
import { setSocket, setTyping } from "@/lib/realtime";
import { isStorefrontHost } from "@/lib/storefront-host";

type LiveEvent =
  | { type: "ready" | "pong" | "notifications_read" }
  | { type: "notification"; notification: { url: string } }
  | { type: "message"; conversation_id: string; message: Message }
  | { type: "read"; conversation_id: string }
  | { type: "typing"; conversation_id: string };

/** Keeps one WebSocket open while signed in and folds live events into the query cache. */
function Connection() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const userId = me?.id;
  const unread = useUnread(!!userId);

  // Number on the installed app's icon.
  const badge = unread.data?.notifications ?? 0;
  useEffect(() => {
    if (!("setAppBadge" in navigator)) return;
    (badge ? navigator.setAppBadge(badge) : navigator.clearAppBadge()).catch(() => {});
  }, [badge]);

  useEffect(() => {
    if (!userId) return;
    syncPush().catch(() => {});
    let ws: WebSocket;
    let stopped = false;
    let attempts = 0;
    let hasConnected = false;
    let retry: ReturnType<typeof setTimeout>;
    let ping: ReturnType<typeof setInterval>;

    const refreshAll = () => {
      qc.invalidateQueries({ queryKey: chatKeys.all });
      qc.invalidateQueries({ queryKey: unreadKey });
      qc.invalidateQueries({ queryKey: ["notifications"] });
      for (const area of ["orders", "returns", "disputes"]) {
        qc.invalidateQueries({ queryKey: [area] });
      }
    };

    const handle = (event: LiveEvent) => {
      if (event.type === "ready") {
        attempts = 0;
        if (hasConnected) refreshAll(); // catch up on anything missed while disconnected
        hasConnected = true;
      } else if (event.type === "message") {
        addMessage(qc, event.conversation_id, event.message);
        if (!event.message.mine) setTyping(event.conversation_id, false);
        qc.invalidateQueries({ queryKey: chatKeys.lists });
        qc.invalidateQueries({ queryKey: unreadKey });
      } else if (event.type === "read") {
        qc.invalidateQueries({ queryKey: chatKeys.detail(event.conversation_id) });
        qc.invalidateQueries({ queryKey: chatKeys.lists });
        qc.invalidateQueries({ queryKey: unreadKey });
      } else if (event.type === "typing") {
        setTyping(event.conversation_id, true);
      } else if (event.type === "notification" || event.type === "notifications_read") {
        qc.invalidateQueries({ queryKey: ["notifications"] });
        qc.invalidateQueries({ queryKey: unreadKey });
        if (event.type === "notification") {
          for (const queryKey of changedBy(event.notification.url)) {
            qc.invalidateQueries({ queryKey });
          }
        }
      }
    };

    const connect = () => {
      clearTimeout(retry);
      ws = new WebSocket(`${env.apiUrl.replace(/^http/, "ws")}/api/v1/ws`);
      ws.onopen = () => {
        setSocket(ws);
        ping = setInterval(() => ws.send(JSON.stringify({ type: "ping" })), 25_000);
      };
      ws.onmessage = (e) => handle(JSON.parse(e.data));
      ws.onclose = async (e) => {
        clearInterval(ping);
        setSocket(null);
        if (stopped) return;
        // 4401: the access token expired. Renew the session, then reconnect.
        if (e.code === 4401 && !(await refreshSession())) {
          qc.invalidateQueries({ queryKey: meKey });
          return;
        }
        retry = setTimeout(connect, Math.min(30_000, 500 * 2 ** attempts++));
      };
    };

    // Phones suspend background tabs: reconnect as soon as the app is visible again.
    const onVisible = () => {
      if (document.visibilityState === "visible" && ws.readyState === WebSocket.CLOSED) connect();
    };
    document.addEventListener("visibilitychange", onVisible);
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      clearInterval(ping);
      document.removeEventListener("visibilitychange", onVisible);
      setSocket(null);
      ws.close();
    };
  }, [userId, qc]);

  return null;
}

/** Marketplace only: store sites don't hold a full signed-in session. */
export function Realtime() {
  const [enabled] = useState(
    () => typeof window !== "undefined" && !isStorefrontHost(window.location.host),
  );
  return enabled ? <Connection /> : null;
}
