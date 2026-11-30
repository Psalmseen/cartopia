import { cn } from "@/lib/utils";

export function CountBadge({ count, className }: { count: number; className?: string }) {
  if (!count) return null;
  return (
    <span
      className={cn(
        "bg-danger text-danger-foreground inline-flex min-w-5 items-center justify-center rounded-full px-1 text-[11px] leading-5 font-semibold",
        className,
      )}
    >
      {count > 99 ? "99+" : count}
    </span>
  );
}
