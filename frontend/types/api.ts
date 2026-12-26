/** TypeScript DTOs mirroring backend Pydantic schemas one-to-one. */

export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string | null;
  };
}

export interface ActivityEvent {
  event_id: string;
  event_type: string;
  document_id: string | null;
  document_name: string | null;
  message: string;
  created_at: string;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  total_documents: number;
  indexed_documents: number;
  total_chunks: number;
  open_conflicts: number;
  resolved_conflicts: number;
  vector_db: {
    status: string;
    mode: string;
    path?: string;
    url?: string;
    dashboard_url?: string;
    collection?: string;
    collection_exists?: boolean;
    active_chunks?: number;
    error?: string;
  };
  embedding_model: {
    model_name: string;
    device: string;
    batch_size: number;
    loaded: boolean;
    dimension: number;
    load_seconds: number | null;
  };
  llm_model: {
    model_name: string;
    requested_mode: string;
    active_mode: string | null;
    loaded: boolean;
    load_seconds: number | null;
    last_error: string | null;
    cuda_available?: boolean;
    gpu_name?: string;
    vram_allocated_mb?: number;
  };
  recent_activity: ActivityEvent[];
}

export interface PricingFact {
  fact_id: string;
  version_id: string;
  version_label: string;
  effective_date: string | null;
  is_authoritative: boolean | null;
  item_key: string;
  item_label: string;
  currency: string;
  amount: number;
  billing_cycle: string;
  section: string;
  page_number: number | null;
  raw_passage: string;
}

export interface DocumentVersion {
  version_id: string;
  document_id: string;
  version_label: string;
  filename: string;
  file_type: string;
  file_size_bytes: number;
  page_count: number | null;
  effective_date: string | null;
  is_authoritative: boolean | null;
  status: string;
  is_active: boolean;
  chunk_count: number;
  uploaded_at: string;
  last_error: string | null;
}

export interface DocumentSummary {
  document_id: string;
  name: string;
  category: string;
  doc_code: string | null;
  current_version_id: string | null;
  current_version_label: string;
  effective_date: string | null;
  is_authoritative: boolean | null;
  status: string;
  chunk_count: number;
  file_type: string;
  file_size_bytes: number;
  page_count: number | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  versions: DocumentVersion[];
  pricing_facts: PricingFact[];
}

export interface DocumentListResponse {
  documents: DocumentSummary[];
  total: number;
}

export interface ConflictBrief {
  conflict_id: string;
  item_label: string;
  currency: string;
  previous_amount: number;
  new_amount: number;
  billing_cycle: string;
  status: string;
  authoritative_document_name: string | null;
  authoritative_amount: number | null;
  resolution_reason: string;
}

export interface DocumentActionResponse {
  document: DocumentSummary;
  version: DocumentVersion;
  pricing_facts_extracted: number;
  conflicts_detected: ConflictBrief[];
  message: string;
}

export interface ConflictRecord {
  conflict_id: string;
  item_key: string;
  item_label: string;
  currency: string;
  previous_amount: number;
  new_amount: number;
  billing_cycle: string;
  previous_document_id: string;
  previous_version_id: string;
  previous_document_name: string;
  previous_version_label: string;
  previous_effective_date: string | null;
  previous_passage: string;
  new_document_id: string;
  new_version_id: string;
  new_document_name: string;
  new_version_label: string;
  new_effective_date: string | null;
  new_passage: string;
  status: "resolved" | "needs_review";
  authoritative_version_id: string | null;
  authoritative_document_name: string | null;
  authoritative_amount: number | null;
  resolution_reason: string;
  detected_at: string;
}

export interface ConflictListResponse {
  conflicts: ConflictRecord[];
  total: number;
  resolved_count: number;
  needs_review_count: number;
}

export interface Citation {
  document_id: string;
  document_name: string;
  version_label: string;
  section: string;
  page_number: number | null;
  score: number;
  excerpt: string;
}

export interface RetrievedPassage {
  chunk_id: string;
  document_id: string;
  document_name: string;
  version_label: string;
  effective_date: string | null;
  section: string;
  page_number: number | null;
  score: number;
  text: string;
  used_in_context?: boolean;
}

export interface ChatResponse {
  request_id: string;
  answer: string;
  refused: boolean;
  refusal_reason: string | null;
  citations: Citation[];
  conflicts: ConflictRecord[];
  retrieved_chunks: RetrievedPassage[];
  top_score: number;
  lexical_overlap: number;
  latency_ms: number;
}

export interface RetrievalSnapshotResponse {
  request_id: string;
  query: string;
  supported: boolean;
  refusal_reason: string | null;
  top_score: number;
  lexical_overlap: number;
  keyword_matches: number;
  chunks: RetrievedPassage[];
  conflicts_referenced: string[];
  created_at: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  meta?: ChatResponse;
  error?: string;
}
