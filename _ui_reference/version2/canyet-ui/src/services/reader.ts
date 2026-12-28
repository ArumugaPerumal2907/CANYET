const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export interface LibraryBook {
  id: string;
  title: string;
  author: string | null;
  filename: string;
  page_count: number;
  created_at: string;
}

export interface ReaderPage {
  book_id: string;
  page_number: number;
  content: string;
}

export interface ReaderBookmark {
  id: number;
  book_id: string;
  page_number: number;
  selected_text: string;
  created_at: string;
}

export interface ReaderNote {
  id: number;
  book_id: string;
  page_number: number;
  content: string;
  created_at: string;
  updated_at: string;
}

export interface ReaderState {
  book_id: string;
  progress: {
    page_number: number;
    updated_at: string | null;
  };
  bookmarks: ReaderBookmark[];
  notes: ReaderNote[];
}

async function apiRequest<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  let response: Response;

  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new Error(
      "CANYET backend is unavailable. Check that FastAPI is running on port 8000."
    );
  }

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(
      data.detail || `CANYET API error (${response.status})`
    );
  }

  return data as T;
}

export async function fetchLibrary(): Promise<LibraryBook[]> {
  const result = await apiRequest<{
    success: boolean;
    books: LibraryBook[];
  }>("/api/books");

  return result.books;
}

export async function fetchBookPage(
  bookId: string,
  pageNumber: number
): Promise<ReaderPage> {
  const result = await apiRequest<{
    success: boolean;
    page: ReaderPage;
  }>(`/api/books/${encodeURIComponent(bookId)}/pages/${pageNumber}`);

  return result.page;
}

export async function fetchReaderState(
  bookId: string
): Promise<ReaderState> {
  const result = await apiRequest<{
    success: boolean;
    state: ReaderState;
  }>(`/api/reader/${encodeURIComponent(bookId)}/state`);

  return result.state;
}

export async function saveProgress(
  bookId: string,
  pageNumber: number
) {
  return apiRequest("/api/reader/" + encodeURIComponent(bookId) + "/progress", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page_number: pageNumber }),
  });
}

export async function addBookmark(
  bookId: string,
  pageNumber: number,
  selectedText = ""
): Promise<ReaderBookmark> {
  const result = await apiRequest<{
    success: boolean;
    bookmark: ReaderBookmark;
  }>(`/api/reader/${encodeURIComponent(bookId)}/bookmarks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page_number: pageNumber,
      selected_text: selectedText,
    }),
  });

  return result.bookmark;
}

export async function removeBookmark(id: number) {
  return apiRequest(`/api/reader/bookmarks/${id}`, {
    method: "DELETE",
  });
}

export async function addNote(
  bookId: string,
  pageNumber: number,
  content: string
): Promise<ReaderNote> {
  const result = await apiRequest<{
    success: boolean;
    note: ReaderNote;
  }>(`/api/reader/${encodeURIComponent(bookId)}/notes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page_number: pageNumber,
      content,
    }),
  });

  return result.note;
}

export async function removeNote(id: number) {
  return apiRequest(`/api/reader/notes/${id}`, {
    method: "DELETE",
  });
}

export async function uploadPdf(file: File): Promise<LibraryBook> {
  const form = new FormData();
  form.append("file", file);

  const result = await apiRequest<{
    success: boolean;
    book: LibraryBook;
  }>("/api/books/upload", {
    method: "POST",
    body: form,
  });

  return result.book;
}

export function pdfFileUrl(bookId: string): string {
  return `${API_URL}/api/books/${encodeURIComponent(bookId)}/file`;
}
