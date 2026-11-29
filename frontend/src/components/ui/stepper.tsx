import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="flex items-center gap-2" aria-label="Progress">
      {steps.map((label, i) => {
        const done = i < current;
        const active = i === current;
        return (
          <li
            key={label}
            className="flex flex-1 items-center gap-2"
            aria-current={active ? "step" : undefined}
          >
            <span
              className={cn(
                "flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
                done && "bg-primary text-primary-foreground",
                active && "bg-primary-soft text-primary-soft-foreground ring-primary ring-2",
                !done && !active && "bg-surface-muted text-muted",
              )}
            >
              {done ? <Check className="size-4" aria-hidden /> : i + 1}
            </span>
            <span
              className={cn("hidden text-sm sm:inline", active ? "font-semibold" : "text-muted")}
            >
              {label}
            </span>
            {i < steps.length - 1 && <span className="bg-border h-px flex-1" aria-hidden />}
          </li>
        );
      })}
    </ol>
  );
}
