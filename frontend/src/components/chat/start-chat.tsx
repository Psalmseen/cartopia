"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { setPersona } from "@/lib/persona";

/** "Chat with seller" lands here: open the thread, then show it with the product attached. */
export function StartChat() {
  const router = useRouter();
  const params = useSearchParams();
  const seller = params.get("seller");
  const product = params.get("product");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!seller) return;
    let cancelled = false;
    unwrap(api.POST("/api/v1/conversations", { body: { seller_slug: seller } }))
      .then((c) => {
        if (cancelled) return;
        setPersona("buyer");
        const subject = product ? `?product=${encodeURIComponent(product)}` : "";
        router.replace(`/inbox/${c.id}${subject}`);
      })
      .catch((e) => !cancelled && setError(messageOf(e)));
    return () => {
      cancelled = true;
    };
  }, [seller, product, router]);

  if (error || !seller) {
    return (
      <Alert tone="danger" className="m-4" title={error ?? "Choose a store to chat with"}>
        <Link href="/search" className="underline">
          Keep shopping
        </Link>
      </Alert>
    );
  }
  return <PageSpinner />;
}
