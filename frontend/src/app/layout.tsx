import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { preconnect } from "react-dom";

import { AppProviders } from "@/components/providers/app-providers";
import { ServiceWorkerRegister } from "@/components/pwa/service-worker-register";
import { SAME_ORIGIN_API } from "@/lib/env";
import { marketplaceUrl } from "@/lib/storefront-host";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const description = "Shop, chat with sellers, negotiate and pay in instalments.";

export const metadata: Metadata = {
  metadataBase: new URL(marketplaceUrl()),
  title: { default: "Cartopia", template: "%s · Cartopia" },
  description,
  applicationName: "Cartopia",
  openGraph: {
    type: "website",
    siteName: "Cartopia",
    title: "Cartopia",
    description,
    images: ["/icons/icon-512.png"],
    locale: "en_NG",
  },
  appleWebApp: { capable: true, title: "Cartopia", statusBarStyle: "default" },
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#0d6e4f" },
    { media: "(prefers-color-scheme: dark)", color: "#0b100e" },
  ],
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  // Product photos and data come from the API's address: open that connection early.
  if (!SAME_ORIGIN_API) preconnect(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000");
  return (
    <html lang="en-NG" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <AppProviders>{children}</AppProviders>
        <ServiceWorkerRegister />
      </body>
    </html>
  );
}
