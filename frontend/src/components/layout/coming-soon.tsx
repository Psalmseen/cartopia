import type { LucideIcon } from "lucide-react";

export function ComingSoon({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-6 py-20 text-center">
      <span className="bg-primary-soft text-primary flex size-14 items-center justify-center rounded-full">
        <Icon className="size-6" aria-hidden />
      </span>
      <h1 className="text-xl font-semibold">{title}</h1>
      <p className="text-muted text-sm">{children}</p>
    </div>
  );
}
