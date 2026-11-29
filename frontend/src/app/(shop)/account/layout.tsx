import { AccountArea } from "@/components/account/account-area";

// Signed-in area: it deliberately waits for the session check before rendering, so opt out of
// Next's instant-navigation validation (which would otherwise warn in development).
export const instant = false;

export default function Layout({ children }: LayoutProps<"/account">) {
  return <AccountArea>{children}</AccountArea>;
}
