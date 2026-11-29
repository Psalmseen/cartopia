"use client";

import { CheckCircle2, FileText, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import {
  DOCUMENT_LABELS,
  useUploadDocument,
  type DocumentType,
  type SellerProfile,
} from "@/lib/seller";
import { cn } from "@/lib/utils";

const MAX_MB = 5;

export function DocumentUploader({
  docType,
  profile,
  required,
}: {
  docType: DocumentType;
  profile: SellerProfile;
  required: boolean;
}) {
  const upload = useUploadDocument();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const existing = profile.documents.find((d) => d.doc_type === docType);
  const { title, help } = DOCUMENT_LABELS[docType];

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`That file is too large. The limit is ${MAX_MB} MB.`);
      return;
    }
    try {
      await upload.mutateAsync({ docType, file });
    } catch (e) {
      setError(messageOf(e));
    } finally {
      if (input.current) input.current.value = "";
    }
  };

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-md border p-4 sm:flex-row sm:items-center",
        existing ? "border-success/30 bg-success-soft/40" : "border-border bg-surface",
      )}
    >
      <div className="flex flex-1 gap-3">
        {existing ? (
          <CheckCircle2 className="text-success mt-0.5 size-5 shrink-0" aria-hidden />
        ) : (
          <FileText className="text-muted mt-0.5 size-5 shrink-0" aria-hidden />
        )}
        <div className="min-w-0">
          <p className="text-sm font-medium">
            {title}
            {!required && <span className="text-muted ml-1 font-normal">(optional)</span>}
          </p>
          <p className="text-muted text-xs">{existing ? existing.original_name : help}</p>
          {error && (
            <p role="alert" className="text-danger mt-1 text-xs font-medium">
              {error}
            </p>
          )}
        </div>
      </div>
      <input
        ref={input}
        type="file"
        className="sr-only"
        accept="image/jpeg,image/png,image/webp,application/pdf"
        capture={docType === "selfie" ? "user" : undefined}
        aria-label={`Upload ${title}`}
        onChange={(e) => onFile(e.target.files?.[0])}
      />
      <Button
        variant={existing ? "secondary" : "primary"}
        size="sm"
        loading={upload.isPending}
        onClick={() => input.current?.click()}
      >
        <Upload aria-hidden /> {existing ? "Replace" : "Upload"}
      </Button>
    </div>
  );
}
