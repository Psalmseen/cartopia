import { Clock, PartyPopper } from "lucide-react";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { SellerProfile } from "@/lib/seller";

export function ApplicationStatus({ profile }: { profile: SellerProfile }) {
  if (profile.verification_status === "verified") {
    return (
      <Card>
        <CardContent className="flex flex-col items-center gap-3 text-center">
          <PartyPopper className="text-primary size-10" aria-hidden />
          <h1 className="text-xl font-semibold">{profile.store_name} is approved</h1>
          <p className="text-muted text-sm">You can now add products and start selling.</p>
          <Link href="/seller" className={buttonVariants({ size: "lg" })}>
            Go to seller dashboard
          </Link>
        </CardContent>
      </Card>
    );
  }
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-3 text-center">
        <Clock className="text-accent size-10" aria-hidden />
        <h1 className="text-xl font-semibold">Application under review</h1>
        <p className="text-muted max-w-sm text-sm">
          Thanks! Our team is checking {profile.store_name}&apos;s details. This usually takes 1-2
          working days. We&apos;ll email you when it&apos;s done.
        </p>
        <Link href="/seller" className={buttonVariants({ variant: "secondary" })}>
          Go to seller dashboard
        </Link>
      </CardContent>
    </Card>
  );
}
