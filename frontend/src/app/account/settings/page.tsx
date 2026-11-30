"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useClearHistory, usePersonalization, useSetPersonalization } from "@/lib/recommendations";

export default function SettingsPage() {
  const { data, error } = usePersonalization();
  const set = useSetPersonalization();
  const clear = useClearHistory();
  const [confirming, setConfirming] = useState(false);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  const failed = set.error ?? clear.error;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold tracking-tight">Privacy &amp; suggestions</h1>
      {failed && <Alert tone="danger">{messageOf(failed)}</Alert>}
      <Card>
        <CardHeader>
          <CardTitle>Personalised suggestions</CardTitle>
          <CardDescription>
            We use what you view, search for, add to your cart, ask sellers about and buy on
            Cartopia to choose what to show you.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <label className="flex items-start gap-3 font-medium">
            <input
              type="checkbox"
              className="accent-primary mt-1 size-4"
              checked={set.isPending ? set.variables : data.enabled}
              disabled={set.isPending}
              onChange={(e) => set.mutate(e.target.checked)}
            />
            Personalise what I see
          </label>
          <p className="text-muted text-sm" role="status">
            {data.enabled
              ? "On. Suggestions follow your activity."
              : "Off. We've stopped recording your activity and using it. You'll see popular items instead."}
          </p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Browsing history</CardTitle>
          <CardDescription>
            Your orders, reviews and chats are kept: this only clears the activity used for
            suggestions.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm" data-testid="history-count">
            {data.history
              ? `${data.history} ${data.history === 1 ? "activity" : "activities"} saved`
              : "Nothing saved"}
          </p>
          <Button variant="secondary" disabled={!data.history} onClick={() => setConfirming(true)}>
            <Trash2 aria-hidden /> Clear history
          </Button>
        </CardContent>
      </Card>
      <Dialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title="Clear your browsing history?"
        description="Your recently viewed items and suggestions start again. This can't be undone."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirming(false)}>
            Keep it
          </Button>
          <Button
            variant="danger"
            loading={clear.isPending}
            onClick={() => clear.mutate(undefined, { onSuccess: () => setConfirming(false) })}
          >
            Clear history
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
