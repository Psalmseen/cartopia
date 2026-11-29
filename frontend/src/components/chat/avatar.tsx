export function Avatar({ name, url }: { name: string; url?: string | null }) {
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element -- store logo from the API
    <img
      src={url}
      alt=""
      className="border-border size-11 shrink-0 rounded-full border bg-white object-contain"
    />
  ) : (
    <span
      aria-hidden
      className="bg-primary-soft text-primary-soft-foreground flex size-11 shrink-0 items-center justify-center rounded-full font-semibold"
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}
