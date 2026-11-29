import { ApiStatus } from "@/components/system/api-status";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-2xl flex-col justify-center gap-6 px-6">
      <h1 className="text-4xl font-bold tracking-tight">
        <span className="text-brand">Cartopia</span>
      </h1>
      <p className="text-muted text-lg">
        Shop from trusted sellers, confirm availability, negotiate and pay in instalments, all in
        one app.
      </p>
      <ApiStatus />
    </main>
  );
}
