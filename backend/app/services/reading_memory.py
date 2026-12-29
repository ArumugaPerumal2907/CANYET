from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from app.services.library import DB_PATH, get_book
from app.services.knowledge_graph import (
    _ALLOWED_ENTITY_TYPES,
    _connect,
    _concept_id,
    _find_relation_evidence,
    _now,
    _stable_id,
    _upsert_edge,
    _upsert_node,
    initialize_graph_tables,
)
from app.services.sarvam_graph import _create_semantica_components

RELATION_TYPES = {
    "BUILDS_ON", "SUPPORTS", "CHALLENGES", "CONTRADICTS",
    "INSPIRED_BY", "APPLIED_TO", "REVISITS", "RELATED_TO",
}
CLASSIFICATIONS = {"EXPLICIT", "INTERPRETATION"}


def _local_day() -> str:
    return datetime.now().astimezone().date().isoformat()


def _normalise(value: str) -> str:
    value = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _decode_json(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _quote_matches(page_text: str, quote: str) -> bool:
    quote_norm = _normalise(quote)
    source_norm = _normalise(page_text)
    return len(quote_norm) >= 8 and quote_norm in source_norm


def initialize_reading_memory_tables() -> None:
    initialize_graph_tables()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reading_interactions (
                interaction_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                session_date TEXT NOT NULL,
                current_page INTEGER,
                question TEXT NOT NULL,
                answer TEXT NOT NULL DEFAULT '',
                context_pages_json TEXT NOT NULL DEFAULT '[]',
                knowledge_capture_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_reading_interactions_book_day ON reading_interactions(book_id, session_date, created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_reading_interactions_book_recent ON reading_interactions(book_id, created_at)")
        conn.commit()


def prepare_semantica() -> tuple[Any, Any, Any]:
    """Preflight the installed Semantica typed graph assembler before paid inference."""
    return _create_semantica_components()


def _make_semantica_graph(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    entity_class: Any,
    relation_class: Any,
    builder: Any,
) -> dict[str, Any]:
    entities: list[Any] = []
    entity_by_id: dict[str, Any] = {}
    for index, node in enumerate(nodes):
        node_id = str(node["node_id"])
        label = str(node["label"])
        node_type = str(node["node_type"]).upper()
        semantic_text = f"{node_type}:{node_id}:{label}"
        metadata = {
            **(node.get("metadata") or {}),
            "canyet_node_id": node_id,
            "canyet_node_type": node["node_type"],
            "book_id": node["book_id"],
            "source_type": node.get("source_type"),
            "source_id": node.get("source_id"),
            "page_number": node.get("page_number"),
        }
        entity = entity_class(
            text=semantic_text,
            label=node_type if node_type in _ALLOWED_ENTITY_TYPES else "CONCEPT",
            start_char=index * 2,
            end_char=index * 2 + len(semantic_text),
            confidence=1.0,
            metadata=metadata,
        )
        entities.append(entity)
        entity_by_id[node_id] = entity

    relationships: list[Any] = []
    for edge in edges:
        subject = entity_by_id.get(str(edge["source_node_id"]))
        object_ = entity_by_id.get(str(edge["target_node_id"]))
        if subject is None or object_ is None:
            raise RuntimeError("Semantica projection contains an edge with a missing endpoint.")
        evidence = str(edge.get("evidence_text") or edge.get("metadata", {}).get("explanation") or "")
        relationships.append(relation_class(
            subject=subject,
            predicate=str(edge["relationship_type"]),
            object=object_,
            confidence=edge.get("confidence") if edge.get("confidence") is not None else 1.0,
            context=evidence,
            metadata={
                **(edge.get("metadata") or {}),
                "canyet_edge_id": edge["edge_id"],
                "source_provenance": {
                    "book_id": edge["book_id"],
                    "source_type": edge.get("source_type"),
                    "source_id": edge.get("source_id"),
                    "page_number": edge.get("page_number"),
                },
            },
        ))

    graph = builder.build(
        {"entities": entities, "relationships": relationships},
        extract=False,
        extract_relations=False,
        extract_triplets=False,
    )
    if not isinstance(graph, dict):
        raise RuntimeError("Semantica returned an invalid graph object.")
    if len(graph.get("entities", [])) != len(entities):
        raise RuntimeError("Semantica did not preserve the reading-memory node set.")
    if len(graph.get("relationships", [])) != len(relationships):
        raise RuntimeError("Semantica did not preserve the reading-memory relationship set.")
    return graph


def _book_node(book: dict[str, Any]) -> dict[str, Any]:
    node_id = _stable_id("book", str(book["id"]))
    return {
        "node_id": node_id,
        "book_id": str(book["id"]),
        "node_type": "book",
        "label": str(book["title"]),
        "source_type": "library",
        "source_id": str(book["id"]),
        "excerpt": None,
        "extraction_method": "direct_library_reference",
        "confidence": 1.0,
        "verification_status": "source_grounded",
        "metadata": {"author": book.get("author"), "page_count": book.get("page_count")},
    }


def _session_node(book_id: str, session_date: str) -> dict[str, Any]:
    return {
        "node_id": _stable_id("reading_session", f"{book_id}:{session_date}"),
        "book_id": book_id,
        "node_type": "reading_session",
        "label": f"Reading session · {session_date}",
        "source_type": "reader_session",
        "source_id": session_date,
        "excerpt": "Questions and ideas captured during this book-reading day.",
        "extraction_method": "reader_interaction_capture",
        "confidence": 1.0,
        "verification_status": "reader_authored",
        "metadata": {"session_date": session_date, "temporal_scope": "local_calendar_day"},
    }


def _question_node(interaction: dict[str, Any]) -> dict[str, Any]:
    return {
        "node_id": _stable_id("reading_question", interaction["interaction_id"]),
        "book_id": interaction["book_id"],
        "node_type": "question",
        "label": str(interaction["question"])[:120],
        "page_number": interaction.get("current_page"),
        "source_type": "reader_interaction",
        "source_id": interaction["interaction_id"],
        "excerpt": str(interaction["question"]),
        "extraction_method": "direct_reader_input",
        "confidence": 1.0,
        "verification_status": "reader_authored",
        "metadata": {
            "interaction_id": interaction["interaction_id"],
            "session_date": interaction["session_date"],
            "question_text": interaction["question"],
        },
    }


def _answer_node(interaction: dict[str, Any], answer: str) -> dict[str, Any]:
    page = interaction.get("current_page")
    suffix = f" · Page {page}" if page else ""
    return {
        "node_id": _stable_id("reading_answer", interaction["interaction_id"]),
        "book_id": interaction["book_id"],
        "node_type": "insight",
        "label": f"Sarvam answer{suffix} · {interaction['session_date']}",
        "page_number": page,
        "source_type": "sarvam_reading_answer",
        "source_id": interaction["interaction_id"],
        "excerpt": str(answer)[:4000],
        "extraction_method": "sarvam_105b_chat",
        "confidence": None,
        "verification_status": "model_generated",
        "metadata": {
            "interaction_id": interaction["interaction_id"],
            "session_date": interaction["session_date"],
            "provider": "sarvam",
        },
    }


def _page_node(book_id: str, page_number: int, page_text: str) -> dict[str, Any]:
    source_type = "ocr_page"
    source_id = str(page_number)
    return {
        "node_id": _stable_id(source_type, f"{book_id}:{source_id}"),
        "book_id": book_id,
        "node_type": "passage",
        "label": f"Page {page_number}",
        "page_number": page_number,
        "source_type": source_type,
        "source_id": source_id,
        "excerpt": str(page_text or "")[:1200],
        "extraction_method": "direct_library_reference",
        "confidence": 1.0,
        "verification_status": "source_grounded",
        "metadata": {"content_length": len(str(page_text or ""))},
    }


def _edge(
    book_id: str,
    source_node_id: str,
    target_node_id: str,
    relationship_type: str,
    interaction_id: str,
    *,
    page_number: int | None = None,
    evidence_text: str | None = None,
    verification_status: str = "suggested",
    metadata: dict[str, Any] | None = None,
    identity_key: str | None = None,
    edge_source_type: str = "reader_interaction",
    edge_source_id: str | None = None,
) -> dict[str, Any]:
    edge_identity = identity_key or interaction_id
    edge_id = _stable_id(
        "edge",
        f"{book_id}:{source_node_id}:{target_node_id}:{relationship_type}:{edge_identity}",
    )
    return {
        "edge_id": edge_id,
        "book_id": book_id,
        "source_node_id": source_node_id,
        "target_node_id": target_node_id,
        "relationship_type": relationship_type,
        "source_type": edge_source_type,
        "source_id": edge_source_id or interaction_id,
        "page_number": page_number,
        "evidence_text": evidence_text,
        "extraction_method": "reader_memory_projection",
        "confidence": None,
        "verification_status": verification_status,
        "metadata": metadata or {},
    }


def _semantica_commit(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    semantica: tuple[Any, Any, Any],
) -> None:
    entity_class, relation_class, builder = semantica
    _make_semantica_graph(nodes, edges, entity_class, relation_class, builder)
    # Semantica has validated and assembled the typed graph. SQLite remains the
    # durable CANYET store and is updated atomically only after that succeeds.
    with _connect() as conn:
        for node in nodes:
            _upsert_node(conn, node)
        for edge in edges:
            _upsert_edge(conn, edge)
        conn.commit()


def _get_interaction(conn: sqlite3.Connection, interaction_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM reading_interactions WHERE interaction_id = ?",
        (interaction_id,),
    ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["context_pages"] = _decode_json(item.pop("context_pages_json", "[]"), [])
    item["knowledge_capture"] = _decode_json(item.pop("knowledge_capture_json", "{}"), {})
    return item


def begin_interaction(
    *, interaction_id: str, book_id: str, current_page: int | None,
    question: str, context_pages: list[int], semantica: tuple[Any, Any, Any] | None = None,
) -> dict[str, Any]:
    initialize_reading_memory_tables()
    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found for reading-memory capture.")
    if current_page is not None and (current_page < 1 or current_page > int(book["page_count"])):
        raise ValueError("Current page is outside this book's page range.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", interaction_id):
        raise ValueError("Invalid reading interaction identifier.")
    session_date = _local_day()
    now = _now()
    with _connect() as conn:
        existing = _get_interaction(conn, interaction_id)
        if existing:
            if existing["book_id"] != book_id or existing["question"] != question:
                raise ValueError("This interaction identifier is already assigned to another question.")
            existing["is_new"] = False
            return existing
        conn.execute("""
            INSERT INTO reading_interactions (
                interaction_id, book_id, session_date, current_page, question,
                answer, context_pages_json, knowledge_capture_json, status,
                error_message, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, '', ?, '{}', 'pending', NULL, ?, ?)
        """, (
            interaction_id, book_id, session_date, current_page, question,
            json.dumps(sorted(set(context_pages))), now, now,
        ))
        conn.commit()
        interaction = _get_interaction(conn, interaction_id)

    # The ledger row is committed above before Semantica preflight. If the
    # installation is unavailable, the question remains recorded and no
    # paid Sarvam request is sent.
    try:
        semantica = semantica or prepare_semantica()
    except Exception as error:
        with _connect() as conn:
            conn.execute(
                "UPDATE reading_interactions SET status = 'graph_pending', error_message = ?, updated_at = ? WHERE interaction_id = ?",
                (f"Semantica preflight failed: {error}"[:1000], _now(), interaction_id),
            )
            conn.commit()
        raise

    # Persist the reader-authored question before calling Sarvam. A provider
    # error therefore cannot erase the question or the reading-session trace.
    book_node = _book_node(book)
    session_node = _session_node(book_id, session_date)
    question_node = _question_node(interaction)
    nodes = [book_node, session_node, question_node]
    edges = [
        _edge(book_id, book_node["node_id"], session_node["node_id"], "HAS_READING_SESSION", interaction_id, verification_status="reader_authored", metadata={"session_date": session_date}, identity_key=f"session:{session_date}", edge_source_type="reader_session", edge_source_id=session_date),
        _edge(book_id, session_node["node_id"], question_node["node_id"], "INCLUDES_QUESTION", interaction_id, page_number=current_page, evidence_text=question, verification_status="reader_authored"),
    ]
    _semantica_commit(nodes, edges, semantica)
    interaction["is_new"] = True
    interaction["_semantica"] = semantica
    return interaction


def _valid_evidence(items: Any, page_texts: dict[int, str]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    accepted: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        try:
            page = int(item.get("page_number"))
        except (TypeError, ValueError):
            continue
        quote = str(item.get("quote") or "").strip()
        if page not in page_texts or not _quote_matches(page_texts[page], quote):
            continue
        key = (page, _normalise(quote))
        if key in seen:
            continue
        seen.add(key)
        accepted.append({"page_number": page, "quote": quote[:500]})
    return accepted


def _record_node_interaction(conn: sqlite3.Connection, node_id: str, interaction_id: str) -> None:
    row = conn.execute(
        "SELECT metadata_json FROM knowledge_graph_nodes WHERE node_id = ?",
        (node_id,),
    ).fetchone()
    if not row:
        return
    metadata = _decode_json(row["metadata_json"], {})
    ids = list(metadata.get("reader_interaction_ids") or [])
    if interaction_id not in ids:
        ids.append(interaction_id)
    metadata["reader_interaction_ids"] = ids[-50:]
    conn.execute(
        "UPDATE knowledge_graph_nodes SET metadata_json = ?, updated_at = ? WHERE node_id = ?",
        (json.dumps(metadata, ensure_ascii=False), _now(), node_id),
    )


def save_answer(
    interaction_id: str,
    answer: str,
    knowledge_capture: dict[str, Any],
) -> None:
    initialize_reading_memory_tables()
    with _connect() as conn:
        cursor = conn.execute("""
            UPDATE reading_interactions
            SET answer = ?, knowledge_capture_json = ?, status = 'graph_pending',
                error_message = NULL, updated_at = ?
            WHERE interaction_id = ?
        """, (
            str(answer), json.dumps(knowledge_capture, ensure_ascii=False), _now(), interaction_id,
        ))
        if cursor.rowcount != 1:
            raise ValueError("Reading interaction was not found while saving its answer.")
        conn.commit()


def mark_interaction_failed(interaction_id: str, error_message: str) -> None:
    initialize_reading_memory_tables()
    with _connect() as conn:
        conn.execute("""
            UPDATE reading_interactions SET status = 'failed', error_message = ?, updated_at = ?
            WHERE interaction_id = ? AND status = 'pending'
        """, (str(error_message)[:1000], _now(), interaction_id))
        conn.commit()


def mark_graph_pending_error(interaction_id: str, error_message: str) -> None:
    initialize_reading_memory_tables()
    with _connect() as conn:
        conn.execute("""
            UPDATE reading_interactions SET status = 'graph_pending', error_message = ?, updated_at = ?
            WHERE interaction_id = ?
        """, (str(error_message)[:1000], _now(), interaction_id))
        conn.commit()


def persist_answer_graph(
    interaction_id: str,
    page_texts: dict[int, str],
    semantica: tuple[Any, Any, Any] | None = None,
) -> dict[str, Any]:
    initialize_reading_memory_tables()
    if semantica is None:
        semantica = prepare_semantica()
    with _connect() as conn:
        interaction = _get_interaction(conn, interaction_id)
    if not interaction or not interaction.get("answer"):
        raise ValueError("A completed answer is required before graph projection.")

    book_id = interaction["book_id"]
    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found for reading-memory graph projection.")
    capture = interaction.get("knowledge_capture") or {}
    if not isinstance(capture, dict):
        capture = {}

    book_node = _book_node(book)
    session_node = _session_node(book_id, interaction["session_date"])
    question_node = _question_node(interaction)
    answer_node = _answer_node(interaction, interaction["answer"])
    nodes: dict[str, dict[str, Any]] = {
        item["node_id"]: item for item in [book_node, session_node, question_node, answer_node]
    }
    edges: dict[str, dict[str, Any]] = {}

    edges_list = [
        _edge(book_id, book_node["node_id"], session_node["node_id"], "HAS_READING_SESSION", interaction_id, verification_status="reader_authored", metadata={"session_date": interaction["session_date"]}, identity_key=f"session:{interaction['session_date']}", edge_source_type="reader_session", edge_source_id=interaction["session_date"]),
        _edge(book_id, session_node["node_id"], question_node["node_id"], "INCLUDES_QUESTION", interaction_id, page_number=interaction.get("current_page"), evidence_text=interaction["question"], verification_status="reader_authored"),
        _edge(book_id, question_node["node_id"], answer_node["node_id"], "ANSWERED_BY", interaction_id, page_number=interaction.get("current_page"), evidence_text=interaction["answer"][:1000], verification_status="model_generated", metadata={"provider": "sarvam"}),
    ]

    page_nodes: dict[int, dict[str, Any]] = {}
    concept_nodes_by_name: dict[str, dict[str, Any]] = {}
    accepted_concepts = 0
    accepted_insights = 0
    accepted_connections = 0

    for item in (capture.get("concepts") or [])[:12]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        category = str(item.get("category") or "CONCEPT").strip().upper()
        if not name or len(name) > 100 or category not in _ALLOWED_ENTITY_TYPES:
            continue
        if not any(ch.isalpha() for ch in name):
            continue
        origin = str(item.get("origin") or "mentor_synthesis").strip().lower()
        if origin not in {"book", "reader_question", "mentor_synthesis"}:
            origin = "mentor_synthesis"
        evidence = _valid_evidence(item.get("evidence"), page_texts)
        concept_node_id = _concept_id(f"{book_id}:{category}:{name}")
        concept_node = {
            "node_id": concept_node_id,
            "book_id": book_id,
            "node_type": "concept",
            "label": name,
            "page_number": evidence[0]["page_number"] if evidence else None,
            "source_type": "sarvam_reading_memory",
            "source_id": interaction_id,
            "excerpt": str(item.get("description") or "")[:1200] or None,
            "extraction_method": "sarvam_105b_structured_chat",
            "confidence": None,
            "verification_status": "suggested",
            "metadata": {
                "entity_type": category,
                "origin": origin,
                "description": str(item.get("description") or "")[:600],
                "evidence_pages": sorted({entry["page_number"] for entry in evidence}),
                "evidence_quotes": evidence,
                "interaction_id": interaction_id,
                "reader_interaction_ids": [interaction_id],
                "session_date": interaction["session_date"],
                "interaction_page": interaction.get("current_page"),
            },
        }
        nodes[concept_node_id] = concept_node
        concept_nodes_by_name[_normalise(name)] = concept_node
        accepted_concepts += 1
        for evidence_item in evidence:
            page_number = evidence_item["page_number"]
            page_node = page_nodes.setdefault(page_number, _page_node(book_id, page_number, page_texts[page_number]))
            edges_list.append(_edge(
                book_id, concept_node_id, page_node["node_id"], "GROUNDED_IN", interaction_id,
                page_number=page_number, evidence_text=evidence_item["quote"],
                verification_status="source_grounded",
                metadata={"evidence_quote_verified": True, "origin": origin},
            ))
        edges_list.append(_edge(
            book_id, question_node["node_id"], concept_node_id, "ASKS_ABOUT", interaction_id,
            page_number=interaction.get("current_page"), evidence_text=interaction["question"],
            verification_status="suggested", metadata={"origin": "reader_question"},
        ))
        edges_list.append(_edge(
            book_id, answer_node["node_id"], concept_node_id, "EXPLAINS", interaction_id,
            page_number=interaction.get("current_page"), evidence_text=str(item.get("description") or "")[:500],
            verification_status="suggested", metadata={"origin": origin},
        ))

    insight_nodes: list[dict[str, Any]] = []
    for index, item in enumerate((capture.get("insights") or [])[:5]):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text or len(text) > 1200:
            continue
        evidence = _valid_evidence(item.get("evidence"), page_texts)
        digest = uuid.uuid5(uuid.NAMESPACE_URL, f"canyet:reading-insight:{interaction_id}:{index}:{_normalise(text)}").hex
        insight = {
            "node_id": f"kg-reading-insight-{digest}",
            "book_id": book_id,
            "node_type": "insight",
            "label": text[:120],
            "page_number": evidence[0]["page_number"] if evidence else None,
            "source_type": "sarvam_reading_memory",
            "source_id": interaction_id,
            "excerpt": text,
            "extraction_method": "sarvam_105b_structured_chat",
            "confidence": None,
            "verification_status": "suggested",
            "metadata": {
                "interaction_id": interaction_id,
                "session_date": interaction["session_date"],
                "evidence_pages": sorted({entry["page_number"] for entry in evidence}),
                "evidence_quotes": evidence,
                "interaction_page": interaction.get("current_page"),
            },
        }
        nodes[insight["node_id"]] = insight
        insight_nodes.append(insight)
        accepted_insights += 1
        edges_list.append(_edge(
            book_id, answer_node["node_id"], insight["node_id"], "CONTAINS_INSIGHT", interaction_id,
            page_number=insight.get("page_number"), evidence_text=text[:500],
            verification_status="suggested",
        ))
        for evidence_item in evidence:
            page_number = evidence_item["page_number"]
            page_node = page_nodes.setdefault(page_number, _page_node(book_id, page_number, page_texts[page_number]))
            edges_list.append(_edge(
                book_id, insight["node_id"], page_node["node_id"], "GROUNDED_IN", interaction_id,
                page_number=page_number, evidence_text=evidence_item["quote"],
                verification_status="source_grounded",
                metadata={"evidence_quote_verified": True},
            ))

    # Make previously captured concepts available as graph endpoints so a
    # new reading turn can connect to ideas from earlier questions/sessions.
    with _connect() as conn:
        existing_rows = conn.execute(
            """SELECT * FROM knowledge_graph_nodes
               WHERE book_id = ? AND node_type = 'concept' AND active = 1""",
            (book_id,),
        ).fetchall()
    for row in existing_rows:
        existing = dict(row)
        metadata = _decode_json(existing.pop("metadata_json", "{}"), {})
        existing["metadata"] = metadata
        key = _normalise(str(existing.get("label") or ""))
        if key and key not in concept_nodes_by_name:
            concept_nodes_by_name[key] = existing
            nodes[existing["node_id"]] = existing

    for item in (capture.get("connections") or [])[:10]:
        if not isinstance(item, dict):
            continue
        source_name = str(item.get("source") or "").strip()
        target_name = str(item.get("target") or "").strip()
        source_node = concept_nodes_by_name.get(_normalise(source_name))
        target_node = concept_nodes_by_name.get(_normalise(target_name))
        relation_type = str(item.get("relationship_type") or "RELATED_TO").strip().upper()
        classification = str(item.get("classification") or "INTERPRETATION").strip().upper()
        if not source_node or not target_node or source_node["node_id"] == target_node["node_id"]:
            continue
        if relation_type not in RELATION_TYPES:
            relation_type = "RELATED_TO"
        if classification not in CLASSIFICATIONS:
            classification = "INTERPRETATION"
        evidence = _valid_evidence(item.get("evidence"), page_texts)
        if classification == "EXPLICIT":
            direct_quote = any(
                _normalise(source_name) in _normalise(entry["quote"])
                and _normalise(target_name) in _normalise(entry["quote"])
                and bool(_find_relation_evidence(
                    page_texts[entry["page_number"]], source_name, target_name
                ))
                for entry in evidence
            )
            if not direct_quote:
                classification = "INTERPRETATION"
        source_pages = set(source_node.get("metadata", {}).get("evidence_pages", []))
        target_pages = set(target_node.get("metadata", {}).get("evidence_pages", []))
        if evidence:
            page_numbers = sorted({entry["page_number"] for entry in evidence})
            evidence_basis = "verified_connection_quote"
        elif classification == "INTERPRETATION":
            # Interpretive links describe the reader's evolving understanding.
            # They may connect existing concepts without claiming that the book
            # states the relationship. Preserve endpoint page evidence where it
            # exists; otherwise keep the interaction provenance without a page.
            page_numbers = sorted(source_pages | target_pages)
            evidence_basis = (
                "endpoint_page_provenance" if page_numbers
                else "reader_interaction_synthesis"
            )
        else:
            # Explicit relationships still require a verified direct quotation.
            continue
        explanation = str(item.get("explanation") or "").strip()[:1000]
        edges_list.append(_edge(
            book_id, source_node["node_id"], target_node["node_id"], relation_type,
            interaction_id, page_number=page_numbers[0] if page_numbers else None,
            evidence_text="\n".join(entry["quote"] for entry in evidence)[:1200] or explanation,
            verification_status="suggested",
            metadata={
                "classification": classification,
                "explanation": explanation,
                "evidence_basis": evidence_basis,
                "source_evidence_pages": sorted(source_pages),
                "target_evidence_pages": sorted(target_pages),
                "evidence_pages": page_numbers,
                "evidence_quotes": evidence,
                "source_concept_origin": source_node.get("metadata", {}).get("origin"),
                "target_concept_origin": target_node.get("metadata", {}).get("origin"),
                "provider": "sarvam",
                "requires_reader_review": True,
                "interaction_id": interaction_id,
            },
        ))
        accepted_connections += 1

    for page_number, page_text in page_texts.items():
        if not page_text.strip():
            continue
        page_nodes.setdefault(page_number, _page_node(book_id, page_number, page_text))
    for page_node in page_nodes.values():
        nodes[page_node["node_id"]] = page_node
        if page_node["page_number"] == interaction.get("current_page"):
            edges_list.append(_edge(
                book_id, question_node["node_id"], page_node["node_id"],
                "ASKED_WHILE_READING", interaction_id,
                page_number=page_node["page_number"],
                evidence_text=interaction["question"],
                verification_status="reader_authored",
            ))
        else:
            edges_list.append(_edge(
                book_id, question_node["node_id"], page_node["node_id"],
                "CONTEXT_RETRIEVED_FROM", interaction_id,
                page_number=page_node["page_number"],
                evidence_text=page_node.get("excerpt"),
                verification_status="source_grounded",
                metadata={"retrieval_method": "same_book_lexical_context"},
            ))
        edges_list.append(_edge(
            book_id, answer_node["node_id"], page_node["node_id"],
            "CONTEXTUALIZED_BY", interaction_id,
            page_number=page_node["page_number"],
            evidence_text=page_node.get("excerpt"),
            verification_status="source_grounded",
        ))
        contains = _edge(
            book_id, book_node["node_id"], page_node["node_id"], "CONTAINS",
            interaction_id, page_number=page_node["page_number"],
            evidence_text=page_node.get("excerpt"), verification_status="source_grounded",
            identity_key=f"page:{page_node['page_number']}",
            edge_source_type="ocr_page", edge_source_id=str(page_node["page_number"]),
        )
        edges_list.append(contains)

    for edge in edges_list:
        edges[edge["edge_id"]] = edge

    # Preserve evidence and source provenance when a concept already exists
    # from a document-level Sarvam/Semantica extraction.
    _make_semantica_graph(list(nodes.values()), list(edges.values()), *semantica)
    with _connect() as conn:
        for node in nodes.values():
            existing = conn.execute(
                "SELECT metadata_json, source_type, source_id, excerpt, extraction_method, confidence, verification_status FROM knowledge_graph_nodes WHERE node_id = ?",
                (node["node_id"],),
            ).fetchone()
            if node["node_type"] == "concept" and existing:
                metadata = _decode_json(existing["metadata_json"], {})
                incoming_metadata = node.get("metadata") or {}
                previous_pages = list(metadata.get("evidence_pages") or [])
                incoming_pages = list(incoming_metadata.get("evidence_pages") or [])
                previous_quotes = list(metadata.get("evidence_quotes") or [])
                incoming_quotes = list(incoming_metadata.get("evidence_quotes") or [])
                metadata.update(incoming_metadata)
                metadata["evidence_pages"] = sorted({int(page) for page in previous_pages + incoming_pages})
                merged_quotes = []
                seen_quotes = set()
                for quote_item in previous_quotes + incoming_quotes:
                    if not isinstance(quote_item, dict):
                        continue
                    quote_key = (quote_item.get("page_number"), _normalise(str(quote_item.get("quote") or "")))
                    if quote_key not in seen_quotes:
                        seen_quotes.add(quote_key)
                        merged_quotes.append(quote_item)
                metadata["evidence_quotes"] = merged_quotes
                metadata.setdefault("reader_interaction_ids", [])
                if interaction_id not in metadata["reader_interaction_ids"]:
                    metadata["reader_interaction_ids"] = (metadata["reader_interaction_ids"] + [interaction_id])[-50:]
                conn.execute(
                    "UPDATE knowledge_graph_nodes SET metadata_json = ?, updated_at = ? WHERE node_id = ?",
                    (json.dumps(metadata, ensure_ascii=False), _now(), node["node_id"]),
                )
            else:
                _upsert_node(conn, node)
        for edge in edges.values():
            _upsert_edge(conn, edge)
        conn.execute(
            "UPDATE reading_interactions SET status = 'graph_saved', error_message = NULL, updated_at = ? WHERE interaction_id = ?",
            (_now(), interaction_id),
        )
        conn.commit()

    return {
        "success": True,
        "interaction_id": interaction_id,
        "nodes_added_or_updated": len(nodes),
        "edges_added_or_updated": len(edges),
        "concepts_saved": accepted_concepts,
        "insights_saved": accepted_insights,
        "connections_saved": accepted_connections,
        "semantica": "GraphBuilder",
    }



def get_interaction(interaction_id: str) -> dict[str, Any] | None:
    initialize_reading_memory_tables()
    with _connect() as conn:
        return _get_interaction(conn, interaction_id)

def get_recent_reading_trail(book_id: str, *, exclude_interaction_id: str | None = None, limit: int = 6) -> str:
    initialize_reading_memory_tables()
    limit = max(1, min(int(limit), 12))
    with _connect() as conn:
        rows = conn.execute(
            """SELECT interaction_id, session_date, current_page, question, answer, knowledge_capture_json
               FROM reading_interactions
               WHERE book_id = ? AND status = 'graph_saved' AND answer <> ''
               ORDER BY created_at DESC LIMIT ?""",
            (book_id, limit + (1 if exclude_interaction_id else 0)),
        ).fetchall()
    blocks: list[str] = []
    for row in rows:
        if exclude_interaction_id and row["interaction_id"] == exclude_interaction_id:
            continue
        capture = _decode_json(row["knowledge_capture_json"], {})
        concepts = [str(item.get("name") or "") for item in (capture.get("concepts") or []) if isinstance(item, dict)]
        page = f"Page {row['current_page']}" if row["current_page"] else "page not recorded"
        blocks.append(
            f"[{row['session_date']} · {page}] Reader question: {row['question'][:450]}\n"
            f"Prior answer summary: {str(row['answer'] or '')[:650]}\n"
            f"Previously captured concepts: {', '.join(concepts[:8]) or 'none'}"
        )
        if len(blocks) >= limit:
            break
    return "\n\n".join(reversed(blocks))


def list_interactions(book_id: str, session_date: str | None = None, limit: int = 100) -> dict[str, Any]:
    initialize_reading_memory_tables()
    if not get_book(book_id):
        raise ValueError("Book not found.")
    limit = max(1, min(int(limit), 250))
    query = "SELECT * FROM reading_interactions WHERE book_id = ?"
    params: list[Any] = [book_id]
    if session_date:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", session_date):
            raise ValueError("session_date must use YYYY-MM-DD format.")
        query += " AND session_date = ?"
        params.append(session_date)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()
    interactions = []
    for row in rows:
        item = dict(row)
        item["context_pages"] = _decode_json(item.pop("context_pages_json", "[]"), [])
        item["knowledge_capture"] = _decode_json(item.pop("knowledge_capture_json", "{}"), {})
        item.pop("error_message", None)
        interactions.append(item)
    return {
        "success": True,
        "book_id": book_id,
        "session_date": session_date,
        "interaction_count": len(interactions),
        "interactions": interactions,
    }
