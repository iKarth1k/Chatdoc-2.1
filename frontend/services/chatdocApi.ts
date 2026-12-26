/** Domain-scoped REST API helpers mapped to FastAPI endpoints. */

import { apiRequest } from "@/services/apiClient";
import type {
  ChatResponse,
  ConflictListResponse,
  ConflictRecord,
  DocumentActionResponse,
  DocumentDetail,
  DocumentListResponse,
  HealthResponse,
  RetrievalSnapshotResponse,
} from "@/types/api";

export interface DocumentUploadMetadata {
  category?: string;
  version_label?: string;
  effective_date?: string;
  is_authoritative?: string;
  doc_code?: string;
}

function toFormData(file: File, meta: DocumentUploadMetadata): FormData {
  const fd = new FormData();
  fd.append("file", file);
  if (meta.category) fd.append("category", meta.category);
  if (meta.version_label) fd.append("version_label", meta.version_label);
  if (meta.effective_date) fd.append("effective_date", meta.effective_date);
  if (meta.is_authoritative) fd.append("is_authoritative", meta.is_authoritative);
  if (meta.doc_code) fd.append("doc_code", meta.doc_code);
  return fd;
}

export const chatdocApi = {
  getHealth: () => apiRequest<HealthResponse>("/api/health"),

  listDocuments: () => apiRequest<DocumentListResponse>("/api/documents"),

  getDocument: (id: string) =>
    apiRequest<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}`),

  uploadDocument: (file: File, meta: DocumentUploadMetadata = {}) =>
    apiRequest<DocumentActionResponse>("/api/documents/upload", {
      method: "POST",
      body: toFormData(file, meta),
    }),

  replaceDocument: (
    documentId: string,
    file: File,
    meta: DocumentUploadMetadata = {}
  ) =>
    apiRequest<DocumentActionResponse>(
      `/api/documents/${encodeURIComponent(documentId)}/replace`,
      {
        method: "POST",
        body: toFormData(file, meta),
      }
    ),

  reindexDocument: (documentId: string) =>
    apiRequest<DocumentActionResponse>(
      `/api/documents/${encodeURIComponent(documentId)}/reindex`,
      { method: "POST" }
    ),

  deleteDocument: (documentId: string) =>
    apiRequest<{ status: string; document_id: string; name: string }>(
      `/api/documents/${encodeURIComponent(documentId)}`,
      { method: "DELETE" }
    ),

  askQuestion: (question: string) =>
    apiRequest<ChatResponse>("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),

  listConflicts: () => apiRequest<ConflictListResponse>("/api/conflicts"),

  getConflict: (id: string) =>
    apiRequest<ConflictRecord>(`/api/conflicts/${encodeURIComponent(id)}`),

  getRetrievalSnapshot: (requestId: string) =>
    apiRequest<RetrievalSnapshotResponse>(
      `/api/retrieval/${encodeURIComponent(requestId)}`
    ),
};
