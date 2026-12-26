export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface UserPublic {
  id: string;
  email: string;
  nim: string | null;
  full_name: string;
  role: "student" | "admin";
  is_active: boolean;
  created_at?: string | null;
}

export interface AuthResponse {
  user: UserPublic | null;
  csrf_token: string | null;
}

export interface HealthResponse {
  status: string;
  database: string;
  active_documents: number;
  active_chunks: number;
  embedding_model: string;
  gemini_model: string;
  retrieval_top_k: number;
  similarity_threshold: number;
  max_question_length: number;
}

export interface StarterPrompt {
  id: string;
  label: string;
  prompt_text: string;
  is_active: boolean;
  sort_order: number;
  created_at?: string | null;
}

export interface Citation {
  id?: string | null;
  chunk_id?: string | null;
  chunk_code: string;
  document_id?: string | null;
  document_title: string;
  section_title?: string | null;
  page_start: number;
  page_end: number;
  excerpt: string;
  similarity_score: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  rewritten_query?: string | null;
  is_out_of_scope?: boolean;
  out_of_scope_reason?: string | null;
  max_similarity?: number | null;
  model_version?: string | null;
  latency_ms?: number | null;
  citations: Citation[];
  created_at?: string;
  isStreaming?: boolean;
  errorMessage?: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
}

export interface IngestionJob {
  id: string;
  document_id: string;
  document_title?: string | null;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed";
  target_version: number;
  total_pages: number;
  processed_pages: number;
  total_chunks: number;
  ocr_pages: number;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface DocumentItem {
  id: string;
  title: string;
  original_filename: string;
  sha256_hash: string;
  file_size_bytes: number;
  page_count: number;
  status: "queued" | "running" | "completed" | "failed";
  is_active: boolean;
  active_version: number;
  active_chunk_count: number;
  error_message?: string | null;
  latest_job?: IngestionJob | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail extends DocumentItem {
  jobs: IngestionJob[];
}

export interface ChunkItem {
  id: string;
  document_id: string;
  version: number;
  chunk_index: number;
  chunk_code: string;
  section_title?: string | null;
  page_start: number;
  page_end: number;
  content: string;
  token_count: number;
  is_table: boolean;
  is_ocr: boolean;
  created_at: string;
}

export interface AdminDashboardMetrics {
  total_documents: number;
  active_documents: number;
  total_chunks: number;
  total_conversations: number;
  total_questions: number;
  out_of_scope_ratio: number | null;
  avg_latency_ms: number | null;
  latest_ingestion_job: IngestionJob | null;
}

export interface RetrievedChunkDebug {
  chunk_id: string;
  chunk_code: string;
  document_id: string;
  document_title: string;
  section_title?: string | null;
  page_start: number;
  page_end: number;
  content: string;
  token_count: number;
  similarity_score: number;
  selected_for_context: boolean;
}

export interface TestingQueryResponse {
  question: string;
  top_k: number;
  similarity_threshold: number;
  retrieved_chunks: RetrievedChunkDebug[];
  final_context: string;
  answerable: boolean;
  is_out_of_scope: boolean;
  out_of_scope_reason?: string | null;
  answer: string;
  citations: Citation[];
  max_similarity?: number | null;
  model_version?: string | null;
  latency_ms: number;
}

export interface EvalCase {
  id: string;
  question: string;
  expected_answer?: string | null;
  expected_document?: string | null;
  expected_page?: number | null;
  is_in_scope: boolean;
  notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvalRunMetrics {
  total_cases?: number;
  completed_cases?: number;
  hit_at_k?: number | null;
  recall_at_k?: number | null;
  mrr?: number | null;
  citation_doc_accuracy?: number | null;
  citation_page_accuracy?: number | null;
  oos_precision?: number | null;
  oos_recall?: number | null;
  false_accept_count?: number;
  false_reject_count?: number;
  avg_faithfulness?: number | null;
  avg_relevance?: number | null;
  llm_judged_count?: number;
  manual_reviewed_count?: number;
  avg_latency_ms?: number | null;
  p95_latency_ms?: number | null;
}

export interface EvalRun {
  id: string;
  name: string;
  status: "queued" | "running" | "completed" | "failed";
  config_json: {
    gemini_model?: string;
    embedding_model?: string;
    top_k?: number;
    similarity_threshold?: number;
    chunk_size_tokens?: number;
    chunk_overlap_tokens?: number;
    use_llm_judge?: boolean;
  };
  metrics_json: EvalRunMetrics;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface EvalResultItem {
  id: string;
  eval_run_id: string;
  eval_case_id?: string | null;
  question_snapshot: string;
  expected_answer_snapshot?: string | null;
  expected_document_snapshot?: string | null;
  expected_page_snapshot?: number | null;
  is_in_scope_expected: boolean;
  predicted_in_scope: boolean;
  actual_answer: string;
  retrieved_chunks_json: Array<{
    chunk_code: string;
    document_title: string;
    section_title?: string | null;
    page_start: number;
    page_end: number;
    similarity_score: number;
  }>;
  cited_sources_json: Array<{
    chunk_code: string;
    document_title: string;
    section_title?: string | null;
    page_start: number;
    page_end: number;
    similarity_score: number;
  }>;
  hit_at_k?: boolean | null;
  recall_at_k?: number | null;
  reciprocal_rank?: number | null;
  citation_doc_match?: boolean | null;
  citation_page_match?: boolean | null;
  llm_faithfulness?: number | null;
  llm_relevance?: number | null;
  llm_judge_notes?: string | null;
  manual_faithfulness?: number | null;
  manual_relevance?: number | null;
  manual_review_notes?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  latency_ms: number;
  model_version?: string | null;
  created_at: string;
}
