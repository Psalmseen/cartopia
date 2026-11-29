"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { AddressForm } from "@/components/orders/address-form";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useAddresses, useDeleteAddress } from "@/lib/orders";

export function AddressBook() {
  const { data, error } = useAddresses();
  const remove = useDeleteAddress();
  const [editing, setEditing] = useState<string | "new" | null>(null);
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Delivery addresses</h1>
      {remove.error && <Alert tone="danger">{messageOf(remove.error)}</Alert>}
      {data.map((a) => (
        <Card key={a.id}>
          <CardContent>
            {editing === a.id ? (
              <AddressForm
                address={a}
                onSaved={() => setEditing(null)}
                onCancel={() => setEditing(null)}
              />
            ) : (
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="text-sm">
                  <p className="font-semibold">
                    {a.full_name} {a.is_default && <Badge tone="brand">Default</Badge>}
                  </p>
                  <p>
                    {a.street}, {a.city}, {a.state}
                  </p>
                  <p className="text-muted">{a.phone}</p>
                </div>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => setEditing(a.id)}>
                    <Pencil aria-hidden /> Edit
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => remove.mutate(a.id)}>
                    <Trash2 aria-hidden /> Remove
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      ))}
      {editing === "new" ? (
        <Card>
          <CardContent>
            <AddressForm onSaved={() => setEditing(null)} onCancel={() => setEditing(null)} />
          </CardContent>
        </Card>
      ) : (
        <Button variant="secondary" className="self-start" onClick={() => setEditing("new")}>
          <Plus aria-hidden /> Add address
        </Button>
      )}
    </div>
  );
}
