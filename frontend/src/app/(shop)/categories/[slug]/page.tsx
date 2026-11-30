import type { Metadata } from "next";
import { Suspense } from "react";

import { CategoryView } from "@/components/market/category-view";
import { PageSpinner } from "@/components/ui/spinner";
import { getCategory } from "@/lib/seo-data";

export async function generateMetadata({
  params,
}: PageProps<"/categories/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const category = await getCategory(slug);
  if (!category) return { title: "Category not found", robots: { index: false } };
  return {
    title: category.name,
    description: `Shop ${category.name} from verified sellers on Cartopia.`,
    alternates: { canonical: `/categories/${category.slug}` },
  };
}

export default function CategoryPage({ params }: PageProps<"/categories/[slug]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <CategoryView params={params} />
    </Suspense>
  );
}
