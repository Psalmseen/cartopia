"use client";

import { useParams } from "next/navigation";

import { ProductEditor } from "@/components/seller/products/product-editor";
import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useSellerProduct } from "@/lib/catalog";

export default function EditProductPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error } = useSellerProduct(id);
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  // Keyed by id so the form re-initialises when switching products.
  return <ProductEditor key={`${data.id}`} product={data} />;
}
