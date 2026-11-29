"use client";

import { ImagePlus, RotateCcw, Send, X } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import { useSendImage, useSendMessage } from "@/lib/chat";
import { formatNaira } from "@/lib/money";
import { sendTyping } from "@/lib/realtime";

export type Subject = { slug: string; title: string; price: number };

export function Composer({
  conversationId,
  subject,
  onSubjectDone,
}: {
  conversationId: string;
  /** The product this chat was opened from, attached to the next message. */
  subject: Subject | null;
  onSubjectDone: () => void;
}) {
  const [text, setText] = useState("");
  const send = useSendMessage(conversationId);
  const photo = useSendImage(conversationId);
  const input = useRef<HTMLInputElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const failed = send.isError ? send.variables : null;
  const error = send.error ?? photo.error;

  const deliver = (body: string, clientId: string = crypto.randomUUID()) => {
    send.mutate(
      { body, client_id: clientId, product_slug: subject?.slug },
      { onSuccess: () => onSubjectDone() },
    );
  };

  const submit = () => {
    const body = text.trim();
    if (!body || send.isPending) return;
    setText("");
    deliver(body);
    area.current?.focus();
  };

  return (
    <div className="border-border bg-surface border-t p-3">
      {subject && (
        <div className="bg-surface-muted mb-2 flex items-center gap-2 rounded-md px-3 py-2 text-sm">
          <span className="min-w-0 flex-1 truncate">
            Asking about <strong>{subject.title}</strong> · {formatNaira(subject.price)}
          </span>
          <button aria-label="Don't attach this product" onClick={onSubjectDone}>
            <X className="text-muted size-4" />
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-danger mb-2 flex flex-wrap items-center gap-2 text-xs">
          {messageOf(error)}
          {failed && (
            <button
              className="inline-flex items-center gap-1 font-semibold underline"
              // Same client_id: if it did arrive, it won't be duplicated.
              onClick={() => deliver(failed.body, failed.client_id)}
            >
              <RotateCcw className="size-3" aria-hidden /> Retry &ldquo;{failed.body.slice(0, 20)}
              &rdquo;
            </button>
          )}
        </p>
      )}
      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="sr-only"
          aria-label="Attach a photo"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) photo.mutate(file);
            e.target.value = "";
          }}
        />
        <Button
          variant="ghost"
          size="icon"
          aria-label="Send a photo"
          loading={photo.isPending}
          onClick={() => input.current?.click()}
        >
          {!photo.isPending && <ImagePlus />}
        </Button>
        <textarea
          ref={area}
          rows={1}
          maxLength={2000}
          aria-label="Message"
          placeholder="Write a message"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            if (e.target.value) sendTyping(conversationId);
          }}
          onKeyDown={(e) => {
            // Enter sends on keyboards; Shift+Enter makes a new line. Touch keyboards use the button.
            if (e.key === "Enter" && !e.shiftKey && matchMedia("(pointer: fine)").matches) {
              e.preventDefault();
              submit();
            }
          }}
          className="border-input bg-surface focus-visible:border-ring field-sizing-content max-h-32 min-h-10 flex-1 resize-none rounded-2xl border px-3.5 py-2 text-base outline-none md:text-sm"
        />
        <Button type="submit" size="icon" aria-label="Send" disabled={!text.trim()}>
          <Send />
        </Button>
      </form>
    </div>
  );
}
