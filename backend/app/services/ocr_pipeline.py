import io
import json
import os
import sqlite3
import time
from pathlib import Path
from datetime import datetime, timezone

import pymupdf
from dotenv import load_dotenv
from sarvamai import SarvamAI

from app.services.library import DB_PATH, BOOKS_DIR, get_book

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=True)

BATCH_SIZE = 20
PRICE_PER_PAGE_INR = 0.50


def initialize_ocr_tables():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ocr_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                provider_job_id TEXT,
                start_page INTEGER NOT NULL,
                end_page INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


def preview_ocr(book_id: str):
    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found.")

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT
                p.page_number,
                p.content,
                o.status AS ocr_status,
                o.provider_job_id,
                o.extraction_method
            FROM pages p
            LEFT JOIN ocr_page_results o
                ON o.book_id = p.book_id
                AND o.page_number = p.page_number
            WHERE p.book_id = ?
            ORDER BY p.page_number
        """, (book_id,)).fetchall()

    native_text_pages = []
    completed_ocr_pages = []
    pending = []

    for row in rows:
        page_number = row["page_number"]

        if row["ocr_status"] == "completed":
            completed_ocr_pages.append(page_number)
        elif (row["content"] or "").strip():
            native_text_pages.append(page_number)
        else:
            pending.append(page_number)

    batches = []
    for offset in range(0, len(pending), BATCH_SIZE):
        batch_pages = pending[offset:offset + BATCH_SIZE]
        batches.append({
            "start_page": batch_pages[0],
            "end_page": batch_pages[-1],
            "page_count": len(batch_pages)
        })

    return {
        "book": book,
        "total_pages": book["page_count"],
        "native_text_pages": native_text_pages,
        "ocr_completed_pages": completed_ocr_pages,
        "ocr_tested_but_not_stored": [],
        "pending_ocr_pages": pending,
        "pending_page_count": len(pending),
        "batch_size": BATCH_SIZE,
        "batches": batches,
        "estimated_pending_cost_inr": round(
            len(pending) * PRICE_PER_PAGE_INR, 2
        ),
        "paid_request_submitted": False
    }


def submit_ocr_batch(book_id: str, start_page: int, end_page: int):
    if os.getenv("CANYET_ENABLE_PAID_OCR", "false").lower() != "true":
        raise PermissionError(
            "Paid OCR is disabled. Set CANYET_ENABLE_PAID_OCR=true "
            "only when you explicitly decide to submit a paid job."
        )

    if end_page < start_page or end_page - start_page + 1 > BATCH_SIZE:
        raise ValueError("Select a valid batch of no more than 20 pages.")

    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found.")

    pdf_path = BOOKS_DIR / f"{book_id}.pdf"
    if not pdf_path.exists():
        raise FileNotFoundError("Original PDF is missing.")

    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    source = pymupdf.open(pdf_path)
    if end_page > source.page_count:
        source.close()
        raise ValueError("Requested page range exceeds the PDF.")

    chunk = pymupdf.open()
    chunk.insert_pdf(
        source,
        from_page=start_page - 1,
        to_page=end_page - 1
    )
    payload = chunk.tobytes()
    chunk.close()
    source.close()

    client = SarvamAI(api_subscription_key=api_key)

    job = client.doc_ai.parse(
        file=[(
            pdf_path.name,
            io.BytesIO(payload),
            "application/pdf"
        )],
        language="ta-IN",
        output_format="md"
    )

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            INSERT INTO ocr_jobs
            (book_id, provider_job_id, start_page, end_page, status)
            VALUES (?, ?, ?, ?, ?)
        """, (
            book_id, job.job_id, start_page, end_page, job.status
        ))
        conn.commit()

    return {
        "job_id": job.job_id,
        "status": job.status,
        "start_page": start_page,
        "end_page": end_page
    }


