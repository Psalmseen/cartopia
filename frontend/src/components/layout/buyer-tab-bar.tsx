"use client";

import { Home, MessageCircle, Search, User } from "lucide-react";

import { BottomTabBar } from "@/components/layout/bottom-tab-bar";
import { useMe } from "@/lib/auth";
import { useUnread } from "@/lib/chat";

export function BuyerTabBar() {
  const { data: me } = useMe();
  const { data: unread } = useUnread(!!me);
  return (
    <BottomTabBar
      tabs={[
        { href: "/", label: "Home", icon: Home, exact: true },
        { href: "/search", label: "Search", icon: Search },
        { href: "/inbox", label: "Inbox", icon: MessageCircle, badge: unread?.buying },
        { href: "/account", label: "Account", icon: User },
      ]}
    />
  );
}
