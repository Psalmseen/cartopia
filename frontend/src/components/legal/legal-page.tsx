import type { ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { legal } from "@/lib/legal";

export function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <article className="[&_a]:text-primary mx-auto flex max-w-2xl flex-col gap-4 px-4 py-10 text-sm leading-relaxed [&_a]:underline [&_h2]:mt-4 [&_h2]:text-lg [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc">
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      <p className="text-muted">Last updated {legal.updated}</p>
      {legal.draft && (
        <Alert tone="warning" title="Draft">
          This text is a working draft and has not yet been reviewed by a lawyer.
        </Alert>
      )}
      {children}
    </article>
  );
}
