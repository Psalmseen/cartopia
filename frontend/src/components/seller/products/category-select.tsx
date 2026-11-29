"use client";

import { useState } from "react";

import { Select } from "@/components/ui/input";
import { useCategories } from "@/lib/catalog";

/** Department → category picker. Products must be filed under a specific (leaf) category. */
export function CategorySelect({
  value,
  onChange,
  invalid,
}: {
  value: string;
  onChange: (id: string) => void;
  invalid?: boolean;
}) {
  const { data: tree = [] } = useCategories();
  const owner = tree.find((d) => d.children?.some((c) => c.id === value));
  const [picked, setPicked] = useState<string | null>(null);
  const department = tree.find((d) => d.id === (picked ?? owner?.id));

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <Select
        aria-label="Department"
        aria-invalid={invalid && !department ? true : undefined}
        value={department?.id ?? ""}
        onChange={(e) => {
          setPicked(e.target.value);
          onChange("");
        }}
      >
        <option value="">Department</option>
        {tree.map((d) => (
          <option key={d.id} value={d.id}>
            {d.name}
          </option>
        ))}
      </Select>
      <Select
        aria-label="Category"
        aria-invalid={invalid ? true : undefined}
        value={value}
        disabled={!department}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">Category</option>
        {department?.children?.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </Select>
    </div>
  );
}
