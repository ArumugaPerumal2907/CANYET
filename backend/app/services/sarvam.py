from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from dotenv import dotenv_values

BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
SARVAM_URL = "https://api.sarvam.ai/v2/chat/completions"


def get_backend_setting(name: str, default: str = "") -> str:
    """Resolve one backend setting: process environment first, then backend/.env."""
    process_value = os.getenv(name)
    if process_value is not None and str(process_value).strip():
        return str(process_value).strip()
    file_value = dotenv_values(BACKEND_ENV_FILE).get(name)
    if file_value is not None and str(file_value).strip():
        return str(file_value).strip()
    return default


def get_sarvam_api_key() -> str:
    """Read the Sarvam key at call time; process env takes precedence over backend/.env."""
    key = get_backend_setting("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")
    return key

def _reading_capture_response_format() -> dict:
    from app.services.knowledge_graph import _ALLOWED_ENTITY_TYPES

    evidence_item = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "page_number": {"type": "integer", "minimum": 1},
            "quote": {"type": "string"},
        },
        "required": ["page_number", "quote"],
    }
    evidence_list = {
        "type": "array",
        "items": evidence_item,
    }
    concept_item = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "name": {"type": "string"},
            "category": {"type": "string", "enum": sorted(_ALLOWED_ENTITY_TYPES)},
            "description": {"type": "string"},
            "origin": {"type": "string", "enum": ["book", "reader_question", "mentor_synthesis"]},
            "evidence": evidence_list,
        },
        "required": ["name", "category", "description", "origin", "evidence"],
    }
    insight_item = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "text": {"type": "string"},
            "evidence": evidence_list,
        },
        "required": ["text", "evidence"],
    }
    connection_item = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "source": {"type": "string"},
            "target": {"type": "string"},
            "relationship_type": {
                "type": "string",
                "enum": ["BUILDS_ON", "SUPPORTS", "CHALLENGES", "CONTRADICTS", "INSPIRED_BY", "APPLIED_TO", "REVISITS", "RELATED_TO"],
            },
            "classification": {"type": "string", "enum": ["EXPLICIT", "INTERPRETATION"]},
            "explanation": {"type": "string"},
            "evidence": evidence_list,
        },
        "required": ["source", "target", "relationship_type", "classification", "explanation", "evidence"],
    }
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "canyet_reading_interaction",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "answer": {"type": "string"},
                    "knowledge_capture": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "concepts": {"type": "array", "items": concept_item},
                            "insights": {"type": "array", "items": insight_item},
                            "connections": {"type": "array", "items": connection_item},
                        },
                        "required": ["concepts", "insights", "connections"],
                    },
                },
                "required": ["answer", "knowledge_capture"],
            },
        },
    }


