from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.cross_book_graph import get_cross_book_index, rebuild_cross_book_index
from app.services.cross_book_semantic import discover_cross_book_semantic_links, SemanticDiscoveryError
from app.services.knowledge_graph import (
    confirm_relationship,
    delete_relationship,
    get_graph,
    initialize_graph_tables,
)
from app.services.sarvam_graph import (
    DEFAULT_MAX_SOURCES,
    MAX_ALLOWED_SOURCES,
    SarvamGraphError,
    build_sarvam_book_graph,
    get_sarvam_graph_status,
)

router = APIRouter(prefix="/api/knowledge-graph", tags=["Knowledge Graph"])
initialize_graph_tables()


class GraphBuildRequest(BaseModel):
    # One Sarvam request per eligible source passage, up to this explicit cap.
    max_sources: int = Field(default=DEFAULT_MAX_SOURCES, ge=1, le=MAX_ALLOWED_SOURCES)
    include_notes: bool = True
    include_bookmarks: bool = True
    # Browser confirmation is mirrored by a server-side paid-operation guard.
    confirm_sarvam_processing: bool = False


@router.get("")
def graph_all():
    return {"success": True, **get_graph()}


# Keep this endpoint path for frontend compatibility; it now reports Sarvam only.
@router.get("/semantic-status")
def semantic_status():
    return get_sarvam_graph_status()


# Static cross-book routes must be registered before /{book_id}.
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


class CrossBookSemanticRequest(BaseModel):
    max_concepts: int = Field(default=48, ge=4, le=60)


@router.post("/cross-book/semantic-discover")
async def semantic_cross_book_discovery(request: CrossBookSemanticRequest):
    try:
        return await discover_cross_book_semantic_links(request.max_concepts)
    except SemanticDiscoveryError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Cross-book semantic discovery failed: {type(error).__name__}: {error}")

@router.get("/{book_id}")
def graph_for_book(book_id: str):
    return {"success": True, **get_graph(book_id)}


@router.post("/{book_id}/build")
def build_graph(book_id: str, request: GraphBuildRequest):
    if not request.confirm_sarvam_processing:
        raise HTTPException(
            status_code=400,
            detail="Explicit Sarvam processing confirmation is required.",
        )
    try:
        return build_sarvam_book_graph(
            book_id=book_id,
            max_sources=request.max_sources,
            include_notes=request.include_notes,
            include_bookmarks=request.include_bookmarks,
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except SarvamGraphError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error))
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
