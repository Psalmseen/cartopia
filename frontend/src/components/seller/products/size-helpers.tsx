"use client";

import { useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { numberRange, SIZE_SETS } from "@/lib/size-ranges";

/** Enter inside these small tools must not save the whole product. */
export const onEnter = (act: () => void) => (e: KeyboardEvent) => {
  if (e.key !== "Enter") return;
  e.preventDefault();
  act();
};

/** One-tap size sets and "from … to …", under a size option. */
export function SizeHelpers({ onAdd }: { onAdd: (sizes: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [halves, setHalves] = useState(false);
  const [error, setError] = useState(false);

  const addRange = () => {
    const sizes = numberRange(Number(from), Number(to), halves);
    setError(!sizes);
    if (!sizes) return;
    onAdd(sizes);
    setFrom("");
    setTo("");
    setOpen(false);
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted text-xs">Quick add:</span>
        {SIZE_SETS.map((set) => (
          <Button key={set.label} size="sm" variant="secondary" onClick={() => onAdd(set.values)}>
            {set.label}
          </Button>
        ))}
        <Button size="sm" variant="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
          Add a range
        </Button>
      </div>
      {open && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-xs font-medium">
            From
            <Input
              inputMode="decimal"
              className="w-24"
              placeholder="38"
              value={from}
              onChange={(e) => setFrom(e.target.value)}
              onKeyDown={onEnter(addRange)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium">
            To
            <Input
              inputMode="decimal"
              className="w-24"
              placeholder="42"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              onKeyDown={onEnter(addRange)}
            />
          </label>
          <label className="flex h-11 items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-[var(--primary)]"
              checked={halves}
              onChange={(e) => setHalves(e.target.checked)}
            />
            Half sizes
          </label>
          <Button onClick={addRange}>Add sizes</Button>
          {error && (
            <p role="alert" className="text-danger w-full text-xs">
              Enter a smaller number first, then a bigger one, up to 30 sizes.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
