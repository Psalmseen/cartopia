"use client";

import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { VerificationBadge } from "@/components/seller/verification-badge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { useAdminSeller, useReviewSeller, useSetInitialPayout } from "@/lib/admin";
import { apiUrl } from "@/lib/api/client";
import { messageOf } from "@/lib/api/errors";
import { DOCUMENT_LABELS } from "@/lib/seller";

export default function AdminSellerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: s, error } = useAdminSeller(id);
  const review = useReviewSeller(id);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!s) return <PageSpinner />;

  const rows: [string, string | null][] = [
    ["Owner", `${s.owner_name} (${s.owner_email})`],
    ["Owner phone", s.owner_phone],
    ["Business phone", s.phone],
    ["Store link", `${s.slug}.cartopia.ng`],
    ["Business type", s.business_type === "individual" ? "Individual" : "Registered business"],
    ["CAC number", s.cac_number],
    ["Address", `${s.address}, ${s.city}, ${s.state}`],
    ["About", s.description],
  ];
  const missing = s.required_documents.filter((d) => !s.documents.some((x) => x.doc_type === d));

  return (
    <div className="flex flex-col gap-5">
      <Link
        href="/admin/sellers"
        className="text-muted hover:text-foreground inline-flex items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden /> All sellers
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">{s.store_name}</h1>
        <VerificationBadge status={s.verification_status} />
      </div>
      {review.error && <Alert tone="danger">{messageOf(review.error)}</Alert>}
      {s.rejection_reason && (
        <Alert tone="warning" title="Previous rejection reason">
          {s.rejection_reason}
        </Alert>
      )}

      <div className="grid gap-5 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="flex flex-col gap-3 text-sm">
              {rows
                .filter(([, v]) => v)
                .map(([k, v]) => (
                  <div key={k}>
                    <dt className="text-muted">{k}</dt>
                    <dd className="break-words">{v}</dd>
                  </div>
                ))}
            </dl>
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Documents</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            {missing.length > 0 && (
              <Alert tone="warning">
                Missing: {missing.map((d) => DOCUMENT_LABELS[d].title).join(", ")}
              </Alert>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              {s.documents.map((d) => {
                const url = apiUrl(`/api/v1/admin/sellers/${s.id}/documents/${d.id}/file`);
                return (
                  <figure key={d.id} className="border-border overflow-hidden rounded-md border">
                    {d.content_type.startsWith("image/") ? (
                      // eslint-disable-next-line @next/next/no-img-element -- private, cookie-authenticated file
                      <img
                        src={url}
                        alt={DOCUMENT_LABELS[d.doc_type].title}
                        className="bg-surface-muted aspect-[4/3] w-full object-contain"
                      />
                    ) : (
                      <div className="bg-surface-muted text-muted flex aspect-[4/3] items-center justify-center text-sm">
                        PDF document
                      </div>
                    )}
                    <figcaption className="flex items-center justify-between gap-2 p-3 text-sm">
                      <span className="font-medium">{DOCUMENT_LABELS[d.doc_type].title}</span>
                      <a
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-primary inline-flex items-center gap-1 hover:underline"
                      >
                        Open <ExternalLink className="size-3.5" aria-hidden />
                      </a>
                    </figcaption>
                  </figure>
                );
              })}
            </div>
          </CardContent>
        </Card>
      </div>

      <InitialPayout id={id} current={s.initial_payout_pct ?? null} />

      {s.verification_status === "pending" && (
        <Card>
          <CardContent className="flex flex-col gap-4">
            {rejecting ? (
              <>
                <Field
                  label="Reason for rejection"
                  hint="The seller sees this message. Say what they need to fix (at least 10 characters)."
                >
                  <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
                </Field>
                <div className="flex gap-3">
                  <Button
                    variant="danger"
                    loading={review.isPending}
                    disabled={reason.trim().length < 10}
                    onClick={() => review.mutate({ approve: false, reason: reason.trim() })}
                  >
                    Reject application
                  </Button>
                  <Button variant="ghost" onClick={() => setRejecting(false)}>
                    Cancel
                  </Button>
                </div>
              </>
            ) : (
              <div className="flex flex-wrap gap-3">
                <Button
                  loading={review.isPending}
                  disabled={missing.length > 0}
                  onClick={() => review.mutate({ approve: true })}
                >
                  Approve seller
                </Button>
                <Button variant="secondary" onClick={() => setRejecting(true)}>
                  Reject…
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

/** With payouts made by hand: how much of a pre-order is paid to this seller when the buyer pays. */
function InitialPayout({ id, current }: { id: string; current: number | null }) {
  const set = useSetInitialPayout(id);
  const [value, setValue] = useState(current === null ? "" : String(current));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Paid up front</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p className="text-muted text-sm">
          When payouts are made by hand, this share of a pre-order is paid to the seller as soon as
          the buyer pays. The rest follows after the buyer has the item. Leave it empty to use the
          platform default (Settings).
        </p>
        {set.error && <Alert tone="danger">{messageOf(set.error)}</Alert>}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const n = value.trim() === "" ? null : Number(value);
            if (n === null || (Number.isInteger(n) && n >= 0 && n <= 100)) set.mutate(n);
          }}
        >
          <Field label="Percent (0 to 100)">
            <Input
              inputMode="numeric"
              className="w-28"
              value={value}
              placeholder="Default"
              onChange={(e) => setValue(e.target.value.replace(/\D/g, "").slice(0, 3))}
            />
          </Field>
          <Button type="submit" loading={set.isPending}>
            Save
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
