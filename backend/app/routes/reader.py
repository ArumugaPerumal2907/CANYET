from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.reader_state import (
    initialize_reader_state,
    get_reader_state,
    save_reading_progress,
    create_bookmark,
    delete_bookmark,
    create_note,
    delete_note,
)

router = APIRouter(prefix="/api/reader", tags=["Reading Workspace"])

initialize_reader_state()


class ProgressRequest(BaseModel):
    page_number: int = Field(ge=1)


class BookmarkRequest(BaseModel):
    page_number: int = Field(ge=1)
    selected_text: str = Field(default="", max_length=12000)


class NoteRequest(BaseModel):
    page_number: int = Field(ge=1)
    content: str = Field(min_length=1, max_length=5000)


@router.get("/{book_id}/state")
def reader_state(book_id: str):
    try:
        return {
            "success": True,
            "state": get_reader_state(book_id)
        }
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.put("/{book_id}/progress")
def update_progress(book_id: str, request: ProgressRequest):
    try:
        return {
            "success": True,
            "progress": save_reading_progress(book_id, request.page_number)
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/{book_id}/bookmarks")
def add_bookmark(book_id: str, request: BookmarkRequest):
    try:
        return {
            "success": True,
            "bookmark": create_bookmark(
                book_id,
                request.page_number,
                request.selected_text
            )
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.delete("/bookmarks/{bookmark_id}")
def remove_bookmark(bookmark_id: int):
    if not delete_bookmark(bookmark_id):
        raise HTTPException(status_code=404, detail="Bookmark not found.")

    return {"success": True, "deleted": bookmark_id}


@router.post("/{book_id}/notes")
def add_note(book_id: str, request: NoteRequest):
    try:
        return {
            "success": True,
            "note": create_note(
                book_id,
                request.page_number,
                request.content
            )
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.delete("/notes/{note_id}")
def remove_note(note_id: int):
    if not delete_note(note_id):
        raise HTTPException(status_code=404, detail="Note not found.")

    return {"success": True, "deleted": note_id}
