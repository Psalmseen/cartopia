import { cn } from "@/lib/utils";

/** Cartopia mark: a "C" that doubles as a cart, with two wheels. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("size-8", className)} aria-hidden>
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path
        d="M21.5 10.2a8 8 0 1 0 0 11.6"
        fill="none"
        strokeWidth="3.4"
        strokeLinecap="round"
        className="stroke-primary-foreground"
      />
      <circle cx="13.5" cy="25.2" r="1.7" className="fill-accent" />
      <circle cx="19" cy="25.2" r="1.7" className="fill-accent" />
    </svg>
  );
}

export function Logo({ className, withText = true }: { className?: string; withText?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark />
      {withText && (
        <span className="text-xl font-bold tracking-tight">
          Cart<span className="text-primary">opia</span>
        </span>
      )}
    </span>
  );
}
