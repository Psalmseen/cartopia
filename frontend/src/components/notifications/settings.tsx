"use client";

import { Download, Share } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { messageOf } from "@/lib/api/errors";
import { useInstall } from "@/lib/install";
import { usePreferences, type Preferences } from "@/lib/notifications";
import { disablePush, enablePush, usePushState } from "@/lib/push";

const LABELS: Record<string, { title: string; channels: Record<string, string> }> = {
  chat: { title: "Chat messages", channels: { push: "Push", email: "Email" } },
  orders: { title: "Orders and payments", channels: { push: "Push", email: "Email" } },
  account: { title: "Account and store updates", channels: { push: "Push" } },
};

function Switch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input
        type="checkbox"
        role="switch"
        className="size-4 accent-[var(--primary)]"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      {label}
    </label>
  );
}

function ThisDevice() {
  const { state, refresh } = usePushState();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
    refresh();
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium">Push notifications on this device</p>
          <p className="text-muted text-xs">
            {
              {
                loading: "Checking…",
                on: "On. You'll hear about messages even when Cartopia is closed.",
                off: "Off.",
                blocked: "Blocked. Allow notifications in your browser's site settings.",
                unsupported: "This browser doesn't support push notifications.",
              }[state]
            }
          </p>
        </div>
        {state === "off" && (
          <Button size="sm" loading={busy} onClick={() => run(enablePush)}>
            Turn on
          </Button>
        )}
        {state === "on" && (
          <Button size="sm" variant="secondary" loading={busy} onClick={() => run(disablePush)}>
            Turn off
          </Button>
        )}
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
    </div>
  );
}

function InstallApp() {
  const { state, install } = useInstall();
  if (state === "installed") return null;
  return (
    <div className="border-border flex flex-wrap items-center justify-between gap-3 border-t pt-4">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">Install Cartopia</p>
        <p className="text-muted text-xs">
          {state === "ios" ? (
            <>
              Tap <Share className="inline size-3.5" aria-label="Share" /> then &ldquo;Add to Home
              Screen&rdquo;. iPhones only allow notifications for installed apps.
            </>
          ) : state === "available" ? (
            "Add it to your home screen and open it like any app."
          ) : (
            "Use your browser's menu to install or add Cartopia to your home screen."
          )}
        </p>
      </div>
      {state === "available" && (
        <Button size="sm" onClick={install}>
          <Download aria-hidden /> Install
        </Button>
      )}
    </div>
  );
}

export function NotificationSettings() {
  const { data, error, save } = usePreferences();
  const preferences = data?.preferences;
  const set = (category: string, channel: string, value: boolean) => {
    const next: Preferences = {
      ...preferences,
      [category]: { ...preferences![category], [channel]: value },
    };
    save.mutate(next);
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Settings</CardTitle>
        <CardDescription>Choose how Cartopia reaches you.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <ThisDevice />
        <div className="border-border flex flex-col gap-3 border-t pt-4">
          {(error || save.error) && <Alert tone="danger">{messageOf(error ?? save.error)}</Alert>}
          {preferences &&
            Object.entries(LABELS).map(([category, { title, channels }]) => (
              <fieldset
                key={category}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <legend className="float-left text-sm font-medium">{title}</legend>
                <div className="flex gap-4">
                  {Object.entries(channels).map(([channel, label]) => (
                    <Switch
                      key={channel}
                      label={label}
                      checked={!!preferences[category]?.[channel]}
                      onChange={(v) => set(category, channel, v)}
                    />
                  ))}
                </div>
              </fieldset>
            ))}
        </div>
        <InstallApp />
      </CardContent>
    </Card>
  );
}
