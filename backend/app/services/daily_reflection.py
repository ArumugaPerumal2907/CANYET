from __future__ import annotations

import json
import re
import uuid
import unicodedata
from datetime import datetime
from typing import Any

import httpx

from app.services.library import get_book
from app.services.sarvam import SARVAM_URL, get_sarvam_api_key
from app.services.reading_memory import (
    _connect,
    _decode_json,
    _edge,
    _now,
    _semantica_commit,
    _session_node,
    _stable_id,
    initialize_reading_memory_tables,
    prepare_semantica,
)

MODEL = "sarvam-105b"
MAX_INTERACTIONS_IN_PROMPT = 25


def _normalise(value: Any) -> str:
    normalized = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def initialize_daily_reflection_tables() -> None:
    initialize_reading_memory_tables()
    with _connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS reading_reflections (
                reflection_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                session_date TEXT NOT NULL,
                reflection_json TEXT NOT NULL,
                model TEXT NOT NULL,
                usage_json TEXT NOT NULL DEFAULT '{}',
                source_interaction_count INTEGER NOT NULL,
                source_updated_at TEXT NOT NULL,
                graph_status TEXT NOT NULL DEFAULT 'graph_saved',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(book_id, session_date)
            )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_reading_reflections_book_day "
            "ON reading_reflections(book_id, session_date)"
        )
        conn.commit()


def _validate_session_date(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value or "")):
        raise ValueError("session_date must use YYYY-MM-DD format.")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError("session_date is not a valid calendar date.") from error
    return value


def _decode_reflection_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["reflection"] = _decode_json(item.pop("reflection_json", "{}"), {})
    item["usage"] = _decode_json(item.pop("usage_json", "{}"), {})
    return item


def get_daily_reflection(book_id: str, session_date: str) -> dict[str, Any]:
    initialize_daily_reflection_tables()
    session_date = _validate_session_date(session_date)
    if not get_book(book_id):
        raise ValueError("Book not found.")
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM reading_reflections WHERE book_id = ? AND session_date = ?",
            (book_id, session_date),
        ).fetchone()
        current = conn.execute(
            """SELECT COUNT(*) AS interaction_count, MAX(updated_at) AS source_updated_at
               FROM reading_interactions
               WHERE book_id = ? AND session_date = ? AND answer <> ''""",
            (book_id, session_date),
        ).fetchone()
    reflection = _decode_reflection_row(row) if row else None
    current_count = int(current["interaction_count"] or 0)
    current_updated = str(current["source_updated_at"] or "")
    stale = bool(
        reflection
        and (
            int(reflection.get("source_interaction_count") or 0) != current_count
            or str(reflection.get("source_updated_at") or "") != current_updated
        )
    )
    return {
        "success": True,
        "book_id": book_id,
        "session_date": session_date,
        "reflection": reflection,
        "is_stale": stale,
        "current_interaction_count": current_count,
    }


def _build_prompt_records(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[int], list[str]]:
    selected = rows
    if len(rows) > MAX_INTERACTIONS_IN_PROMPT:
        # Preserve the beginning and end of the day's journey, rather than only
        # retaining the most recent questions.
        first_count = MAX_INTERACTIONS_IN_PROMPT // 2
        last_count = MAX_INTERACTIONS_IN_PROMPT - first_count
        selected = rows[:first_count] + rows[-last_count:]

    records: list[dict[str, Any]] = []
    pages: set[int] = set()
    interaction_ids: list[str] = []
    for index, row in enumerate(selected, start=1):
        capture = _decode_json(row.get("knowledge_capture_json"), {})
        if not isinstance(capture, dict):
            capture = {}
        context_pages = []
        for page in _decode_json(row.get("context_pages_json"), []):
            try:
                number = int(page)
            except (TypeError, ValueError):
                continue
            if number > 0:
                context_pages.append(number)
                pages.add(number)
        current_page = row.get("current_page")
        if current_page:
            try:
                pages.add(int(current_page))
            except (TypeError, ValueError):
                pass
        concepts = [
            {
                "name": str(item.get("name") or "")[:120],
                "origin": str(item.get("origin") or ""),
                "evidence": [
                    {"page_number": int(e.get("page_number")), "quote": str(e.get("quote") or "")[:240]}
                    for e in (item.get("evidence") or [])[:3]
                    if isinstance(e, dict) and str(e.get("page_number", "")).isdigit()
                ],
            }
            for item in (capture.get("concepts") or [])[:8]
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        ]
        insights = [
            {"text": str(item.get("text") or "")[:450]}
            for item in (capture.get("insights") or [])[:3]
            if isinstance(item, dict) and str(item.get("text") or "").strip()
        ]
        connections = [
            {
                "source": str(item.get("source") or "")[:100],
                "relationship_type": str(item.get("relationship_type") or "RELATED_TO"),
                "target": str(item.get("target") or "")[:100],
                "classification": str(item.get("classification") or "INTERPRETATION"),
                "explanation": str(item.get("explanation") or "")[:400],
                "evidence": [
                    {"page_number": int(e.get("page_number")), "quote": str(e.get("quote") or "")[:240]}
                    for e in (item.get("evidence") or [])[:2]
                    if isinstance(e, dict) and str(e.get("page_number", "")).isdigit()
                ],
            }
            for item in (capture.get("connections") or [])[:5]
            if isinstance(item, dict)
        ]
        records.append({
            "interaction_number": index,
            "interaction_id": row["interaction_id"],
            "time": row["created_at"],
            "reading_page": current_page,
            "context_pages": sorted(set(context_pages)),
            "question": str(row.get("question") or "")[:700],
            "answer": str(row.get("answer") or "")[:1100],
            "captured_concepts": concepts,
            "captured_insights": insights,
            "captured_connections": connections,
        })
        interaction_ids.append(str(row["interaction_id"]))
    return records, sorted(pages), interaction_ids


