"use client";

import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/** Native <dialog> modal: focus trapping, Esc to close and backdrop come from the browser. */
export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  className,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
    // Leaving the page keeps it around, hidden. A modal left open there would go on blocking
    // every click and key press on the next page, so close it on the way out.
    return () => {
      if (el.open) el.close();
    };
  }, [open]);

  return (
    <dialog
      ref={ref}
      // The close event arrives later: ignore it if the dialog has been opened again since.
      onClose={() => {
        if (!ref.current?.open) onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
      className={cn(
        "border-border bg-surface text-foreground shadow-card m-auto w-[calc(100%-2rem)] max-w-lg rounded-lg border p-0 backdrop:bg-black/50",
        className,
      )}
    >
      {open && (
        <div className="flex flex-col gap-4 p-5 sm:p-6">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold">{title}</h2>
              {description && <p className="text-muted mt-1 text-sm">{description}</p>}
            </div>
            <button
              onClick={onClose}
              aria-label="Close"
              className="text-muted hover:bg-surface-muted hover:text-foreground rounded-md p-1"
            >
              <X className="size-5" />
            </button>
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}
