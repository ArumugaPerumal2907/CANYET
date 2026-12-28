from pathlib import Path

app = Path("backend/app")

service = r'''
import io
import os
import sqlite3
import time
from pathlib import Path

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
            SELECT page_number, content
            FROM pages
            WHERE book_id = ?
            ORDER BY page_number
        """, (book_id,)).fetchall()

    scanned_candidates = [
        row["page_number"]
        for row in rows
        if not (row["content"] or "").strip()
    ]

    text_pages = [
        row["page_number"]
        for row in rows
        if (row["content"] or "").strip()
    ]

    # Pages 1–5 have already been submitted and tested in the
    # previous OCR test. Their result is not yet stored locally.
    previously_tested = [
        page for page in scanned_candidates if page <= 5
    ]

    pending = [
        page for page in scanned_candidates if page > 5
    ]

    batches = []
    for offset in range(0, len(pending), BATCH_SIZE):
        pages = pending[offset:offset + BATCH_SIZE]
        batches.append({
            "start_page": pages[0],
            "end_page": pages[-1],
            "page_count": len(pages)
        })

    return {
        "book": book,
        "total_pages": book["page_count"],
        "text_extracted_pages": text_pages,
        "ocr_tested_but_not_stored": previously_tested,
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


initialize_ocr_tables()
'''

routes = r'''
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.ocr_pipeline import (
    preview_ocr,
    submit_ocr_batch,
    get_ocr_job
)

router = APIRouter(prefix="/api/books", tags=["OCR Processing"])


class OCRSubmission(BaseModel):
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    confirm_paid: bool = False


@router.get("/{book_id}/ocr/preview")
def ocr_preview(book_id: str):
    try:
        return {
            "success": True,
            "preview": preview_ocr(book_id)
        }
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.post("/{book_id}/ocr/submit")
def ocr_submit(book_id: str, request: OCRSubmission):
    if not request.confirm_paid:
        raise HTTPException(
            status_code=400,
            detail="Explicit paid OCR confirmation is required."
        )

    try:
        result = submit_ocr_batch(
            book_id,
            request.start_page,
            request.end_page
        )
        return {"success": True, "job": result}
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@router.get("/ocr/jobs/{job_id}")
def ocr_job_status(job_id: str):
    try:
        return {
            "success": True,
            "job": get_ocr_job(job_id)
        }
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))
'''

(app / "services" / "ocr_pipeline.py").write_text(service.strip() + "\n", encoding="utf-8")
(app / "routes" / "ocr.py").write_text(routes.strip() + "\n", encoding="utf-8")

main_path = app / "main.py"
main = main_path.read_text(encoding="utf-8-sig")

if "from app.routes.ocr import router as ocr_router" not in main:
    main = main.replace(
        "from app.routes.books import router as books_router",
        "from app.routes.books import router as books_router\nfrom app.routes.ocr import router as ocr_router"
    )

if "app.include_router(ocr_router)" not in main:
    main = main.replace(
        "app.include_router(books_router)",
        "app.include_router(books_router)\napp.include_router(ocr_router)"
    )

main_path.write_text(main, encoding="utf-8")

print("CANYET OCR pipeline and routes created.")
print("Paid OCR remains disabled unless explicitly enabled.")
