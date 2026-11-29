import { z } from "zod";

/** Mirrors backend rules (app/schemas/auth.py, app/utils/phone.py) for instant feedback. */
export const password = z
  .string()
  .min(8, "Use at least 8 characters")
  .max(128)
  .regex(/[A-Za-z]/, "Include at least one letter")
  .regex(/\d/, "Include at least one number");

const NG_MOBILE = /^(?:\+?234|0)[789][01]\d{8}$/;
export const ngPhone = z
  .string()
  .trim()
  .refine((v) => NG_MOBILE.test(v.replace(/[\s\-()]/g, "")), {
    message: "Enter a valid Nigerian mobile number, e.g. 0803 123 4567",
  });

export const optionalNgPhone = z.union([z.literal(""), ngPhone]);

/** Only allow same-site relative redirects. */
export function safeNext(next: string | null, fallback = "/") {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : fallback;
}
