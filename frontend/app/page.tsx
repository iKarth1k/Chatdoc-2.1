"use client";

import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Cpu,
  Database,
  FileCheck2,
  FileText,
  Layers,
  MessageSquare,
  RefreshCw,
} from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { useSystemHealth } from "@/hooks/useSystemHealth";
import { formatDateTime } from "@/services/apiClient";

export default function DashboardPage() {
  const { health, loading, refreshing, error, lastUpdated, refresh } =
    useSystemHealth(15000);

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-zinc-200/80 pb-5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-zinc-900">
            Dashboard
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Operational overview of indexed documents, conflicts, and local runtime health.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          {lastUpdated && (
            <span className="hidden text-[11px] text-zinc-400 sm:inline">
              Updated{" "}
              {lastUpdated.toLocaleTimeString("en-IN", {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
              })}
            </span>
          )}
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void refresh(true)}
            aria-busy={refreshing}
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-zinc-300 bg-white px-3 text-[13px] font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:cursor-wait disabled:opacity-70"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 text-zinc-500 ${loading || refreshing ? "animate-spin" : ""}`}
              strokeWidth={1.75}
            />
            <span>{refreshing ? "Refreshing…" : "Refresh"}</span>
          </button>
          <Link
            href="/chat"
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[#1b365d] px-3.5 text-[13px] font-medium text-white transition-colors hover:bg-[#142947]"
          >
            <MessageSquare className="h-3.5 w-3.5" strokeWidth={1.75} />
            <span>Open Chat</span>
          </Link>
        </div>
      </header>

      {error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50/80 px-4 py-3 text-[13px] text-rose-800"
        >
          <span>
            <span className="font-semibold">Backend unreachable:</span> {error}
          </span>
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void refresh(true)}
            className="text-xs font-semibold text-rose-900 underline underline-offset-2 disabled:opacity-60"
          >
            {refreshing ? "Retrying…" : "Retry"}
          </button>
        </div>
      )}

      {/* Primary KPI Strip */}
      <section aria-label="Key metrics" className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          title="Documents"
          value={health ? String(health.total_documents) : null}
          loading={loading && !health}
          subtitle="Logical records stored"
          icon={FileText}
        />
        <MetricCard
          title="Indexed"
          value={health ? String(health.indexed_documents) : null}
          loading={loading && !health}
          subtitle="Available for retrieval"
          icon={FileCheck2}
          tone="emerald"
        />
        <MetricCard
          title="Active Chunks"
          value={health ? String(health.total_chunks) : null}
          loading={loading && !health}
          subtitle="Vectors in collection"
          icon={Layers}
          tone="navy"
        />
        <MetricCard
          title="Pricing Conflicts"
          value={
            health
              ? String(health.open_conflicts + health.resolved_conflicts)
              : null
          }
          loading={loading && !health}
          subtitle={
            health
              ? `${health.resolved_conflicts} resolved · ${health.open_conflicts} needs review`
              : "Cross-version checks"
          }
          icon={AlertTriangle}
          tone={health && health.open_conflicts > 0 ? "amber" : "neutral"}
        />
      </section>

      {/* Infrastructure Status */}
      <section aria-label="System health" className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="rounded-lg border border-zinc-200 bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-zinc-900">
              <Database className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
              Vector Database
            </h2>
            <StatusBadge status={health?.vector_db.status || "pending"} />
          </div>
          <dl className="mt-4 divide-y divide-zinc-100 text-xs">
            <InfoRow label="Engine" value="Qdrant (Docker)" />
            <InfoRow
              label="Collection"
              value={health?.vector_db.collection || "chatdoc_chunks"}
              mono
            />
            <InfoRow
              label="Active Vectors"
              value={
                health?.vector_db.active_chunks !== undefined
                  ? String(health.vector_db.active_chunks)
                  : "—"
              }
              mono
            />
          </dl>
          {health?.vector_db.dashboard_url && (
            <div className="mt-3.5 border-t border-zinc-100 pt-3">
              <a
                href={health.vector_db.dashboard_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-[#1b365d] hover:underline"
              >
                <span>Open Qdrant console</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </a>
            </div>
          )}
        </div>

        <div className="rounded-lg border border-zinc-200 bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-zinc-900">
              <Layers className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
              Embedding Model
            </h2>
            <StatusBadge
              status={health?.embedding_model.loaded ? "loaded" : "standby"}
            />
          </div>
          <dl className="mt-4 divide-y divide-zinc-100 text-xs">
            <InfoRow
              label="Model"
              value={
                health?.embedding_model.model_name.split("/").pop() ||
                "all-MiniLM-L6-v2"
              }
              mono
            />
            <InfoRow
              label="Runtime"
              value={
                health
                  ? `${health.embedding_model.device.toUpperCase()} · batch ${health.embedding_model.batch_size}`
                  : "—"
              }
            />
            <InfoRow
              label="Dimensions"
              value={String(health?.embedding_model.dimension ?? 384)}
              mono
            />
          </dl>
        </div>

        <div className="rounded-lg border border-zinc-200 bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-zinc-900">
              <Cpu className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
              Language Model
            </h2>
            <StatusBadge
              status={
                health?.llm_model.last_error
                  ? "error"
                  : health?.llm_model.loaded
                  ? "loaded"
                  : "standby"
              }
            />
          </div>
          <dl className="mt-4 divide-y divide-zinc-100 text-xs">
            <InfoRow
              label="Model"
              value={
                health?.llm_model.model_name.split("/").pop() ||
                "Qwen2.5-1.5B-Instruct"
              }
              mono
            />
            <InfoRow
              label="Mode"
              value={
                health
                  ? `${health.llm_model.active_mode || health.llm_model.requested_mode}${
                      health.llm_model.gpu_name
                        ? ` · ${health.llm_model.gpu_name}`
                        : ""
                    }`
                  : "—"
              }
            />
            <InfoRow
              label="VRAM"
              value={
                health?.llm_model.vram_allocated_mb !== undefined
                  ? `${health.llm_model.vram_allocated_mb} MB`
                  : health?.llm_model.cuda_available
                  ? "CUDA ready"
                  : "CPU fallback"
              }
              mono
            />
          </dl>
        </div>
      </section>

      {/* Activity Feed & Quick Workflows */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <section className="rounded-lg border border-zinc-200 bg-white lg:col-span-2">
          <div className="flex items-center justify-between border-b border-zinc-200/80 px-5 py-3.5">
            <h2 className="text-[13px] font-semibold text-zinc-900">
              Recent Activity
            </h2>
            <Link
              href="/documents"
              className="text-xs font-medium text-[#1b365d] hover:underline"
            >
              View documents
            </Link>
          </div>
          {loading && !health ? (
            <div className="space-y-3 p-5">
              {[0, 1, 2].map((i) => (
                <div key={i} className="flex items-center justify-between gap-4">
                  <div className="h-4 w-2/3 animate-pulse rounded bg-zinc-100" />
                  <div className="h-3 w-24 animate-pulse rounded bg-zinc-100" />
                </div>
              ))}
            </div>
          ) : !health || health.recent_activity.length === 0 ? (
            <div className="px-5 py-12 text-center text-[13px] text-zinc-500">
              No recent activity recorded. Upload a document to start indexing.
            </div>
          ) : (
            <ul className="divide-y divide-zinc-100">
              {health.recent_activity.map((event) => (
                <li
                  key={event.event_id}
                  className="flex flex-col gap-1.5 px-5 py-3.5 sm:flex-row sm:items-start sm:justify-between sm:gap-4"
                >
                  <div className="min-w-0">
                    <p className="text-[13px] leading-snug text-zinc-800">
                      {event.message}
                    </p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <span className="inline-flex rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-[0.04em] text-zinc-600">
                        {event.event_type.replace(/_/g, " ")}
                      </span>
                      {event.document_name && (
                        <span className="truncate text-[11px] text-zinc-500">
                          {event.document_name}
                        </span>
                      )}
                    </div>
                  </div>
                  <time
                    dateTime={event.created_at}
                    className="shrink-0 whitespace-nowrap font-mono text-[11px] tabular-nums text-zinc-400"
                  >
                    {formatDateTime(event.created_at)}
                  </time>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-lg border border-zinc-200 bg-white p-5">
          <h2 className="border-b border-zinc-100 pb-3 text-[13px] font-semibold text-zinc-900">
            Quick Actions
          </h2>
          <div className="mt-3 divide-y divide-zinc-100">
            <QuickLink
              href="/documents"
              title="Manage Documents"
              description="Upload, replace, re-index, or inspect version history."
            />
            <QuickLink
              href="/chat"
              title="Query Knowledge Base"
              description="Ask grounded questions with inline citations and evidence checks."
            />
            <QuickLink
              href="/conflicts"
              title="Review Conflicts"
              description="Compare cross-version pricing differences and resolution status."
            />
            <QuickLink
              href="/retrieval"
              title="Inspect Retrieval"
              description="Audit similarity scores, overlap, and passages by request ID."
            />
          </div>
        </section>
      </div>
    </div>
  );
}

function MetricCard({
  title,
  value,
  loading,
  subtitle,
  icon: Icon,
  tone = "neutral",
}: {
  title: string;
  value: string | null;
  loading?: boolean;
  subtitle: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  tone?: "neutral" | "navy" | "emerald" | "amber";
}) {
  const iconTone = {
    neutral: "text-zinc-400",
    navy: "text-[#1b365d]",
    emerald: "text-emerald-600",
    amber: "text-amber-600",
  }[tone];

  return (
    <div className="rounded-lg border border-zinc-200 bg-white px-5 py-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-zinc-500">{title}</p>
        <Icon className={`h-4 w-4 shrink-0 ${iconTone}`} strokeWidth={1.75} />
      </div>
      {loading ? (
        <div className="mt-2.5 h-7 w-14 animate-pulse rounded bg-zinc-100" />
      ) : (
        <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums text-zinc-900">
          {value ?? "—"}
        </p>
      )}
      <p className="mt-1 text-[11px] text-zinc-500">{subtitle}</p>
    </div>
  );
}

function InfoRow({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
      <dt className="shrink-0 text-zinc-500">{label}</dt>
      <dd
        className={`truncate text-right font-medium text-zinc-800 ${
          mono ? "font-mono text-[11px] tabular-nums" : ""
        }`}
        title={value}
      >
        {value}
      </dd>
    </div>
  );
}

function QuickLink({
  href,
  title,
  description,
}: {
  href: string;
  title: string;
  description: string;
}) {
  return (
    <Link
      href={href}
      className="group block py-3 first:pt-2 last:pb-0"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] font-medium text-zinc-900 transition-colors group-hover:text-[#1b365d]">
          {title}
        </span>
        <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#1b365d]" />
      </div>
      <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">
        {description}
      </p>
    </Link>
  );
}
