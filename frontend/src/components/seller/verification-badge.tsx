import { BadgeCheck, Clock, FilePen, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { VerificationStatus } from "@/lib/seller";

const MAP = {
  draft: { tone: "neutral", icon: FilePen, label: "Application not submitted" },
  pending: { tone: "warning", icon: Clock, label: "Under review" },
  verified: { tone: "success", icon: BadgeCheck, label: "Verified seller" },
  rejected: { tone: "danger", icon: XCircle, label: "Needs changes" },
} as const;

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  const { tone, icon: Icon, label } = MAP[status];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden /> {label}
    </Badge>
  );
}
