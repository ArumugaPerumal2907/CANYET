const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export interface CrossBookRebuildResult {
  success: boolean;
  documents_scanned: number;
  eligible_concept_groups: number;
  candidate_groups_written: number;
  active_candidate_links_written: number;
  dismissed_links_preserved: number;
  active_cross_book_links: number;
  user_confirmed_links: number;
  sarvam_api_calls: number;
  hosted_model_api_calls: number;
  llm_calls: number;
  matching_policy: string;
}

export interface CrossBookIndex {
  success: boolean;
  groups: Array<{
    node_id: string;
    label: string;
    entity_type: string | null;
    resolution_method: string | null;
    verification_status: string;
    book_count: number;
    member_count: number;
    notice: string;
    members: Array<{
      node_id: string;
      book_id: string;
      book_title: string;
      label: string;
      entity_type: string | null;
      edge_id: string;
      verification_status: string;
      evidence: Array<{ page_number: number | null; evidence_text: string | null }>;
    }>;
  }>;
  stats: { candidate_groups: number; documents_represented: number; member_links: number };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error("CANYET backend is unavailable. Start FastAPI on port 8000.");
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Cross-book graph API error (${response.status})`);
  return payload as T;
}

export function rebuildCrossBookConceptIndex(): Promise<CrossBookRebuildResult> {
  return request<CrossBookRebuildResult>("/api/knowledge-graph/cross-book/rebuild", { method: "POST" });
}

export function fetchCrossBookConceptIndex(): Promise<CrossBookIndex> {
  return request<CrossBookIndex>("/api/knowledge-graph/cross-book");
}
