"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { customDomainUrl } from "@/lib/storefront-host";

export default function HandoffPage() {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center px-4 py-10">
      <Suspense fallback={<PageSpinner />}>
        <Consent />
      </Suspense>
    </main>
  );
}

/** "Sign in on this store's own website?" Nothing is shared until the shopper agrees. */
function Consent() {
  const params = useSearchParams();
  const router = useRouter();
  const domain = params.get("domain") ?? "";
  const state = params.get("state") ?? "";
  const returnPath = params.get("return") ?? "/";
  const { data: me, isPending } = useMe();
  const signedOut = !isPending && !me;

  useEffect(() => {
    if (signedOut) {
      router.replace(`/login?next=${encodeURIComponent(`/handoff?${params.toString()}`)}`);
    }
  }, [signedOut, router, params]);

  const store = useQuery({
    queryKey: ["handoff", domain],
    enabled: !!me && !!domain,
    retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/me/handoff", { params: { query: { domain } } })),
  });
  const approve = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/me/handoff", { body: { domain, state, return_path: returnPath } })),
    // The address comes from our API, for a domain it has checked.
    onSuccess: ({ url }) => window.location.assign(url),
  });

  if (!domain || !state) {
    return <Alert tone="danger">This sign-in link is incomplete. Go back to the store.</Alert>;
  }
  if (store.error) return <Alert tone="danger">{messageOf(store.error)}</Alert>;
  if (!me || !store.data) return <PageSpinner />;
  const first = me.full_name.split(" ")[0];

  return (
    <Card>
      <CardContent className="flex flex-col gap-4 pt-6">
        <ShieldCheck className="text-primary size-8" aria-hidden />
        <h1 className="text-xl font-bold text-balance">Sign in on {store.data.domain}?</h1>
        <p className="text-sm">
          This is the website of <strong>{store.data.store_name}</strong>. If you continue:
        </p>
        <ul className="list-disc pl-5 text-sm leading-relaxed">
          <li>
            it will greet you as <strong>{first}</strong>;
          </li>
          <li>what you look at there can shape your Cartopia suggestions;</li>
          <li>it can&apos;t see your email, orders, addresses, chats or payment details.</li>
        </ul>
        {approve.error && <Alert tone="danger">{messageOf(approve.error)}</Alert>}
        <Button loading={approve.isPending || approve.isSuccess} onClick={() => approve.mutate()}>
          Continue as {first}
        </Button>
        <a
          href={customDomainUrl(store.data.domain)}
          className={buttonVariants({ variant: "ghost" })}
        >
          Not now
        </a>
      </CardContent>
    </Card>
  );
}
