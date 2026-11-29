"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { use, useEffect } from "react";

import { SearchView } from "@/components/market/search-view";
import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useCategoryPage } from "@/lib/marketplace";
import { track } from "@/lib/track";

export function CategoryView({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  const { data: cat, error } = useCategoryPage(slug);

  useEffect(() => {
    if (cat) track({ type: "view_category", category_id: cat.id });
  }, [cat]);

  if (error)
    return (
      <Alert tone="danger" className="m-4">
        {messageOf(error)}
      </Alert>
    );
  if (!cat) return <PageSpinner />;

  const department = cat.parent ?? cat;
  return (
    <>
      <nav
        aria-label="Breadcrumb"
        className="text-muted mx-auto flex max-w-6xl items-center gap-1 px-4 pt-5 text-sm"
      >
        <Link href="/" className="hover:text-foreground">
          Home
        </Link>
        <ChevronRight className="size-3.5" aria-hidden />
        <Link href={`/categories/${department.slug}`} className="hover:text-foreground">
          {department.name}
        </Link>
        {cat.parent && (
          <>
            <ChevronRight className="size-3.5" aria-hidden />
            <span className="text-foreground">{cat.name}</span>
          </>
        )}
      </nav>
      {cat.parent && (cat.children?.length ?? 0) > 1 && (
        <nav
          aria-label={`More in ${department.name}`}
          className="mx-auto flex max-w-6xl gap-2 overflow-x-auto px-4 pt-3"
        >
          {cat.children!.map((c) => (
            <Link
              key={c.slug}
              href={`/categories/${c.slug}`}
              aria-current={c.slug === cat.slug ? "page" : undefined}
              className={
                c.slug === cat.slug
                  ? "bg-primary text-primary-foreground shrink-0 rounded-full px-3 py-1.5 text-xs font-medium"
                  : "border-border bg-surface hover:bg-surface-muted shrink-0 rounded-full border px-3 py-1.5 text-xs font-medium"
              }
            >
              {c.name}
            </Link>
          ))}
        </nav>
      )}
      <SearchView
        key={cat.slug}
        title={cat.name}
        fixedCategory={cat.slug}
        // Departments filter within their categories; a category page links to its siblings instead.
        categoryLinks={
          cat.parent
            ? undefined
            : (cat.children ?? []).map((c) => ({ label: c.name, value: c.slug }))
        }
      />
    </>
  );
}
