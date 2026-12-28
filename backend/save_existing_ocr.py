import json
import os
from pathlib import Path
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv(".env", override=True)

api_key = os.getenv("SARVAM_API_KEY")
if not api_key:
    raise RuntimeError("SARVAM_API_KEY is missing.")

job_id = "01a2b2c2-f158-7b92-9d44-841fc1b3951c"

client = SarvamAI(api_subscription_key=api_key)

status = client.doc_ai.get_status(job_id=job_id)
if status.status != "completed":
    raise RuntimeError(f"OCR job is not completed: {status.status}")

result = client.doc_ai.get_results(job_id=job_id)

documents = []

for document in result.documents:
    pages = []

    for page in document.pages:
        pages.append({
            "page_num": page.page_num,
            "status": page.status,
            "blocks": [
                {
                    "block_id": block.block_id,
                    "text": block.text,
                    "layout_tag": block.layout_tag,
                    "reading_order": block.reading_order
                }
                for block in page.blocks
            ]
        })

    documents.append({
        "filename": document.filename,
        "language": document.language,
        "page_count": document.page_count,
        "pages": pages
    })

output = {
    "job_id": job_id,
    "status": status.status,
    "language": "ta-IN",
    "documents": documents
}

output_dir = Path("data")
output_dir.mkdir(exist_ok=True)

output_file = output_dir / f"{job_id}_normalized.json"
output_file.write_text(
    json.dumps(output, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print("OCR result saved:", output_file.resolve())
print("Documents:", len(documents))
print("Pages:", sum(len(d["pages"]) for d in documents))
print("Text blocks:", sum(
    len(p["blocks"])
    for d in documents
    for p in d["pages"]
))
