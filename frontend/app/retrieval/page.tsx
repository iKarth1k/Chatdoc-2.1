"use client";

import {
  Check,
  Copy,
  FileText,
  Loader2,
  Search,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { chatdocApi } from "@/services/chatdocApi";
import { formatDateTime } from "@/services/apiClient";
import type { RetrievalSnapshotResponse } from "@/types/api";

function RetrievalInspectorContent() {
  const params = useSearchParams();
  const initialId = params.get("id") || "";
  const [requestId, setRequestId] = useState(initialId);
  const [snapshot, setSnapshot] = useState<RetrievalSnapshotResponse | null>(
    null
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const fetchSnapshot = useCallback(async (id: string) => {
    const trimmed = id.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const data = await chatdocApi.getRetrievalSnapshot(trimmed);
      setSnapshot(data);
    } catch (err) {
      setSnapshot(null);
      setError(
        err instanceof Error ? err.message : "Failed to fetch retrieval snapshot."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialId) {
      void fetchSnapshot(initialId);
    }
  }, [initialId, fetchSnapshot]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void fetchSnapshot(requestId);
  };

  const handleCopy = async () => {
    if (!snapshot) return;
    try {
      await navigator.clipboard.writeText(snapshot.request_id);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <header className="border-b border-zinc-200/80 pb-5">
        <h1 className="text-[20px] font-semibold tracking-tight text-zinc-900">
          Retrieval
        </h1>
        <p className="mt-1 text-[13px] text-zinc-500">
          Audit similarity scores, lexical overlap, evidence-gate decisions, and retrieved passages for any chat request.
        </p>
      </header>

      {/* Lookup Bar */}
      <form
        onSubmit={handleSubmit}
        className="flex flex-wrap items-center gap-2 rounded-lg border border-zinc-300 bg-white p-2 transition-colors focus-within:border-[#1b365d] focus-within:ring-2 focus-within:ring-[#1b365d]/10"
      >
        <Search className="ml-2 h-4 w-4 shrink-0 text-zinc-400" strokeWidth={1.75} />
        <input
          type="text"
          value={requestId}
          onChange={(e) => setRequestId(e.target.value)}
          placeholder="Paste request ID from a chat response…"
          className="min-w-0 flex-1 bg-transparent px-1.5 py-1.5 font-mono text-[13px] text-zinc-900 placeholder:font-sans placeholder:text-zinc-400 focus:outline-none"
          aria-label="Request ID"
        />
        <button
          type="submit"
          disabled={loading || !requestId.trim()}
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-[#1b365d] px-4 text-[13px] font-medium text-white transition-colors hover:bg-[#142947] disabled:cursor-not-allowed disabled:opacity-40"
        >
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{loading ? "Loading…" : "Inspect"}</span>
        </button>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50/80 px-4 py-3 text-[13px] text-rose-800"
        >
          {error}
        </div>
      )}

      {!snapshot && !error && (
        <div className="rounded-lg border border-dashed border-zinc-300 bg-white px-6 py-16 text-center">
          <p className="text-sm font-medium text-zinc-900">
            No retrieval snapshot loaded
          </p>
          <p className="mx-auto mt-1.5 max-w-md text-[13px] text-zinc-500">
            Open a snapshot directly from{" "}
            <span className="font-medium text-zinc-700">Inspect context</span>{" "}
            in Chat, or enter a{" "}
            <code className="rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-xs text-zinc-700">
              request_id
            </code>{" "}
            above.
          </p>
        </div>
      )}

      {snapshot && (
        <div className="space-y-5">
          {/* Snapshot Summary Card */}
          <section className="overflow-hidden rounded-lg border border-zinc-200 bg-white">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-zinc-200/80 px-5 py-4">
              <div className="min-w-0">
                <p className="text-[10px] font-semibold uppercase tracking-[0.06em] text-zinc-400">
                  Query
                </p>
                <p className="mt-1 text-[15px] font-medium leading-snug text-zinc-900">
                  {snapshot.query}
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-zinc-500">
                  <span className="truncate font-mono">{snapshot.request_id}</span>
                  <button
                    type="button"
                    onClick={() => void handleCopy()}
                    className="inline-flex items-center gap-1 rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 text-[10px] font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-900"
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
                  <span className="text-zinc-300">·</span>
                  <time className="font-mono tabular-nums">
                    {formatDateTime(snapshot.created_at)}
                  </time>
                </div>
              </div>

              <span
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${
                  snapshot.supported
                    ? "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80"
                    : "bg-amber-50/80 text-amber-800 ring-amber-200/80"
                }`}
              >
                {snapshot.supported ? (
                  <>
                    <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                    <span>Supported</span>
                  </>
                ) : (
                  <>
                    <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
                    <span>Refused</span>
                  </>
                )}
              </span>
            </div>

            {/* Evidence Metrics */}
            <div className="grid grid-cols-1 divide-y divide-zinc-200 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
              <div className="px-5 py-3.5">
                <p className="text-[11px] font-medium text-zinc-500">
                  Top Similarity
                </p>
                <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-zinc-900">
                  {snapshot.top_score.toFixed(4)}
                </p>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-zinc-100">
                  <div
                    className="h-full rounded-full bg-[#1b365d]"
                    style={{
                      width: `${Math.min(100, Math.max(0, snapshot.top_score * 100))}%`,
                    }}
                  />
                </div>
              </div>

              <div className="px-5 py-3.5">
                <p className="text-[11px] font-medium text-zinc-500">
                  Lexical Overlap
                </p>
                <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-zinc-900">
                  {Math.round(snapshot.lexical_overlap * 100)}%
                </p>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-zinc-100">
                  <div
                    className={`h-full rounded-full ${
                      snapshot.supported ? "bg-emerald-600" : "bg-amber-500"
                    }`}
                    style={{
                      width: `${Math.min(100, Math.max(0, snapshot.lexical_overlap * 100))}%`,
                    }}
                  />
                </div>
              </div>

              <div className="px-5 py-3.5">
                <p className="text-[11px] font-medium text-zinc-500">
                  Keyword Matches
                </p>
                <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-zinc-900">
                  {snapshot.keyword_matches}
                </p>
                <p className="mt-2 text-[11px] text-zinc-400">
                  Content terms matched in context
                </p>
              </div>
            </div>

            {snapshot.refusal_reason && (
              <div className="border-t border-amber-200 bg-amber-50/70 px-5 py-3 text-xs leading-relaxed text-amber-900">
                <span className="font-semibold">Refusal reason: </span>
                {snapshot.refusal_reason}
              </div>
            )}
          </section>

          {/* Retrieved Chunks */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                Retrieved Chunks ({snapshot.chunks.length})
              </h2>
              {snapshot.conflicts_referenced.length > 0 && (
                <span className="text-[11px] text-zinc-500">
                  Conflicts referenced:{" "}
                  <span className="font-mono tabular-nums font-medium text-zinc-700">
                    {snapshot.conflicts_referenced.length}
                  </span>
                </span>
              )}
            </div>

            {snapshot.chunks.map((p, idx) => (
              <article
                key={p.chunk_id}
                className={`rounded-lg border bg-white p-4 sm:p-5 ${
                  p.used_in_context === false
                    ? "border-zinc-200/80 opacity-85"
                    : "border-zinc-200"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2 text-[13px] font-semibold text-zinc-900">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-zinc-100 font-mono text-[10px] font-medium text-zinc-600">
                      {idx + 1}
                    </span>
                    <FileText
                      className="h-3.5 w-3.5 shrink-0 text-[#1b365d]"
                      strokeWidth={1.75}
                    />
                    <span className="truncate">{p.document_name}</span>
                    <span className="shrink-0 rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[10px] font-medium tabular-nums text-zinc-600">
                      v{p.version_label}
                    </span>
                  </div>

                  <div className="flex shrink-0 items-center gap-2.5">
                    {p.used_in_context !== undefined && (
                      <span
                        className={`rounded px-2 py-0.5 text-[10.5px] font-medium ring-1 ring-inset ${
                          p.used_in_context
                            ? "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80"
                            : "bg-zinc-100 text-zinc-500 ring-zinc-200"
                        }`}
                      >
                        {p.used_in_context ? "Used in prompt" : "Filtered out"}
                      </span>
                    )}
                    <span className="font-mono text-xs font-semibold tabular-nums text-[#1b365d]">
                      {p.score.toFixed(4)}
                    </span>
                  </div>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-zinc-500">
                  <span>{p.section}</span>
                  <span className="text-zinc-300">·</span>
                  <span className="tabular-nums">
                    {p.page_number !== null ? `Page ${p.page_number}` : "No page"}
                  </span>
                  {p.effective_date && (
                    <>
                      <span className="text-zinc-300">·</span>
                      <span className="font-mono tabular-nums">
                        Effective {p.effective_date}
                      </span>
                    </>
                  )}
                </div>

                <pre className="mt-3 whitespace-pre-wrap rounded-md border border-zinc-100 bg-zinc-50/80 p-3.5 font-sans text-[12.5px] leading-relaxed text-zinc-700">
                  {p.text}
                </pre>
              </article>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}

export default function RetrievalPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-lg border border-zinc-200 bg-white px-5 py-10 text-center text-[13px] text-zinc-500">
          Loading retrieval inspector…
        </div>
      }
    >
      <RetrievalInspectorContent />
    </Suspense>
  );
}