async def ask_reading_mentor(
    book_title: str,
    chapter_title: str,
    passage: str,
    question: str,
    history: list | None = None,
    reading_trail: str = "",
):
    api_key = get_sarvam_api_key()

    trail_block = reading_trail.strip() or "No earlier reading interactions have been recorded for this book."
    system_prompt = f"""
You are CANYET Mentor, the intelligence layer of a personal knowledge graph for reading.

BOOK: {book_title}
CURRENT READING LOCATION: {chapter_title}

CURRENT BOOK EVIDENCE (the [Page N] labels identify original PDF pages):
---
{passage}
---

THE READER'S EARLIER READING TRAIL (memory for continuity; it is NOT book evidence):
---
{trail_block}
---

YOUR TASK:
Help the reader understand the current passage and preserve the evolution of their thinking across reading sessions. Answer the question and produce a compact, structured knowledge capture in the same response.

ANSWER RULES:
1. Start with the central idea of the current reading, then answer the reader's actual question.
2. Use other supplied pages to extend or clarify the current reading. Make the page sources clear.
3. Use the earlier reading trail to recognise recurring ideas, revisit earlier questions, and connect new thinking to previous reading interactions.
4. Treat the earlier reading trail only as reader-memory context. Do not present it as a quotation or claim from the book.
5. Distinguish the author's direct statements from your interpretation. When uncertain, classify a connection as INTERPRETATION.
6. Cite only supplied book page labels, formatted exactly as [Page N]. Never invent page numbers or quotations.
7. If the source does not support a claim, state the limitation instead of filling the gap with outside knowledge.
8. Support Tamil, English and natural Tanglish when appropriate. Avoid malformed separators such as ???.
9. Keep the answer useful and clear, not artificially long.

KNOWLEDGE CAPTURE RULES:
1. Extract up to 12 meaningful concepts from the reader's question, the answer, and the supplied book passages. Keep the reader's own question concepts distinct from book concepts where appropriate.
2. For each concept, set origin to exactly one of: book, reader_question, mentor_synthesis. Use book only when the concept is evidenced in the supplied book pages.
3. Each evidence quote must be a short, verbatim excerpt copied exactly from the supplied page text and paired with its original page number. Do not fabricate, paraphrase, translate, or combine quotations. If no exact quote is available, use an empty evidence array.
4. Extract up to five durable insights from this interaction. Prefer ideas that may help the reader connect concepts later. Attach exact page evidence when available.
5. Extract up to ten useful connections between the concepts in this interaction and concepts in the earlier reading trail. Use only these relationship types: BUILDS_ON, SUPPORTS, CHALLENGES, CONTRADICTS, INSPIRED_BY, APPLIED_TO, REVISITS, RELATED_TO.
6. A connection is EXPLICIT only when the book text itself directly states the relationship and an exact supplied quote supports it. All cross-passage synthesis, recurring themes, or links inferred from earlier reader questions are INTERPRETATION.
7. If a proposed connection has no valid book evidence, do not invent evidence. It may be retained only as an INTERPRETATION when its endpoint concepts are present in this interaction or the supplied earlier reading trail. Otherwise omit it.
8. Keep concepts and connections concise, reusable and meaningful. Do not create generic concepts such as "book", "page", "author", or "idea" unless they are genuinely central.

OUTPUT CONTRACT:
Return one JSON object matching the supplied JSON schema. The answer field must contain the reader-facing response with the headings ANSWER, CONNECTING DOTS, and EVIDENCE. The knowledge_capture field must contain concepts, insights, and connections arrays. Return no Markdown fences and no text outside the JSON object.
"""

    messages = [{"role": "system", "content": system_prompt}]
    for item in (history or [])[-8:]:
        if item.get("role") in ("user", "assistant"):
            messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000],
            })
    messages.append({"role": "user", "content": question})

    payload = {
        "model": "sarvam-105b",
        "messages": messages,
        "temperature": 0.6,
        "reasoning_effort": "none",
        "max_tokens": 2600,
        "stream": False,
        "response_format": _reading_capture_response_format(),
    }
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(SARVAM_URL, headers=headers, json=payload)

    if not response.is_success:
        raise httpx.HTTPStatusError(
            f"Sarvam API returned {response.status_code}",
            request=response.request,
            response=response,
        )

    data = response.json()
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Sarvam returned no completion choices.")

    choice = choices[0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("Sarvam's structured reading response reached its token limit.")
    raw_content = (choice.get("message") or {}).get("content")
    if not isinstance(raw_content, str) or not raw_content.strip():
        raise RuntimeError("Sarvam returned an empty structured reading response.")
    try:
        parsed = json.loads(raw_content)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Sarvam returned invalid structured reading JSON at character {error.pos}.") from error
    if not isinstance(parsed, dict):
        raise RuntimeError("Sarvam returned an invalid reading response object.")
    answer = str(parsed.get("answer") or "").strip()
    capture = parsed.get("knowledge_capture")
    if not answer or not isinstance(capture, dict):
        raise RuntimeError("Sarvam omitted the answer or structured knowledge capture.")
    for key in ("concepts", "insights", "connections"):
        if not isinstance(capture.get(key), list):
            raise RuntimeError(f"Sarvam's knowledge capture omitted the {key} array.")

    return {
        "answer": answer,
        "knowledge_capture": capture,
        "model": data.get("model", "sarvam-105b"),
        "finish_reason": choice.get("finish_reason"),
        "usage": data.get("usage", {}),
        "request_id": data.get("id"),
    }
