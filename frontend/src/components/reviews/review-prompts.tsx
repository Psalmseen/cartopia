"use client";

import { usePathname } from "next/navigation";
import { useState } from "react";

import { ReviewForm } from "@/components/reviews/review-form";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useMe } from "@/lib/auth";
import { useHydrated } from "@/lib/hydration";
import { usePersona } from "@/lib/persona";
import { useAnswerPrompt, useReviewPrompts } from "@/lib/reviews";
import { isStorefrontHost } from "@/lib/storefront-host";

// Never interrupt paying, chatting, signing in or running a store.
const QUIET = [
  "/cart",
  "/checkout",
  "/inbox",
  "/seller",
  "/sell",
  "/admin",
  "/login",
  "/register",
  "/account/reviews",
  "/account/returns",
  "/account/disputes",
  "/offline",
];
const CLOSED_KEY = "cartopia_reviews_closed";

function closedThisVisit() {
  try {
    return sessionStorage.getItem(CLOSED_KEY) === "1";
  } catch {
    return false;
  }
}

/** The post-purchase review pop-up: steps through delivered items waiting for a rating. */
export function ReviewPrompts() {
  const pathname = usePathname();
  const hydrated = useHydrated();
  const { data: me } = useMe();
  const [persona] = usePersona();
  const [closed, setClosed] = useState(false);
  const allowed =
    hydrated &&
    !!me &&
    persona === "buyer" &&
    !isStorefrontHost(window.location.host) &&
    !QUIET.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  const { data } = useReviewPrompts(allowed && !closed);
  const answer = useAnswerPrompt();
  const prompt = data?.[0];

  if (!allowed || closed || !prompt || closedThisVisit()) return null;
  const close = () => {
    setClosed(true);
    try {
      sessionStorage.setItem(CLOSED_KEY, "1");
    } catch {
      // Private browsing: it stays closed until the page is reloaded.
    }
  };

  return (
    <Dialog
      open
      onClose={close}
      title="How was your order?"
      description={data.length > 1 ? `${data.length} items to review` : undefined}
    >
      <ReviewForm key={prompt.id} item={prompt} onDone={() => answer.reset()}>
        <Button
          variant="ghost"
          size="sm"
          loading={answer.isPending}
          onClick={() => answer.mutate({ id: prompt.id, action: "dismiss" })}
        >
          Don&apos;t ask again
        </Button>
        <Button
          variant="secondary"
          size="sm"
          loading={answer.isPending}
          onClick={() => answer.mutate({ id: prompt.id, action: "later" })}
        >
          Remind me later
        </Button>
      </ReviewForm>
    </Dialog>
  );
}
