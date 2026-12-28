const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export interface DiscoveredBook {
  key: string;
  title: string;
  authors: string[];
  first_publish_year: number | null;
  edition_count: number | null;
  cover_id: number | null;
  languages: string[];
  has_fulltext_hint: boolean;
  public_scan_hint: boolean;
  metadata_url: string;
  cover_url: string | null;
  availability_note: string;
}

export interface DiscoveryResponse {
  success: boolean;
  query: string;
  page: number;
  limit: number;
  total_results: number;
  provider: string;
  results: DiscoveredBook[];
  notice: string;
}

export async function searchCatalogue(query: string, signal?: AbortSignal): Promise<DiscoveryResponse> {
  const params = new URLSearchParams({ q: query, page: "1", limit: "12" });
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/discovery/search?${params.toString()}`, { signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("CANYET backend is unavailable. Start FastAPI on port 8000.");
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Catalogue search failed (${response.status}).`);
  return payload as DiscoveryResponse;
}
