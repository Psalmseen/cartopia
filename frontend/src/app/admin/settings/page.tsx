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
