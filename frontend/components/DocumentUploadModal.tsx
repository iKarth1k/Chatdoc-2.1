"use client";

import { FileText, Loader2, UploadCloud, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  ApiClientError,
  MAX_UPLOAD_FILE_SIZE_BYTES,
  MAX_UPLOAD_FILE_SIZE_MB,
  formatBytes,
} from "@/services/apiClient";
import { chatdocApi } from "@/services/chatdocApi";
import type { DocumentActionResponse, DocumentSummary } from "@/types/api";

interface DocumentUploadModalProps {
  open: boolean;
  onClose: () => void;
  replaceTarget?: DocumentSummary | null;
  onSuccess: (result: DocumentActionResponse) => void;
}

const CATEGORIES = [
  "services",
  "pricing",
  "policies",
  "faqs",
  "onboarding",
  "general",
];

export function DocumentUploadModal({
  open,
  onClose,
  replaceTarget,
  onSuccess,
}: DocumentUploadModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState(replaceTarget?.category || "");
  const [versionLabel, setVersionLabel] = useState("");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [isAuthoritative, setIsAuthoritative] = useState("");
  const [docCode, setDocCode] = useState(replaceTarget?.doc_code || "");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, submitting, onClose]);

  if (!open) return null;

  const isReplace = Boolean(replaceTarget);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please select a PDF, DOCX, TXT, or Markdown file.");
      return;
    }
    if (file.size > MAX_UPLOAD_FILE_SIZE_BYTES) {
      setError(
        `File exceeds the maximum allowed size of ${MAX_UPLOAD_FILE_SIZE_MB} MB.`
      );
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const meta = {
        category: category || undefined,
        version_label: versionLabel.trim() || undefined,
        effective_date: effectiveDate.trim() || undefined,
        is_authoritative: isAuthoritative || undefined,
        doc_code: docCode.trim() || undefined,
      };
      const result =
        isReplace && replaceTarget
          ? await chatdocApi.replaceDocument(
              replaceTarget.document_id,
              file,
              meta
            )
          : await chatdocApi.uploadDocument(file, meta);
      setFile(null);
      setVersionLabel("");
      setEffectiveDate("");
      setIsAuthoritative("");
      onSuccess(result);
      onClose();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 413) {
        setError(
          err.message ||
            `File or upload request exceeds the maximum allowed size of ${MAX_UPLOAD_FILE_SIZE_MB} MB.`
        );
      } else {
        setError(err instanceof Error ? err.message : "Upload failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-modal-title"
    >
      <div
        className="absolute inset-0 bg-zinc-900/25 transition-opacity"
        onClick={() => {
          if (!submitting) onClose();
        }}
      />
      <div className="relative w-full max-w-lg rounded-xl border border-zinc-200 bg-white shadow-xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-zinc-200 px-6 py-4">
          <div className="min-w-0">
            <h2
              id="upload-modal-title"
              className="text-[15px] font-semibold tracking-tight text-zinc-900"
            >
              {isReplace
                ? `Replace "${replaceTarget?.name}"`
                : "Upload Document"}
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-zinc-500">
              {isReplace
                ? `Obsolete vectors are removed after the new version is indexed (max ${MAX_UPLOAD_FILE_SIZE_MB} MB). Version and pricing history remain intact.`
                : `PDF, DOCX, TXT, or Markdown up to ${MAX_UPLOAD_FILE_SIZE_MB} MB. Document header metadata is detected automatically when omitted.`}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-800 disabled:opacity-40"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4 px-6 py-5">
          <label
            className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed px-4 py-6 text-center transition-colors ${
              file
                ? "border-[#1b365d]/40 bg-[#eef2f7]/50"
                : "border-zinc-300 bg-zinc-50/70 hover:border-zinc-400 hover:bg-zinc-50"
            }`}
          >
            <div
              className={`flex h-9 w-9 items-center justify-center rounded-md border ${
                file
                  ? "border-[#cbd5e1] bg-white text-[#1b365d]"
                  : "border-zinc-200 bg-white text-zinc-500"
              }`}
            >
              {file ? (
                <FileText className="h-4 w-4" strokeWidth={1.75} />
              ) : (
                <UploadCloud className="h-4 w-4" strokeWidth={1.75} />
              )}
            </div>
            <span className="mt-2.5 max-w-full truncate text-[13px] font-medium text-zinc-900">
              {file ? file.name : "Select a file to upload"}
            </span>
            <span className="mt-0.5 text-xs text-zinc-500">
              {file
                ? `${formatBytes(file.size)} · Click to choose a different file`
                : "Accepted formats: .pdf, .docx, .txt, .md"}
            </span>
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md"
              className="sr-only"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
          </label>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label
                htmlFor="doc-category"
                className="block text-xs font-medium text-zinc-700"
              >
                Category
              </label>
              <select
                id="doc-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-zinc-300 bg-white px-2.5 text-[13px] text-zinc-900 transition-colors focus:border-[#1b365d] focus:outline-none focus:ring-2 focus:ring-[#1b365d]/15"
              >
                <option value="">Auto-detect / default</option>
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c.charAt(0).toUpperCase() + c.slice(1)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="doc-version"
                className="block text-xs font-medium text-zinc-700"
              >
                Version Label
              </label>
              <input
                id="doc-version"
                type="text"
                placeholder="e.g. 2.0"
                value={versionLabel}
                onChange={(e) => setVersionLabel(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-zinc-300 bg-white px-2.5 text-[13px] text-zinc-900 placeholder:text-zinc-400 transition-colors focus:border-[#1b365d] focus:outline-none focus:ring-2 focus:ring-[#1b365d]/15"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label
                htmlFor="doc-effective-date"
                className="block text-xs font-medium text-zinc-700"
              >
                Effective Date
              </label>
              <input
                id="doc-effective-date"
                type="date"
                value={effectiveDate}
                onChange={(e) => setEffectiveDate(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-zinc-300 bg-white px-2.5 text-[13px] text-zinc-900 transition-colors focus:border-[#1b365d] focus:outline-none focus:ring-2 focus:ring-[#1b365d]/15"
              />
            </div>
            <div>
              <label
                htmlFor="doc-authority"
                className="block text-xs font-medium text-zinc-700"
              >
                Authority Status
              </label>
              <select
                id="doc-authority"
                value={isAuthoritative}
                onChange={(e) => setIsAuthoritative(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-zinc-300 bg-white px-2.5 text-[13px] text-zinc-900 transition-colors focus:border-[#1b365d] focus:outline-none focus:ring-2 focus:ring-[#1b365d]/15"
              >
                <option value="">Auto from document</option>
                <option value="true">Authoritative (official)</option>
                <option value="false">Draft / non-authoritative</option>
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="doc-code"
              className="block text-xs font-medium text-zinc-700"
            >
              Document Code <span className="font-normal text-zinc-400">(optional)</span>
            </label>
            <input
              id="doc-code"
              type="text"
              placeholder="e.g. PRC-001"
              value={docCode}
              onChange={(e) => setDocCode(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-zinc-300 bg-white px-2.5 font-mono text-[13px] text-zinc-900 placeholder:font-sans placeholder:text-zinc-400 transition-colors focus:border-[#1b365d] focus:outline-none focus:ring-2 focus:ring-[#1b365d]/15"
            />
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-md border border-rose-200 bg-rose-50/80 px-3 py-2 text-xs leading-relaxed text-rose-800"
            >
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 border-t border-zinc-100 pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="h-9 rounded-md border border-zinc-300 bg-white px-3.5 text-[13px] font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !file}
              className="inline-flex h-9 items-center gap-2 rounded-md bg-[#1b365d] px-4 text-[13px] font-medium text-white transition-colors hover:bg-[#142947] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>
                {submitting
                  ? "Indexing..."
                  : isReplace
                  ? "Replace & Re-index"
                  : "Upload & Index"}
              </span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
