from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.ocr_pipeline import (
    preview_ocr,
    submit_ocr_batch,
    get_ocr_job,
    import_ocr_results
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


@router.post("/ocr/jobs/{job_id}/import-results")
def ocr_import_results(job_id: str):
    try:
        return {
            "success": True,
            "import": import_ocr_results(job_id)
        }
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))
