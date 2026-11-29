"use client";

import { StorefrontEditor } from "@/components/seller/storefront/storefront-editor";
import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useMyStorefront } from "@/lib/storefront";

export default function SellerStorefrontPage() {
  const { data, error } = useMyStorefront();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return <StorefrontEditor key={data.slug} data={data} />;
}
