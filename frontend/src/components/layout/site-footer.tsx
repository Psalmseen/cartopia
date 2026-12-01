import Link from "next/link";

import { legal } from "@/lib/legal";

export function SiteFooter() {
  return (
    <footer className="border-border text-muted pb-tabbar border-t px-4 py-6 text-xs">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2">
        <span>© {legal.company}</span>
        <Link href="/terms" className="hover:underline">
          Terms
        </Link>
        <Link href="/privacy" className="hover:underline">
          Privacy
        </Link>
        <Link href="/returns" className="hover:underline">
          Returns and refunds
        </Link>
        <a href={`mailto:${legal.email}`} className="hover:underline">
          Contact
        </a>
      </div>
    </footer>
  );
}
