import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "@/lib/api/errors";

/** Map FastAPI 422 field errors onto react-hook-form; return whatever is left as a message. */
export function applyServerErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): string | null {
  if (error instanceof ApiError) {
    const byField = error.fieldErrors;
    let mapped = false;
    for (const f of fields) {
      if (byField[f]) {
        setError(f, { message: byField[f] });
        mapped = true;
      }
    }
    return mapped ? null : error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}
