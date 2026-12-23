import type { Metadata, Viewport } from "next";
import { Geist } from "next/font/google";
import { MESSAGES } from "@/lib/i18n";
import { requestLang } from "@/lib/request-lang";
import "./globals.css";

const geist = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin", "latin-ext"],
});

export async function generateMetadata(): Promise<Metadata> {
  const m = MESSAGES[await requestLang()];
  return {
    title: m.metaTitle,
    description: m.metaDescription,
    openGraph: { title: m.metaTitle, description: m.metaDescription, type: "website" },
  };
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f3f5f7" },
    { media: "(prefers-color-scheme: dark)", color: "#0d1014" },
  ],
};

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang={await requestLang()} className={`${geist.variable} antialiased`}>
      <body>{children}</body>
    </html>
  );
}
