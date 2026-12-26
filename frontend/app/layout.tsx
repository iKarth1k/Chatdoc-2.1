import type { Metadata } from "next";
import { AppShell } from "@/components/AppShell";
import "./globals.css";

export const metadata: Metadata = {
  title: "ChatDoc 2.1 — Enterprise Document Intelligence",
  description:
    "Locally hosted document intelligence workspace with grounded answers, source citations, version management, and deterministic conflict detection.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#f7f7f5] text-zinc-900 antialiased selection:bg-[#1b365d]/15 selection:text-[#1b365d]">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
