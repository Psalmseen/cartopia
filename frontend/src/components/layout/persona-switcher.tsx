"use client";

import { ShoppingBag, Store } from "lucide-react";
import { useRouter } from "next/navigation";

import { hasRole, useMe } from "@/lib/auth";
import { usePersona, type Persona } from "@/lib/persona";
import { cn } from "@/lib/utils";

/** Selling / Shopping toggle. Only shown to sellers. */
export function PersonaSwitcher({ className }: { className?: string }) {
  const { data: me } = useMe();
  const [persona, setPersona] = usePersona();
  const router = useRouter();
  if (!hasRole(me, "seller")) return null;

  const choose = (p: Persona) => {
    setPersona(p);
    router.push(p === "seller" ? "/seller" : "/");
  };

  const options = [
    { value: "buyer" as const, label: "Shopping", icon: ShoppingBag },
    { value: "seller" as const, label: "Selling", icon: Store },
  ];
  return (
    <div
      role="radiogroup"
      aria-label="Switch mode"
      className={cn(
        "border-border bg-surface-muted inline-flex rounded-full border p-0.5",
        className,
      )}
    >
      {options.map(({ value, label, icon: Icon }) => (
        <button
          key={value}
          role="radio"
          aria-checked={persona === value}
          onClick={() => choose(value)}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-xs font-medium transition-colors sm:px-3",
            persona === value
              ? "bg-surface text-foreground shadow-card"
              : "text-muted hover:text-foreground",
          )}
        >
          <Icon className="size-3.5" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}
