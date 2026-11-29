"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { Spinner } from "@/components/ui/spinner";
import { api, type Schemas } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { shortWhen } from "@/lib/time";

type Scope = Schemas["CommissionScope"];

export default function CommissionPage() {
  const qc = useQueryClient();
  const [scope, setScope] = useState<Scope>("global");
  const [target, setTarget] = useState("");
  const [percent, setPercent] = useState("");
  const [flat, setFlat] = useState<number | null>(null);
  const rules = useQuery({
    queryKey: ["admin", "commission"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/commission-rules")),
  });
  const targets = useQuery({
    queryKey: ["admin", "commission-targets", scope],
    enabled: scope !== "global",
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/commission-targets", { params: { query: { scope } } })),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin", "commission"] });
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/commission-rules", {
          body: {
            scope,
            target_id: scope === "global" ? null : target,
            percent: Number(percent),
            flat_fee: flat ?? 0,
          },
        }),
      ),
    onSuccess: () => {
      refresh();
      setPercent("");
      setFlat(null);
    },
  });
  const end = useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.DELETE("/api/v1/admin/commission-rules/{rule_id}", {
          params: { path: { rule_id: id } },
        }),
      ),
    onSuccess: refresh,
  });
  const valid =
    percent !== "" &&
    Number(percent) >= 0 &&
    Number(percent) <= 50 &&
    (scope === "global" || !!target);
  const error = rules.error ?? save.error ?? end.error;

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Commission</h1>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Set a rate</CardTitle>
          <CardDescription>
            A seller rate wins over a category rate, which wins over the default. Past orders keep
            the rate they were placed with.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (valid) save.mutate();
            }}
          >
            <Field label="Applies to">
              <Select
                value={scope}
                onChange={(e) => {
                  setScope(e.target.value as Scope);
                  setTarget("");
                }}
              >
                <option value="global">Everything (default)</option>
                <option value="category">A category</option>
                <option value="seller">A seller</option>
              </Select>
            </Field>
            {scope !== "global" && (
              <Field label={scope === "category" ? "Category" : "Seller"}>
                <Select value={target} onChange={(e) => setTarget(e.target.value)}>
                  <option value="">Choose</option>
                  {targets.data?.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            <Field label="Percentage" hint="0 to 50">
              <Input
                inputMode="decimal"
                value={percent}
                onChange={(e) => setPercent(e.target.value)}
              />
            </Field>
            <Field label="Flat fee per item line" optional>
              <MoneyInput value={flat} onChange={setFlat} />
            </Field>
            <Button type="submit" className="self-end" disabled={!valid} loading={save.isPending}>
              Save rate
            </Button>
          </form>
        </CardContent>
      </Card>
      {!rules.data ? (
        <Spinner />
      ) : (
        <Card className="divide-border divide-y">
          {!rules.data.length && (
            <p className="text-muted p-4 text-sm">No rates set: Cartopia takes no commission.</p>
          )}
          {rules.data.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center gap-3 p-4 text-sm">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{r.target_name}</p>
                <p className="text-muted">
                  {Number(r.percent)}%{r.flat_fee ? ` + ${formatNaira(r.flat_fee)}` : ""} · from{" "}
                  {shortWhen(r.created_at)}
                  {r.ended_at && ` to ${shortWhen(r.ended_at)}`}
                </p>
              </div>
              {r.ended_at ? (
                <Badge>Past</Badge>
              ) : (
                <>
                  <Badge tone="success">Active</Badge>
                  <Button size="sm" variant="ghost" onClick={() => end.mutate(r.id)}>
                    End
                  </Button>
                </>
              )}
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
