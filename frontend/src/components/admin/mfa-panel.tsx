"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useLogout } from "@/lib/auth";
import { useMfaDisable, useMfaEnable, useMfaSetup, useMfaStatus } from "@/lib/mfa";

/** Sets up, shows and turns off two-factor sign-in for the signed-in admin. */
export function MfaPanel({ gate = false }: { gate?: boolean }) {
  const { data: status, error } = useMfaStatus();
  const setup = useMfaSetup();
  const enable = useMfaEnable();
  const disable = useMfaDisable();
  const logout = useLogout();
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [saved, setSaved] = useState(false);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!status) return <PageSpinner />;

  if (recovery && !saved) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Save your recovery codes</CardTitle>
          <CardDescription>
            Each code works once if you lose your phone. They are shown only now. Store them
            somewhere safe, away from this computer.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <ul
            aria-label="Recovery codes"
            className="bg-surface-muted grid grid-cols-2 gap-2 rounded-md p-4 font-mono text-sm"
          >
            {recovery.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <Button className="self-start" onClick={() => setSaved(true)}>
            I have saved them
          </Button>
        </CardContent>
      </Card>
    );
  }

  if (gate && status.required && !status.verified && status.enabled) {
    return (
      <Alert tone="warning" title="Sign in again with your code">
        <p className="mb-3">
          This session started before two-factor sign-in was on. Sign out, then sign in with the
          code from your authenticator app.
        </p>
        <Button loading={logout.isPending} onClick={() => logout.mutate()}>
          Sign out
        </Button>
      </Alert>
    );
  }

  if (status.enabled) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Two-factor sign-in</CardTitle>
          <CardDescription>
            <Badge tone="success">On</Badge> Signing in asks for a code from your authenticator app.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {status.required ? (
            <p className="text-muted text-sm">
              It is required for admins, so it can&apos;t be turned off.
            </p>
          ) : (
            <form
              className="flex max-w-sm flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                disable.mutate({ password, code });
              }}
            >
              <Field label="Your password">
                <PasswordInput
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </Field>
              <Field label="Code from your app">
                <Input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </Field>
              {disable.error && <Alert tone="danger">{messageOf(disable.error)}</Alert>}
              <Button type="submit" variant="danger" loading={disable.isPending}>
                Turn off
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Set up two-factor sign-in</CardTitle>
        <CardDescription>
          {gate ? "Admins must use two-factor sign-in before they can continue. " : ""}
          You need an authenticator app such as Google Authenticator, Microsoft Authenticator or
          1Password.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {!setup.data ? (
          <>
            {setup.error && <Alert tone="danger">{messageOf(setup.error)}</Alert>}
            <Button className="self-start" loading={setup.isPending} onClick={() => setup.mutate()}>
              Start setup
            </Button>
          </>
        ) : (
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              enable.mutate(code, { onSuccess: (r) => setRecovery(r.recovery_codes) });
            }}
          >
            <p className="text-sm">Scan this with the app, then type the 6-digit code it shows.</p>
            <div
              role="img"
              aria-label="QR code for your authenticator app"
              className="w-fit rounded-md bg-white p-2 [&>svg]:size-48"
              dangerouslySetInnerHTML={{ __html: setup.data.qr_svg }}
            />
            <p className="text-muted text-sm">
              Can&apos;t scan? Enter this key in the app:{" "}
              <code className="font-mono break-all">{setup.data.secret}</code>
            </p>
            <Field label="6-digit code">
              <Input
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={8}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </Field>
            {enable.error && <Alert tone="danger">{messageOf(enable.error)}</Alert>}
            <Button type="submit" className="self-start" loading={enable.isPending}>
              Turn on
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
