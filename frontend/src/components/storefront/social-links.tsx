import { AtSign, MessageCircle, Music2, ThumbsUp } from "lucide-react";

import type { StoreConfig } from "@/lib/storefront-types";

/** Links are built from validated handles, never from seller-supplied URLs. */
export function SocialLinks({ social }: { social: StoreConfig["social"] }) {
  if (!social) return null;
  const links = [
    social.whatsapp && {
      label: "WhatsApp",
      icon: MessageCircle,
      href: `https://wa.me/${social.whatsapp.replace(/\D/g, "")}`,
    },
    social.instagram && {
      label: "Instagram",
      icon: AtSign,
      href: `https://instagram.com/${encodeURIComponent(social.instagram)}`,
    },
    social.tiktok && {
      label: "TikTok",
      icon: Music2,
      href: `https://tiktok.com/@${encodeURIComponent(social.tiktok)}`,
    },
    social.facebook && {
      label: "Facebook",
      icon: ThumbsUp,
      href: `https://facebook.com/${encodeURIComponent(social.facebook)}`,
    },
  ].filter((l) => !!l);
  if (!links.length) return null;
  return (
    <ul className="flex flex-wrap gap-2">
      {links.map(({ label, icon: Icon, href }) => (
        <li key={label}>
          <a
            href={href}
            target="_blank"
            rel="noreferrer nofollow"
            className="border-border bg-surface hover:bg-surface-muted inline-flex items-center gap-1.5 rounded-md border px-3 py-2 text-sm font-medium"
          >
            <Icon className="text-primary size-4" aria-hidden /> {label}
          </a>
        </li>
      ))}
    </ul>
  );
}