def get_ocr_job(job_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("""
            SELECT * FROM ocr_jobs WHERE provider_job_id = ?
        """, (job_id,)).fetchone()

    if not row:
        raise ValueError("OCR job not found.")

    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    client = SarvamAI(api_subscription_key=api_key)
    status = client.doc_ai.get_status(job_id=job_id)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE ocr_jobs SET status = ? WHERE provider_job_id = ?",
            (status.status, job_id)
        )
        conn.commit()

    return {
        "job_id": job_id,
        "status": status.status,
        "start_page": row["start_page"],
        "end_page": row["end_page"]
    }


def import_ocr_results(job_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        job = conn.execute("""
            SELECT *
            FROM ocr_jobs
            WHERE provider_job_id = ?
        """, (job_id,)).fetchone()

    if not job:
        raise ValueError("OCR job not found in CANYET.")

    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    client = SarvamAI(api_subscription_key=api_key)

    status = client.doc_ai.get_status(job_id=job_id)

    if status.status != "completed":
        return {
            "job_id": job_id,
            "status": status.status,
            "imported": False,
            "message": "OCR job is not completed yet."
        }

    result = client.doc_ai.get_results(job_id=job_id)

    prepared = []

    for document in result.documents:
        for page in document.pages:
            if page.status != "completed":
                continue

            original_page_number = (
                job["start_page"] + int(page.page_num) - 1
            )

            if original_page_number > job["end_page"]:
                raise ValueError(
                    "Provider page number exceeds the recorded OCR batch."
                )

            blocks = sorted(
                [
                    {
                        "block_id": block.block_id,
                        "text": block.text,
                        "layout_tag": block.layout_tag,
                        "reading_order": block.reading_order
                    }
                    for block in page.blocks
                ],
                key=lambda block: block.get("reading_order") or 0
            )

            content = "\n\n".join(
                block["text"].strip()
                for block in blocks
                if block.get("text", "").strip()
            )

            if not content:
                continue

            prepared.append({
                "page_number": original_page_number,
                "content": content,
                "blocks_json": json.dumps(
                    blocks, ensure_ascii=False
                ),
                "language": document.language
            })

    if not prepared:
        raise ValueError("No completed OCR pages were returned.")

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")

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

        now = datetime.now(timezone.utc).isoformat()

        imported_pages = []
        total_blocks = 0

        for item in prepared:
            page_number = item["page_number"]

            page_row = conn.execute("""
                SELECT content FROM pages
                WHERE book_id = ? AND page_number = ?
            """, (job["book_id"], page_number)).fetchone()

            if not page_row:
                raise ValueError(
                    f"Original PDF page {page_number} was not found."
                )

            existing = conn.execute("""
                SELECT provider_job_id, content
                FROM ocr_page_results
                WHERE book_id = ? AND page_number = ?
            """, (job["book_id"], page_number)).fetchone()

            if existing:
                if (
                    existing["provider_job_id"] != job_id
                    or existing["content"] != item["content"]
                ):
                    raise ValueError(
                        f"Conflicting OCR data on page {page_number}."
                    )

            current_content = (page_row["content"] or "").strip()

            if current_content and current_content != item["content"]:
                raise ValueError(
                    f"Existing page content conflicts on page {page_number}."
                )

            conn.execute("""
                INSERT OR IGNORE INTO ocr_page_results (
                    book_id, page_number, provider_job_id,
                    language, extraction_method, status,
                    content, blocks_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                job["book_id"],
                page_number,
                job_id,
                item["language"],
                "sarvam_doc_ai",
                "completed",
                item["content"],
                item["blocks_json"],
                now
            ))

            conn.execute("""
                UPDATE pages
                SET content = ?
                WHERE book_id = ? AND page_number = ?
                  AND (content IS NULL OR TRIM(content) = '')
            """, (
                item["content"],
                job["book_id"],
                page_number
            ))

            imported_pages.append(page_number)
            total_blocks += len(json.loads(item["blocks_json"]))

        conn.execute("""
            UPDATE ocr_jobs
            SET status = 'completed'
            WHERE provider_job_id = ?
        """, (job_id,))

        conn.commit()

    return {
        "job_id": job_id,
        "status": "completed",
        "imported": True,
        "imported_pages": imported_pages,
        "page_count": len(imported_pages),
        "text_blocks": total_blocks,
        "paid_request_submitted": False
    }



initialize_ocr_tables()


