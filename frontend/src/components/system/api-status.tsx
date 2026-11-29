"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api/client";

type Status = "checking" | "ok" | "degraded" | "down";

/** Dev aid for Phase 0: shows whether the browser can reach the API, DB and Redis. */
export function ApiStatus() {
  const [status, setStatus] = useState<Status>("checking");
  const [detail, setDetail] = useState("");

  useEffect(() => {
    api
      .GET("/api/v1/health/ready")
      .then(({ data, error }) => {
        const body = data ?? (error as typeof data);
        if (!body) return setStatus("down");
        setStatus(body.status);
        setDetail(`database ${body.database ? "✓" : "✗"} · redis ${body.redis ? "✓" : "✗"}`);
      })
      .catch(() => setStatus("down"));
  }, []);

  const color = {
    checking: "bg-gray-400",
    ok: "bg-brand",
    degraded: "bg-amber-500",
    down: "bg-red-600",
  }[status];

  return (
    <p className="text-muted flex items-center gap-2 text-sm" aria-live="polite">
      <span className={`inline-block size-2.5 rounded-full ${color}`} />
      API: {status}
      {detail && <span>({detail})</span>}
    </p>
  );
}
