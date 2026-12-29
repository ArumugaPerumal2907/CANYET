import httpx

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.library import get_page
from app.services.reading_memory import (
    get_interaction,
    list_interactions,
    initialize_reading_memory_tables,
    mark_graph_pending_error,
    persist_answer_graph,
)
from app.services.daily_reflection import (
    generate_daily_reflection,
    get_daily_reflection,
    initialize_daily_reflection_tables,
)

router = APIRouter(prefix="/api/reading-memory", tags=["Personal Reading Memory"])
initialize_reading_memory_tables()
initialize_daily_reflection_tables()


class DailyReflectionRequest(BaseModel):
    session_date: str = Field(min_length=10, max_length=10)


@router.get("/{book_id}")
def reading_memory_for_book(
    book_id: str,
    session_date: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=250),
):
    try:
        return list_interactions(book_id, session_date=session_date, limit=limit)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/{book_id}/reflection")
def daily_reflection_for_book(
    book_id: str,
    session_date: str = Query(..., min_length=10, max_length=10),
):
    try:
        return get_daily_reflection(book_id, session_date)
    except ValueError as error:
        message = str(error)
        status = 404 if "Book not found" in message else 400
        raise HTTPException(status_code=status, detail=message)


@router.post("/{book_id}/reflection")
async def create_daily_reflection(book_id: str, request: DailyReflectionRequest):
    try:
        return await generate_daily_reflection(book_id, request.session_date)
    except ValueError as error:
        message = str(error)
        status = 404 if "Book not found" in message else 400
        raise HTTPException(status_code=status, detail=message)
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=error.response.status_code, detail=error.response.text[:1000])
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Sarvam daily reflection request timed out. No reflection was saved.")
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail=f"Could not reach Sarvam for the daily reflection: {type(error).__name__}.")
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Daily reflection generation failed: {type(error).__name__}: {error}")


@router.post("/interactions/{interaction_id}/retry-graph")
def retry_reading_interaction_graph(interaction_id: str, force: bool = Query(default=False)):
    interaction = get_interaction(interaction_id)
    if not interaction:
        raise HTTPException(status_code=404, detail="Reading interaction not found.")
    if not interaction.get("answer"):
        raise HTTPException(status_code=409, detail="This interaction has no completed answer to project.")
    if interaction.get("status") == "graph_saved" and not force:
        return {"success": True, "already_saved": True, "interaction_id": interaction_id}

    page_texts: dict[int, str] = {}
    for page_number in interaction.get("context_pages", []):
        try:
            number = int(page_number)
        except (TypeError, ValueError):
            continue
        page = get_page(interaction["book_id"], number)
        if page and str(page.get("content") or "").strip():
            page_texts[number] = str(page["content"])

    try:
        result = persist_answer_graph(interaction_id, page_texts)
        return {"success": True, "already_saved": False, **result}
    except Exception as error:
        mark_graph_pending_error(interaction_id, str(error))
        raise HTTPException(status_code=503, detail=f"Graph projection is still pending: {error}")
