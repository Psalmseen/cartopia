"use client";

import { useState, type InputHTMLAttributes } from "react";

import { nairaInputValue, parseNaira } from "@/lib/money";
import { cn } from "@/lib/utils";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & {
  value: number | null | undefined;
  onChange: (kobo: number | null) => void;
};

/** Naira input that stores kobo. Shows thousands separators when not focused. */
export function MoneyInput({ value, onChange, className, onBlur, onFocus, ...props }: Props) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <div
      className={cn(
        "border-input bg-surface focus-within:border-ring focus-within:ring-ring/30 has-[[aria-invalid=true]]:border-danger flex h-11 items-stretch overflow-hidden rounded-md border focus-within:ring-2",
        className,
      )}
    >
      <span className="bg-surface-muted text-muted flex items-center px-3 text-sm" aria-hidden>
        ₦
      </span>
      <input
        inputMode="decimal"
        autoComplete="off"
        className="min-w-0 flex-1 bg-transparent px-3 text-base tabular-nums outline-none md:text-sm"
        value={draft ?? nairaInputValue(value)}
        onFocus={(e) => {
          setDraft(value == null ? "" : String(value / 100));
          onFocus?.(e);
        }}
        onChange={(e) => {
          setDraft(e.target.value);
          onChange(parseNaira(e.target.value));
        }}
        onBlur={(e) => {
          setDraft(null);
          onBlur?.(e);
        }}
        {...props}
      />
    </div>
  );
}
