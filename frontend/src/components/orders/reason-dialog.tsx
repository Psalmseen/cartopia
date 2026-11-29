"use client";

import { useState, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";

/** A confirmation that needs a short written reason. */
export function ReasonDialog({
  title,
  description,
  label,
  confirm,
  danger,
  loading,
  error,
  onConfirm,
  onClose,
}: {
  title: string;
  description: ReactNode;
  label: string;
  confirm: string;
  danger?: boolean;
  loading?: boolean;
  error?: string | null;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open onClose={onClose} title={title} description={description}>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label={label} hint="At least 5 characters">
        <Textarea maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Back
        </Button>
        <Button
          variant={danger ? "danger" : "primary"}
          disabled={reason.trim().length < 5}
          loading={loading}
          onClick={() => onConfirm(reason.trim())}
        >
          {confirm}
        </Button>
      </div>
    </Dialog>
  );
}
