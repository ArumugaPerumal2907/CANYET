const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export interface SarvamProviderStatus {
  success: boolean;
  provider: "sarvam" | string;
  selected_model: string;
  endpoint: string;
  configured: boolean;
  ready: boolean;
  message: string;
  sarvam_api_calls: number;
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
  extraction_engine: string;
  semantic_model: string;
  provider: string;
  semantic_chunks_processed: number;
  entity_type_counts: Record<string, number>;
  relation_type_counts: Record<string, number>;
  rejected_relation_counts: Record<string, number>;
  relationship_policy: string;
  sarvam_api_calls: number;
  hosted_model_api_calls: number;
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  max_sources_applied: number;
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
    const detail = typeof payload.detail === "string"
      ? payload.detail
      : `Knowledge Graph API error (${response.status})`;
    throw new Error(detail);
  }
  return payload as T;
}

export function fetchSarvamProviderStatus(): Promise<SarvamProviderStatus> {
  return request<SarvamProviderStatus>("/api/knowledge-graph/semantic-status");
}

export function fetchKnowledgeGraph(bookId?: string): Promise<KnowledgeGraph> {
  const suffix = bookId ? `/${encodeURIComponent(bookId)}` : "";
  return request<KnowledgeGraph>(`/api/knowledge-graph${suffix}`);
}

export function buildKnowledgeGraph(
  bookId: string,
  maxSources = 1,
  confirmed = false,
): Promise<KnowledgeGraphBuildResult> {
  return request<KnowledgeGraphBuildResult>(`/api/knowledge-graph/${encodeURIComponent(bookId)}/build`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      max_sources: maxSources,
      confirm_sarvam_processing: confirmed,
      include_notes: true,
      include_bookmarks: true,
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
