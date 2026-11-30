"use client";

import { Film, ImagePlus, X } from "lucide-react";
import { useRef } from "react";

import { Button } from "@/components/ui/button";
import { EVIDENCE_TYPES } from "@/lib/disputes";

/** Choose photos and videos to upload as evidence. */
export function FilePicker({
  files,
  onChange,
  max,
  label = "Add photos or video",
}: {
  files: File[];
  onChange: (files: File[]) => void;
  max: number;
  label?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const room = max - files.length;
  return (
    <div className="flex flex-col gap-2">
      {files.length > 0 && (
        <ul aria-label="Files to upload" className="flex flex-col gap-1">
          {files.map((file, i) => (
            <li
              key={`${file.name}-${i}`}
              className="bg-surface-muted flex items-center gap-2 rounded-md px-3 py-1.5 text-sm"
            >
              {file.type.startsWith("video/") ? (
                <Film className="size-4 shrink-0" aria-hidden />
              ) : (
                <ImagePlus className="size-4 shrink-0" aria-hidden />
              )}
              <span className="min-w-0 flex-1 truncate">{file.name}</span>
              <span className="text-muted text-xs">{(file.size / 1024 / 1024).toFixed(1)} MB</span>
              <button
                type="button"
                aria-label={`Remove ${file.name}`}
                onClick={() => onChange(files.filter((_, n) => n !== i))}
              >
                <X className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      {room > 0 && (
        <Button
          variant="secondary"
          size="sm"
          className="self-start"
          onClick={() => input.current?.click()}
        >
          <ImagePlus aria-hidden /> {label}
        </Button>
      )}
      <input
        ref={input}
        type="file"
        multiple
        accept={EVIDENCE_TYPES}
        aria-label="Evidence files"
        className="hidden"
        onChange={(e) => {
          onChange([...files, ...Array.from(e.target.files ?? []).slice(0, room)]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
