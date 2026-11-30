"use client";

import {
  LogOut,
  Package,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Star,
  Store,
  Undo2,
  User,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { hasRole, useLogout, useMe } from "@/lib/auth";
import { setPersona } from "@/lib/persona";
import { cn } from "@/lib/utils";

export function UserMenu() {
  const { data: me, isPending } = useMe();
  const logout = useLogout();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (
        e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (isPending) return <div className="bg-surface-muted size-9 animate-pulse rounded-full" />;
  if (!me) {
    return (
      <div className="flex items-center gap-2">
        <Link href="/login" className={buttonVariants({ variant: "ghost", size: "sm" })}>
          Sign in
        </Link>
        <Link
          href="/register"
          className={cn(buttonVariants({ size: "sm" }), "hidden sm:inline-flex")}
        >
          Create account
        </Link>
      </div>
    );
  }

  const initials = me.full_name
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  const item =
    "flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-surface-muted [&_svg]:size-4 [&_svg]:text-muted";

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`${initials}, account menu`}
        className="bg-primary-soft text-primary-soft-foreground focus-visible:ring-ring flex size-9 items-center justify-center rounded-full text-sm font-semibold focus-visible:ring-2 focus-visible:outline-none"
      >
        {initials}
      </button>
      {open && (
        <div
          role="menu"
          className="border-border bg-surface shadow-card absolute right-0 z-50 mt-2 w-60 rounded-lg border p-1.5"
        >
          <div className="px-3 py-2">
            <p className="truncate text-sm font-semibold">{me.full_name}</p>
            <p className="text-muted truncate text-xs">{me.email}</p>
          </div>
          <div className="bg-border my-1 h-px" />
          <Link role="menuitem" href="/account" className={item} onClick={() => setOpen(false)}>
            <User /> My account
          </Link>
          <Link
            role="menuitem"
            href="/account/orders"
            className={item}
            onClick={() => setOpen(false)}
          >
            <Package /> My orders
          </Link>
          <Link
            role="menuitem"
            href="/account/reviews"
            className={item}
            onClick={() => setOpen(false)}
          >
            <Star /> My reviews
          </Link>
          <Link
            role="menuitem"
            href="/account/returns"
            className={item}
            onClick={() => setOpen(false)}
          >
            <Undo2 /> My returns
          </Link>
          <Link
            role="menuitem"
            href="/account/disputes"
            className={item}
            onClick={() => setOpen(false)}
          >
            <ShieldAlert /> Problem reports
          </Link>
          <Link
            role="menuitem"
            href="/account/settings"
            className={item}
            onClick={() => setOpen(false)}
          >
            <SlidersHorizontal /> Privacy & suggestions
          </Link>
          {hasRole(me, "seller") ? (
            <Link
              role="menuitem"
              href="/seller"
              className={item}
              onClick={() => {
                setPersona("seller");
                setOpen(false);
              }}
            >
              <Store /> Seller dashboard
            </Link>
          ) : (
            <Link role="menuitem" href="/sell" className={item} onClick={() => setOpen(false)}>
              <Store /> Start selling
            </Link>
          )}
          {hasRole(me, "admin") && (
            <Link
              role="menuitem"
              href="/admin/sellers"
              className={item}
              onClick={() => setOpen(false)}
            >
              <ShieldCheck /> Admin
            </Link>
          )}
          <div className="bg-border my-1 h-px" />
          <button
            role="menuitem"
            className={item}
            onClick={() =>
              logout.mutate(undefined, {
                onSettled: () => {
                  setPersona("buyer");
                  router.replace("/");
                },
              })
            }
          >
            <LogOut /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}
