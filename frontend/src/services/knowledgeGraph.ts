const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export type SemanticExtractionMode = "sarvam_llm" | "auto" | "local_llm" | "pattern";

export interface SemanticEngineStatus {
  success: boolean;
  provider: string;
  base_url: string;
  selected_model: string;
  ollama_server_available: boolean;
  ollama_sdk_available: boolean;
  model_available: boolean;
  available_models: string[];
  ready: boolean;
  message: string;
  server_error?: string | null;
  semantica_version: string;
  recommended_python_package: string;
  recommended_model_command: string;
  default_mode: SemanticExtractionMode;
  modes: SemanticExtractionMode[];
  pattern_mode_note: string;
  sarvam_api_calls: number;
  sarvam_api_key_configured: boolean;
  sarvam_hosted_processing_enabled: boolean;
  sarvam_ready: boolean;
  sarvam_model: string;
  sarvam_message: string;
  routing_policy: string;
  local_fallback_ready: boolean;
  local_fallback_model: string;
  automatic_local_fallback_enabled: boolean;
  provider_policy_message: string;
}

export interface KnowledgeNode {
  node_id: string;
  book_id: string;
  node_type: "book" | "passage" | "note" | "bookmark" | "concept" | string;
  label: string;
  page_number: number | null;
  source_type: string | null;
  source_id: string | null;
  excerpt: string | null;
  extraction_method: string | null;
  confidence: number | null;
  verification_status: string;
  metadata: Record<string, unknown>;
  active: number;
}

export interface KnowledgeEdge {
  edge_id: string;
  book_id: string;
  source_node_id: string;
  target_node_id: string;
  relationship_type: string;
  source_type: string | null;
  source_id: string | null;
  page_number: number | null;
  evidence_text: string | null;
  extraction_method: string | null;
  confidence: number | null;
  verification_status: string;
  metadata: Record<string, unknown>;
  active: number;
}

export interface KnowledgeGraph {
  success: boolean;
  nodes: KnowledgeNode[];
  edges: KnowledgeEdge[];
  stats: {
    node_count: number;
    edge_count: number;
    book_count: number;
    suggested_relationships: number;
    confirmed_relationships: number;
    source_mentions?: number;
    structural_links?: number;
  };
}

export interface KnowledgeGraphBuildResult {
  success: boolean;
  book_id: string;
  book_title: string;
  sources_available: number;
  sources_processed: number;
  entities_extracted: number;
  relationship_candidates: number;
  relationships_extracted: number;
  nodes_saved: number;
  edges_saved: number;
  warnings: string[];
  extraction_mode_requested: SemanticExtractionMode;
  extraction_engine: string;
  semantic_model: string | null;
  provider: string | null;
  semantic_chunks_processed: number;
  chunking_methods: Record<string, number>;
  normalization_methods: Record<string, number>;
  entity_type_counts: Record<string, number>;
  relation_type_counts: Record<string, number>;
  rejected_relation_counts: Record<string, number>;
  relationship_policy: string;
  sarvam_api_calls: number;
  hosted_model_api_calls: number;
  provider_used_counts: Record<string, number>;
  sarvam_sources_attempted: number;
  local_fallback_sources: number;
  provider_routing_policy: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error("CANYET backend is unavailable. Start FastAPI on port 8000.");
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || `Knowledge Graph API error (${response.status})`);
  }
  return payload as T;
}

export function fetchSemanticEngineStatus(): Promise<SemanticEngineStatus> {
  return request<SemanticEngineStatus>("/api/knowledge-graph/semantic-status");
}

export function fetchKnowledgeGraph(bookId?: string): Promise<KnowledgeGraph> {
  const suffix = bookId ? `/${encodeURIComponent(bookId)}` : "";
  return request<KnowledgeGraph>(`/api/knowledge-graph${suffix}`);
}

export function buildKnowledgeGraph(
  bookId: string,
  extractionMode: SemanticExtractionMode = "auto",
  allowHostedProcessing = false,
  allowLocalFallback = true,
): Promise<KnowledgeGraphBuildResult> {
  return request<KnowledgeGraphBuildResult>(`/api/knowledge-graph/${encodeURIComponent(bookId)}/build`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      max_sources: 200,
      include_notes: true,
      include_bookmarks: true,
      extraction_mode: extractionMode,
      allow_hosted_processing: allowHostedProcessing,
      allow_local_fallback: allowLocalFallback,
    }),
  });
}

export function confirmKnowledgeRelationship(edgeId: string): Promise<{ success: boolean }> {
  return request(`/api/knowledge-graph/relationships/${encodeURIComponent(edgeId)}/confirm`, {
    method: "POST",
  });
}

export function removeKnowledgeRelationship(edgeId: string): Promise<{ success: boolean }> {
  return request(`/api/knowledge-graph/relationships/${encodeURIComponent(edgeId)}`, {
    method: "DELETE",
  });
}
