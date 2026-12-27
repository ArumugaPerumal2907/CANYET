from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.knowledge_board import (
    create_card, create_link, delete_card, delete_link, get_board,
    initialize_board_tables, save_position, update_card,
)

router = APIRouter(prefix="/api/knowledge-board", tags=["Knowledge Blackboard"])
initialize_board_tables()


class CardCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=6000)
    card_type: Literal["note", "question", "insight", "hypothesis", "concept", "project", "decision"] = "note"
    book_id: str | None = None
    source_node_id: str | None = None
    page_number: int | None = Field(default=None, ge=1)
    color: Literal["sage", "cream", "yellow", "blue", "lavender", "rose"] = "yellow"
    x: float = Field(default=40, ge=0, le=10000)
    y: float = Field(default=40, ge=0, le=10000)


class CardUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    content: str | None = Field(default=None, max_length=6000)
    card_type: Literal["note", "question", "insight", "hypothesis", "concept", "project", "decision"] | None = None
    color: Literal["sage", "cream", "yellow", "blue", "lavender", "rose"] | None = None


class LinkCreate(BaseModel):
    source_ref: str = Field(min_length=3, max_length=180)
    target_ref: str = Field(min_length=3, max_length=180)
    relationship_type: Literal["BUILDS_ON", "CONTRADICTS", "INSPIRED_BY", "APPLIED_TO", "REVISITS", "SUPPORTS", "CHALLENGES", "RELATED_TO"]
    rationale: str = Field(min_length=5, max_length=1000)


class PositionUpdate(BaseModel):
    node_ref: str = Field(min_length=3, max_length=180)
    x: float = Field(ge=0, le=10000)
    y: float = Field(ge=0, le=10000)


@router.get("")
def read_board(book_id: str | None = None):
    return get_board(book_id)


@router.post("/cards")
def add_card(request: CardCreate):
    try:
        return {"success": True, "card": create_card(**request.model_dump())}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.patch("/cards/{card_id}")
def edit_card(card_id: str, request: CardUpdate):
    try:
        card = update_card(card_id, request.model_dump(exclude_unset=True))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    if not card:
        raise HTTPException(status_code=404, detail="Board card not found.")
    return {"success": True, "card": card}


@router.delete("/cards/{card_id}")
def remove_card(card_id: str):
    if not delete_card(card_id):
        raise HTTPException(status_code=404, detail="Board card not found.")
    return {"success": True, "card_id": card_id, "deleted": True}


@router.post("/connections")
def add_connection(request: LinkCreate):
    try:
        link = create_link(**request.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return {"success": True, "connection": link}


@router.delete("/connections/{link_id}")
def remove_connection(link_id: str):
    if not delete_link(link_id):
        raise HTTPException(status_code=404, detail="Board connection not found.")
    return {"success": True, "link_id": link_id, "deleted": True}


@router.put("/positions")
def update_position(request: PositionUpdate):
    try:
        return save_position(**request.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
