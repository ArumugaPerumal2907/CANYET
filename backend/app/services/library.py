import sqlite3
import uuid
from pathlib import Path
from datetime import datetime, timezone

import pymupdf

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
BOOKS_DIR = BASE_DIR / "storage" / "books"
DB_PATH = DATA_DIR / "canyet.db"

MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_PAGES = 500


def initialize_library():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT,
                filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                content TEXT NOT NULL,
                UNIQUE(book_id, page_number),
                FOREIGN KEY(book_id) REFERENCES books(id)
            )
        """)
        conn.commit()


def save_pdf(content: bytes, filename: str):
    if len(content) > MAX_FILE_SIZE:
        raise ValueError("PDF exceeds the 25 MB upload limit.")

    if not content.startswith(b"%PDF-"):
        raise ValueError("The uploaded file is not a valid PDF.")

    book_id = str(uuid.uuid4())

    try:
        document = pymupdf.open(stream=content, filetype="pdf")

        if document.needs_pass:
            document.close()
            raise ValueError("Password-protected PDFs are not supported yet.")

        if document.page_count == 0:
            document.close()
            raise ValueError("The PDF contains no pages.")

        if document.page_count > MAX_PAGES:
            document.close()
            raise ValueError(f"PDF exceeds the {MAX_PAGES}-page limit.")

        metadata = document.metadata or {}
        title = (metadata.get("title") or "").strip()
        author = (metadata.get("author") or "").strip()

        if not title:
            title = Path(filename).stem

        extracted_pages = []
        for index in range(document.page_count):
            page = document.load_page(index)
            extracted_pages.append((index + 1, page.get_text("text").strip()))

        page_count = document.page_count
        document.close()

    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not read this PDF: {exc}") from exc

    stored_filename = f"{book_id}.pdf"
    destination = BOOKS_DIR / stored_filename
    destination.write_bytes(content)

    created_at = datetime.now(timezone.utc).isoformat()

    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                """INSERT INTO books
                (id, title, author, filename, stored_filename, page_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    book_id, title, author, filename,
                    stored_filename, page_count, created_at
                )
            )

            conn.executemany(
                "INSERT INTO pages (book_id, page_number, content) VALUES (?, ?, ?)",
                [(book_id, number, text) for number, text in extracted_pages]
            )
            conn.commit()
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    return {
        "id": book_id,
        "title": title,
        "author": author,
        "filename": filename,
        "page_count": page_count,
        "created_at": created_at,
        "extracted_text_pages": sum(1 for _, text in extracted_pages if text)
    }


def list_books():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT id, title, author, filename, page_count, created_at
            FROM books ORDER BY created_at DESC
        """).fetchall()
        return [dict(row) for row in rows]


def get_book(book_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("""
            SELECT id, title, author, filename, page_count, created_at
            FROM books WHERE id = ?
        """, (book_id,)).fetchone()
        return dict(row) if row else None


def get_page(book_id: str, page_number: int):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("""
            SELECT book_id, page_number, content
            FROM pages WHERE book_id = ? AND page_number = ?
        """, (book_id, page_number)).fetchone()
        return dict(row) if row else None
