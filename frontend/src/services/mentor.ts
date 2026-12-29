export interface MentorMessage {
  role: "user" | "assistant";
  content: string;
}

export interface MentorRequest {
  book_title: string;
  chapter_title: string;
  passage: string;
  question: string;
  history: MentorMessage[];
  book_id?: string;
  current_page?: number;
  interaction_id?: string;
}

export interface MentorResponse {
  success: boolean;
  answer: string;
  model: string;
  finish_reason?: string;
  usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  sources_used?: number[];
  interaction_id?: string;
  graph_saved?: boolean | null;
  graph_status?: string;
  graph_error?: string | null;
  graph_summary?: { nodes_added_or_updated: number; edges_added_or_updated: number; concepts_saved: number; insights_saved: number; connections_saved: number; semantica: string } | null;
}

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export async function askMentor(
  request: MentorRequest
): Promise<MentorResponse> {
  const response = await fetch(`${API_URL}/api/mentor/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(request),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      data.detail || `CANYET API error: ${response.status}`
    );
  }

  if (!data.success || !data.answer) {
    throw new Error("CANYET Mentor returned an empty response.");
  }

  return data as MentorResponse;
}
