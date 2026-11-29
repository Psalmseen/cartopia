"use client";

import { ImagePlus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import { useStoreAsset, type AssetKind } from "@/lib/storefront";
import { cn } from "@/lib/utils";

const COPY = {
  logo: { title: "Logo", help: "Square works best, at least 128 × 128. PNG keeps transparency." },
  banner: { title: "Banner", help: "A wide photo for the top of your store, at least 600 × 200." },
};

export function AssetUpload({ kind, url }: { kind: AssetKind; url: string | null | undefined }) {
  const { upload, remove } = useStoreAsset();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const { title, help } = COPY[kind];

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error("Images must be 5 MB or smaller.");
      await upload.mutateAsync({ kind, file });
    } catch (e) {
      setError(messageOf(e));
    } finally {
      if (input.current) input.current.value = "";
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-medium">{title}</p>
      <div className="flex flex-wrap items-center gap-3">
        <div
          className={cn(
            "border-border bg-surface-muted text-muted flex items-center justify-center overflow-hidden rounded-md border",
            kind === "logo" ? "size-20" : "h-20 w-56",
          )}
        >
          {url ? (
            // eslint-disable-next-line @next/next/no-img-element -- API-served upload
            <img
              src={url}
              alt={`Your ${kind}`}
              className={cn("size-full", kind === "logo" ? "object-contain" : "object-cover")}
            />
          ) : (
            <ImagePlus className="size-6" aria-hidden />
          )}
        </div>
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          aria-label={`Upload ${kind}`}
          className="sr-only"
          onChange={(e) => onFile(e.target.files?.[0])}
        />
        <Button
          size="sm"
          variant="secondary"
          loading={upload.isPending}
          onClick={() => input.current?.click()}
        >
          {url ? "Replace" : "Upload"}
        </Button>
        {url && (
          <Button
            size="sm"
            variant="ghost"
            aria-label={`Remove ${kind}`}
            loading={remove.isPending}
            onClick={() => remove.mutate(kind, { onError: (e) => setError(messageOf(e)) })}
          >
            <Trash2 aria-hidden />
          </Button>
        )}
      </div>
      <p className="text-muted text-xs">{help}</p>
      {error && (
        <p role="alert" className="text-danger text-xs font-medium">
          {error}
        </p>
      )}
    </div>
  );
}
