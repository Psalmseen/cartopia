import type { Metadata } from "next";

import { NotificationsArea } from "@/components/notifications/notifications-area";

export const metadata: Metadata = { title: "Notifications" };

export default function Layout({ children }: LayoutProps<"/notifications">) {
  return <NotificationsArea>{children}</NotificationsArea>;
}
