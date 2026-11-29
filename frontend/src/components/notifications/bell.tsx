"use client";

import { Bell, MessageCircle } from "lucide-react";
import Link from "next/link";

import { CountBadge } from "@/components/ui/count-badge";
import { useMe } from "@/lib/auth";
import { useUnread } from "@/lib/chat";
import { cn } from "@/lib/utils";

/** Header shortcuts to messages and notifications, with unread counts. */
export function HeaderAlerts({ side }: { side: "buying" | "selling" }) {
  const { data: me } = useMe();
  const { data: unread } = useUnread(!!me);
  if (!me) return null;
  const items = [
    {
      href: "/inbox",
      label: "Inbox",
      icon: MessageCircle,
      count: unread?.[side] ?? 0,
      // Phones have the inbox in the bottom tab bar.
      className: "hidden md:flex",
    },
    {
      href: "/notifications",
      label: "Notifications",
      icon: Bell,
      count: unread?.notifications ?? 0,
      className: "flex",
    },
  ];
  return (
    <div className="flex items-center">
      {items.map(({ href, label, icon: Icon, count, className }) => (
        <Link
          key={href}
          href={href}
          aria-label={count ? `${label}, ${count} unread` : label}
          className={cn("hover:bg-surface-muted relative rounded-full p-2", className)}
        >
          <Icon className="size-5" aria-hidden />
          <CountBadge count={count} className="absolute -top-0.5 -right-0.5" />
        </Link>
      ))}
    </div>
  );
}
