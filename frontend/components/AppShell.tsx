"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FileText,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  MessageSquare,
  ScanSearch,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/chat", label: "Chat", icon: MessageSquare },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/conflicts", label: "Conflicts", icon: GitCompareArrows },
  { href: "/retrieval", label: "Retrieval", icon: ScanSearch },
];

function BrandMark({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div
        className={`flex shrink-0 items-center justify-center rounded-md bg-[#1b365d] font-mono text-[11px] font-semibold tracking-tight text-white ${
          compact ? "h-7 w-7" : "h-8 w-8"
        }`}
        aria-hidden="true"
      >
        CD
      </div>
      <div className="min-w-0 leading-tight">
        <div className="flex items-baseline gap-1.5">
          <span className="text-[14px] font-semibold tracking-tight text-zinc-900">
            ChatDoc
          </span>
          <span className="rounded bg-zinc-100 px-1.5 py-px font-mono text-[10px] font-medium text-zinc-600 ring-1 ring-inset ring-zinc-200/80">
            2.1
          </span>
        </div>
        {!compact && (
          <p className="mt-0.5 text-[11px] font-normal text-zinc-500">
            Document Intelligence
          </p>
        )}
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  const navLinks = (
    <nav className="flex flex-col gap-0.5 px-3 py-3" aria-label="Primary navigation">
      <p className="px-2.5 pb-1.5 pt-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-zinc-400">
        Workspace
      </p>
      {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
        const active =
          href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={() => setMobileOpen(false)}
            aria-current={active ? "page" : undefined}
            className={`group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors ${
              active
                ? "bg-[#eef2f7] text-[#1b365d]"
                : "text-zinc-600 hover:bg-zinc-100/80 hover:text-zinc-900"
            }`}
          >
            {active && (
              <span
                className="absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-r bg-[#1b365d]"
                aria-hidden="true"
              />
            )}
            <Icon
              className={`h-4 w-4 shrink-0 transition-colors ${
                active
                  ? "text-[#1b365d]"
                  : "text-zinc-400 group-hover:text-zinc-600"
              }`}
              strokeWidth={1.75}
            />
            <span className="truncate">{label}</span>
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen flex-col bg-[#f7f7f5] lg:flex-row">
      {/* Mobile Header */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-zinc-200 bg-white px-4 lg:hidden">
        <Link href="/" className="flex items-center">
          <BrandMark compact />
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-zinc-200 bg-white text-zinc-700 transition-colors hover:bg-zinc-50"
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={mobileOpen}
        >
          {mobileOpen ? (
            <X className="h-4 w-4" strokeWidth={1.75} />
          ) : (
            <Menu className="h-4 w-4" strokeWidth={1.75} />
          )}
        </button>
      </header>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <div
            className="absolute inset-0 bg-zinc-900/25 transition-opacity"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative flex h-full w-64 max-w-[80vw] flex-col border-r border-zinc-200 bg-white shadow-lg">
            <div className="flex h-14 items-center justify-between border-b border-zinc-200/80 px-4">
              <BrandMark compact />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900"
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto">{navLinks}</div>
          </aside>
        </div>
      )}

      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-zinc-200/90 bg-white lg:sticky lg:top-0 lg:flex lg:h-screen">
        <div className="flex h-16 items-center border-b border-zinc-200/70 px-4">
          <Link href="/" className="flex items-center">
            <BrandMark />
          </Link>
        </div>
        <div className="flex-1 overflow-y-auto">{navLinks}</div>
      </aside>

      {/* Main Content */}
      <main className="min-w-0 flex-1">
        <div className="mx-auto w-full max-w-[1280px] px-4 py-6 sm:px-6 lg:px-8 lg:py-7">
          {children}
        </div>
      </main>
    </div>
  );
}
