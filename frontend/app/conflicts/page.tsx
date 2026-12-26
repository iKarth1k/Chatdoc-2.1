"use client";

import {
  ArrowRight,
  CheckCircle2,
  GitCompareArrows,
  RefreshCw,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { StatusBadge } from "@/components/StatusBadge";
import { chatdocApi } from "@/services/chatdocApi";
import { formatCurrency, formatDateTime } from "@/services/apiClient";
import type { ConflictListResponse } from "@/types/api";

export default function ConflictsPage() {
  const [data, setData] = useState<ConflictListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlightRef = useRef(false);

  const load = useCallback(async (manual = false) => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    const startedAt = Date.now();
    if (manual) {
      setRefreshing(true);
    }
    try {
      setError(null);
      const res = await chatdocApi.listConflicts();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conflicts.");
    } finally {
      if (manual) {
        const remaining = 350 - (Date.now() - startedAt);
        if (remaining > 0) {
          await new Promise((resolve) => window.setTimeout(resolve, remaining));
        }
        setRefreshing(false);
      }
      setLoading(false);
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-zinc-200/80 pb-5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-zinc-900">
            Conflicts
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Cross-version pricing comparison resolved deterministically via authority flags, effective dates, and versions.
          </p>
        </div>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void load(true)}
          aria-busy={refreshing}
          className="inline-flex h-9 items-center gap-1.5 rounded-md border border-zinc-300 bg-white px-3 text-[13px] font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:cursor-wait disabled:opacity-70"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 text-zinc-500 ${loading || refreshing ? "animate-spin" : ""}`}
            strokeWidth={1.75}
          />
          <span>{refreshing ? "Refreshing…" : "Refresh"}</span>
        </button>
      </header>

      {/* Summary Strip */}
      <section
        aria-label="Conflict summary"
        className="grid grid-cols-1 divide-y divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white sm:grid-cols-3 sm:divide-x sm:divide-y-0"
      >
        <div className="px-5 py-4">
          <p className="text-xs font-medium text-zinc-500">Total Detected</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-zinc-900">
            {loading && !data ? (
              <span className="inline-block h-7 w-10 animate-pulse rounded bg-zinc-100" />
            ) : (
              data?.total ?? "—"
            )}
          </p>
        </div>
        <div className="px-5 py-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-zinc-500">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" aria-hidden="true" />
            Resolved by Metadata
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-zinc-900">
            {loading && !data ? (
              <span className="inline-block h-7 w-10 animate-pulse rounded bg-zinc-100" />
            ) : (
              data?.resolved_count ?? "—"
            )}
          </p>
        </div>
        <div className="px-5 py-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-zinc-500">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-600" aria-hidden="true" />
            Needs Human Review
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular-nums text-zinc-900">
            {loading && !data ? (
              <span className="inline-block h-7 w-10 animate-pulse rounded bg-zinc-100" />
            ) : (
              data?.needs_review_count ?? "—"
            )}
          </p>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50/80 px-4 py-3 text-[13px] text-rose-800"
        >
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="space-y-4">
          {[0, 1].map((i) => (
            <div key={i} className="rounded-lg border border-zinc-200 bg-white p-5">
              <div className="h-5 w-48 animate-pulse rounded bg-zinc-100" />
              <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="h-28 animate-pulse rounded bg-zinc-50" />
                <div className="h-28 animate-pulse rounded bg-zinc-50" />
              </div>
            </div>
          ))}
        </div>
      ) : data && data.conflicts.length === 0 ? (
        <div className="rounded-lg border border-dashed border-zinc-300 bg-white px-6 py-16 text-center">
          <CheckCircle2
            className="mx-auto h-7 w-7 text-emerald-600"
            strokeWidth={1.75}
          />
          <h2 className="mt-3 text-[15px] font-semibold text-zinc-900">
            No pricing conflicts detected
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-[13px] leading-relaxed text-zinc-500">
            When a newer pricing document version introduces differing rates for the same item, side-by-side comparisons and authority rationale will appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {data?.conflicts.map((c) => {
            const isResolved = c.status === "resolved";
            const prevIsAuth =
              isResolved && c.authoritative_version_id === c.previous_version_id;
            const newIsAuth =
              isResolved && c.authoritative_version_id === c.new_version_id;

            return (
              <article
                key={c.conflict_id}
                className="overflow-hidden rounded-lg border border-zinc-200 bg-white"
              >
                {/* Card Header */}
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-zinc-200/80 bg-zinc-50/50 px-5 py-3.5">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <GitCompareArrows
                        className="h-4 w-4 text-zinc-400"
                        strokeWidth={1.75}
                      />
                      <h2 className="text-[14px] font-semibold text-zinc-900">
                        {c.item_label}
                      </h2>
                      <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-medium capitalize text-zinc-600 ring-1 ring-inset ring-zinc-200">
                        {c.billing_cycle}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] tabular-nums text-zinc-400">
                      Detected {formatDateTime(c.detected_at)} · {c.conflict_id.slice(0, 8)}
                    </p>
                  </div>
                  <StatusBadge status={c.status} />
                </div>

                {/* Comparison Columns */}
                <div className="grid grid-cols-1 items-stretch gap-3 p-5 md:grid-cols-[1fr_auto_1fr]">
                  {/* Previous */}
                  <div
                    className={`rounded-md border p-4 ${
                      prevIsAuth
                        ? "border-emerald-200 bg-emerald-50/40"
                        : "border-zinc-200 bg-zinc-50/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                        Previous value
                      </span>
                      <div className="flex items-center gap-1.5">
                        {prevIsAuth && (
                          <span className="rounded bg-emerald-100/80 px-1.5 py-0.5 text-[10px] font-medium text-emerald-800">
                            Authoritative
                          </span>
                        )}
                        <span className="font-mono text-[11px] tabular-nums text-zinc-500">
                          v{c.previous_version_label}
                        </span>
                      </div>
                    </div>
                    <p className="mt-2 font-mono text-xl font-semibold tabular-nums text-zinc-800">
                      {formatCurrency(c.previous_amount, c.currency)}
                    </p>
                    <p className="mt-2 truncate text-xs font-medium text-zinc-800">
                      {c.previous_document_name}
                    </p>
                    <p className="mt-0.5 font-mono text-[11px] tabular-nums text-zinc-500">
                      Effective: {c.previous_effective_date || "unspecified"}
                    </p>
                    <p className="mt-2.5 rounded border border-zinc-200/70 bg-white px-2.5 py-2 text-[11.5px] leading-relaxed text-zinc-600">
                      {c.previous_passage}
                    </p>
                  </div>

                  {/* Connector */}
                  <div className="hidden items-center justify-center md:flex">
                    <ArrowRight className="h-4 w-4 text-zinc-300" strokeWidth={1.75} />
                  </div>

                  {/* New */}
                  <div
                    className={`rounded-md border p-4 ${
                      newIsAuth
                        ? "border-emerald-200 bg-emerald-50/40"
                        : isResolved
                        ? "border-zinc-200 bg-zinc-50/50"
                        : "border-amber-200 bg-amber-50/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                        Current value
                      </span>
                      <div className="flex items-center gap-1.5">
                        {newIsAuth && (
                          <span className="rounded bg-emerald-100/80 px-1.5 py-0.5 text-[10px] font-medium text-emerald-800">
                            Authoritative
                          </span>
                        )}
                        <span className="font-mono text-[11px] tabular-nums text-zinc-500">
                          v{c.new_version_label}
                        </span>
                      </div>
                    </div>
                    <p className="mt-2 font-mono text-xl font-semibold tabular-nums text-zinc-900">
                      {formatCurrency(c.new_amount, c.currency)}
                    </p>
                    <p className="mt-2 truncate text-xs font-medium text-zinc-800">
                      {c.new_document_name}
                    </p>
                    <p className="mt-0.5 font-mono text-[11px] tabular-nums text-zinc-500">
                      Effective: {c.new_effective_date || "unspecified"}
                    </p>
                    <p className="mt-2.5 rounded border border-zinc-200/70 bg-white px-2.5 py-2 text-[11.5px] leading-relaxed text-zinc-700">
                      {c.new_passage}
                    </p>
                  </div>
                </div>

                {/* Resolution Rationale */}
                <div className="border-t border-zinc-200/80 bg-zinc-50/60 px-5 py-3 text-xs leading-relaxed text-zinc-700">
                  <span className="font-semibold text-zinc-900">
                    Resolution rationale:{" "}
                  </span>
                  {isResolved && c.authoritative_amount !== null ? (
                    <>
                      Selected{" "}
                      <span className="font-mono font-semibold tabular-nums text-emerald-800">
                        {formatCurrency(c.authoritative_amount, c.currency)}
                      </span>{" "}
                      from{" "}
                      <span className="font-medium text-zinc-900">
                        {c.authoritative_document_name}
                      </span>
                      .{" "}
                    </>
                  ) : (
                    <span className="font-semibold text-amber-800">
                      Flagged for human review.{" "}
                    </span>
                  )}
                  {c.resolution_reason}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
