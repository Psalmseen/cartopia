"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { usePolicies, useSavePolicies } from "@/lib/deals";
import type { Schemas } from "@/lib/api/client";

function Instalments({ policies }: { policies: Schemas["PoliciesOut"] }) {
  const [value, setValue] = useState(String(policies.cancellation_fee_pct));
  const save = useSavePolicies();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Instalments</CardTitle>
        <CardDescription>
          You approve each buyer&apos;s request to pay in two parts. If they don&apos;t pay the
          balance, they&apos;re refunded less this fee, which they agree to before paying.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex max-w-sm flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate(Number(value));
          }}
        >
          {save.error && <Alert tone="danger">{messageOf(save.error)}</Alert>}
          {save.isSuccess && <Alert tone="success">Saved.</Alert>}
          {policies.applied_fee_pct < policies.cancellation_fee_pct && (
            <Alert tone="warning">
              The platform now caps this at {policies.max_cancellation_fee_pct}%, so new orders use{" "}
              {policies.applied_fee_pct}%.
            </Alert>
          )}
          <Field
            label="Cancellation fee (% of the order)"
            hint={`0 to ${policies.max_cancellation_fee_pct}. Orders already placed keep their fee.`}
          >
            <Input
              inputMode="numeric"
              value={value}
              onChange={(e) => {
                save.reset();
                setValue(e.target.value.replace(/\D/g, ""));
              }}
            />
          </Field>
          <Button type="submit" className="self-start" disabled={!value} loading={save.isPending}>
            Save
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

export default function StoreSettingsPage() {
  const { data, error } = usePolicies();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Store settings</h1>
      <Instalments policies={data} />
    </div>
  );
}
