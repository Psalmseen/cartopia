"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, ImagePlus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { BulkShareDialog } from "@/components/seller/products/bulk-share-dialog";
import { ShareDialog } from "@/components/seller/products/share-dialog";
import { SharedDetails } from "@/components/seller/quick-add/shared-details";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { uploadProductImage } from "@/lib/catalog";
import { formatNaira } from "@/lib/money";
import { preparePhoto } from "@/lib/prepare-photo";
import {
  draftFor,
  EMPTY_SHARED,
  MAX_PHOTOS_EACH,
  mergeUp,
  split,
  type Own,
  type Shared,
} from "@/lib/quick-add";
import { takeShared } from "@/lib/share-inbox";
import { readVendorMessage } from "@/lib/vendor-message";

const MAX_BATCH = 30;

type Photo = { file: File; url: string };
type Item = Own & {
  id: number;
  photos: Photo[];
  /** Set once the draft exists: retrying never creates it twice. */
  productId?: string;
  uploaded: number;
  saved: boolean;
  live: boolean;
  problem?: string;
};

export function QuickAdd() {
  const qc = useQueryClient();
  const [items, setItems] = useState<Item[]>([]);
  const [shared, setShared] = useState<Shared>(EMPTY_SHARED);
  const [message, setMessage] = useState("");
  const [read, setRead] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const ids = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const nextId = () => ++ids.current;
  const [sharing, setSharing] = useState<string | null>(null);
  const [sharingAll, setSharingAll] = useState(false);

  const addPhotos = useCallback((files: File[]) => {
    setItems((current) => {
      const room = MAX_BATCH - current.length;
      setNotice(files.length > room ? `Add up to ${MAX_BATCH} products at a time.` : "");
      return [
        ...current,
        ...files.slice(0, Math.max(0, room)).map((file) => ({
          id: ++ids.current,
          name: "",
          price: null,
          photos: [{ file, url: URL.createObjectURL(file) }],
          uploaded: 0,
          saved: false,
          live: false,
        })),
      ];
    });
  }, []);

  const fillFrom = useCallback((text: string) => {
    const found = readVendorMessage(text);
    setShared((s) => ({
      ...s,
      name: found.name ?? s.name,
      price: found.price ?? s.price,
      sizes: found.sizes.length ? found.sizes : s.sizes,
      colours: found.colours.length ? found.colours : s.colours,
    }));
    const parts = [
      found.name && "a name",
      found.price != null && `the price ${formatNaira(found.price)}`,
      found.sizes.length && `${found.sizes.length} sizes`,
      found.colours.length && `${found.colours.length} colours`,
    ].filter(Boolean);
    setRead(
      parts.length
        ? `Filled in ${parts.join(", ")}. Check them below.${found.severalPrices ? " The message has more than one price: check that the right one was picked." : ""}`
        : "Nothing found to fill in. Enter the details below.",
    );
  }, []);

  // Photos sent here from another app's share menu.
  useEffect(() => {
    const how = new URLSearchParams(window.location.search).get("shared");
    if (!how) return;
    window.history.replaceState(null, "", window.location.pathname);
    takeShared().then(({ photos, text }) => {
      if (photos.length) addPhotos(photos);
      else setNotice("The shared photos didn't arrive. Choose them here instead.");
      if (text) {
        setMessage(text);
        fillFrom(text);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when arriving
  }, []);

  const unsaved = items.some((i) => !i.saved);
  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  const update = (id: number, changes: Partial<Item>) =>
    setItems((current) => current.map((i) => (i.id === id ? { ...i, ...changes } : i)));

  const remove = (item: Item) => {
    item.photos.forEach((p) => URL.revokeObjectURL(p.url));
    setItems((current) => current.filter((i) => i.id !== item.id));
  };

  const toSave = items.filter((i) => !i.saved);
  const toPublish = items.filter((i) => i.saved && !i.live);

  const save = async () => {
    // Check everything first, so nothing half-finished is created for a missing detail.
    const drafts = toSave.map((item) => ({ item, draft: draftFor(shared, item) }));
    const missing = drafts.filter((d) => !d.item.productId && "problem" in d.draft);
    setItems((current) =>
      current.map((i) => {
        const found = missing.find((d) => d.item.id === i.id);
        return {
          ...i,
          problem: found && "problem" in found.draft ? found.draft.problem : undefined,
        };
      }),
    );
    if (missing.length) return;
    for (const [n, { item, draft }] of drafts.entries()) {
      setBusy(`Saving ${n + 1} of ${drafts.length}…`);
      try {
        let productId = item.productId;
        if (!productId) {
          if (!("body" in draft)) continue;
          productId = (await unwrap(api.POST("/api/v1/seller/products", { body: draft.body }))).id;
          update(item.id, { productId });
        }
        for (let i = item.uploaded; i < item.photos.length; i++) {
          await uploadProductImage(productId, await preparePhoto(item.photos[i].file));
          update(item.id, { uploaded: i + 1 });
        }
        update(item.id, { saved: true });
      } catch (e) {
        update(item.id, { problem: messageOf(e) });
      }
    }
    qc.invalidateQueries({ queryKey: ["seller"] });
    setBusy("");
  };

  const publish = async () => {
    for (const [n, item] of toPublish.entries()) {
      setBusy(`Publishing ${n + 1} of ${toPublish.length}…`);
      try {
        await unwrap(
          api.POST("/api/v1/seller/products/{product_id}/publish", {
            params: { path: { product_id: item.productId! } },
          }),
        );
        update(item.id, { live: true, problem: undefined });
      } catch (e) {
        update(item.id, { problem: messageOf(e) });
      }
    }
    qc.invalidateQueries({ queryKey: ["seller"] });
    setBusy("");
  };

  const startAgain = () => {
    items.forEach((i) => i.photos.forEach((p) => URL.revokeObjectURL(p.url)));
    setItems([]);
    setShared(EMPTY_SHARED);
    setMessage("");
    setRead("");
    setNotice("");
  };

  const started = items.some((i) => i.productId);

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5 pb-28">
      <Link
        href="/seller/products"
        className="text-muted hover:text-foreground inline-flex items-center gap-1 text-sm"
      >
        <ArrowLeft className="size-4" aria-hidden /> Products
      </Link>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Add from photos</h1>
        <p className="text-muted text-sm">
          Each photo becomes one product. Set the details once, then save them all.
        </p>
      </div>

      {notice && <Alert tone="info">{notice}</Alert>}

      <Card>
        <CardContent className="flex flex-col gap-3">
          <input
            ref={input}
            type="file"
            multiple
            accept="image/*"
            aria-label="Choose product photos"
            className="sr-only"
            onChange={(e) => {
              addPhotos(Array.from(e.target.files ?? []));
              e.target.value = "";
            }}
          />
          <Button size="lg" disabled={!!busy} onClick={() => input.current?.click()}>
            <ImagePlus aria-hidden /> {items.length ? "Add more photos" : "Choose photos"}
          </Button>
          <p className="text-muted text-xs">
            Save the pictures from WhatsApp to your phone, then pick them here. On Android with
            Cartopia installed, you can also share them from WhatsApp to Cartopia.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Vendor&apos;s message (optional)
            <Textarea
              rows={4}
              value={message}
              placeholder="Paste it here, e.g. “Italian loafers, 18k, size 38-45, black and brown”"
              onChange={(e) => setMessage(e.target.value)}
            />
          </label>
          <Button
            variant="secondary"
            className="self-start"
            disabled={!message.trim() || started}
            onClick={() => fillFrom(message)}
          >
            Fill in from this message
          </Button>
          <p className="text-muted text-xs" aria-live="polite">
            {read || "Only the details are taken. Buyers never see the message."}
          </p>
        </CardContent>
      </Card>

      {items.length > 0 && (
        <>
          <SharedDetails value={shared} onChange={setShared} />

          <h2 className="text-lg font-semibold">
            {items.length} {items.length === 1 ? "product" : "products"}
          </h2>
          <ul className="flex flex-col gap-3">
            {items.map((item, n) => (
              <li key={item.id} aria-label={`Product ${n + 1}`}>
                <Card>
                  <CardContent className="flex flex-col gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      {item.photos.map((photo, i) => (
                        // eslint-disable-next-line @next/next/no-img-element -- local preview
                        <img
                          key={photo.url}
                          src={photo.url}
                          alt={`Photo ${i + 1} of product ${n + 1}`}
                          className="border-border size-20 rounded-md border object-cover"
                        />
                      ))}
                      {!item.productId && (
                        <Button
                          variant="ghost"
                          size="icon"
                          className="ml-auto"
                          aria-label={`Remove product ${n + 1}`}
                          disabled={!!busy}
                          onClick={() => remove(item)}
                        >
                          <Trash2 />
                        </Button>
                      )}
                    </div>
                    {item.productId ? (
                      <p className="flex flex-wrap items-center gap-2 text-sm">
                        <strong className="w-full">{item.name.trim() || shared.name.trim()}</strong>
                        <Check className="text-success size-4" aria-hidden />
                        {item.live ? "Live" : item.saved ? "Saved as a draft" : "Draft created"}
                        {item.live && (
                          <button
                            type="button"
                            className="text-primary font-medium underline"
                            onClick={() => setSharing(item.productId!)}
                          >
                            Share
                          </button>
                        )}
                        <Link
                          href={`/seller/products/${item.productId}`}
                          className="text-primary font-medium underline"
                        >
                          Edit
                        </Link>
                      </p>
                    ) : (
                      <>
                        <div className="grid gap-2 sm:grid-cols-[1fr_12rem]">
                          <Input
                            aria-label={`Name of product ${n + 1}`}
                            placeholder={shared.name || "Name this product"}
                            value={item.name}
                            onChange={(e) => update(item.id, { name: e.target.value })}
                          />
                          <MoneyInput
                            aria-label={`Price of product ${n + 1}`}
                            placeholder={shared.price ? String(shared.price / 100) : "Price"}
                            value={item.price}
                            onChange={(price) => update(item.id, { price })}
                          />
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {n > 0 &&
                            !items[n - 1].productId &&
                            items[n - 1].photos.length + item.photos.length <= MAX_PHOTOS_EACH && (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={!!busy}
                                onClick={() => setItems((c) => mergeUp(c, item.id) as Item[])}
                              >
                                Same item as the one above
                              </Button>
                            )}
                          {item.photos.length > 1 && (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={!!busy}
                              onClick={() =>
                                setItems(
                                  (c) =>
                                    split(c, item.id, nextId).map((i) => ({
                                      uploaded: 0,
                                      saved: false,
                                      live: false,
                                      ...i,
                                    })) as Item[],
                                )
                              }
                            >
                              Separate these photos
                            </Button>
                          )}
                        </div>
                      </>
                    )}
                    {item.problem && (
                      <p role="alert" className="text-danger text-sm">
                        {item.problem}
                      </p>
                    )}
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>

          <div className="border-border bg-surface/95 shadow-card sticky bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-20 flex flex-wrap items-center justify-end gap-3 rounded-lg border p-3 backdrop-blur md:bottom-4">
            <p className="text-muted mr-auto text-sm" aria-live="polite">
              {busy ||
                (toSave.length
                  ? `${toSave.length} to save`
                  : toPublish.length
                    ? `${toPublish.length} saved as drafts`
                    : "All live")}
            </p>
            {toSave.length > 0 ? (
              <Button loading={!!busy} onClick={save}>
                Save {toSave.length} {toSave.length === 1 ? "draft" : "drafts"}
              </Button>
            ) : toPublish.length > 0 ? (
              <>
                <Link href="/seller/products" className={buttonVariants({ variant: "ghost" })}>
                  Review first
                </Link>
                <Button loading={!!busy} onClick={publish}>
                  Publish all
                </Button>
              </>
            ) : (
              <>
                {items.filter((i) => i.live).length > 1 && (
                  <Button variant="secondary" onClick={() => setSharingAll(true)}>
                    Share all
                  </Button>
                )}
                <Button variant="ghost" onClick={startAgain}>
                  Add more products
                </Button>
                <Link href="/seller/products" className={buttonVariants()}>
                  See my products
                </Link>
              </>
            )}
          </div>
        </>
      )}
      {sharing && <ShareDialog productId={sharing} onClose={() => setSharing(null)} />}
      {sharingAll && (
        <BulkShareDialog
          productIds={items.flatMap((i) => (i.live && i.productId ? [i.productId] : []))}
          onClose={() => setSharingAll(false)}
        />
      )}
    </div>
  );
}
