"use client";

import { Ban, Flag, MoreVertical } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { useBlock, useReport, type ConversationDetail } from "@/lib/chat";

export function ThreadMenu({ conversation: c }: { conversation: ConversationDetail }) {
  const [open, setOpen] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState("");
  const block = useBlock(c.id);
  const report = useReport(c.id);

  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Conversation options"
        onClick={() => setOpen(true)}
      >
        <MoreVertical />
      </Button>
      <Dialog open={open} onClose={() => setOpen(false)} title={c.counterpart.name}>
        {block.error && <Alert tone="danger">{messageOf(block.error)}</Alert>}
        <Button
          variant="secondary"
          block
          loading={block.isPending}
          onClick={() => block.mutate(!c.blocked_by_me, { onSuccess: () => setOpen(false) })}
        >
          <Ban aria-hidden /> {c.blocked_by_me ? "Unblock" : "Block"}
        </Button>
        <Button
          variant="ghost"
          block
          className="text-danger"
          onClick={() => {
            setOpen(false);
            report.reset();
            setReason("");
            setReporting(true);
          }}
        >
          <Flag aria-hidden /> Report conversation
        </Button>
      </Dialog>
      <Dialog
        open={reporting}
        onClose={() => setReporting(false)}
        title="Report conversation"
        description="Our team will be able to read this conversation to review your report."
      >
        {report.isSuccess ? (
          <>
            <Alert tone="success">{(report.data as { detail?: string })?.detail}</Alert>
            <Button onClick={() => setReporting(false)}>Done</Button>
          </>
        ) : (
          <>
            {report.error && <Alert tone="danger">{messageOf(report.error)}</Alert>}
            <Field label="What happened?" hint="At least 10 characters">
              <Textarea
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
            <Button
              variant="danger"
              disabled={reason.trim().length < 10}
              loading={report.isPending}
              onClick={() => report.mutate(reason.trim())}
            >
              Send report
            </Button>
          </>
        )}
      </Dialog>
    </>
  );
}
