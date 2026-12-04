"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { api, type Schemas } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";

type Settings = Schemas["SettingsIO"];

const FIELDS: [keyof Settings, string, string][] = [
  [
    "premium_price_naira",
    "Premium storefront price (₦ a month)",
    "For new subscriptions. 500 to 500,000.",
  ],
  [
    "premium_grace_days",
    "Premium grace (days)",
    "After a failed renewal, before Premium switches off. 0 to 14.",
  ],
  ["availability_response_hours", "Time to answer a request (hours)", "1 to 168."],
  ["offer_hours", "Offer lifetime (hours)", "1 to 168."],
  ["quote_hours", "Quote lifetime (hours)", "How long a price and its stock are held. 1 to 168."],
  [
    "sourcing_grace_days",
    "Pre-order grace (days)",
    "After the lead time, the buyer may cancel. 0 to 14.",
  ],
  ["early_release_pct", "Early release (%)", "Of money held, when a pre-order is bought. 0 to 80."],
  [
    "manual_initial_pct",
    "Paid up front when paying by hand (%)",
    "Of what a pre-order seller is owed, when the buyer pays. You can set it per seller. 0 to 100.",
  ],
  ["max_balance_days", "Longest time to pay a balance (days)", "7 to 30."],
  [
    "instalment_grace_hours",
    "Instalment grace (hours)",
    "After the due date, before cancelling. 0 to 168.",
  ],
  ["max_cancellation_fee_pct", "Highest cancellation fee (%)", "0 to 20."],
  [
    "dispute_response_hours",
    "Seller answers a problem report (hours)",
    "Or an admin steps in. 24 to 168.",
  ],
  ["dispute_buyer_days", "Buyer answers an offer or refusal (days)", "1 to 14."],
  ["replacement_days", "Send and confirm a replacement (days)", "For each step. 3 to 30."],
  ["return_response_hours", "Seller answers a return (hours)", "Or it's approved. 12 to 168."],
  ["return_ship_days", "Buyer sends a return (days)", "Or it's cancelled. 1 to 14."],
  ["return_receive_days", "Seller confirms arrival (days)", "Or an admin steps in. 3 to 30."],
  ["return_inspect_days", "Seller inspects a return (days)", "Or an admin steps in. 1 to 14."],
  ["return_appeal_days", "Buyer disputes an inspection (days)", "Or it closes. 1 to 14."],
  [
    "return_window_days",
    "Return window (days)",
    "After delivery, before the seller is paid. 7 to 30.",
  ],
  [
    "auto_confirm_days",
    "Auto-confirm delivery (days)",
    "After shipping, if the buyer says nothing. 3 to 30.",
  ],
  [
    "payment_expiry_minutes",
    "Unpaid order expiry (minutes)",
    "How long stock is held. 10 to 1440.",
  ],
];

function Form({ initial }: { initial: Settings }) {
  const qc = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(initial).map(([k, v]) => [k, String(v)])),
  );
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/admin/settings", {
          body: Object.fromEntries(
            Object.entries(values).map(([k, v]) => [k, Number(v)]),
          ) as Settings,
        }),
      ),
    onSuccess: (data) => qc.setQueryData(["admin", "settings"], data),
  });
  return (
    <Card>
      <CardContent>
        <form
          className="flex max-w-sm flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          {save.error && <Alert tone="danger">{messageOf(save.error)}</Alert>}
          {save.isSuccess && <Alert tone="success">Settings saved.</Alert>}
          {FIELDS.map(([key, label, hint]) => (
            <Field key={key} label={label} hint={hint}>
              <Input
                inputMode="numeric"
                value={values[key]}
                onChange={(e) => {
                  save.reset();
                  setValues((v) => ({ ...v, [key]: e.target.value.replace(/\D/g, "") }));
                }}
              />
            </Field>
          ))}
          <Button type="submit" loading={save.isPending} className="self-start">
            Save settings
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export default function SettingsPage() {
  const { data, error } = useQuery({
    queryKey: ["admin", "settings"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/settings")),
  });
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Platform settings</h1>
      <Form initial={data} />
    </div>
  );
}