def _reflection_schema() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "canyet_daily_reading_reflection",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "learning_progression": {"type": "string"},
                    "themes": {
                        "type": "array",
                        "items": {
                            "type": "object", "additionalProperties": False,
                            "properties": {
                                "name": {"type": "string"},
                                "description": {"type": "string"},
                                "page_numbers": {"type": "array", "items": {"type": "integer"}},
                                "interaction_numbers": {"type": "array", "items": {"type": "integer"}},
                            },
                            "required": ["name", "description", "page_numbers", "interaction_numbers"],
                        },
                    },
                    "connections": {
                        "type": "array",
                        "items": {
                            "type": "object", "additionalProperties": False,
                            "properties": {
                                "source": {"type": "string"},
                                "relationship_type": {"type": "string", "enum": ["BUILDS_ON", "SUPPORTS", "CHALLENGES", "CONTRADICTS", "INSPIRED_BY", "APPLIED_TO", "REVISITS", "RELATED_TO"]},
                                "target": {"type": "string"},
                                "classification": {"type": "string", "enum": ["EXPLICIT", "INTERPRETATION"]},
                                "explanation": {"type": "string"},
                                "page_numbers": {"type": "array", "items": {"type": "integer"}},
                                "interaction_numbers": {"type": "array", "items": {"type": "integer"}},
                            },
                            "required": ["source", "relationship_type", "target", "classification", "explanation", "page_numbers", "interaction_numbers"],
                        },
                    },
                    "unresolved_questions": {"type": "array", "items": {"type": "string"}},
                    "next_reading_prompts": {"type": "array", "items": {"type": "string"}},
                    "closing_reflection": {"type": "string"},
                },
                "required": ["title", "summary", "learning_progression", "themes", "connections", "unresolved_questions", "next_reading_prompts", "closing_reflection"],
            },
        },
    }


