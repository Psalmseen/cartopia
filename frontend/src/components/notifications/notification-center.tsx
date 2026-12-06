"use client";

import { BadgeCheck, Bell, MessageCircle, Package } from "lucide-react";
import Link from "next/link";

import { NotificationSettings } from "@/components/notifications/settings";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useHostStore } from "@/lib/host-store";
import { useMarkNotificationsRead, useNotifications } from "@/lib/notifications";
import { marketplaceUrl } from "@/lib/storefront-host";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

export function NotificationCenter() {
  // On a store's own address: only what concerns that store.
  const store = useHostStore() ?? undefined;
  const { data, isPending, error } = useNotifications(store);
  const markRead = useMarkNotificationsRead(store);

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5 px-4 py-6">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight">Notifications</h1>
        {!!data?.unread && (
          <Button
            size="sm"
            variant="ghost"
            loading={markRead.isPending}
            onClick={() => markRead.mutate(undefined)}
          >
            Mark all read
          </Button>
        )}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {isPending ? (
        <Spinner />
      ) : !data?.items.length ? (
        <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
          <Bell className="size-8" aria-hidden />
          {store
            ? "Nothing yet. Messages and updates about your orders here appear in this list."
            : "Nothing yet. Messages and store updates appear here."}
        </Card>
      ) : (
        <Card className="divide-border divide-y overflow-hidden">
          <ul aria-label="Notifications" className="divide-border divide-y">
            {data.items.map((n) => {
              const Icon =
                n.category === "chat"
                  ? MessageCircle
                  : n.category === "orders"
                    ? Package
                    : BadgeCheck;
              return (
                <li key={n.id}>
                  <Link
                    href={n.url}
                    onClick={() => !n.read && markRead.mutate([n.id])}
                    className={cn(
                      "hover:bg-surface-muted flex gap-3 p-4",
                      !n.read && "bg-primary-soft",
                    )}
                  >
                    <Icon className="text-primary mt-0.5 size-5 shrink-0" aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className={cn("block text-sm", !n.read && "font-semibold")}>
                        {n.title}
                        {n.count > 1 && <span className="text-muted"> · {n.count} new</span>}
                      </span>
                      <span className="text-muted line-clamp-2 text-sm">{n.body}</span>
                    </span>
                    <span className="text-muted shrink-0 text-xs">{shortWhen(n.updated_at)}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
      {store ? (
        <a
          href={marketplaceUrl("/notifications")}
          className="text-muted hover:text-foreground text-sm underline"
        >
          Email and push settings
        </a>
      ) : (
        <NotificationSettings />
      )}
    </div>
  );
}
