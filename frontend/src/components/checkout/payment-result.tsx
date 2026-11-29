"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { cartKey } from "@/lib/cart";
import { payAgain } from "@/lib/orders";

/** Where the payment page sends the buyer back. The API confirms with the provider: nothing in
 *  the address bar is trusted. */
export function PaymentResult() {
  const reference = useSearchParams().get("reference") ?? "";
  const qc = useQueryClient();
  const [retryError, setRetryError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const { data, error } = useQuery({
    queryKey: ["payment", reference],
    enabled: !!reference,
    // Keep checking while the provider hasn't settled it.
    refetchInterval: (q) =>
      q.state.data?.status === "pending" &&
      q.state.data.order_status !== "cancelled" &&
      q.state.dataUpdateCount < 10
        ? 3000
        : false,
    queryFn: () =>
      unwrap(api.GET("/api/v1/payments/{reference}", { params: { path: { reference } } })),
  });
  const status = data?.order_status;
  useEffect(() => {
    if (status === "paid") qc.invalidateQueries({ queryKey: cartKey });
  }, [status, qc]);

  if (!reference || error) {
    return (
      <Alert tone="danger" className="m-4">
        {error ? messageOf(error) : "No payment to show."}
      </Alert>
    );
  }
  if (!data) return <PageSpinner />;

  const balance = data.purpose === "balance";
  // A balance belongs to an order that's already paid in part, so look at the payment itself.
  const paid = data.order_status === "paid" && (!balance || data.status === "success");
  const failed = data.status === "failed";
  const cancelled = data.order_status === "cancelled";
  const Icon = paid ? CheckCircle2 : failed || cancelled ? XCircle : Clock;

  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-4 px-4 py-16 text-center">
      <Icon
        className={`size-14 ${paid ? "text-success" : failed || cancelled ? "text-danger" : "text-warning"}`}
        aria-hidden
      />
      <h1 className="text-2xl font-bold">
        {paid
          ? "Payment received"
          : cancelled
            ? "This order was cancelled"
            : failed
              ? "Payment didn't go through"
              : "Waiting for your payment"}
      </h1>
      <p className="text-muted text-sm">
        {paid
          ? balance
            ? `Order ${data.order_reference} is now fully paid.`
            : data.purpose === "first"
              ? `Order ${data.order_reference} is confirmed. Pay the balance from your order page.`
              : `Order ${data.order_reference} is confirmed. We hold your money until you receive it.`
          : cancelled
            ? "If you were charged, the money is being returned to your original payment method."
            : balance
              ? `The balance on ${data.order_reference} isn't paid yet. Try again from the order.`
              : `Order ${data.order_reference} isn't paid yet. Your items are held for a short while.`}
      </p>
      {retryError && <Alert tone="danger">{retryError}</Alert>}
      <div className="flex flex-wrap justify-center gap-2">
        {data.order_status === "pending_payment" && (
          <Button
            loading={retrying}
            onClick={async () => {
              setRetrying(true);
              try {
                window.location.assign((await payAgain(data.order_id)).payment_url);
              } catch (e) {
                setRetryError(messageOf(e));
                setRetrying(false);
              }
            }}
          >
            Try payment again
          </Button>
        )}
        <Link
          href={`/account/orders/${data.order_id}`}
          className={buttonVariants({ variant: paid ? "primary" : "secondary" })}
        >
          View order
        </Link>
      </div>
    </div>
  );
}
