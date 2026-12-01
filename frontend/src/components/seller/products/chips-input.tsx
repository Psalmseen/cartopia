"use client";

import { X } from "lucide-react";
import { useState } from "react";

/** Type a value and press Enter or comma to add it as a chip. */
export function ChipsInput({
  values,
  onChange,
  placeholder,
  label,
  max = 30,
  onTyped,
}: {
  values: string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  label: string;
  max?: number;
  /** May handle what was typed itself (e.g. a range): return true to skip adding one chip. */
  onTyped?: (text: string) => boolean;
}) {
  const [draft, setDraft] = useState("");
  const add = (raw: string) => {
    const v = raw.trim().replace(/\s+/g, " ").slice(0, 30);
    if (v && onTyped?.(v)) return setDraft("");
    if (v && values.length < max && !values.some((x) => x.toLowerCase() === v.toLowerCase())) {
      onChange([...values, v]);
    }
    setDraft("");
  };
  return (
    <div className="border-input bg-surface focus-within:border-ring focus-within:ring-ring/30 flex min-h-11 flex-wrap items-center gap-1.5 rounded-md border px-2 py-1.5 focus-within:ring-2">
      {values.map((v) => (
        <span
          key={v}
          className="bg-surface-muted inline-flex items-center gap-1 rounded-full py-0.5 pr-1 pl-2.5 text-sm"
        >
          {v}
          <button
            type="button"
            aria-label={`Remove ${v}`}
            onClick={() => onChange(values.filter((x) => x !== v))}
            className="text-muted hover:bg-border hover:text-foreground rounded-full p-0.5"
          >
            <X className="size-3.5" />
          </button>
        </span>
      ))}
      <input
        aria-label={label}
        value={draft}
        placeholder={values.length ? "" : placeholder}
        onChange={(e) =>
          e.target.value.endsWith(",") ? add(e.target.value.slice(0, -1)) : setDraft(e.target.value)
        }
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add(draft);
          } else if (e.key === "Backspace" && !draft && values.length) {
            onChange(values.slice(0, -1));
          }
        }}
        onBlur={() => draft && add(draft)}
        className="min-w-24 flex-1 bg-transparent px-1 text-base outline-none md:text-sm"
      />
    </div>
  );
}
