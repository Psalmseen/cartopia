import { SellerArea } from "@/components/layout/seller-area";

// Signed-in area: it deliberately waits for the session check before rendering, so opt out of
// Next's instant-navigation validation (which would otherwise warn in development).
export const instant = false;

export default function Layout({ children }: LayoutProps<"/seller">) {
  return <SellerArea>{children}</SellerArea>;
}
