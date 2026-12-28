from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.cross_book_graph import get_cross_book_index, rebuild_cross_book_index

from app.services.knowledge_graph import (
    SemanticEngineUnavailable,
    build_book_graph,
    confirm_relationship,
    delete_relationship,
    get_graph,
    get_semantic_engine_status,
    initialize_graph_tables,
)

router = APIRouter(prefix="/api/knowledge-graph", tags=["Knowledge Graph"])
initialize_graph_tables()


class GraphBuildRequest(BaseModel):
    max_sources: int = Field(default=200, ge=1, le=500)
    include_notes: bool = True
    include_bookmarks: bool = True
    extraction_mode: Literal["auto", "local_llm", "pattern", "sarvam_llm"] = "auto"
    allow_hosted_processing: bool = False
    allow_local_fallback: bool = True


@router.get("")
def graph_all():
    return {"success": True, **get_graph()}


# This static route must be registered before /{book_id}.
@router.get("/semantic-status")
def semantic_status():
    return get_semantic_engine_status()


# Cross-book routes are static and must be registered before /{book_id}.
@router.get("/cross-book")
def cross_book_index():
    return get_cross_book_index()


@router.post("/cross-book/rebuild")
def rebuild_cross_book_index_route():
    try:
        return rebuild_cross_book_index()
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Cross-book index build failed: {type(error).__name__}: {error}",
        )


# This static route must be registered before /{book_id}.
@router.get("/{book_id}")
def graph_for_book(book_id: str):
    return {"success": True, **get_graph(book_id)}


@router.post("/{book_id}/build")
def build_graph(book_id: str, request: GraphBuildRequest):
    try:
        return build_book_graph(
            book_id=book_id,
            max_sources=request.max_sources,
            include_notes=request.include_notes,
            include_bookmarks=request.include_bookmarks,
            extraction_mode=request.extraction_mode,
            allow_hosted_processing=request.allow_hosted_processing,
            allow_local_fallback=request.allow_local_fallback,
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except SemanticEngineUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error))
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Knowledge graph build failed: {type(error).__name__}: {error}",
        )


@router.post("/relationships/{edge_id}/confirm")
def confirm_graph_relationship(edge_id: str):
    if not confirm_relationship(edge_id):
        raise HTTPException(status_code=404, detail="Active relationship not found.")
    return {"success": True, "edge_id": edge_id, "verification_status": "user_confirmed"}


@router.delete("/relationships/{edge_id}")
def remove_graph_relationship(edge_id: str):
    if not delete_relationship(edge_id):
        raise HTTPException(status_code=404, detail="Active relationship not found.")
    return {"success": True, "edge_id": edge_id, "active": False}
