import { Inter, Lora, Nunito, Playfair_Display, Poppins, Space_Grotesk } from "next/font/google";

// Storefront font choices (plan §5.14). Not preloaded: a browser only downloads the one in use.
const inter = Inter({ subsets: ["latin"], preload: false });
const poppins = Poppins({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  preload: false,
});
const lora = Lora({ subsets: ["latin"], preload: false });
const playfair = Playfair_Display({ subsets: ["latin"], preload: false });
const spaceGrotesk = Space_Grotesk({ subsets: ["latin"], preload: false });
const nunito = Nunito({ subsets: ["latin"], preload: false });

export const STORE_FONTS = {
  geist: { label: "Modern (Geist)", family: "var(--font-geist-sans), system-ui, sans-serif" },
  inter: { label: "Clean (Inter)", family: inter.style.fontFamily },
  poppins: { label: "Friendly (Poppins)", family: poppins.style.fontFamily },
  nunito: { label: "Soft (Nunito)", family: nunito.style.fontFamily },
  "space-grotesk": { label: "Tech (Space Grotesk)", family: spaceGrotesk.style.fontFamily },
  lora: { label: "Classic (Lora)", family: lora.style.fontFamily },
  playfair: { label: "Elegant (Playfair Display)", family: playfair.style.fontFamily },
} as const;

export type StoreFont = keyof typeof STORE_FONTS;
