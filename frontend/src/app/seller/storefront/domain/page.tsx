"use client";

import { Check, Copy, ExternalLink, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useDomainActions, useMyDomain, type SellerDomain } from "@/lib/storefront";

const STATUS = {
  pending_dns: ["warning", "Waiting for DNS"],
  active: ["success", "Connected"],
  failed: ["danger", "Not working"],
} as const;

export default function DomainPage() {
  const { data, error } = useMyDomain();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return <Domain data={data} />;
}

function Domain({ data }: { data: SellerDomain }) {
  const { connect, verify, remove } = useDomainActions();
  const [hostname, setHostname] = useState("");
  const [removing, setRemoving] = useState(false);
  const domain = data.domain;
  const failed = connect.error ?? verify.error ?? remove.error;

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Your own domain</h1>
      {failed && <Alert tone="danger">{messageOf(failed)}</Alert>}
      {!data.premium && (
        <Alert tone="info" title="Your own domain is part of Premium">
          <div className="flex flex-col items-start gap-2">
            {domain && `${domain.hostname} is saved and will work again when you subscribe.`}
            <Link
              href="/seller/storefront/plan"
              className={buttonVariants({ size: "sm", variant: "secondary" })}
            >
              <Sparkles aria-hidden /> See Premium
            </Link>
          </div>
        </Alert>
      )}
      {data.premium && !domain && (
        <Card>
          <CardContent className="pt-6">
            <form
              className="flex flex-col items-start gap-4"
              onSubmit={(e) => {
                e.preventDefault();
                connect.mutate(hostname);
              }}
            >
              <Field
                label="Domain"
                className="w-full"
                hint="One you've bought, such as shop.mamankechi.com"
              >
                <Input
                  value={hostname}
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  required
                  onChange={(e) => setHostname(e.target.value)}
                />
              </Field>
              <Button type="submit" loading={connect.isPending}>
                Connect domain
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
      {domain && (
        <Card>
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2 break-all">
              {domain.hostname}
              <Badge tone={STATUS[domain.status][0]}>{STATUS[domain.status][1]}</Badge>
            </CardTitle>
            <CardDescription>
              {domain.status === "active"
                ? "Visitors can open your store here. Keep these DNS records in place."
                : "Add these two records where you bought the domain (its DNS settings), then check."}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col items-start gap-4">
            {domain.problem && data.premium && <Alert tone="warning">{domain.problem}</Alert>}
            <ul className="flex w-full flex-col gap-3">
              {domain.records.map((r) => (
                <li key={r.type} className="border-border rounded-md border p-3 text-sm">
                  <p className="mb-2 font-semibold">{r.type} record</p>
                  <dl className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
                    <Copyable label="Name" value={r.name} what={`${r.type} name`} />
                    <Copyable label="Value" value={r.value} what={`${r.type} value`} />
                  </dl>
                </li>
              ))}
            </ul>
            {data.addresses.length > 0 && (
              <p className="text-muted text-sm">
                If your domain can&apos;t have a CNAME record (usually one without “shop.” or
                “www.”), use an A record pointing to {data.addresses.join(" or ")} instead.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {data.premium && (
                <Button loading={verify.isPending} onClick={() => verify.mutate()}>
                  Check now
                </Button>
              )}
              {data.premium && domain.status === "active" && (
                <a
                  href={domain.url}
                  target="_blank"
                  rel="noreferrer"
                  className={buttonVariants({ variant: "secondary" })}
                >
                  Visit <ExternalLink aria-hidden />
                </a>
              )}
              <Button variant="ghost" onClick={() => setRemoving(true)}>
                Remove domain
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
      <Dialog
        open={removing}
        onClose={() => setRemoving(false)}
        title={`Remove ${domain?.hostname}?`}
        description="Your store stays on its Cartopia address. To use this domain again you'll need to add new DNS records."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setRemoving(false)}>
            Keep it
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() => remove.mutate(undefined, { onSettled: () => setRemoving(false) })}
          >
            Remove
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Copyable({ label, value, what }: { label: string; value: string; what: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className="font-mono break-all">{value}</dd>
      <dd>
        <button
          type="button"
          aria-label={`Copy the ${what}`}
          className="text-muted hover:bg-surface-muted hover:text-foreground rounded-md p-1.5"
          onClick={async () => {
            await navigator.clipboard.writeText(value);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }}
        >
          {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        </button>
      </dd>
    </>
  );
}
