import type { Schemas } from "@/lib/api/client";

export function AddressBlock({ address: a }: { address: Schemas["ShippingAddress"] }) {
  return (
    <address className="text-sm not-italic">
      <strong>{a.full_name}</strong>
      <br />
      {a.street}, {a.city}, {a.state}
      <br />
      <a href={`tel:${a.phone}`} className="text-primary">
        {a.phone}
      </a>
      {a.note && <span className="text-muted block">Note: {a.note}</span>}
    </address>
  );
}
