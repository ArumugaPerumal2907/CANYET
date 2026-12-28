import os
import time
import io
from pathlib import Path

import pymupdf
from dotenv import load_dotenv
from sarvamai import SarvamAI

ROOT = Path(__file__).resolve().parent
PDF_PATH = ROOT / "storage" / "books" / "cce9c3d1-9dae-4ad9-9131-512e65552252.pdf"

load_dotenv(ROOT / ".env", override=True)

api_key = os.getenv("SARVAM_API_KEY")
if not api_key:
    raise RuntimeError("SARVAM_API_KEY not found in backend/.env")

if not PDF_PATH.exists():
    raise FileNotFoundError(f"Uploaded PDF not found: {PDF_PATH}")

client = SarvamAI(api_subscription_key=api_key)

source = pymupdf.open(PDF_PATH)

# Test only the first five pages to limit initial cost.
chunk = pymupdf.open()
chunk.insert_pdf(source, from_page=0, to_page=min(4, source.page_count - 1))
pdf_bytes = chunk.tobytes()

print(f"Submitting {chunk.page_count} pages for Tamil OCR...")

job = client.doc_ai.parse(
    file=[(
        PDF_PATH.name,
        io.BytesIO(pdf_bytes),
        "application/pdf"
    )],
    language="ta-IN",
    output_format="md"
)

print("Job ID:", job.job_id)
print("Initial status:", job.status)

terminal = {
    "completed",
    "partially_completed",
    "failed",
    "rejected"
}

status = None

for attempt in range(120):
    status = client.doc_ai.get_status(job_id=job.job_id)

    state = status.status
    usage = getattr(status, "usage", None)

    if usage:
        print(
            f"Status: {state} | "
            f"Processed: {getattr(usage, 'pages_processed', '?')}"
        )
    else:
        print("Status:", state)

    if state in terminal:
        break

    time.sleep(5)

if not status or status.status not in {"completed", "partially_completed"}:
    raise RuntimeError(
        f"OCR did not complete. Final status: "
        f"{getattr(status, 'status', 'timeout')}"
    )

result = client.doc_ai.get_results(job_id=job.job_id)

print("\n========== TAMIL OCR RESULTS ==========")

total_chars = 0

for document in result.documents:
    for page in document.pages:
        blocks = sorted(
            page.blocks,
            key=lambda block: getattr(block, "reading_order", 0) or 0
        )

        text = "\n".join(
            block.text for block in blocks
            if getattr(block, "text", None)
        )

        total_chars += len(text)

        print(f"\n--- PDF PAGE {page.page_num} ---")
        print(text[:1800] if text else "[No text recognized]")

print("\n========== SUMMARY ==========")
print("Pages tested:", chunk.page_count)
print("Extracted characters:", total_chars)
print("Final job status:", status.status)

source.close()
chunk.close()
