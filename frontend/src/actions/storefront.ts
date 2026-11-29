"use server";

import { updateTag } from "next/cache";
import { cookies } from "next/headers";

import { serverApiUrl } from "@/lib/server-api";

/** Expire the cached storefront right after publishing, so the seller sees changes at once.
 *  The tag comes from the API's answer about the signed-in seller, never from the caller. */
export async function refreshMyStorefront(): Promise<void> {
  const token = (await cookies()).get("cartopia_at")?.value;
  if (!token) return;
  const res = await fetch(`${serverApiUrl}/api/v1/seller/storefront`, {
    headers: { cookie: `cartopia_at=${token}` },
    cache: "no-store",
  });
  if (!res.ok) return;
  const { slug } = (await res.json()) as { slug: string };
  updateTag(`storefront:${slug}`);
}
