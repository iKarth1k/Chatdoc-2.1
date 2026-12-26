"use client";

import {
  Check,
  Copy,
  FileText,
  Layers,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import type { RetrievedPassage } from "@/types/api";

interface RetrievedContextDrawerProps {
  open: boolean;
  onClose: () => void;
  requestId: string;
  question?: string;
  refused?: boolean;
  refusalReason?: string | null;
  topScore?: number;
  lexicalOverlap?: number;
  passages: RetrievedPassage[];
}

export function RetrievedContextDrawer({
  open,
  onClose,
  requestId,
  question,
  refused,
  refusalReason,
  topScore,
  lexicalOverlap,
  passages,
}: RetrievedContextDrawerProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleCopyId = async () => {
    try {
      await navigator.clipboard.writeText(requestId);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Retrieved Context Inspector"
    >
      <div
        className="absolute inset-0 bg-zinc-900/25 transition-opacity"
        onClick={onClose}
      />
      <div className="relative flex h-full w-full max-w-xl flex-col border-l border-zinc-200 bg-white shadow-xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-zinc-200 px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold tracking-tight text-zinc-900">
              Retrieved Context
            </h2>
            <div className="mt-1 flex items-center gap-2">
              <span className="truncate font-mono text-[11px] text-zinc-500">
                {requestId}
              </span>
              <button
                type="button"
                onClick={() => void handleCopyId()}
                className="inline-flex shrink-0 items-center gap-1 rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 text-[10px] font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-900"
                title="Copy request ID"
              >
                {copied ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-600" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" />
                    Copy
                  </>
                )}
              </button>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-800"
            aria-label="Close context viewer"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 sm:px-6">
          {question && (
            <div className="rounded-lg border border-zinc-200/90 bg-zinc-50/80 px-3.5 py-3">
              <p className="text-[10px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                Query
              </p>
              <p className="mt-1 text-[13px] leading-relaxed text-zinc-900">
                {question}
              </p>
            </div>
          )}

          {/* Metric Strip */}
          <div className="grid grid-cols-3 divide-x divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white">
            <div className="px-3.5 py-3">
              <p className="text-[11px] font-medium text-zinc-500">
                Top Score
              </p>
              <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-zinc-900">
                {topScore !== undefined ? topScore.toFixed(3) : "—"}
              </p>
            </div>
            <div className="px-3.5 py-3">
              <p className="text-[11px] font-medium text-zinc-500">
                Overlap
              </p>
              <p className="mt-1 font-mono text-sm font-semibold tabular-nums text-zinc-900">
                {lexicalOverlap !== undefined
                  ? `${Math.round(lexicalOverlap * 100)}%`
                  : "—"}
              </p>
            </div>
            <div className="px-3.5 py-3">
              <p className="text-[11px] font-medium text-zinc-500">
                Gate
              </p>
              <div className="mt-1 flex items-center gap-1.5 text-[12px] font-medium">
                {refused ? (
                  <>
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                    <span className="text-amber-800">Refused</span>
                  </>
                ) : (
                  <>
                    <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    <span className="text-emerald-800">Supported</span>
                  </>
                )}
              </div>
            </div>
          </div>

          {refusalReason && (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs leading-relaxed text-amber-900">
              <span className="font-semibold">Gate reason: </span>
              {refusalReason}
            </div>
          )}

          {/* Passages */}
          <div className="space-y-3">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-2">
              <h3 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                <Layers className="h-3.5 w-3.5" />
                Passages ({passages.length})
              </h3>
              <Link
                href={`/retrieval?id=${encodeURIComponent(requestId)}`}
                className="text-xs font-medium text-[#1b365d] hover:underline"
              >
                Open full snapshot
              </Link>
            </div>

            {passages.length === 0 ? (
              <div className="rounded-lg border border-dashed border-zinc-300 bg-zinc-50/50 px-4 py-8 text-center text-xs text-zinc-500">
                No passages were retrieved for this query.
              </div>
            ) : (
              passages.map((p, idx) => (
                <article
                  key={p.chunk_id}
                  className={`rounded-lg border bg-white p-3.5 transition-colors ${
                    p.used_in_context === false
                      ? "border-zinc-200/80 opacity-80"
                      : "border-zinc-200"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2 text-xs font-semibold text-zinc-900">
                      <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-zinc-100 font-mono text-[10px] font-medium text-zinc-600">
                        {idx + 1}
                      </span>
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[#1b365d]" strokeWidth={1.75} />
                      <span className="truncate">{p.document_name}</span>
                      <span className="shrink-0 rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[10px] font-medium text-zinc-600">
                        v{p.version_label}
                      </span>
                    </div>
                    <span className="shrink-0 font-mono text-[11px] font-semibold tabular-nums text-[#1b365d]">
                      {p.score.toFixed(3)}
                    </span>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-zinc-500">
                    <span className="truncate">{p.section}</span>
                    <span className="text-zinc-300">·</span>
                    <span className="tabular-nums">
                      {p.page_number !== null ? `Page ${p.page_number}` : "No page"}
                    </span>
                    {p.effective_date && (
                      <>
                        <span className="text-zinc-300">·</span>
                        <span className="tabular-nums">Eff. {p.effective_date}</span>
                      </>
                    )}
                    {p.used_in_context !== undefined && (
                      <>
                        <span className="text-zinc-300">·</span>
                        <span
                          className={`font-medium ${
                            p.used_in_context
                              ? "text-emerald-700"
                              : "text-zinc-400"
                          }`}
                        >
                          {p.used_in_context ? "Used in prompt" : "Filtered out"}
                        </span>
                      </>
                    )}
                  </div>

                  <pre className="mt-2.5 whitespace-pre-wrap rounded-md border border-zinc-100 bg-zinc-50/80 p-3 font-sans text-[12px] leading-relaxed text-zinc-700">
                    {p.text}
                  </pre>
                </article>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
