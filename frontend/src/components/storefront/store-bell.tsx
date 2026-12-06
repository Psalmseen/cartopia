"use client";

import { Bell } from "lucide-react";
import Link from "next/link";

import { CountBadge } from "@/components/ui/count-badge";
import { useMe } from "@/lib/auth";
import { useHostStore } from "@/lib/host-store";
import { useNotifications } from "@/lib/notifications";

/** Messages and order updates about this store, with a count: only for a signed-in shopper, on
 *  the store's own address. */
export function StoreBell() {
  const store = useHostStore();
  const { data: me } = useMe();
  if (!store || !me) return null;
  return <BellWithCount store={store} />;
}

function BellWithCount({ store }: { store: string }) {
  const { data } = useNotifications(store);
  const unread = data?.unread ?? 0;
  return (
    <Link
      href="/notifications"
      aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
      className="hover:bg-surface-muted relative rounded-md p-2"
    >
      <Bell className="size-5" aria-hidden />
      <CountBadge count={unread} className="absolute -top-0.5 -right-0.5" />
    </Link>
  );
}
