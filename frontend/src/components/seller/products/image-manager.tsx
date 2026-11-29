"use client";

import { ChevronLeft, ChevronRight, ImagePlus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { messageOf } from "@/lib/api/errors";
import { useImageActions, useUploadProductImage, type Product } from "@/lib/catalog";

const MAX = 10;

export function ImageManager({ product }: { product: Product }) {
  const upload = useUploadProductImage(product.id);
  const { remove, reorder } = useImageActions(product.id);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(0);
  const images = product.images;

  const onFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setError(null);
    const list = Array.from(files).slice(0, MAX - images.length);
    setUploading(list.length);
    for (const file of list) {
      try {
        if (file.size > 5 * 1024 * 1024) throw new Error(`${file.name} is larger than 5 MB`);
        await upload.mutateAsync(file);
      } catch (e) {
        setError(messageOf(e));
      }
      setUploading((n) => n - 1);
    }
    if (input.current) input.current.value = "";
  };

  const move = (index: number, delta: number) => {
    const ids = images.map((i) => i.id);
    const [id] = ids.splice(index, 1);
    ids.splice(index + delta, 0, id);
    reorder.mutate(ids);
  };

  return (
    <div className="flex flex-col gap-3">
      {error && <Alert tone="danger">{error}</Alert>}
      <ul className="grid grid-cols-3 gap-3 sm:grid-cols-5">
        {images.map((img, i) => (
          <li
            key={img.id}
            className="group border-border bg-surface-muted relative overflow-hidden rounded-md border"
          >
            {/* eslint-disable-next-line @next/next/no-img-element -- API-served thumbnail */}
            <img
              src={img.thumb_url}
              alt={img.alt ?? ""}
              className="aspect-square w-full object-cover"
            />
            {i === 0 && (
              <span className="bg-primary text-primary-foreground absolute top-1.5 left-1.5 rounded px-1.5 py-0.5 text-[10px] font-semibold">
                Cover
              </span>
            )}
            <div className="absolute inset-x-0 bottom-0 flex justify-between bg-black/55 p-1 text-white">
              <button
                type="button"
                aria-label="Move left"
                disabled={i === 0 || reorder.isPending}
                onClick={() => move(i, -1)}
                className="rounded p-1 hover:bg-white/20 disabled:opacity-30"
              >
                <ChevronLeft className="size-4" />
              </button>
              <button
                type="button"
                aria-label="Delete photo"
                disabled={remove.isPending}
                onClick={() => remove.mutate(img.id, { onError: (e) => setError(messageOf(e)) })}
                className="rounded p-1 hover:bg-white/20"
              >
                <Trash2 className="size-4" />
              </button>
              <button
                type="button"
                aria-label="Move right"
                disabled={i === images.length - 1 || reorder.isPending}
                onClick={() => move(i, 1)}
                className="rounded p-1 hover:bg-white/20 disabled:opacity-30"
              >
                <ChevronRight className="size-4" />
              </button>
            </div>
          </li>
        ))}
        {Array.from({ length: uploading }).map((_, i) => (
          <li key={`u${i}`} className="bg-surface-muted aspect-square animate-pulse rounded-md" />
        ))}
        {images.length + uploading < MAX && (
          <li>
            <button
              type="button"
              onClick={() => input.current?.click()}
              className="border-input text-muted hover:border-primary hover:text-primary flex aspect-square w-full flex-col items-center justify-center gap-1 rounded-md border-2 border-dashed text-sm"
            >
              <ImagePlus className="size-6" aria-hidden />
              Add photos
            </button>
          </li>
        )}
      </ul>
      <input
        ref={input}
        type="file"
        multiple
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        aria-label="Upload product photos"
        onChange={(e) => onFiles(e.target.files)}
      />
      <p className="text-muted text-xs">
        Up to {MAX} photos, JPG, PNG or WEBP, 5 MB each. The first photo is the cover. Use clear
        photos on a plain background.
      </p>
    </div>
  );
}
