from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse

from app.services.library import (
    initialize_library,
    save_pdf,
    list_books,
    get_book,
    get_page,
    MAX_FILE_SIZE,
    BOOKS_DIR,
)

router = APIRouter(prefix="/api/books", tags=["Digital Library"])

initialize_library()


@router.post("/upload")
async def upload_book(file: UploadFile = File(...)):
    filename = file.filename or "uploaded-book.pdf"

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    content = await file.read(MAX_FILE_SIZE + 1)
    await file.close()

    try:
        result = save_pdf(content, filename)
        return {"success": True, "book": result}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Book storage failed: {error}")


@router.get("")
def books_list():
    return {"success": True, "books": list_books()}


@router.get("/{book_id}/file")
def book_pdf(book_id: str):
    book = get_book(book_id)

    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    # save_pdf stores every PDF as <book_id>.pdf.
    pdf_path = BOOKS_DIR / f"{book_id}.pdf"

    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="PDF file is missing from storage.")

    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline"},
    )


@router.get("/{book_id}")
def book_detail(book_id: str):
    book = get_book(book_id)

    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    return {"success": True, "book": book}


@router.get("/{book_id}/pages/{page_number}")
def book_page(book_id: str, page_number: int):
    if page_number < 1:
        raise HTTPException(status_code=400, detail="Page numbers start at 1.")

    book = get_book(book_id)

    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")

    if page_number > book["page_count"]:
        raise HTTPException(
            status_code=404,
            detail="Page number exceeds this book's page count.",
        )

    page = get_page(book_id, page_number)

    if not page:
        raise HTTPException(status_code=404, detail="Page content not found.")

    return {"success": True, "page": page}
