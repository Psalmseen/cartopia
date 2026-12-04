"use client";

import { Check, Copy, Link2 } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import {
  useCreateInvite,
  useInvites,
  usePilot,
  useRevokeInvite,
  useSetPilot,
  type Invite,
} from "@/lib/pilot";
import { marketplaceUrl } from "@/lib/storefront-host";
import { shortWhen } from "@/lib/time";

const inviteLink = (code: string) => marketplaceUrl(`/sell/apply?invite=${code}`);

const STATE: Record<Invite["state"], ["success" | "neutral" | "warning", string]> = {
  open: ["success", "Waiting to be used"],
  used: ["neutral", "Used"],
  expired: ["warning", "Expired"],
  revoked: ["neutral", "Revoked"],
};

export default function PilotPage() {
  const { data: pilot, error } = usePilot();
  const set = useSetPilot();
  const [confirmPause, setConfirmPause] = useState(false);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!pilot) return <PageSpinner />;

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Pilot controls</h1>
        <p className="text-muted text-sm">
          Who may sell, a pause on new orders, and whether payments are live.
        </p>
      </div>
      {set.error && <Alert tone="danger">{messageOf(set.error)}</Alert>}

      <Card>
        <CardHeader>
          <CardTitle>Payments</CardTitle>
          <CardDescription>
            Decided by the Paystack key this server holds, not by a switch here.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          <Badge tone={pilot.payments_mode === "live" ? "success" : "warning"}>
            {pilot.payments_mode === "live" ? "LIVE: real money moves" : "TEST: no real money"}
          </Badge>
          <Button
            variant={pilot.checkout_paused ? "primary" : "danger"}
            loading={set.isPending}
            onClick={() =>
              pilot.checkout_paused ? set.mutate({ checkout_paused: false }) : setConfirmPause(true)
            }
          >
            {pilot.checkout_paused ? "Resume checkout" : "Pause new checkouts"}
          </Button>
          <p className="text-muted w-full text-sm">
            {pilot.checkout_paused
              ? "Customers see a notice and can't place new orders. Payments already started still complete."
              : "Pausing stops new orders at once. Payments already started still complete."}
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Who can sell</CardTitle>
          <CardDescription>
            {pilot.seller_invite_only
              ? "Only people with an invite link can apply to sell. You still approve each one."
              : "Anyone with an account can apply to sell. You approve each one."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button
            variant="secondary"
            loading={set.isPending}
            onClick={() => set.mutate({ seller_invite_only: !pilot.seller_invite_only })}
          >
            {pilot.seller_invite_only ? "Open selling to everyone" : "Make selling invite-only"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>How sellers are paid</CardTitle>
          <CardDescription>
            {pilot.manual_payouts
              ? "By hand: when a payout is due, admins are emailed who to pay and how much, then press Mark as paid on the Payouts page. Nothing is sent through Paystack."
              : "Automatically through Paystack transfers. This needs a Paystack account that is allowed to send transfers."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button
            variant="secondary"
            loading={set.isPending}
            onClick={() => set.mutate({ manual_payouts: !pilot.manual_payouts })}
          >
            {pilot.manual_payouts ? "Pay through Paystack" : "Pay sellers by hand"}
          </Button>
        </CardContent>
      </Card>

      <Invites />

      <Dialog
        open={confirmPause}
        onClose={() => setConfirmPause(false)}
        title="Pause new checkouts?"
        description="Customers can't place new orders until you resume. Use this if something looks wrong with payments."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmPause(false)}>
            Keep checkout open
          </Button>
          <Button
            variant="danger"
            loading={set.isPending}
            onClick={() =>
              set.mutate({ checkout_paused: true }, { onSuccess: () => setConfirmPause(false) })
            }
          >
            Pause checkouts
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Invites() {
  const { data, error } = useInvites();
  const create = useCreateInvite();
  const revoke = useRevokeInvite();
  const [note, setNote] = useState("");
  const [days, setDays] = useState("14");
  const [copied, setCopied] = useState<string | null>(null);

  const copy = async (code: string) => {
    await navigator.clipboard.writeText(inviteLink(code)).catch(() => {});
    setCopied(code);
    setTimeout(() => setCopied(null), 2000);
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Seller invite links</CardTitle>
        <CardDescription>
          One link per person. It works once, then stops. Send it to them privately.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <form
          className="grid items-end gap-3 sm:grid-cols-[1fr_8rem_auto]"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate(
              { note: note.trim(), days: Number(days) || 14 },
              {
                onSuccess: (made) => {
                  setNote("");
                  void copy(made.code);
                },
              },
            );
          }}
        >
          <Field label="Who is it for?" optional>
            <Input
              value={note}
              maxLength={80}
              placeholder="e.g. Chidi, staff"
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
          <Field label="Valid for (days)">
            <Input
              inputMode="numeric"
              value={days}
              onChange={(e) => setDays(e.target.value.replace(/\D/g, ""))}
            />
          </Field>
          <Button type="submit" loading={create.isPending}>
            <Link2 aria-hidden /> Create link
          </Button>
        </form>
        {create.error && <Alert tone="danger">{messageOf(create.error)}</Alert>}
        {error && <Alert tone="danger">{messageOf(error)}</Alert>}
        {!data ? (
          <PageSpinner />
        ) : data.length === 0 ? (
          <p className="text-muted text-sm">No invite links yet.</p>
        ) : (
          <ul aria-label="Invite links" className="divide-border divide-y text-sm">
            {data.map((invite) => {
              const [tone, label] = STATE[invite.state];
              return (
                <li key={invite.id} className="flex flex-wrap items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{invite.note || "No name"}</p>
                    <p className="text-muted text-xs">
                      {invite.used_by
                        ? `Used by ${invite.used_by}, ${shortWhen(invite.used_at!)}`
                        : `Created ${shortWhen(invite.created_at)}, expires ${shortWhen(invite.expires_at)}`}
                    </p>
                  </div>
                  <Badge tone={tone}>{label}</Badge>
                  {invite.state === "open" && (
                    <>
                      <Button size="sm" variant="secondary" onClick={() => copy(invite.code)}>
                        {copied === invite.code ? <Check aria-hidden /> : <Copy aria-hidden />}{" "}
                        {copied === invite.code ? "Copied" : "Copy link"}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        loading={revoke.isPending && revoke.variables === invite.id}
                        onClick={() => revoke.mutate(invite.id)}
                      >
                        Revoke
                      </Button>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
