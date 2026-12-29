from __future__ import annotations

import uuid

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from app.services.book_context import retrieve_related_pages
from app.services.library import get_page
from app.services.reading_memory import (
    begin_interaction,
    get_recent_reading_trail,
    mark_graph_pending_error,
    mark_interaction_failed,
    persist_answer_graph,
    save_answer,
)
from app.services.sarvam import ask_reading_mentor

router = APIRouter(prefix="/api/mentor", tags=["AI Mentor"])


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class MentorRequest(BaseModel):
    book_title: str
    chapter_title: str
    passage: str = Field(max_length=12000)
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list)
    book_id: str | None = None
    current_page: int | None = Field(default=None, ge=1)
    interaction_id: str | None = Field(default=None, min_length=8, max_length=80)


def _response_from_saved(interaction: dict, *, sources_used: list[int], graph_saved: bool) -> dict:
    return {
        "success": True,
        "answer": interaction.get("answer", ""),
        "knowledge_capture": interaction.get("knowledge_capture", {}),
        "model": "sarvam-105b",
        "finish_reason": "stored_interaction",
        "usage": {},
        "sources_used": sources_used,
        "interaction_id": interaction["interaction_id"],
        "graph_saved": graph_saved,
        "graph_status": "saved" if graph_saved else interaction.get("status", "graph_pending"),
        "graph_error": interaction.get("error_message"),
        "graph_summary": None,
        "sarvam_api_calls": 0,
    }


@router.post("/chat")
async def mentor_chat(request: MentorRequest):
    interaction_id = request.interaction_id or uuid.uuid4().hex
    sources_used: list[int] = []
    page_texts: dict[int, str] = {}
    passage = request.passage
    reading_trail = ""
    interaction = None
    semantica = None

    try:
        if request.book_id:
            retrieval = retrieve_related_pages(
                book_id=request.book_id,
                question=request.question,
                current_page=request.current_page,
                limit=4,
                max_chars=7600,
            )
            chunks: list[str] = []
            current_text = str(request.passage or "").strip()
            extra_text = str(retrieval.get("passage") or "").strip()
            current_limit = 2800 if extra_text else 12000
            if current_text:
                page_label = f"Page {request.current_page}" if request.current_page else "Selected passage"
                chunks.append(f"[Current reading: {page_label}]\n{current_text[:current_limit]}")
            if extra_text:
                chunks.append("[Additional relevant passages from this same book]\n" + extra_text)
            passage = "\n\n".join(chunks)[:12000]
            sources_used = list(retrieval.get("page_numbers") or [])
            if request.current_page:
                sources_used.append(request.current_page)
            sources_used = sorted(set(sources_used))

            for page_number in sources_used:
                page = get_page(request.book_id, page_number)
                if page and str(page.get("content") or "").strip():
                    page_texts[page_number] = str(page["content"])

            interaction = begin_interaction(
                interaction_id=interaction_id,
                book_id=request.book_id,
                current_page=request.current_page,
                question=request.question,
                context_pages=sources_used,
            )

            if not interaction.get("is_new"):
                status = interaction.get("status")
                if status == "graph_saved" and interaction.get("answer"):
                    return _response_from_saved(interaction, sources_used=sources_used, graph_saved=True)
                if status == "graph_pending" and interaction.get("answer"):
                    try:
                        graph_summary = persist_answer_graph(interaction_id, page_texts)
                        interaction["status"] = "graph_saved"
                        interaction["error_message"] = None
                        return {
                            **_response_from_saved(interaction, sources_used=sources_used, graph_saved=True),
                            "graph_summary": graph_summary,
                            "sarvam_api_calls": 0,
                        }
                    except Exception as error:
                        mark_graph_pending_error(interaction_id, str(error))
                        return {
                            **_response_from_saved(interaction, sources_used=sources_used, graph_saved=False),
                            "graph_error": str(error)[:500],
                            "sarvam_api_calls": 0,
                        }
                raise HTTPException(
                    status_code=409,
                    detail=f"This interaction was already recorded with status '{status}'. A new question submission will receive a new interaction ID.",
                )

            semantica = interaction.pop("_semantica", None)
            reading_trail = get_recent_reading_trail(
                request.book_id,
                exclude_interaction_id=interaction_id,
                limit=6,
            )

        result = await ask_reading_mentor(
            book_title=request.book_title,
            chapter_title=request.chapter_title,
            passage=passage,
            question=request.question,
            history=[item.model_dump() for item in request.history],
            reading_trail=reading_trail,
        )

        graph_saved = None
        graph_summary = None
        graph_error = None
        graph_status = "not_applicable"
        if request.book_id:
            save_answer(interaction_id, result["answer"], result.get("knowledge_capture") or {})
            try:
                graph_summary = persist_answer_graph(interaction_id, page_texts, semantica=semantica)
                graph_saved = True
                graph_status = "saved"
            except Exception as error:
                graph_saved = False
                graph_status = "graph_pending"
                graph_error = str(error)[:500]
                mark_graph_pending_error(interaction_id, graph_error)

        return {
            "success": True,
            **result,
            "sources_used": sources_used,
            "interaction_id": interaction_id if request.book_id else None,
            "graph_saved": graph_saved,
            "graph_status": graph_status,
            "graph_error": graph_error,
            "graph_summary": graph_summary,
            "sarvam_api_calls": 1,
        }

    except HTTPException:
        raise
    except ValueError as error:
        if interaction_id and request.book_id:
            mark_graph_pending_error(interaction_id, str(error))
        raise HTTPException(status_code=404, detail=str(error))
    except httpx.HTTPStatusError as error:
        if request.book_id:
            mark_interaction_failed(interaction_id, error.response.text[:1000])
        raise HTTPException(
            status_code=error.response.status_code,
            detail=error.response.text[:1000],
        )
    except RuntimeError as error:
        if request.book_id:
            mark_interaction_failed(interaction_id, str(error))
        raise HTTPException(status_code=getattr(error, "status_code", 502), detail=str(error))
    except Exception as error:
        if request.book_id:
            mark_interaction_failed(interaction_id, f"{type(error).__name__}: {error}")
        raise HTTPException(
            status_code=500,
            detail=f"Mentor request failed: {type(error).__name__}: {error}",
        )
