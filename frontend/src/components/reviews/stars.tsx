"use client";

import { Star } from "lucide-react";
import { useId } from "react";

import { STAR_WORDS } from "@/lib/reviews";
import { cn } from "@/lib/utils";

/** A rating shown as five stars, with the fraction filled in. */
export function Stars({ rating, className }: { rating: number; className?: string }) {
  return (
    <span
      role="img"
      aria-label={`${rating} out of 5 stars`}
      className={cn("relative inline-flex shrink-0 [&_svg]:size-4", className)}
    >
      <span className="text-border inline-flex">
        {[1, 2, 3, 4, 5].map((i) => (
          <Star key={i} className="fill-current" aria-hidden />
        ))}
      </span>
      <span
        className="text-accent absolute inset-y-0 left-0 inline-flex overflow-hidden"
        style={{ width: `${(rating / 5) * 100}%` }}
      >
        {[1, 2, 3, 4, 5].map((i) => (
          <Star key={i} className="shrink-0 fill-current" aria-hidden />
        ))}
      </span>
    </span>
  );
}

/** Choose 1 to 5 stars. Native radios, so arrow keys work. */
export function StarInput({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  const name = useId();
  return (
    <fieldset className="flex flex-col items-center gap-1">
      <legend className="sr-only">Your rating</legend>
      <div className="flex">
        {[1, 2, 3, 4, 5].map((i) => (
          <label
            key={i}
            className="has-[:focus-visible]:ring-ring cursor-pointer rounded-md p-1.5 has-[:focus-visible]:ring-2"
          >
            <input
              type="radio"
              name={name}
              className="sr-only"
              aria-label={`${i} star${i > 1 ? "s" : ""}: ${STAR_WORDS[i]}`}
              checked={value === i}
              onChange={() => onChange(i)}
            />
            <Star
              className={cn("size-8", i <= value ? "text-accent fill-current" : "text-muted")}
              aria-hidden
            />
          </label>
        ))}
      </div>
      <p className="text-muted h-5 text-sm">{STAR_WORDS[value]}</p>
    </fieldset>
  );
}
