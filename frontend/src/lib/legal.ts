/** Who the legal pages speak for. Set these in the host's environment before opening to the public. */
export const legal = {
  company: process.env.NEXT_PUBLIC_COMPANY_NAME || "Cartopia",
  email: process.env.NEXT_PUBLIC_SUPPORT_EMAIL || "support@cartopia.ng",
  address: process.env.NEXT_PUBLIC_COMPANY_ADDRESS || "Nigeria",
  /** Shows a notice that a lawyer hasn't reviewed the text yet. Set NEXT_PUBLIC_LEGAL_DRAFT=off once they have. */
  draft: process.env.NEXT_PUBLIC_LEGAL_DRAFT !== "off",
  updated: "2 December 2026",
};
