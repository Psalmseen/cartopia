import { describe, expect, it } from "vitest";

import { catchUpFrom, type Message } from "@/lib/chat";
import { cardStatus, firstPayment, type DealCard } from "@/lib/deals";

const card = (status: string, expires_at: string | null = null) =>
  ({ status, expires_at }) as DealCard;
const message = (id: number, status?: string) =>
  ({ id, card: status ? card(status) : null }) as Message;

describe("cardStatus", () => {
  const now = Date.parse("2026-11-30T12:00:00Z");

  it("shows a waiting card past its deadline as expired", () => {
    expect(cardStatus(card("open", "2026-11-30T11:00:00Z"), now)).toBe("expired");
    expect(cardStatus(card("active", "2026-11-30T13:00:00Z"), now)).toBe("active");
  });

  it("leaves settled cards alone", () => {
    expect(cardStatus(card("accepted", "2026-11-29T00:00:00Z"), now)).toBe("accepted");
    expect(cardStatus(card("checkout", "2026-11-29T00:00:00Z"), now)).toBe("checkout");
  });
});

describe("firstPayment", () => {
  it("rounds up to the kobo, like the API", () => {
    expect(firstPayment(1_000_001, 60)).toBe(600_001);
    expect(firstPayment(9_000_000, 60)).toBe(5_400_000);
  });
});

describe("catchUpFrom", () => {
  it("starts after the newest message when nothing can still change", () => {
    expect(catchUpFrom([message(1), message(5, "used"), message(9)])).toBe(9);
  });

  it("goes back to the oldest card that is still waiting", () => {
    expect(catchUpFrom([message(1), message(5, "open"), message(7, "active"), message(9)])).toBe(4);
  });
});
