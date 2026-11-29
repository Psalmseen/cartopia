"use client";

import { useEffect } from "react";

import { track } from "@/lib/track";

/** Browser-only extras for a storefront: brand the browser toolbar and record the visit. */
export function StoreClient({ slug, themeColor }: { slug: string; themeColor: string }) {
  useEffect(() => {
    document
      .querySelectorAll('meta[name="theme-color"]')
      .forEach((meta) => meta.setAttribute("content", themeColor));
  }, [themeColor]);

  useEffect(() => {
    track({ type: "view_store", properties: { store: slug } });
  }, [slug]);

  return null;
}
