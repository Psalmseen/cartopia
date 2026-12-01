"use client";

import { Check, Copy, Download, Link2, Share2 } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useSellerProduct } from "@/lib/catalog";
import {
  canShareFiles,
  fetchPicture,
  pictureUrl,
  SHARE_FORMATS,
  shareText,
  shortLink,
  type ShareFormat,
} from "@/lib/share";
import { cn } from "@/lib/utils";

/** Share a live product as a picture or a link: WhatsApp Status, Instagram, Facebook… */
export function ShareDialog({ productId, onClose }: { productId: string; onClose: () => void }) {
  const { data: product } = useSellerProduct(productId);
  const [format, setFormat] = useState<ShareFormat>("story");
  const [loaded, setLoaded] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      title="Share this product"
      description="Post the picture on your WhatsApp Status, Instagram or Facebook. It carries your price and link."
    >
      {!product ? (
        <Spinner />
      ) : (
        <div className="flex flex-col gap-4">
          {error && <Alert tone="danger">{error}</Alert>}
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
          <div className="bg-surface-muted flex max-h-[55vh] min-h-40 items-center justify-center overflow-hidden rounded-md">
            {loaded !== `${product.id}${format}` && <Spinner />}
            {/* eslint-disable-next-line @next/next/no-img-element -- drawn by the API */}
            <img
              key={format}
              src={pictureUrl(product, format)}
              alt={`The ${format === "story" ? "tall" : "square"} picture to share`}
              onLoad={() => setLoaded(`${product.id}${format}`)}
              className={cn(
                "max-h-[55vh] w-auto max-w-full object-contain",
                loaded !== `${product.id}${format}` && "hidden",
              )}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Button
              size="lg"
              loading={busy}
              onClick={() =>
                guard(async () => {
                  const file = await fetchPicture(product, format);
                  if (canShareFiles(file)) {
                    await navigator.share({ files: [file], text: shareText(product) });
                  } else {
                    // No share menu here (a computer): keep the picture instead.
                    const link = document.createElement("a");
                    link.href = URL.createObjectURL(file);
                    link.download = file.name;
                    link.click();
                    URL.revokeObjectURL(link.href);
                  }
                })
              }
            >
              <Share2 aria-hidden /> Share picture
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button
                variant="secondary"
                onClick={() =>
                  guard(async () => {
                    if (navigator.share) {
                      await navigator.share({ title: product.title, text: shareText(product) });
                    } else {
                      window.open(
                        `https://wa.me/?text=${encodeURIComponent(shareText(product))}`,
                        "_blank",
                        "noopener",
                      );
                    }
                  })
                }
              >
                <Link2 aria-hidden /> Share link
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  guard(async () => {
                    await navigator.clipboard.writeText(shortLink(product));
                    setCopied(true);
                    setTimeout(() => setCopied(false), 2000);
                  })
                }
              >
                {copied ? <Check aria-hidden /> : <Copy aria-hidden />}{" "}
                {copied ? "Copied" : "Copy link"}
              </Button>
            </div>
            <a
              href={pictureUrl(product, format)}
              download={`${product.slug}-${format}.jpg`}
              className="text-primary inline-flex items-center justify-center gap-1.5 text-sm font-medium hover:underline"
            >
              <Download className="size-4" aria-hidden /> Save the picture
            </a>
          </div>
          <p className="text-muted text-xs">
            Your link: <strong className="text-foreground">{shortLink(product)}</strong>. On
            WhatsApp Status a link under a photo may not be tappable. To make it tappable, post the
            link on its own as a text Status.
          </p>
        </div>
      )}
    </Dialog>
  );
}
