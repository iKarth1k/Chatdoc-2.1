"use client";

import {
  AlertTriangle,
  Eye,
  RefreshCw,
  Replace,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DocumentUploadModal } from "@/components/DocumentUploadModal";
import { StatusBadge } from "@/components/StatusBadge";
import { chatdocApi } from "@/services/chatdocApi";
import {
  MAX_UPLOAD_FILE_SIZE_MB,
  formatBytes,
  formatCurrency,
  formatDateTime,
} from "@/services/apiClient";
import type {
  DocumentActionResponse,
  DocumentDetail,
  DocumentSummary,
} from "@/types/api";

const FILE_TYPE_STYLES: Record<string, string> = {
  pdf: "bg-rose-50 text-rose-700 ring-rose-200/80",
  docx: "bg-[#eef2f7] text-[#1b365d] ring-[#cbd5e1]",
  md: "bg-zinc-100 text-zinc-700 ring-zinc-200",
  txt: "bg-zinc-100 text-zinc-600 ring-zinc-200",
};

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{
    message: string;
    conflicts: number;
  } | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [replaceTarget, setReplaceTarget] = useState<DocumentSummary | null>(
    null
  );
  const [busyId, setBusyId] = useState<string | null>(null);
  const [detail, setDetail] = useState<DocumentDetail | null>(null);

  const loadDocuments = useCallback(async () => {
    try {
      setError(null);
      const data = await chatdocApi.listDocuments();
      setDocuments(data.documents);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  useEffect(() => {
    if (!detail) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDetail(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [detail]);

  const handleActionSuccess = (result: DocumentActionResponse) => {
    setBanner({
      message: result.message,
      conflicts: result.conflicts_detected.length,
    });
    void loadDocuments();
  };

  const handleReindex = async (doc: DocumentSummary) => {
    setBusyId(doc.document_id);
    setError(null);
    try {
      const result = await chatdocApi.reindexDocument(doc.document_id);
      handleActionSuccess(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-indexing failed.");
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (doc: DocumentSummary) => {
    if (!window.confirm(`Delete "${doc.name}" and all indexed vectors/history?`)) {
      return;
    }
    setBusyId(doc.document_id);
    setError(null);
    try {
      await chatdocApi.deleteDocument(doc.document_id);
      setBanner({ message: `Deleted "${doc.name}".`, conflicts: 0 });
      if (detail?.document_id === doc.document_id) setDetail(null);
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setBusyId(null);
    }
  };

  const openDetail = async (docId: string) => {
    try {
      const d = await chatdocApi.getDocument(docId);
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load details.");
    }
  };

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-zinc-200/80 pb-5">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-zinc-900">
            Documents
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Manage indexed files, version history, safe replacement, and extracted pricing metadata.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setReplaceTarget(null);
            setUploadOpen(true);
          }}
          className="inline-flex h-9 items-center gap-1.5 rounded-md bg-[#1b365d] px-3.5 text-[13px] font-medium text-white transition-colors hover:bg-[#142947]"
        >
          <UploadCloud className="h-4 w-4" strokeWidth={1.75} />
          <span>Upload Document</span>
        </button>
      </header>

      {/* Action Feedback Banner */}
      {banner && (
        <div
          role="status"
          className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-[13px] ${
            banner.conflicts > 0
              ? "border-amber-200 bg-amber-50/70 text-amber-950"
              : "border-emerald-200 bg-emerald-50/70 text-emerald-900"
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.conflicts > 0 && (
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
            )}
            <span>{banner.message}</span>
          </div>
          <div className="flex items-center gap-3">
            {banner.conflicts > 0 && (
              <Link
                href="/conflicts"
                className="text-xs font-semibold text-amber-900 underline underline-offset-2"
              >
                Review conflicts
              </Link>
            )}
            <button
              type="button"
              onClick={() => setBanner(null)}
              className="rounded p-0.5 text-zinc-500 transition-colors hover:text-zinc-900"
              aria-label="Dismiss notification"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50/80 px-4 py-3 text-[13px] text-rose-800"
        >
          {error}
        </div>
      )}

      {/* Format & Count Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-medium text-zinc-700">Accepted:</span>
          {["PDF", "DOCX", "MD", "TXT"].map((ext) => (
            <span
              key={ext}
              className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] font-medium text-zinc-600 ring-1 ring-inset ring-zinc-200"
            >
              .{ext.toLowerCase()}
            </span>
          ))}
          <span className="ml-1 text-zinc-400">
            · Max {MAX_UPLOAD_FILE_SIZE_MB} MB per file
          </span>
        </div>
        {!loading && (
          <span className="font-mono text-[11px] tabular-nums text-zinc-500">
            {documents.length} {documents.length === 1 ? "document" : "documents"}
          </span>
        )}
      </div>

      {/* Documents Table */}
      <div className="overflow-hidden rounded-lg border border-zinc-200 bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-zinc-200 text-left text-[13px]">
            <thead className="bg-zinc-50/80 text-[11px] font-semibold uppercase tracking-[0.05em] text-zinc-500">
              <tr>
                <th scope="col" className="px-5 py-2.5">
                  Document
                </th>
                <th scope="col" className="px-4 py-2.5">
                  Category
                </th>
                <th scope="col" className="px-4 py-2.5">
                  Version
                </th>
                <th scope="col" className="px-4 py-2.5">
                  Effective Date
                </th>
                <th scope="col" className="px-4 py-2.5">
                  Status
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  Chunks
                </th>
                <th scope="col" className="px-4 py-2.5 text-right">
                  Size
                </th>
                <th scope="col" className="px-5 py-2.5 text-right">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {loading ? (
                [0, 1, 2, 3].map((row) => (
                  <tr key={row}>
                    <td className="px-5 py-3.5">
                      <div className="h-4 w-48 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-3.5 w-16 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-4 w-10 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-3.5 w-20 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-5 w-16 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="ml-auto h-3.5 w-8 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="ml-auto h-3.5 w-14 animate-pulse rounded bg-zinc-100" />
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="ml-auto h-4 w-24 animate-pulse rounded bg-zinc-100" />
                    </td>
                  </tr>
                ))
              ) : documents.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-14 text-center">
                    <p className="text-sm font-medium text-zinc-900">
                      No documents uploaded
                    </p>
                    <p className="mt-1 text-xs text-zinc-500">
                      Upload a PDF, DOCX, TXT, or Markdown file to index it for retrieval.
                    </p>
                  </td>
                </tr>
              ) : (
                documents.map((doc) => {
                  const typeKey = doc.file_type.toLowerCase();
                  const typeStyle =
                    FILE_TYPE_STYLES[typeKey] ||
                    "bg-zinc-100 text-zinc-600 ring-zinc-200";
                  const isBusy = busyId === doc.document_id;

                  return (
                    <tr
                      key={doc.document_id}
                      className="transition-colors hover:bg-zinc-50/70"
                    >
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-3">
                          <span
                            className={`inline-flex h-7 w-10 shrink-0 items-center justify-center rounded font-mono text-[10px] font-semibold uppercase ring-1 ring-inset ${typeStyle}`}
                          >
                            {doc.file_type}
                          </span>
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() => void openDetail(doc.document_id)}
                              className="block max-w-[260px] truncate text-left font-medium text-zinc-900 transition-colors hover:text-[#1b365d] hover:underline"
                              title={doc.name}
                            >
                              {doc.name}
                            </button>
                            <p className="mt-0.5 text-[11px] text-zinc-400">
                              {doc.page_count !== null
                                ? `${doc.page_count} ${
                                    doc.page_count === 1 ? "page" : "pages"
                                  }`
                                : "Text document"}
                              {doc.doc_code ? ` · ${doc.doc_code}` : ""}
                              {doc.is_authoritative === true
                                ? " · Authoritative"
                                : doc.is_authoritative === false
                                ? " · Draft"
                                : ""}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs capitalize text-zinc-600">
                        {doc.category}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <span className="rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[11px] font-medium tabular-nums text-zinc-700">
                          v{doc.current_version_label}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-mono text-xs tabular-nums text-zinc-600">
                        {doc.effective_date || (
                          <span className="font-sans text-zinc-400">—</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <StatusBadge status={doc.status} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-xs tabular-nums text-zinc-700">
                        {doc.chunk_count}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-xs tabular-nums text-zinc-500">
                        {formatBytes(doc.file_size_bytes)}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => void openDetail(doc.document_id)}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-zinc-100 hover:text-zinc-900"
                            title="View version history and details"
                            aria-label={`View details for ${doc.name}`}
                          >
                            <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setReplaceTarget(doc);
                              setUploadOpen(true);
                            }}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-[#eef2f7] hover:text-[#1b365d]"
                            title="Replace with new version"
                            aria-label={`Replace ${doc.name}`}
                          >
                            <Replace className="h-3.5 w-3.5" strokeWidth={1.75} />
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleReindex(doc)}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-emerald-50 hover:text-emerald-700 disabled:opacity-40"
                            title="Re-index document"
                            aria-label={`Re-index ${doc.name}`}
                          >
                            <RefreshCw
                              className={`h-3.5 w-3.5 ${isBusy ? "animate-spin" : ""}`}
                              strokeWidth={1.75}
                            />
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleDelete(doc)}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-rose-50 hover:text-rose-700 disabled:opacity-40"
                            title="Delete document"
                            aria-label={`Delete ${doc.name}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <DocumentUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        replaceTarget={replaceTarget}
        onSuccess={handleActionSuccess}
      />

      {/* Document Details Drawer */}
      {detail && (
        <div
          className="fixed inset-0 z-50 flex justify-end"
          role="dialog"
          aria-modal="true"
          aria-label={`Details for ${detail.name}`}
        >
          <div
            className="absolute inset-0 bg-zinc-900/25 transition-opacity"
            onClick={() => setDetail(null)}
          />
          <div className="relative flex h-full w-full max-w-xl flex-col border-l border-zinc-200 bg-white shadow-xl">
            <div className="flex items-start justify-between gap-4 border-b border-zinc-200 px-5 py-4 sm:px-6">
              <div className="min-w-0">
                <h2 className="truncate text-[15px] font-semibold tracking-tight text-zinc-900">
                  {detail.name}
                </h2>
                <p className="mt-0.5 truncate font-mono text-[11px] text-zinc-500">
                  {detail.document_id}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetail(null)}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-800"
                aria-label="Close document details"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>

            <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5 sm:px-6">
              {/* Summary Strip */}
              <div className="grid grid-cols-3 divide-x divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-zinc-50/50 text-xs">
                <div className="px-3.5 py-2.5">
                  <p className="text-[11px] text-zinc-500">Category</p>
                  <p className="mt-0.5 font-medium capitalize text-zinc-900">
                    {detail.category}
                  </p>
                </div>
                <div className="px-3.5 py-2.5">
                  <p className="text-[11px] text-zinc-500">Version</p>
                  <p className="mt-0.5 font-mono font-semibold tabular-nums text-zinc-900">
                    v{detail.current_version_label}
                  </p>
                </div>
                <div className="px-3.5 py-2.5">
                  <p className="text-[11px] text-zinc-500">Chunks</p>
                  <p className="mt-0.5 font-mono font-semibold tabular-nums text-zinc-900">
                    {detail.chunk_count}
                  </p>
                </div>
              </div>

              {/* Version History */}
              <section>
                <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                  Version History ({detail.versions.length})
                </h3>
                <div className="mt-2.5 divide-y divide-zinc-100 rounded-lg border border-zinc-200">
                  {detail.versions.map((v) => (
                    <div key={v.version_id} className="p-3.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-zinc-900">
                            v{v.version_label}
                          </span>
                          <StatusBadge status={v.is_active ? "indexed" : v.status} />
                        </div>
                        <time className="font-mono text-[11px] tabular-nums text-zinc-400">
                          {formatDateTime(v.uploaded_at)}
                        </time>
                      </div>
                      <p className="mt-1.5 leading-relaxed text-zinc-600">
                        {v.filename} ·{" "}
                        <span className="tabular-nums">{v.chunk_count} chunks</span>{" "}
                        · Effective:{" "}
                        <span className="font-mono tabular-nums">
                          {v.effective_date || "unspecified"}
                        </span>{" "}
                        · Authority:{" "}
                        {v.is_authoritative === null
                          ? "unspecified"
                          : v.is_authoritative
                          ? "authoritative"
                          : "draft"}
                      </p>
                    </div>
                  ))}
                </div>
              </section>

              {/* Extracted Pricing Facts */}
              <section>
                <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-zinc-500">
                  Extracted Pricing Facts ({detail.pricing_facts.length})
                </h3>
                {detail.pricing_facts.length === 0 ? (
                  <p className="mt-2 rounded-lg border border-dashed border-zinc-200 px-4 py-6 text-center text-xs text-zinc-500">
                    No structured pricing entries detected in this document.
                  </p>
                ) : (
                  <div className="mt-2.5 space-y-2">
                    {detail.pricing_facts.map((f) => (
                      <div
                        key={f.fact_id}
                        className="rounded-lg border border-zinc-200 bg-zinc-50/60 p-3.5 text-xs"
                      >
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="font-semibold text-zinc-900">
                            {f.item_label}{" "}
                            <span className="font-mono font-normal text-zinc-500">
                              v{f.version_label}
                            </span>
                          </span>
                          <span className="font-mono text-[13px] font-semibold tabular-nums text-[#1b365d]">
                            {formatCurrency(f.amount, f.currency)}
                            <span className="text-[11px] font-normal text-zinc-500">
                              {" "}
                              / {f.billing_cycle}
                            </span>
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-zinc-500">
                          {f.section}
                          {f.page_number !== null ? ` · p.${f.page_number}` : ""}
                          {f.effective_date ? ` · effective ${f.effective_date}` : ""}
                        </p>
                        <p className="mt-2 rounded border border-zinc-200/70 bg-white px-2.5 py-1.5 text-[11.5px] leading-relaxed text-zinc-700">
                          {f.raw_passage}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
