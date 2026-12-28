import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path("data/canyet.db")
JSON_PATH = Path(
    "data/01a2b2c2-f158-7b92-9d44-841fc1b3951c_normalized.json"
)

BOOK_ID = "cce9c3d1-9dae-4ad9-9131-512e65552252"
JOB_ID = "01a2b2c2-f158-7b92-9d44-841fc1b3951c"
START_PAGE = 1

if not JSON_PATH.exists():
    raise FileNotFoundError(JSON_PATH)

payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))

if payload.get("job_id") != JOB_ID or payload.get("status") != "completed":
    raise ValueError("Unexpected OCR job ID or incomplete OCR result.")

documents = payload.get("documents", [])
if len(documents) != 1:
    raise ValueError("Expected exactly one OCR document.")

document = documents[0]
if document.get("language") != "ta-IN":
    raise ValueError("Unexpected OCR language.")

pages = document.get("pages", [])
if len(pages) != 5:
    raise ValueError(f"Expected 5 OCR pages, received {len(pages)}.")

prepared = []

for page in pages:
    original_page_number = START_PAGE + int(page["page_num"]) - 1

    if page.get("status") != "completed":
        raise ValueError(f"OCR page {page['page_num']} is not completed.")

    blocks = sorted(
        page.get("blocks", []),
        key=lambda block: block.get("reading_order", 0)
    )

    content = "\n\n".join(
        block["text"].strip()
        for block in blocks
        if block.get("text", "").strip()
    )

    if not content:
        raise ValueError(f"No text found on original page {original_page_number}.")

    prepared.append({
        "page_number": original_page_number,
        "content": content,
        "blocks_json": json.dumps(blocks, ensure_ascii=False),
    })

conn = sqlite3.connect(DB_PATH)

try:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("BEGIN IMMEDIATE")

    book = conn.execute(
        "SELECT page_count FROM books WHERE id = ?",
        (BOOK_ID,)
    ).fetchone()

    if not book:
        raise ValueError("Book does not exist in the database.")

    if book[0] < max(p["page_number"] for p in prepared):
        raise ValueError("OCR page range exceeds the book page count.")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS ocr_page_results (
            book_id TEXT NOT NULL,
            page_number INTEGER NOT NULL,
            provider_job_id TEXT NOT NULL,
            language TEXT NOT NULL,
            extraction_method TEXT NOT NULL,
            status TEXT NOT NULL,
            content TEXT NOT NULL,
            blocks_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (book_id, page_number),
            FOREIGN KEY (book_id) REFERENCES books(id)
        )
    """)

    # Validate all target pages before writing anything.
    for item in prepared:
        page_row = conn.execute("""
            SELECT content FROM pages
            WHERE book_id = ? AND page_number = ?
        """, (BOOK_ID, item["page_number"])).fetchone()

        if not page_row:
            raise ValueError(
                f"Missing pages row: {item['page_number']}"
            )

        existing = conn.execute("""
            SELECT provider_job_id, content
            FROM ocr_page_results
            WHERE book_id = ? AND page_number = ?
        """, (BOOK_ID, item["page_number"])).fetchone()

        if existing:
            if existing[0] != JOB_ID or existing[1] != item["content"]:
                raise ValueError(
                    f"Conflicting OCR result on page {item['page_number']}. "
                    "No changes were committed."
                )

        current_content = (page_row[0] or "").strip()
        if current_content and current_content != item["content"]:
            raise ValueError(
                f"Existing page content differs on page {item['page_number']}. "
                "No changes were committed."
            )

    now = datetime.now(timezone.utc).isoformat()

    for item in prepared:
        conn.execute("""
            INSERT OR IGNORE INTO ocr_page_results (
                book_id, page_number, provider_job_id,
                language, extraction_method, status,
                content, blocks_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            BOOK_ID,
            item["page_number"],
            JOB_ID,
            "ta-IN",
            "sarvam_doc_ai",
            "completed",
            item["content"],
            item["blocks_json"],
            now
        ))

        # Fill the existing reader content only when it is empty.
        conn.execute("""
            UPDATE pages
            SET content = ?
            WHERE book_id = ? AND page_number = ?
              AND (content IS NULL OR TRIM(content) = '')
        """, (
            item["content"],
            BOOK_ID,
            item["page_number"]
        ))

    job = conn.execute("""
        SELECT id, start_page, end_page, status
        FROM ocr_jobs
        WHERE provider_job_id = ?
    """, (JOB_ID,)).fetchone()

    if job:
        if job[1] != 1 or job[2] != 5:
            raise ValueError("Existing OCR job has a conflicting page range.")
        conn.execute("""
            UPDATE ocr_jobs SET status = 'completed'
            WHERE provider_job_id = ?
        """, (JOB_ID,))
    else:
        conn.execute("""
            INSERT INTO ocr_jobs (
                book_id, provider_job_id,
                start_page, end_page, status
            )
            VALUES (?, ?, 1, 5, 'completed')
        """, (BOOK_ID, JOB_ID))

    conn.commit()

    print("\nOCR IMPORT SUCCESSFUL")
    print("Book ID:", BOOK_ID)
    print("Provider job:", JOB_ID)
    print("Original PDF pages:", len(prepared))
    print("Text blocks:", sum(
        len(json.loads(p["blocks_json"])) for p in prepared
    ))
    print("Extraction method: sarvam_doc_ai")
    print("New paid OCR requests: 0")

except Exception:
    conn.rollback()
    raise

finally:
    conn.close()
