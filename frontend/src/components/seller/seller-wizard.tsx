"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";

import { FormError } from "@/components/auth/form-error";
import { RegisterForm } from "@/components/auth/register-form";
import { ApplicationStatus } from "@/components/seller/application-status";
import { DocumentUploader } from "@/components/seller/document-uploader";
import { StoreDetailsForm } from "@/components/seller/store-details-form";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { Stepper } from "@/components/ui/stepper";
import { messageOf } from "@/lib/api/errors";
import { hasRole, useMe } from "@/lib/auth";
import { forgetInvite, rememberInvite } from "@/lib/invite";
import { useInviteCheck, useSignupStatus } from "@/lib/pilot";
import { setPersona } from "@/lib/persona";
import {
  DOCUMENT_LABELS,
  useMySellerProfile,
  useSubmitApplication,
  type SellerProfile,
} from "@/lib/seller";

const subscribeNever = () => () => {};
const STEPS = ["Account", "Store", "Verification", "Review"];
const OPTIONAL_DOCS = ["proof_of_address"] as const;

export function SellerWizard() {
  const { data: me, isPending: meLoading } = useMe();
  const { data: profile, isPending: profileLoading } = useMySellerProfile(!!me);
  const [step, setStep] = useState<number | null>(null);
  const invite = useSyncExternalStore(subscribeNever, rememberInvite, () => undefined);
  const { data: signup } = useSignupStatus();
  const check = useInviteCheck(invite ?? null);

  if (meLoading || (me && profileLoading) || invite === undefined || !signup)
    return <PageSpinner />;

  const mayApply = !signup.invite_only || hasRole(me, "admin") || (!!invite && !!check.data?.valid);
  if (!profile && !mayApply) {
    if (invite && check.isPending) return <PageSpinner />;
    return (
      <Card>
        <CardHeader>
          <CardTitle>Selling is by invitation for now</CardTitle>
          <CardDescription>
            {invite
              ? "This invite link has already been used, has expired or is no longer valid. Ask us for a new one."
              : "We are letting in a small group of sellers first. If you have an invite link, open it to apply."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Link href="/" className="text-primary text-sm font-medium underline">
            Back to shopping
          </Link>
        </CardContent>
      </Card>
    );
  }

  if (
    profile &&
    (profile.verification_status === "pending" || profile.verification_status === "verified")
  ) {
    return <ApplicationStatus profile={profile} />;
  }

  // Default step: wherever the seller left off.
  const current = step ?? (!me ? 0 : !profile ? 1 : profile.documents.length === 0 ? 2 : 3);

  return (
    <div className="flex flex-col gap-6">
      <Stepper steps={STEPS} current={current} />
      {profile?.verification_status === "rejected" && profile.rejection_reason && (
        <Alert tone="warning" title="Please update your application">
          {profile.rejection_reason}
        </Alert>
      )}
      <Card>
        {current === 0 && (
          <>
            <CardHeader>
              <CardTitle>Create your account</CardTitle>
              <CardDescription>You&apos;ll use this account to shop and to sell.</CardDescription>
            </CardHeader>
            <CardContent>
              <RegisterForm
                submitLabel="Continue"
                loginHref="/login?next=/sell/apply"
                onRegistered={() => setStep(1)}
              />
            </CardContent>
          </>
        )}
        {current === 1 && me && (
          <>
            <CardHeader>
              <CardTitle>Tell us about your store</CardTitle>
              <CardDescription>You can change your description later.</CardDescription>
            </CardHeader>
            <CardContent>
              <StoreDetailsForm
                profile={profile ?? null}
                defaultPhone={me.phone}
                inviteCode={invite ?? null}
                onSaved={() => {
                  forgetInvite();
                  setPersona("seller");
                  setStep(2);
                }}
              />
            </CardContent>
          </>
        )}
        {current === 2 && profile && (
          <DocumentsStep profile={profile} onBack={() => setStep(1)} onNext={() => setStep(3)} />
        )}
        {current === 3 && profile && <ReviewStep profile={profile} onEdit={setStep} />}
      </Card>
    </div>
  );
}

function DocumentsStep({
  profile,
  onBack,
  onNext,
}: {
  profile: SellerProfile;
  onBack: () => void;
  onNext: () => void;
}) {
  const have = new Set(profile.documents.map((d) => d.doc_type));
  const missing = profile.required_documents.filter((d) => !have.has(d));
  return (
    <>
      <CardHeader>
        <CardTitle>Verify your identity</CardTitle>
        <CardDescription>
          Buyers trust verified sellers. Your documents are private and only seen by the Cartopia
          review team. JPG, PNG or PDF, up to 5 MB each.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {profile.required_documents.map((d) => (
          <DocumentUploader key={d} docType={d} profile={profile} required />
        ))}
        {OPTIONAL_DOCS.map((d) => (
          <DocumentUploader key={d} docType={d} profile={profile} required={false} />
        ))}
        <div className="mt-3 flex justify-between gap-3">
          <Button variant="ghost" onClick={onBack}>
            <ArrowLeft aria-hidden /> Back
          </Button>
          <Button size="lg" disabled={missing.length > 0} onClick={onNext}>
            Continue
          </Button>
        </div>
      </CardContent>
    </>
  );
}

function ReviewStep({
  profile,
  onEdit,
}: {
  profile: SellerProfile;
  onEdit: (step: number) => void;
}) {
  const submit = useSubmitApplication();
  const rows: [string, string | null | undefined][] = [
    ["Store name", profile.store_name],
    ["Store link", `${profile.slug}.cartopia.ng`],
    [
      "Business type",
      profile.business_type === "individual" ? "Individual" : "Registered business",
    ],
    ["CAC number", profile.cac_number],
    ["Phone", profile.phone],
    ["Location", `${profile.city}, ${profile.state}`],
    ["Address", profile.address],
  ];
  return (
    <>
      <CardHeader>
        <CardTitle>Review and submit</CardTitle>
        <CardDescription>Check everything is correct before sending it for review.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <FormError message={submit.error ? messageOf(submit.error) : null} />
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold">Store details</h3>
            <Button variant="link" size="sm" onClick={() => onEdit(1)}>
              Edit
            </Button>
          </div>
          <dl className="divide-border border-border divide-y rounded-md border text-sm">
            {rows
              .filter(([, v]) => v)
              .map(([k, v]) => (
                <div key={k} className="grid grid-cols-3 gap-3 px-3 py-2.5">
                  <dt className="text-muted">{k}</dt>
                  <dd className="col-span-2 break-words">{v}</dd>
                </div>
              ))}
          </dl>
        </section>
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold">Documents</h3>
            <Button variant="link" size="sm" onClick={() => onEdit(2)}>
              Edit
            </Button>
          </div>
          <ul className="flex flex-col gap-1 text-sm">
            {profile.documents.map((d) => (
              <li key={d.id}>
                ✓ {DOCUMENT_LABELS[d.doc_type].title}{" "}
                <span className="text-muted">({d.original_name})</span>
              </li>
            ))}
          </ul>
        </section>
        <p className="text-muted text-xs">
          By submitting you confirm these details are accurate and agree to Cartopia&apos;s{" "}
          <Link href="/sell" className="underline">
            seller terms
          </Link>
          .
        </p>
        <Button size="lg" loading={submit.isPending} onClick={() => submit.mutate()}>
          Submit for review
        </Button>
      </CardContent>
    </>
  );
}
