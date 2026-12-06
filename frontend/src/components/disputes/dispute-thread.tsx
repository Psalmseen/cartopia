"use client";

import { useState } from "react";

import { FilePicker } from "@/components/disputes/file-picker";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { apiFile } from "@/lib/env";
import { useDisputeAction, type Dispute } from "@/lib/disputes";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

const WHO = { buyer: "Buyer", seller: "Seller", admin: "Cartopia" };

export function EvidenceGallery({ dispute: d }: { dispute: Dispute }) {
  const upload = useDisputeAction(d.id);
  const [files, setFiles] = useState<File[]>([]);
  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <h2 className="font-semibold">Evidence</h2>
        {!d.evidence.length && <p className="text-muted text-sm">No photos or videos.</p>}
        <ul aria-label="Evidence" className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {d.evidence.map((e) => (
            <li key={e.id} className="flex flex-col gap-1">
              {e.kind === "video" ? (
                <video
                  controls
                  preload="metadata"
                  src={apiFile(e.url)}
                  className="border-border bg-surface-muted aspect-square w-full rounded-md border"
                />
              ) : (
                <a href={apiFile(e.url)} target="_blank" rel="noreferrer">
                  {/* eslint-disable-next-line @next/next/no-img-element -- private evidence */}
                  <img
                    src={apiFile(e.url)}
                    alt={`Evidence from the ${e.party}`}
                    className="border-border aspect-square w-full rounded-md border object-cover"
                  />
                </a>
              )}
              <span className="text-muted text-xs">
                {WHO[e.party]} · {shortWhen(e.created_at)}
              </span>
            </li>
          ))}
        </ul>
        {d.can_add && (
          <>
            {upload.error && <Alert tone="danger">{messageOf(upload.error)}</Alert>}
            <FilePicker files={files} onChange={setFiles} max={6} label="Add evidence" />
            {files.length > 0 && (
              <Button
                size="sm"
                className="self-start"
                loading={upload.isPending}
                onClick={() =>
                  upload.mutate({ type: "evidence", files }, { onSuccess: () => setFiles([]) })
                }
              >
                Upload {files.length} file{files.length > 1 ? "s" : ""}
              </Button>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function DisputeThread({ dispute: d }: { dispute: Dispute }) {
  const send = useDisputeAction(d.id);
  const [body, setBody] = useState("");
  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <h2 className="font-semibold">Discussion</h2>
        <ol aria-label="Discussion" className="flex flex-col gap-2">
          {!d.messages.length && <li className="text-muted text-sm">No messages yet.</li>}
          {d.messages.map((m) => (
            <li
              key={m.id}
              className={cn(
                "max-w-[85%] rounded-lg px-3 py-2 text-sm",
                m.mine ? "bg-primary-soft self-end" : "bg-surface-muted self-start",
              )}
            >
              <p className="text-muted text-xs font-medium">
                {m.mine ? "You" : WHO[m.party]} · {shortWhen(m.created_at)}
              </p>
              <p className="break-words whitespace-pre-wrap">{m.body}</p>
            </li>
          ))}
        </ol>
        {d.can_add && (
          <form
            className="flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!body.trim()) return;
              send.mutate({ type: "message", body: body.trim() }, { onSuccess: () => setBody("") });
            }}
          >
            {send.error && <Alert tone="danger">{messageOf(send.error)}</Alert>}
            <Textarea
              aria-label="Message about this report"
              maxLength={2000}
              className="min-h-16"
              placeholder="Write a message"
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
            <Button
              type="submit"
              size="sm"
              className="self-end"
              disabled={!body.trim()}
              loading={send.isPending}
            >
              Send
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
