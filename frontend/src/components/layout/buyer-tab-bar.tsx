"use client";

import { Home, MessageCircle, Search, User } from "lucide-react";

import { BottomTabBar } from "@/components/layout/bottom-tab-bar";

export function BuyerTabBar() {
  return (
    <BottomTabBar
      tabs={[
        { href: "/", label: "Home", icon: Home, exact: true },
        { href: "/search", label: "Search", icon: Search },
        { href: "/inbox", label: "Inbox", icon: MessageCircle },
        { href: "/account", label: "Account", icon: User },
      ]}
    />
  );
}