def _clean_reflection(
    raw: Any,
    allowed_pages: set[int],
    interaction_count: int,
    explicit_pairs: set[tuple[str, str]],
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError("Sarvam returned an invalid daily reflection structure.")

    def text(value: Any, limit: int = 1800) -> str:
        return str(value or "").strip()[:limit]

    def valid_numbers(values: Any, maximum: int) -> list[int]:
        result: list[int] = []
        if not isinstance(values, list):
            return result
        for value in values:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= number <= maximum and number not in result:
                result.append(number)
        return result

    themes = []
    for item in (raw.get("themes") or [])[:8]:
        if not isinstance(item, dict) or not text(item.get("name"), 120):
            continue
        themes.append({
            "name": text(item.get("name"), 120),
            "description": text(item.get("description"), 900),
            "page_numbers": [n for n in valid_numbers(item.get("page_numbers"), 5000) if n in allowed_pages],
            "interaction_numbers": valid_numbers(item.get("interaction_numbers"), interaction_count),
        })

    connections = []
    allowed_relations = {"BUILDS_ON", "SUPPORTS", "CHALLENGES", "CONTRADICTS", "INSPIRED_BY", "APPLIED_TO", "REVISITS", "RELATED_TO"}
    for item in (raw.get("connections") or [])[:10]:
        if not isinstance(item, dict):
            continue
        source, target = text(item.get("source"), 120), text(item.get("target"), 120)
        if not source or not target or source.casefold() == target.casefold():
            continue
        relation = text(item.get("relationship_type"), 40).upper()
        if relation not in allowed_relations:
            relation = "RELATED_TO"
        classification = text(item.get("classification"), 30).upper()
        if classification not in {"EXPLICIT", "INTERPRETATION"}:
            classification = "INTERPRETATION"
        pair = tuple(sorted((_normalise(source), _normalise(target))))
        # The reflection model cannot upgrade an interpretation to an explicit
        # source claim. Explicit labels must already have a validated quotation
        # in one of the underlying stored interaction captures.
        if classification == "EXPLICIT" and pair not in explicit_pairs:
            classification = "INTERPRETATION"
        connections.append({
            "source": source,
            "relationship_type": relation,
            "target": target,
            "classification": classification,
            "explanation": text(item.get("explanation"), 1000),
            "page_numbers": [n for n in valid_numbers(item.get("page_numbers"), 5000) if n in allowed_pages],
            "interaction_numbers": valid_numbers(item.get("interaction_numbers"), interaction_count),
        })

    def text_list(name: str, limit: int, item_limit: int = 300) -> list[str]:
        values = raw.get(name)
        if not isinstance(values, list):
            return []
        return [text(value, item_limit) for value in values[:limit] if text(value, item_limit)]

    return {
        "title": text(raw.get("title"), 160) or "Daily reading reflection",
        "summary": text(raw.get("summary"), 2000),
        "learning_progression": text(raw.get("learning_progression"), 2000),
        "themes": themes,
        "connections": connections,
        "unresolved_questions": text_list("unresolved_questions", 8, 500),
        "next_reading_prompts": text_list("next_reading_prompts", 6, 500),
        "closing_reflection": text(raw.get("closing_reflection"), 1200),
    }


def _reflection_graph_projection(
    book_id: str,
    session_date: str,
    reflection_id: str,
    reflection: dict[str, Any],
    interaction_ids: list[str],
    semantica: tuple[Any, Any, Any],
) -> None:
    session = _session_node(book_id, session_date)
    node_id = _stable_id("daily_reflection", f"{book_id}:{session_date}")
    node = {
        "node_id": node_id,
        "book_id": book_id,
        "node_type": "reflection",
        "label": reflection.get("title") or f"Daily reflection · {session_date}",
        "source_type": "daily_reading_reflection",
        "source_id": session_date,
        "excerpt": reflection.get("summary", "")[:1600],
        "extraction_method": "sarvam_manual_daily_reflection",
        "confidence": None,
        "verification_status": "model_generated",
        "metadata": {
            "reflection_id": reflection_id,
            "session_date": session_date,
            "provider": "sarvam",
            "source_interaction_ids": interaction_ids,
            "theme_names": [item["name"] for item in reflection.get("themes", [])],
        },
    }
    edge = _edge(
        book_id, session["node_id"], node_id, "HAS_REFLECTION", reflection_id,
        evidence_text=reflection.get("summary", "")[:1200],
        verification_status="model_generated",
        metadata={"reflection_id": reflection_id, "session_date": session_date, "interaction_count": len(interaction_ids)},
        identity_key=f"daily_reflection:{session_date}",
        edge_source_type="daily_reading_reflection",
        edge_source_id=session_date,
    )
    _semantica_commit([session, node], [edge], semantica)


async def generate_daily_reflection(book_id: str, session_date: str) -> dict[str, Any]:
    initialize_daily_reflection_tables()
    session_date = _validate_session_date(session_date)
    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found.")

    with _connect() as conn:
        rows = conn.execute(
            """SELECT interaction_id, session_date, current_page, question, answer,
                      context_pages_json, knowledge_capture_json, status, created_at, updated_at
               FROM reading_interactions
               WHERE book_id = ? AND session_date = ? AND answer <> ''
               ORDER BY created_at ASC""",
            (book_id, session_date),
        ).fetchall()
        existing_row = conn.execute(
            "SELECT * FROM reading_reflections WHERE book_id = ? AND session_date = ?",
            (book_id, session_date),
        ).fetchone()

    if not rows:
        raise ValueError("There are no completed reading interactions for this day.")

    records = [dict(row) for row in rows]
    source_count = len(records)
    source_updated_at = max(str(row.get("updated_at") or "") for row in records)
    existing = _decode_reflection_row(existing_row) if existing_row else None
    if existing and int(existing.get("source_interaction_count") or 0) == source_count and str(existing.get("source_updated_at") or "") == source_updated_at:
        return {
            "success": True,
            "cached": True,
            "sarvam_api_calls": 0,
            "book_id": book_id,
            "session_date": session_date,
            "reflection": existing,
        }

    prompt_records, allowed_pages_list, interaction_ids = _build_prompt_records(records)
    allowed_pages = set(allowed_pages_list)
    explicit_pairs: set[tuple[str, str]] = set()
    for record in records:
        capture = _decode_json(record.get("knowledge_capture_json"), {})
        if not isinstance(capture, dict):
            continue
        for candidate in (capture.get("connections") or []):
            if not isinstance(candidate, dict):
                continue
            if str(candidate.get("classification") or "").upper() != "EXPLICIT":
                continue
            if not (candidate.get("evidence") or []):
                continue
            source = _normalise(candidate.get("source") or "")
            target = _normalise(candidate.get("target") or "")
            if source and target and source != target:
                explicit_pairs.add(tuple(sorted((source, target))))
    semantica = prepare_semantica()  # fail before paid inference if graph assembly is unavailable
    api_key = get_sarvam_api_key()

    system_prompt = """You are CANYET's Daily Reading Reflection engine.
Create a grounded reflection from one reader's saved interactions with one book on one local calendar day.
This is a mirror of the reader's observable questions and exploration, not a psychological profile.
Rules:
- Use only the supplied questions, answers, captured concepts, connections and evidence.
- Do not invent the reader's feelings, beliefs, conclusions, motivations or knowledge. Describe only the topics and questions visible in the record.
- Distinguish the author's directly stated ideas from Sarvam explanations and reader questions.
- Mark a connection EXPLICIT only when the supplied interaction record contains direct evidence for that relationship; otherwise use INTERPRETATION.
- Do not invent page numbers. Use only pages present in the supplied records.
- Put page references in the structured page_numbers fields; avoid inventing page references in prose.
- Describe how questions and ideas developed across the day in chronological order where possible.
- Unresolved questions must be grounded in questions that remain open in the record; do not manufacture uncertainties.
- Next-reading prompts should be useful follow-up questions, not claims about what the reader should believe.
- Return only the JSON object matching the requested schema. No markdown fences."""
    user_payload = {
        "book_title": book["title"],
        "reading_date": session_date,
        "total_completed_interactions": source_count,
        "interactions_included": len(prompt_records),
        "earlier_interactions_omitted_if_any": max(0, source_count - len(prompt_records)),
        "available_source_pages": allowed_pages_list,
        "chronological_interaction_record": prompt_records,
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "temperature": 0.2,
        "reasoning_effort": "none",
        "max_tokens": 1800,
        "stream": False,
        "response_format": _reflection_schema(),
    }
    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(
            SARVAM_URL,
            headers={
                "api-subscription-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
        )

    if not response.is_success:
        raise httpx.HTTPStatusError(
            f"Sarvam daily reflection request returned HTTP {response.status_code}: {response.text[:800]}",
            request=response.request,
            response=response,
        )
    data = response.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("Sarvam returned no daily reflection completion choices.")
    choice = choices[0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("Sarvam daily reflection reached its output-token limit. No reflection was saved.")
    raw_content = (choice.get("message") or {}).get("content")
    if not isinstance(raw_content, str) or not raw_content.strip():
        raise RuntimeError("Sarvam returned an empty daily reflection.")
    try:
        raw_reflection = json.loads(raw_content)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Sarvam returned invalid daily reflection JSON at character {error.pos}.") from error
    reflection = _clean_reflection(raw_reflection, allowed_pages, source_count, explicit_pairs)
    if not reflection["summary"]:
        raise RuntimeError("Sarvam returned a daily reflection without a summary.")

    reflection_id = _stable_id("daily_reflection_record", f"{book_id}:{session_date}")
    usage = data.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    now = _now()

    # Assemble and persist the graph projection through the installed Semantica
    # builder before marking this reflection as fully saved.
    _reflection_graph_projection(book_id, session_date, reflection_id, reflection, interaction_ids, semantica)

    with _connect() as conn:
        conn.execute(
            """INSERT INTO reading_reflections (
                reflection_id, book_id, session_date, reflection_json, model, usage_json,
                source_interaction_count, source_updated_at, graph_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'graph_saved', ?, ?)
            ON CONFLICT(book_id, session_date) DO UPDATE SET
                reflection_json=excluded.reflection_json,
                model=excluded.model,
                usage_json=excluded.usage_json,
                source_interaction_count=excluded.source_interaction_count,
                source_updated_at=excluded.source_updated_at,
                graph_status='graph_saved',
                updated_at=excluded.updated_at""",
            (
                reflection_id, book_id, session_date,
                json.dumps(reflection, ensure_ascii=False), MODEL,
                json.dumps(usage, ensure_ascii=False), source_count,
                source_updated_at, now, now,
            ),
        )
        conn.commit()
        saved_row = conn.execute(
            "SELECT * FROM reading_reflections WHERE book_id = ? AND session_date = ?",
            (book_id, session_date),
        ).fetchone()

    return {
        "success": True,
        "cached": False,
        "sarvam_api_calls": 1,
        "book_id": book_id,
        "session_date": session_date,
        "reflection": _decode_reflection_row(saved_row),
    }
