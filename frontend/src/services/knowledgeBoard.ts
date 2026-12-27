import type { KnowledgeNode, KnowledgeEdge } from "./knowledgeGraph";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export type BoardCardType = "note" | "question" | "insight" | "hypothesis" | "concept" | "project" | "decision";
export type BoardColor = "sage" | "cream" | "yellow" | "blue" | "lavender" | "rose";
export type BoardRelation = "BUILDS_ON" | "CONTRADICTS" | "INSPIRED_BY" | "APPLIED_TO" | "REVISITS" | "SUPPORTS" | "CHALLENGES" | "RELATED_TO";

export interface BoardCard {
  card_id: string;
  book_id: string | null;
  source_node_id: string | null;
  page_number: number | null;
  card_type: BoardCardType;
  title: string;
  content: string;
  color: BoardColor;
  x: number;
  y: number;
  created_at: string;
  updated_at: string;
}

export interface BoardLink {
  link_id: string;
  source_ref: string;
  target_ref: string;
  relationship_type: BoardRelation;
  rationale: string;
  verification_status: "user_confirmed";
}

export interface BoardPosition { x: number; y: number }
export interface KnowledgeBoard {
  success: boolean;
  nodes: KnowledgeNode[];
  edges: KnowledgeEdge[];
  cards: BoardCard[];
  board_links: BoardLink[];
  positions: Record<string, BoardPosition>;
  stats: { node_count: number; edge_count: number; book_count: number; suggested_relationships: number; confirmed_relationships: number; source_mentions?: number; structural_links?: number };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error("CANYET backend is unavailable. Start FastAPI on port 8000.");
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Knowledge Blackboard API error (${response.status})`);
  return payload as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export function fetchKnowledgeBoard(bookId?: string): Promise<KnowledgeBoard> {
  const query = bookId ? `?book_id=${encodeURIComponent(bookId)}` : "";
  return request<KnowledgeBoard>(`/api/knowledge-board${query}`);
}

export function createBoardCard(payload: {
  title: string; content: string; card_type: BoardCardType; color: BoardColor;
  book_id?: string | null; source_node_id?: string | null; page_number?: number | null;
  x: number; y: number;
}): Promise<{ success: boolean; card: BoardCard }> {
  return request<{ success: boolean; card: BoardCard }>("/api/knowledge-board/cards", json(payload));
}

export function updateBoardCard(cardId: string, payload: Partial<Pick<BoardCard, "title" | "content" | "card_type" | "color">>) {
  return request<{ success: boolean; card: BoardCard }>(`/api/knowledge-board/cards/${encodeURIComponent(cardId)}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
}

export function deleteBoardCard(cardId: string) {
  return request(`/api/knowledge-board/cards/${encodeURIComponent(cardId)}`, { method: "DELETE" });
}

export function createBoardConnection(payload: {
  source_ref: string; target_ref: string; relationship_type: BoardRelation; rationale: string;
}) {
  return request<{ success: boolean; connection: BoardLink }>("/api/knowledge-board/connections", json(payload));
}

export function deleteBoardConnection(linkId: string) {
  return request(`/api/knowledge-board/connections/${encodeURIComponent(linkId)}`, { method: "DELETE" });
}

export function saveBoardPosition(nodeRef: string, x: number, y: number) {
  return request("/api/knowledge-board/positions", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node_ref: nodeRef, x, y }),
  });
}
