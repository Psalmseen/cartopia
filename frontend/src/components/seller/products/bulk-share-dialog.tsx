"use client";

import { Check, Copy, Download, Share2 } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { useSellerProductsById } from "@/lib/catalog";
import {
  canShareAll,
  fetchPicture,
  fetchPictures,
  MAX_LISTED,
  MAX_PICTURES,
  pictureUrl,
  saveFiles,
  SHARE_FORMATS,
  shareListText,
  shareText,
  type ShareFormat,
} from "@/lib/share";
import { cn } from "@/lib/utils";

/** Share several live products at once: their pictures together, or one message listing them. */
export function BulkShareDialog({
  productIds,
  onClose,
}: {
  productIds: string[];
  onClose: () => void;
}) {
  const { products, loading } = useSellerProductsById(productIds);
  const [format, setFormat] = useState<ShareFormat>("story");
  const [edited, setEdited] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  const live = products.filter((p) => p.status === "active");
  const skipped = products.length - live.length;
  const message = edited ?? shareListText(live);
  const pictures = live.slice(0, MAX_PICTURES);

  const guard = async (work: () => Promise<void>) => {
    setError(null);
    setBusy(true);
    try {
      await work();
    } catch (e) {
      // Closing the phone's share menu isn't a failure.
      if (!(e instanceof DOMException && e.name === "AbortError")) setError(messageOf(e));
    }
    setBusy(false);
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title={`Share ${live.length || productIds.length} ${(live.length || productIds.length) === 1 ? "product" : "products"}`}
      description="Send their pictures together, or one message listing them all."
    >
      {loading ? (
        <Spinner />
      ) : !live.length ? (
        <Alert tone="info">Only live products can be shared. Publish them first.</Alert>
      ) : (
        <div className="flex flex-col gap-4">
          {error && <Alert tone="danger">{error}</Alert>}
          {skipped > 0 && (
            <Alert tone="info">
              {skipped} {skipped === 1 ? "product isn't" : "products aren't"} live yet and{" "}
              {skipped === 1 ? "was" : "were"} left out.
            </Alert>
          )}
          <div role="tablist" aria-label="Picture shape" className="flex gap-1">
            {SHARE_FORMATS.map((f) => (
              <button
                key={f.value}
                role="tab"
                aria-selected={format === f.value}
                onClick={() => setFormat(f.value)}
                className={cn(
                  "rounded-full px-3 py-1.5 text-sm font-medium",
                  format === f.value
                    ? "bg-primary text-primary-foreground"
                    : "text-muted hover:bg-surface-muted",
                )}
              >
                {f.label}
              </button>
            ))}
          </div>
          <div className="flex flex-col gap-2">
            <h3 className="text-sm font-semibold">One at a time: each picture with its own link</h3>
            <ul
              aria-label="Products to share"
              className="bg-surface-muted flex max-h-64 flex-col gap-2 overflow-y-auto rounded-md p-2"
            >
              {live.slice(0, MAX_LISTED).map((p) => (
                <li key={`${p.id}${format}`} className="flex items-center gap-3">
                  {/* eslint-disable-next-line @next/next/no-img-element -- drawn by the API */}
                  <img
                    src={pictureUrl(p, format)}
                    alt=""
                    loading="lazy"
                    className="aspect-[3/4] w-10 shrink-0 rounded object-cover"
                  />
                  <span className="min-w-0 flex-1 truncate text-sm">{p.title}</span>
                  <Button
                    size="sm"
                    variant={sent.has(p.id) ? "secondary" : "primary"}
                    disabled={busy}
                    aria-label={`Share ${p.title}`}
                    onClick={() =>
                      guard(async () => {
                        const file = await fetchPicture(p, format);
                        if (navigator.canShare?.({ files: [file] }))
                          await navigator.share({ files: [file], text: shareText(p) });
                        else saveFiles([file]);
                        setSent((prev) => new Set(prev).add(p.id));
                      })
                    }
                  >
                    {sent.has(p.id) ? <Check aria-hidden /> : <Share2 aria-hidden />}{" "}
                    {sent.has(p.id) ? "Shared" : "Share"}
                  </Button>
                </li>
              ))}
            </ul>
            <p className="text-muted text-xs">
              WhatsApp puts one caption on every picture sent together, so each picture here goes
              out alone with only its own link.
            </p>
          </div>
          <h3 className="text-sm font-semibold">Or all together</h3>
          {live.length > MAX_PICTURES && (
            <p className="text-muted text-xs">
              Pictures: the first {MAX_PICTURES} of {live.length}. The message lists them all
              {live.length > MAX_LISTED ? ` (up to ${MAX_LISTED})` : ""}.
            </p>
          )}
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Message (you can change it)
            <Textarea
              rows={Math.min(10, live.length * 3)}
              value={message}
              onChange={(e) => setEdited(e.target.value)}
            />
          </label>
          <div className="flex flex-col gap-2">
            <Button
              size="lg"
              loading={busy}
              onClick={() =>
                guard(async () => {
                  const files = await fetchPictures(live, format);
                  if (canShareAll(files)) await navigator.share({ files });
                  else saveFiles(files);
                })
              }
            >
              <Share2 aria-hidden /> Share {pictures.length}{" "}
              {pictures.length === 1 ? "picture" : "pictures"} (no links)
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button
                variant="secondary"
                onClick={() =>
                  guard(async () => {
                    if (navigator.share) await navigator.share({ text: message });
                    else
                      window.open(
                        `https://wa.me/?text=${encodeURIComponent(message)}`,
                        "_blank",
                        "noopener",
                      );
                  })
                }
              >
                Share message
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  guard(async () => {
                    await navigator.clipboard.writeText(message);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 2000);
                  })
                }
              >
                {copied ? <Check aria-hidden /> : <Copy aria-hidden />}{" "}
                {copied ? "Copied" : "Copy message"}
              </Button>
            </div>
            <Button
              variant="ghost"
              onClick={() => guard(async () => saveFiles(await fetchPictures(live, format)))}
            >
              <Download aria-hidden /> Save the pictures
            </Button>
          </div>
          <p className="text-muted text-xs">
            Pictures sent together carry no links. Send the message with the links after them. Links
            under photo Statuses may not be tappable.
          </p>
        </div>
      )}
    </Dialog>
  );
}
