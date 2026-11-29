"use client";

import { FolderTree, Search, Store } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { useSuggestions, type Suggestion } from "@/lib/marketplace";
import { track } from "@/lib/track";
import { cn } from "@/lib/utils";

const hrefFor = (s: Suggestion) =>
  s.kind === "product"
    ? `/products/${s.slug}`
    : s.kind === "category"
      ? `/categories/${s.slug}`
      : `/search?store=${s.slug}`;

/** Header search with typo-tolerant suggestions (products, categories, stores). ARIA combobox. */
export function SearchBox({ store }: { store?: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const [value, setValue] = useState(params.get("q") ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [debounced, setDebounced] = useState(value);
  const listId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const { data: suggestions = [] } = useSuggestions(debounced, store);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), 150);
    return () => clearTimeout(t);
  }, [value]);

  useEffect(() => {
    const close = (e: MouseEvent) => !wrapper.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const go = (href: string) => {
    setOpen(false);
    setActive(-1);
    router.push(href);
  };
  const submit = () => {
    const q = value.trim();
    if (active >= 0 && suggestions[active]) {
      const s = suggestions[active];
      track({ type: "click_suggestion", query: q, properties: { kind: s.kind, slug: s.slug } });
      go(hrefFor(s));
    } else if (q) {
      go(`/search?q=${encodeURIComponent(q)}`);
    }
  };
  const showList = open && value.trim().length >= 2 && suggestions.length > 0;

  return (
    <div ref={wrapper} className="relative flex-1">
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Search
          className="text-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
          aria-hidden
        />
        <input
          type="search"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          aria-label={store ? "Search this store" : "Search products and stores"}
          placeholder={store ? "Search this store" : "Search products and stores"}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => Math.min(a + 1, suggestions.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => Math.max(a - 1, -1));
            } else if (e.key === "Escape") {
              setOpen(false);
            }
          }}
          className="border-border bg-surface-muted placeholder:text-muted focus-visible:border-ring focus-visible:bg-surface h-10 w-full rounded-full border pr-4 pl-9 text-base focus-visible:outline-none md:text-sm"
        />
      </form>
      {showList && (
        <ul
          id={listId}
          role="listbox"
          className="border-border bg-surface shadow-card absolute inset-x-0 top-12 z-50 max-h-[70vh] overflow-y-auto rounded-lg border p-1"
        >
          {suggestions.map((s, i) => (
            <li
              key={`${s.kind}-${s.slug}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                track({
                  type: "click_suggestion",
                  query: value.trim(),
                  properties: { kind: s.kind, slug: s.slug },
                });
                go(hrefFor(s));
              }}
              onMouseEnter={() => setActive(i)}
              className={cn(
                "flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm",
                i === active && "bg-surface-muted",
              )}
            >
              {s.kind === "product" ? (
                s.thumb_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- tiny API thumbnail
                  <img src={s.thumb_url} alt="" className="size-9 rounded object-cover" />
                ) : (
                  <Search className="text-muted size-4" aria-hidden />
                )
              ) : s.kind === "category" ? (
                <FolderTree className="text-muted size-4" aria-hidden />
              ) : (
                <Store className="text-muted size-4" aria-hidden />
              )}
              <span className="min-w-0 flex-1 truncate">{s.label}</span>
              {s.hint && <span className="text-muted text-xs">{s.hint}</span>}
              {s.kind === "store" && !s.hint && <span className="text-muted text-xs">Store</span>}
            </li>
          ))}
          {value.trim() && (
            <li
              role="option"
              aria-selected={false}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => go(`/search?q=${encodeURIComponent(value.trim())}`)}
              className="text-primary hover:bg-surface-muted flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm"
            >
              <Search className="size-4" aria-hidden /> Search for &ldquo;{value.trim()}&rdquo;
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
