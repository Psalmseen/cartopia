"use client";

import { useId, useState } from "react";

import { Input } from "@/components/ui/input";

const HEX = /^#[0-9a-f]{6}$/i;

/** Colour picker plus hex text box. Only complete, valid colours are passed on. */
export function ColorField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (hex: string) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <div className="flex items-center gap-2">
        <input
          type="color"
          aria-label={`${label} picker`}
          value={value}
          onChange={(e) => onChange(e.target.value.toLowerCase())}
          className="border-input bg-surface h-11 w-14 shrink-0 cursor-pointer rounded-md border p-1"
        />
        <Input
          id={id}
          spellCheck={false}
          className="font-mono"
          value={draft ?? value}
          onChange={(e) => {
            const next = e.target.value.trim();
            setDraft(next);
            const hex = next.startsWith("#") ? next : `#${next}`;
            if (HEX.test(hex)) onChange(hex.toLowerCase());
          }}
          onBlur={() => setDraft(null)}
        />
      </div>
    </div>
  );
}
