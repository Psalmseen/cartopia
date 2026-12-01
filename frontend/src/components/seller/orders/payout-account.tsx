"use client";

import { Landmark } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { messageOf } from "@/lib/api/errors";
import { useAccountActions, useBanks, type PayoutSummary } from "@/lib/payouts";

export function PayoutAccountCard({ account }: { account: PayoutSummary["account"] }) {
  const [editing, setEditing] = useState(false);
  const [bank, setBank] = useState("");
  const [number, setNumber] = useState("");
  const [password, setPassword] = useState("");
  const banks = useBanks();
  const { resolve, save } = useAccountActions();
  // The confirmed name belongs to exactly this bank and number.
  const checked =
    resolve.data &&
    resolve.variables?.bank_code === bank &&
    resolve.variables.account_number === number
      ? resolve.data.account_name
      : null;
  const error = banks.error ?? resolve.error ?? save.error;
  const showForm = editing || !account;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Landmark className="text-primary size-5" aria-hidden /> Payout bank account
        </CardTitle>
        <CardDescription>
          {account
            ? `${account.account_name} · ${account.bank_name} · ••••${account.account_last4}`
            : "Add the account you want to be paid into."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {save.isSuccess && !editing && (
          <Alert tone="success">Saved. We&apos;ve emailed you to confirm the change.</Alert>
        )}
        {!showForm ? (
          <Button variant="secondary" className="self-start" onClick={() => setEditing(true)}>
            Change account
          </Button>
        ) : (
          <form
            className="grid gap-4 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!checked) {
                resolve.mutate({ bank_code: bank, account_number: number });
                return;
              }
              save.mutate(
                { bank_code: bank, account_number: number, password },
                {
                  onSuccess: () => {
                    setEditing(false);
                    setPassword("");
                    setNumber("");
                    resolve.reset();
                  },
                },
              );
            }}
          >
            {error && (
              <div className="sm:col-span-2">
                <Alert tone="danger">{messageOf(error)}</Alert>
              </div>
            )}
            <Field label="Bank">
              <Select value={bank} onChange={(e) => setBank(e.target.value)}>
                <option value="">Select bank</option>
                {banks.data?.map((b) => (
                  <option key={b.code} value={b.code}>
                    {b.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Account number" hint="10 digits">
              <Input
                inputMode="numeric"
                maxLength={10}
                value={number}
                onChange={(e) => setNumber(e.target.value.replace(/\D/g, ""))}
              />
            </Field>
            {checked && (
              <>
                <div className="sm:col-span-2">
                  <Alert tone="success" title={checked}>
                    Check this is your account before saving.
                  </Alert>
                </div>
                <Field
                  label="Your Cartopia password"
                  hint="Needed to change where your money goes"
                  className="sm:col-span-2"
                >
                  <PasswordInput
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </Field>
              </>
            )}
            <div className="flex gap-2 sm:col-span-2">
              <Button
                type="submit"
                loading={resolve.isPending || save.isPending}
                disabled={!bank || number.length !== 10 || (!!checked && !password)}
              >
                {checked ? "Save account" : "Check account"}
              </Button>
              {account && (
                <Button variant="ghost" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              )}
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
