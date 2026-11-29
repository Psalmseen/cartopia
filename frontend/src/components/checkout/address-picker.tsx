"use client";

import { Plus } from "lucide-react";

import { AddressForm } from "@/components/orders/address-form";
import { Button } from "@/components/ui/button";
import type { Address } from "@/lib/orders";
import { cn } from "@/lib/utils";

export function AddressPicker({
  addresses,
  selected,
  onSelect,
  adding,
  setAdding,
  defaults,
}: {
  addresses: Address[];
  selected: string | null;
  onSelect: (id: string) => void;
  adding: boolean;
  setAdding: (v: boolean) => void;
  defaults: { full_name?: string; phone?: string | null };
}) {
  return (
    <div className="flex flex-col gap-3">
      {addresses.map((a) => (
        <label
          key={a.id}
          className={cn(
            "flex cursor-pointer gap-3 rounded-md border p-3 text-sm",
            a.id === selected ? "border-primary bg-primary-soft" : "border-border",
          )}
        >
          <input
            type="radio"
            name="address"
            className="mt-1 accent-[var(--primary)]"
            checked={a.id === selected}
            onChange={() => onSelect(a.id)}
          />
          <span>
            <strong>{a.full_name}</strong> · {a.phone}
            <span className="text-muted block">
              {a.street}, {a.city}, {a.state}
            </span>
          </span>
        </label>
      ))}
      {adding || !addresses.length ? (
        <AddressForm
          defaults={defaults}
          onSaved={(a) => {
            onSelect(a.id);
            setAdding(false);
          }}
          onCancel={addresses.length ? () => setAdding(false) : undefined}
        />
      ) : (
        <Button
          variant="secondary"
          size="sm"
          className="self-start"
          onClick={() => setAdding(true)}
        >
          <Plus aria-hidden /> New address
        </Button>
      )}
    </div>
  );
}
