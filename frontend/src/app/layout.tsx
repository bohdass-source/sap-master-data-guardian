import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";
import { Providers } from "@/features/session/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Master Data Guardian", template: "%s | Master Data Guardian" },
  description: "Prüfung von Versorgungsstammdaten und Bewertung der Migrationsbereitschaft",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#111c26" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // The CSP nonce changes with every request, so no page may be prerendered.
  await connection();
  return (
    <html lang="de" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body className="font-sans antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
