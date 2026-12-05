"use client";

import { UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { apiUrl } from "@/lib/api/client";
import { useLogout, useMe } from "@/lib/auth";
import { useHostStore } from "@/lib/host-store";
import { useHydrated } from "@/lib/hydration";
import { customDomain, marketplaceUrl } from "@/lib/storefront-host";

const ACCOUNT = "hover:bg-surface-muted flex items-center gap-1.5 rounded-md p-2";

/** The account corner of a store's header. On a seller's own domain, Cartopia's sign-in doesn't
 *  reach, so shoppers can carry a limited one over: the store learns their first name. */
export function StoreAccount() {
  const onSubdomain = useHostStore();
  const hydrated = useHydrated();
  const own = hydrated && !!customDomain(window.location.host);
  if (onSubdomain) return <SubdomainAccount />;
  return own ? <DomainAccount /> : <AccountLink />;
}

/** On a store's own subdomain, shoppers sign in and out right here, with their Cartopia account. */
function SubdomainAccount() {
  const { data: me, isPending } = useMe();
  const logout = useLogout();
  const pathname = usePathname();
  if (isPending) return <AccountLink />;
  if (!me) {
    return (
      <Link href={`/login?next=${encodeURIComponent(pathname)}`} className={ACCOUNT}>
        <UserRound className="size-5" aria-hidden />
        Sign in
      </Link>
    );
  }
  return (
    <span className="flex items-center">
      <a href={marketplaceUrl("/account")} className={ACCOUNT}>
        <UserRound className="size-5" aria-hidden />
        <span className="max-w-24 truncate">Hi, {me.full_name.split(" ")[0]}</span>
      </a>
      <button
        type="button"
        className="hover:bg-surface-muted rounded-md p-2"
        disabled={logout.isPending}
        onClick={() => logout.mutate()}
      >
        Sign out
      </button>
    </span>
  );
}

function AccountLink() {
  return (
    <a href={marketplaceUrl("/account")} aria-label="My Cartopia account" className={ACCOUNT}>
      <UserRound className="size-5" aria-hidden />
    </a>
  );
}

function DomainAccount() {
  // undefined while asking; null when nobody is signed in on this domain.
  const [name, setName] = useState<string | null>();
  const [failed] = useState(() => /[?&]signin=failed\b/.test(window.location.search));

  useEffect(() => {
    let current = true;
    fetch(apiUrl("/api/v1/storefront-session"), { credentials: "include" })
      .then((r) => (r.ok ? r.json() : { name: null }))
      .then((body: { name: string | null }) => current && setName(body.name))
      .catch(() => current && setName(null));
    return () => {
      current = false;
    };
  }, []);

  const signOut = async () => {
    await fetch(apiUrl("/api/v1/storefront-session"), {
      method: "DELETE",
      credentials: "include",
    }).catch(() => {});
    setName(null);
  };

  if (name === undefined) return <AccountLink />;
  if (name === null) {
    return (
      <button
        type="button"
        className={ACCOUNT}
        onClick={() => {
          const back = encodeURIComponent(window.location.pathname);
          window.location.assign(apiUrl(`/api/v1/storefront-session/start?return=${back}`));
        }}
      >
        <UserRound className="size-5" aria-hidden />
        {failed ? "Try signing in again" : "Sign in"}
      </button>
    );
  }
  return (
    <span className="flex items-center">
      <a href={marketplaceUrl("/account")} className={ACCOUNT}>
        <UserRound className="size-5" aria-hidden />
        <span className="max-w-24 truncate">Hi, {name}</span>
      </a>
      <button type="button" className="hover:bg-surface-muted rounded-md p-2" onClick={signOut}>
        Sign out
      </button>
    </span>
  );
}
