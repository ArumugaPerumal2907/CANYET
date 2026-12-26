import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from app.services.library import DB_PATH, get_book


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def require_book_page(book_id: str, page_number: int):
    book = get_book(book_id)

    if not book:
        raise ValueError("Book not found.")

    if page_number < 1 or page_number > book["page_count"]:
        raise ValueError("Page number is outside this book's page range.")

    return book


def initialize_reader_state():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    with closing(connect()) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reading_progress (
                book_id TEXT PRIMARY KEY,
                page_number INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS reader_bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                selected_text TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS reader_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        conn.commit()


def get_reader_state(book_id: str):
    if not get_book(book_id):
        raise ValueError("Book not found.")

    with closing(connect()) as conn:
        progress = conn.execute(
            """SELECT page_number, updated_at
               FROM reading_progress WHERE book_id = ?""",
            (book_id,)
        ).fetchone()

        bookmarks = conn.execute("""
            SELECT id, book_id, page_number, selected_text, created_at
            FROM reader_bookmarks
            WHERE book_id = ?
            ORDER BY created_at DESC
        """, (book_id,)).fetchall()

        notes = conn.execute("""
            SELECT id, book_id, page_number, content, created_at, updated_at
            FROM reader_notes
            WHERE book_id = ?
            ORDER BY updated_at DESC
        """, (book_id,)).fetchall()

    return {
        "book_id": book_id,
        "progress": dict(progress) if progress else {
            "page_number": 1,
            "updated_at": None
        },
        "bookmarks": [dict(row) for row in bookmarks],
        "notes": [dict(row) for row in notes]
    }


def save_reading_progress(book_id: str, page_number: int):
    require_book_page(book_id, page_number)
    timestamp = now_utc()

    with closing(connect()) as conn:
        conn.execute("""
            INSERT INTO reading_progress (book_id, page_number, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(book_id) DO UPDATE SET
                page_number = excluded.page_number,
                updated_at = excluded.updated_at
        """, (book_id, page_number, timestamp))
        conn.commit()

    return {
        "book_id": book_id,
        "page_number": page_number,
        "updated_at": timestamp
    }


def create_bookmark(book_id: str, page_number: int, selected_text: str = ""):
    require_book_page(book_id, page_number)
    timestamp = now_utc()

    with closing(connect()) as conn:
        cursor = conn.execute("""
            INSERT INTO reader_bookmarks
                (book_id, page_number, selected_text, created_at)
            VALUES (?, ?, ?, ?)
        """, (book_id, page_number, selected_text, timestamp))

        bookmark_id = cursor.lastrowid
        conn.commit()

        row = conn.execute(
            "SELECT * FROM reader_bookmarks WHERE id = ?",
            (bookmark_id,)
        ).fetchone()

    return dict(row)


def delete_bookmark(bookmark_id: int):
    with closing(connect()) as conn:
        cursor = conn.execute(
            "DELETE FROM reader_bookmarks WHERE id = ?",
            (bookmark_id,)
        )
        conn.commit()

    return cursor.rowcount > 0


def create_note(book_id: str, page_number: int, content: str):
    require_book_page(book_id, page_number)
    timestamp = now_utc()

    with closing(connect()) as conn:
        cursor = conn.execute("""
            INSERT INTO reader_notes
                (book_id, page_number, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (book_id, page_number, content, timestamp, timestamp))

        note_id = cursor.lastrowid
        conn.commit()

        row = conn.execute(
            "SELECT * FROM reader_notes WHERE id = ?",
            (note_id,)
        ).fetchone()

    return dict(row)


def delete_note(note_id: int):
    with closing(connect()) as conn:
        cursor = conn.execute(
            "DELETE FROM reader_notes WHERE id = ?",
            (note_id,)
        )
        conn.commit()

    return cursor.rowcount > 0
