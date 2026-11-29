type ValidationItem = { loc: (string | number)[]; msg: string };
type ErrorBody = { detail?: string | ValidationItem[] } | undefined;

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: ErrorBody,
  ) {
    super(errorMessage(body, status));
  }

  /** Field-level messages from FastAPI 422 responses, keyed by field name. */
  get fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    if (Array.isArray(this.body?.detail)) {
      for (const item of this.body.detail) {
        const field = String(item.loc.at(-1) ?? "");
        if (field && !out[field]) out[field] = cleanMsg(item.msg);
      }
    }
    return out;
  }
}

const cleanMsg = (msg: string) => msg.replace(/^Value error, /, "");

function errorMessage(body: ErrorBody, status: number): string {
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail) && body.detail[0]) return cleanMsg(body.detail[0].msg);
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return "Request failed. Please try again.";
}

/** Turn an openapi-fetch result into data or a thrown ApiError (for React Query). */
export async function unwrap<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await promise;
  } catch {
    throw new ApiError(0, { detail: "Can't reach Cartopia. Check your internet connection." });
  }
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.response.status, result.error as ErrorBody);
  }
  return result.data as T;
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
