"use client";

import { TriangleAlert } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { usePlatformStatus } from "@/lib/pilot";

/** On the checkout: why paying may not work right now, and when it's only a test. */
export function CheckoutNotice() {
  const { data } = usePlatformStatus();
  if (!data) return null;
  if (data.checkout_paused) {
    return (
      <Alert tone="warning" title="Checkout is paused for a short while">
        New orders can&apos;t be placed right now. Please try again soon. Your cart is safe.
      </Alert>
    );
  }
  if (data.payments_mode === "test") {
    return (
      <Alert tone="info" title="Test payments">
        This site is not taking real money yet. Orders here are for testing.
      </Alert>
    );
  }
  return null;
}

/** For the admin header: a strip you can't miss while payments are paused or only a test. */
export function AdminPaymentsStrip() {
  const { data } = usePlatformStatus();
  if (!data) return null;
  const paused = data.checkout_paused;
  const live = data.payments_mode === "live";
  return (
    <div
      role="status"
      className={
        paused
          ? "bg-danger text-danger-foreground"
          : live
            ? "bg-success text-white"
            : "bg-warning text-black"
      }
    >
      <p className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-1 text-sm font-medium">
        <TriangleAlert className="size-4 shrink-0" aria-hidden />
        {paused
          ? "Checkout is PAUSED: customers can't place new orders."
          : live
            ? "Payments are LIVE: real money moves."
            : "Payments are in TEST mode: no real money moves."}
      </p>
    </div>
  );
}
