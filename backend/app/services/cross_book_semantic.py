from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from app.services.library import DB_PATH
from app.services.knowledge_graph import initialize_graph_tables
from app.services.sarvam import get_sarvam_api_key

CROSS_BOOK_SCOPE = "__cross_book__"
MODEL = "sarvam-105b"
URL = "https://api.sarvam.ai/v2/chat/completions"
ALLOWED_RELATIONS = {
    "RELATED_TO", "BUILDS_ON", "SUPPORTS", "CHALLENGES", "CONTRADICTS",
    "INSPIRED_BY", "APPLIED_TO",
}


class SemanticDiscoveryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(value: str) -> str:
    value = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _contains_quote(source: str, quote: str) -> bool:
    return bool(quote and _norm(quote) in _norm(source))


def _load_concepts(max_concepts: int) -> list[dict[str, Any]]:
    initialize_graph_tables()
    with sqlite3.connect(DB_PATH, timeout=20) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT n.node_id, n.book_id, n.label, n.metadata_json,
                   b.title AS book_title, e.page_number, e.evidence_text
            FROM knowledge_graph_nodes AS n
            INNER JOIN books AS b ON b.id = n.book_id
            INNER JOIN knowledge_graph_edges AS e
              ON e.target_node_id = n.node_id
             AND e.relationship_type = 'MENTIONS' AND e.active = 1
            WHERE n.node_type = 'concept' AND n.active = 1
            ORDER BY n.updated_at DESC, e.page_number
            """
        ).fetchall()

    concepts: dict[str, dict[str, Any]] = {}
    for row in rows:
        node_id = str(row["node_id"])
        item = concepts.setdefault(node_id, {
            "node_id": node_id,
            "book_id": str(row["book_id"]),
            "book_title": str(row["book_title"] or "Untitled document"),
            "label": str(row["label"] or "").strip(),
            "evidence": [],
        })
        excerpt = str(row["evidence_text"] or "").strip()
        page = row["page_number"]
        if excerpt and not any(x["page_number"] == page and x["text"] == excerpt for x in item["evidence"]):
            item["evidence"].append({"page_number": page, "text": excerpt[:500]})

    values = [item for item in concepts.values() if item["label"] and item["evidence"]]
    # Only concepts from a library with at least two represented books are useful here.
    if len({item["book_id"] for item in values}) < 2:
        return []
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in values:
        grouped.setdefault(item["book_id"], []).append(item)
    # Round-robin across books so one large book cannot crowd every other book out.
    ordered: list[dict[str, Any]] = []
    book_ids = sorted(grouped)
    cursor = 0
    while len(ordered) < max_concepts and any(cursor < len(grouped[book_id]) for book_id in book_ids):
        for book_id in book_ids:
            if cursor < len(grouped[book_id]) and len(ordered) < max_concepts:
                ordered.append(grouped[book_id][cursor])
        cursor += 1
    return ordered


def _parse_json(content: Any) -> dict[str, Any]:
    if isinstance(content, list):
        content = "\n".join(str(item.get("text", "")) if isinstance(item, dict) else str(item) for item in content)
    raw = str(content or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise SemanticDiscoveryError("Sarvam returned no valid JSON proposal set. No graph records were changed.")
    try:
        parsed = json.loads(raw[start:end + 1])
    except json.JSONDecodeError as exc:
        raise SemanticDiscoveryError("Sarvam returned malformed JSON. No graph records were changed.") from exc
    if not isinstance(parsed, dict):
        raise SemanticDiscoveryError("Sarvam returned an unexpected proposal format. No graph records were changed.")
    return parsed


def _find_evidence(concept: dict[str, Any], quote: str) -> dict[str, Any] | None:
    if len(str(quote or "").strip()) < 12:
        return None
    for evidence in concept["evidence"]:
        if _contains_quote(evidence["text"], quote):
            return evidence
    return None


async def discover_cross_book_semantic_links(max_concepts: int = 48) -> dict[str, Any]:
    """Ask Sarvam once for cross-book hypotheses; persist source-checked proposals only."""
    max_concepts = max(4, min(int(max_concepts), 60))
    concepts = _load_concepts(max_concepts)
    if len(concepts) < 2 or len({item["book_id"] for item in concepts}) < 2:
        raise SemanticDiscoveryError(
            "At least two books with source-grounded concepts are required. Ask questions in both books first.",
            400,
        )

    compact = [{
        "id": item["node_id"],
        "book_id": item["book_id"],
        "book": item["book_title"],
        "concept": item["label"],
        "source_evidence": item["evidence"][:2],
    } for item in concepts]
    system = """You are the cross-book knowledge-linking component of CANYET. Identify only genuinely meaningful conceptual relationships between concepts from DIFFERENT books. Treat every proposed link as an INTERPRETATION, never as an author's explicit claim. Do not infer equivalence merely because ideas sound similar. Avoid weak, generic, or speculative matches. Use only the supplied concept IDs and evidence. Return JSON only, with this shape: {\"proposals\":[{\"source_id\":\"...\",\"target_id\":\"...\",\"relationship_type\":\"BUILDS_ON|SUPPORTS|CHALLENGES|CONTRADICTS|INSPIRED_BY|APPLIED_TO|RELATED_TO\",\"explanation\":\"...\",\"source_quote\":\"exact substring copied from source_evidence text\",\"target_quote\":\"exact substring copied from target source_evidence text\"}]}. Quote each endpoint from its own evidence exactly. Do not invent page numbers. Return at most 12 high-quality proposals. If there are no defensible relationships, return an empty proposals array."""
    user = "Compare these source-grounded concepts across books. Only return meaningful cross-book interpretations.\n" + json.dumps(compact, ensure_ascii=False)

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(
                URL,
                headers={
                    "api-subscription-key": get_sarvam_api_key(),
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "model": MODEL,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0.1,
                    "reasoning_effort": "none",
                    "max_tokens": 2600,
                    "stream": False,
                },
            )
    except httpx.TimeoutException as exc:
        raise SemanticDiscoveryError("Sarvam semantic discovery timed out. No proposals were saved.", 504) from exc
    except httpx.RequestError as exc:
        raise SemanticDiscoveryError("Could not reach Sarvam. No proposals were saved.", 502) from exc
    if not response.is_success:
        raise SemanticDiscoveryError(f"Sarvam returned HTTP {response.status_code}. No proposals were saved.", response.status_code)

    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise SemanticDiscoveryError("Sarvam returned no completion choices. No proposals were saved.")
    content = (choices[0].get("message") or {}).get("content")
    parsed = _parse_json(content)

    by_id = {item["node_id"]: item for item in concepts}
    proposals: list[dict[str, Any]] = []
    for raw in parsed.get("proposals", [])[:24]:
        if not isinstance(raw, dict):
            continue
        source = by_id.get(str(raw.get("source_id") or ""))
        target = by_id.get(str(raw.get("target_id") or ""))
        relation = str(raw.get("relationship_type") or "RELATED_TO").upper()
        explanation = str(raw.get("explanation") or "").strip()
        source_quote = str(raw.get("source_quote") or "").strip()
        target_quote = str(raw.get("target_quote") or "").strip()
        if not source or not target or source["book_id"] == target["book_id"]:
            continue
        if relation not in ALLOWED_RELATIONS or not (30 <= len(explanation) <= 900):
            continue
        source_evidence = _find_evidence(source, source_quote)
        target_evidence = _find_evidence(target, target_quote)
        if not source_evidence or not target_evidence:
            continue
        edge_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"canyet:cross-book-semantic:{source['node_id']}:{relation}:{target['node_id']}",
        ).hex
        proposals.append({
            "edge_id": edge_id,
            "source": source,
            "target": target,
            "relationship_type": relation,
            "explanation": explanation,
            "source_quote": source_quote,
            "target_quote": target_quote,
            "source_evidence": source_evidence,
            "target_evidence": target_evidence,
        })

    written = 0
    skipped_existing = 0
    now = _now()
    initialize_graph_tables()
    with sqlite3.connect(DB_PATH, timeout=20) as conn:
        for item in proposals:
            existing = conn.execute(
                "SELECT active, verification_status FROM knowledge_graph_edges WHERE edge_id = ?",
                (item["edge_id"],),
            ).fetchone()
            # Preserve rejected (inactive) or already confirmed records; never silently reopen them.
            if existing:
                skipped_existing += 1
                continue
            metadata = {
                "classification": "INTERPRETATION",
                "resolution_method": "sarvam_semantic_discovery",
                "model": MODEL,
                "explanation": item["explanation"],
                "review_required": True,
                "quote_validation": "exact_substring_of_source_grounded_mention_evidence",
                "source_book_id": item["source"]["book_id"],
                "source_book_title": item["source"]["book_title"],
                "source_page_number": item["source_evidence"]["page_number"],
                "source_quote": item["source_quote"],
                "target_book_id": item["target"]["book_id"],
                "target_book_title": item["target"]["book_title"],
                "target_page_number": item["target_evidence"]["page_number"],
                "target_quote": item["target_quote"],
            }
            evidence_text = (
                f"{item['source']['book_title']} · p. {item['source_evidence']['page_number']}: {item['source_quote']}\n"
                f"{item['target']['book_title']} · p. {item['target_evidence']['page_number']}: {item['target_quote']}"
            )
            conn.execute(
                """INSERT INTO knowledge_graph_edges (
                    edge_id, book_id, source_node_id, target_node_id, relationship_type,
                    source_type, source_id, page_number, evidence_text, extraction_method,
                    confidence, verification_status, metadata_json, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'cross_book_semantic', ?, NULL, ?, 'sarvam_semantic_discovery', NULL, 'suggested', ?, 1, ?, ?)""",
                (
                    item["edge_id"], CROSS_BOOK_SCOPE, item["source"]["node_id"],
                    item["target"]["node_id"], item["relationship_type"], item["edge_id"],
                    evidence_text, json.dumps(metadata, ensure_ascii=False), now, now,
                ),
            )
            written += 1
        conn.commit()

    return {
        "success": True,
        "model": MODEL,
        "concepts_considered": len(concepts),
        "candidate_proposals": len(proposals),
        "proposals_saved": written,
        "existing_proposals_preserved": skipped_existing,
        "sarvam_api_calls": 1,
        "hosted_model_api_calls": 1,
        "llm_calls": 1,
        "matching_policy": "Sarvam-generated INTERPRETATION candidates only; both endpoint quotations must exactly match source-grounded page evidence; user approval required.",
    }
