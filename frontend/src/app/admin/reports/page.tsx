"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { MessageBubble } from "@/components/chat/message-bubble";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

type Status = "open" | "resolved";

function ReportDetail({ id }: { id: string }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const params = { path: { report_id: id } };
  const { data, error } = useQuery({
    queryKey: ["admin", "report", id],
    queryFn: () => unwrap(api.GET("/api/v1/admin/reports/{report_id}", { params })),
  });
  const resolve = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/reports/{report_id}/resolve", {
          params,
          body: { note: note.trim() },
        }),
      ),
    onSuccess: (detail) => {
      qc.setQueryData(["admin", "report", id], detail);
      qc.invalidateQueries({ queryKey: ["admin", "reports"] });
    },
  });
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <Spinner />;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-muted text-xs">
        Buyer messages are on the left, {data.store_name} on the right.
      </p>
      <ol
        aria-label="Reported conversation"
        className="bg-background border-border flex max-h-96 flex-col gap-2 overflow-y-auto rounded-md border p-3"
      >
        {data.messages.map((m) => (
          <MessageBubble key={m.id} message={m} own={m.from_seller} />
        ))}
      </ol>
      {data.status === "resolved" ? (
        <Alert tone="success" title="Resolved">
          {data.resolution_note}
        </Alert>
      ) : (
        <>
          {resolve.error && <Alert tone="danger">{messageOf(resolve.error)}</Alert>}
          <Field label="What did you decide?">
            <Textarea maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button
            className="self-start"
            disabled={note.trim().length < 3}
            loading={resolve.isPending}
            onClick={() => resolve.mutate()}
          >
            Mark resolved
          </Button>
        </>
      )}
    </div>
  );
}

export default function AdminReportsPage() {
  const [status, setStatus] = useState<Status>("open");
  const [openId, setOpenId] = useState<string | null>(null);
  const { data, isPending, error } = useQuery({
    queryKey: ["admin", "reports", status],
    queryFn: () => unwrap(api.GET("/api/v1/admin/reports", { params: { query: { status } } })),
  });

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Reported conversations</h1>
      <div role="tablist" className="border-border flex gap-1 border-b">
        {(["open", "resolved"] as const).map((s) => (
          <button
            key={s}
            role="tab"
            aria-selected={status === s}
            onClick={() => {
              setStatus(s);
              setOpenId(null);
            }}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium capitalize",
              status === s ? "border-primary text-primary" : "text-muted border-transparent",
            )}
          >
            {s}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {isPending ? (
        <Spinner />
      ) : !data?.length ? (
        <p className="text-muted py-10 text-center text-sm">No {status} reports.</p>
      ) : (
        data.map((r) => (
          <Card key={r.id}>
            <CardContent className="flex flex-col gap-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium">
                    {r.buyer_name} and {r.store_name}
                  </p>
                  <p className="text-muted text-sm">
                    <Badge tone="warning">
                      Reported by {r.reporter_is_seller ? "seller" : "buyer"}
                    </Badge>{" "}
                    {r.reporter_name} · {shortWhen(r.created_at)}
                  </p>
                  <p className="mt-1 text-sm">{r.reason}</p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  aria-expanded={openId === r.id}
                  onClick={() => setOpenId(openId === r.id ? null : r.id)}
                >
                  {openId === r.id ? "Close" : "Review"}
                </Button>
              </div>
              {openId === r.id && <ReportDetail id={r.id} />}
            </CardContent>
          </Card>
        ))
      )}
    </div>
  );
}
