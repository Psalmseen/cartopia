"use client";

import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, type ReactNode } from "react";

import { PageSpinner } from "@/components/ui/spinner";
import { hasRole, useMe, type Me, type Role } from "@/lib/auth";

type Props = {
  role?: Role;
  redirectTo?: string;
  children: (me: Me) => ReactNode;
};

/** Client-side guard: the real check after proxy.ts (and after a token refresh).
 *  Wrapped in Suspense because it reads the URL, which Next 16 can't prerender. */
export function RequireAuth(props: Props) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Guard {...props} />
    </Suspense>
  );
}

function Guard({ role, redirectTo, children }: Props) {
  const { data: me, isPending } = useMe();
  const router = useRouter();
  const pathname = usePathname();

  const allowed = !!me && (!role || hasRole(me, role));
  useEffect(() => {
    if (isPending || allowed) return;
    if (!me) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else router.replace(redirectTo ?? "/");
  }, [isPending, allowed, me, router, pathname, redirectTo]);

  if (!allowed) return <PageSpinner />;
  return <>{children(me)}</>;
}
