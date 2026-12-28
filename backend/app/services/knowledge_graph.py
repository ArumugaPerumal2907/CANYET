from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import sqlite3
from contextlib import contextmanager
import uuid
from datetime import datetime, timezone
from html import unescape
from typing import Any, Iterator

from app.services.library import DB_PATH, get_book

MAX_SOURCE_CHARS = 6000
MAX_GRAPH_SOURCES = 200

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Yield a row-enabled SQLite connection and always close its handle.

    sqlite3.Connection's built-in context manager commits or rolls back but
    does not close the connection. Explicit closure is important on Windows,
    where open handles prevent temporary database cleanup and file replacement.
    """
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def _stable_id(kind: str, value: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"canyet:{kind}:{value}").hex

def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()

def _concept_id(value: str) -> str:
    digest = hashlib.sha256(_normalise(value).encode("utf-8")).hexdigest()[:24]
    return f"kg-concept-{digest}"

# Semantic entity categories, not only conventional English NER categories.
_ALLOWED_ENTITY_TYPES = {
    "PERSON", "ORG", "ORGANIZATION", "GPE", "LOC", "LOCATION", "DATE",
    "TIME", "MONEY", "PERCENT", "QUANTITY", "CARDINAL", "ORDINAL", "FAC",
    "FACILITY", "PRODUCT", "EVENT", "WORK_OF_ART", "LAW", "LANGUAGE", "NORP",
    "CONCEPT", "THEORY", "METHOD", "PRINCIPLE", "TECHNOLOGY", "DISCIPLINE",
    "PROCESS", "SKILL", "TOPIC", "STRATEGY", "SYSTEM", "MODEL", "FRAMEWORK",
    "VALUE", "BELIEF", "IDEA", "PHENOMENON", "ORGANISM", "MATERIAL",
}

_GENERIC_ENTITY_LABELS = {
    "the", "a", "an", "this", "that", "these", "those", "he", "she", "it",
    "they", "we", "you", "i", "something", "anything", "everything",
}

# Constrained vocabulary for propositions extracted from source text.
# Board-authored links have a separate ontology and are not written here.
_ALLOWED_RELATION_TYPES = {
    "CAUSES", "INFLUENCES", "SHAPES", "AFFECTS", "LEADS_TO", "RESULTS_IN",
    "SUPPORTS", "CHALLENGES", "CONTRADICTS", "BUILDS_ON", "INSPIRED_BY",
    "APPLIED_TO", "USED_FOR", "PART_OF", "HAS_PROPERTY", "DEFINED_AS",
    "EXAMPLE_OF", "COMPARED_WITH", "REQUIRES", "PRECEDES", "OCCURS_DURING",
    "ENABLES", "LIMITS", "INCREASES", "DECREASES", "DEPENDS_ON", "CREATED_BY",
    "AUTHORED_BY", "PUBLISHED_BY", "WORKS_FOR", "EMPLOYED_BY", "MEMBER_OF",
    "LOCATED_IN", "FOUNDED_BY", "BORN_IN", "DIED_IN", "HAS_DATE", "PUBLISHED_IN",
    "USES", "PRODUCES", "DEVELOPS", "DEFINES", "REPRESENTS", "CONTAINS",
}

_GENERIC_RELATION_TYPES = {
    "RELATED_TO", "RELATES_TO", "ASSOCIATED_WITH", "CONNECTED_TO",
    "HAS_RELATIONSHIP_WITH", "CO_OCCURS_WITH",
}

def _is_valid_entity(label: str, entity_type: str) -> bool:
    label = str(label or "").strip()
    entity_type = str(entity_type or "").strip().upper()
    if not label or len(label) > 140 or entity_type not in _ALLOWED_ENTITY_TYPES:
        return False
    if _normalise(label) in _GENERIC_ENTITY_LABELS:
        return False
    if len(label) < 2:
        return False
    if not any(ch.isalpha() for ch in label) and entity_type != "DATE":
        return False
    return True

def _json(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, default=str)

def initialize_graph_tables() -> None:
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_graph_nodes (
                node_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                node_type TEXT NOT NULL,
                label TEXT NOT NULL,
                page_number INTEGER,
                source_type TEXT,
                source_id TEXT,
                excerpt TEXT,
                extraction_method TEXT,
                confidence REAL,
                verification_status TEXT NOT NULL DEFAULT 'unreviewed',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_graph_edges (
                edge_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                source_node_id TEXT NOT NULL,
                target_node_id TEXT NOT NULL,
                relationship_type TEXT NOT NULL,
                source_type TEXT,
                source_id TEXT,
                page_number INTEGER,
                evidence_text TEXT,
                extraction_method TEXT,
                confidence REAL,
                verification_status TEXT NOT NULL DEFAULT 'suggested',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_nodes_book_active ON knowledge_graph_nodes(book_id, active)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_book_active ON knowledge_graph_edges(book_id, active)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_source ON knowledge_graph_edges(source_node_id)")
        conn.commit()

def _upsert_node(conn: sqlite3.Connection, node: dict[str, Any]) -> None:
    now = _now()
    conn.execute("""
        INSERT INTO knowledge_graph_nodes (
            node_id, book_id, node_type, label, page_number, source_type, source_id,
            excerpt, extraction_method, confidence, verification_status, metadata_json,
            active, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(node_id) DO UPDATE SET
            book_id=excluded.book_id, node_type=excluded.node_type, label=excluded.label,
            page_number=excluded.page_number, source_type=excluded.source_type,
            source_id=excluded.source_id, excerpt=excluded.excerpt,
            extraction_method=excluded.extraction_method, confidence=excluded.confidence,
            verification_status=excluded.verification_status,
            metadata_json=excluded.metadata_json, active=1, updated_at=excluded.updated_at
    """, (
        node["node_id"], node["book_id"], node["node_type"], node["label"],
        node.get("page_number"), node.get("source_type"), node.get("source_id"),
        node.get("excerpt"), node.get("extraction_method"), node.get("confidence"),
        node.get("verification_status", "unreviewed"), _json(node.get("metadata")), now, now,
    ))

def _upsert_edge(conn: sqlite3.Connection, edge: dict[str, Any]) -> None:
    now = _now()
    conn.execute("""
        INSERT INTO knowledge_graph_edges (
            edge_id, book_id, source_node_id, target_node_id, relationship_type,
            source_type, source_id, page_number, evidence_text, extraction_method,
            confidence, verification_status, metadata_json, active, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(edge_id) DO UPDATE SET
            book_id=excluded.book_id, source_node_id=excluded.source_node_id,
            target_node_id=excluded.target_node_id, relationship_type=excluded.relationship_type,
            source_type=excluded.source_type, source_id=excluded.source_id,
            page_number=excluded.page_number, evidence_text=excluded.evidence_text,
            extraction_method=excluded.extraction_method, confidence=excluded.confidence,
            metadata_json=excluded.metadata_json, active=1, updated_at=excluded.updated_at
    """, (
        edge["edge_id"], edge["book_id"], edge["source_node_id"], edge["target_node_id"],
        edge["relationship_type"], edge.get("source_type"), edge.get("source_id"),
        edge.get("page_number"), edge.get("evidence_text"), edge.get("extraction_method"),
        edge.get("confidence"), edge.get("verification_status", "suggested"),
        _json(edge.get("metadata")), now, now,
    ))

def _prepare_semantic_text(raw_text: str) -> tuple[str, str]:
    """Build a deterministic request-side text view; do not alter stored OCR."""
    text = str(raw_text or "")
    text = re.sub(
        r"<tr\b[^>]*>([\s\S]*?)</tr>",
        lambda match: " | ".join(
            re.sub(r"<[^>]+>", " ", cell).strip()
            for cell in re.findall(r"<t[dh]\b[^>]*>([\s\S]*?)</t[dh]>", match.group(1), re.I)
            if re.sub(r"<[^>]+>", " ", cell).strip()
        ) + "\n",
        text,
        flags=re.I,
    )
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(?:p|div|li|h[1-6]|section|article)>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    text = unicodedata.normalize("NFC", text)
    return text, "html_cleanup_nfc"

def _unicode_word_character(value: str) -> bool:
    if not value:
        return False
    category = unicodedata.category(value)
    return value == "_" or category[0] in {"L", "M", "N"} or category == "Pc"


def _literal_matches(text: str, phrase: str):
    """Yield boundary-safe, whitespace-tolerant literal matches in Unicode text."""
    source = str(text or "")
    term = str(phrase or "").strip()
    if not source or not term:
        return
    parts = [part for part in re.split(r"\s+", term) if part]
    if not parts:
        return
    expression = re.compile(r"\s+".join(re.escape(part) for part in parts), re.IGNORECASE)
    for match in expression.finditer(source):
        before = source[match.start() - 1] if match.start() else ""
        after = source[match.end()] if match.end() < len(source) else ""
        if _unicode_word_character(term[0]) and _unicode_word_character(before):
            continue
        if _unicode_word_character(term[-1]) and _unicode_word_character(after):
            continue
        yield match


def _contains_literal(text: str, phrase: str) -> bool:
    return next(_literal_matches(text, phrase), None) is not None


def _find_mention_evidence(text: str, label: str, max_chars: int = 420) -> str | None:
    """Return a source span containing a boundary-safe entity surface form."""
    source = str(text or "")
    match = next(_literal_matches(source, label), None)
    if match is None:
        return None
    index, end_index = match.start(), match.end()
    left = max(
        source.rfind("\n\n", 0, index), source.rfind(". ", 0, index),
        source.rfind("? ", 0, index), source.rfind("! ", 0, index),
    )
    right_candidates = [
        pos for pos in (
            source.find("\n\n", end_index), source.find(". ", end_index),
            source.find("? ", end_index), source.find("! ", end_index),
        ) if pos >= 0
    ]
    right = min(right_candidates) + 1 if right_candidates else len(source)
    snippet = source[max(0, left + 1):right].strip()
    if not snippet:
        snippet = source[max(0, index - 90):end_index + 90].strip()
    return snippet[:max_chars]

def _find_relation_evidence(text: str, subject: str, object_: str, max_chars: int = 560) -> str | None:
    """Require both endpoints in one source sentence or paragraph before persisting a relation."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    for paragraph in paragraphs:
        sentences = [part.strip() for part in re.split(r"(?<=[.!?।])\s+", paragraph) if part.strip()]
        candidates = [part for part in sentences if _contains_literal(part, subject) and _contains_literal(part, object_)]
        if candidates:
            return min(candidates, key=len)[:max_chars]
        # OCR line wraps often remove terminal punctuation. A short window within
        # the same paragraph is still a traceable source span; never bridge paragraphs.
        subject_match = next(_literal_matches(paragraph, subject), None)
        object_match = next(_literal_matches(paragraph, object_), None)
        if subject_match and object_match:
            si, se = subject_match.start(), subject_match.end()
            oi, oe = object_match.start(), object_match.end()
            if abs(si - oi) <= 260:
                between_start = min(se, oe)
                between_end = max(si, oi)
                between = paragraph[between_start:between_end]
                if re.search(r"[.!?।]", between):
                    continue
                left = max(0, min(si, oi) - 110)
                right = min(len(paragraph), max(se, oe) + 110)
                excerpt = paragraph[left:right].strip()
                if _contains_literal(excerpt, subject) and _contains_literal(excerpt, object_):
                    return excerpt[:max_chars]
    return None

def _collect_sources(
    conn: sqlite3.Connection,
    book_id: str,
    max_sources: int,
    include_notes: bool,
    include_bookmarks: bool,
) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    pages = conn.execute("""
        SELECT page_number, content FROM pages
        WHERE book_id = ? AND content IS NOT NULL AND TRIM(content) <> ''
        ORDER BY page_number
    """, (book_id,)).fetchall()
    for row in pages:
        text = str(row["content"] or "").strip()
        if text:
            sources.append({"source_type": "ocr_page", "source_id": str(row["page_number"]), "node_type": "passage", "label": f"Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})

    if include_notes:
        try:
            notes = conn.execute("SELECT id, page_number, content FROM reader_notes WHERE book_id = ? ORDER BY id", (book_id,)).fetchall()
            for row in notes:
                text = str(row["content"] or "").strip()
                if text:
                    sources.append({"source_type": "reader_note", "source_id": str(row["id"]), "node_type": "note", "label": f"Reader note · Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})
        except sqlite3.OperationalError:
            pass

    if include_bookmarks:
        try:
            bookmarks = conn.execute("SELECT id, page_number, selected_text FROM reader_bookmarks WHERE book_id = ? ORDER BY id", (book_id,)).fetchall()
            for row in bookmarks:
                text = str(row["selected_text"] or "").strip()
                if text:
                    sources.append({"source_type": "bookmark", "source_id": str(row["id"]), "node_type": "bookmark", "label": f"Bookmark · Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})
        except sqlite3.OperationalError:
            pass
    return sources[:max_sources]

def _get_board_referenced_node_ids(
    conn: sqlite3.Connection,
    book_id: str | None = None,
) -> set[str]:
    """Return graph nodes still referenced by reader-authored Blackboard data."""
    referenced: set[str] = set()
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }

    if "knowledge_board_cards" in tables:
        query = """
            SELECT DISTINCT n.node_id
            FROM knowledge_board_cards AS c
            JOIN knowledge_graph_nodes AS n ON n.node_id = c.source_node_id
            WHERE c.source_node_id IS NOT NULL
        """
        params: tuple[Any, ...] = ()
        if book_id is not None:
            query += " AND n.book_id = ?"
            params = (book_id,)
        referenced.update(row[0] for row in conn.execute(query, params).fetchall())

    if "knowledge_board_links" in tables:
        for column in ("source_ref", "target_ref"):
            query = f"""
                SELECT DISTINCT n.node_id
                FROM knowledge_board_links AS l
                JOIN knowledge_graph_nodes AS n
                  ON n.node_id = SUBSTR(l.{column}, 4)
                WHERE l.{column} LIKE 'kg:%'
            """
            params = ()
            if book_id is not None:
                query += " AND n.book_id = ?"
                params = (book_id,)
            referenced.update(row[0] for row in conn.execute(query, params).fetchall())

    return referenced


def deactivate_stale_graph_records(
    conn: sqlite3.Connection,
    book_id: str,
) -> set[str]:
    """Deactivate stale suggestions but retain user-confirmed and Blackboard-linked data."""
    board_node_ids = _get_board_referenced_node_ids(conn, book_id)

    if board_node_ids:
        placeholders = ",".join("?" for _ in board_node_ids)
        values = tuple(board_node_ids)
        conn.execute(
            f"""UPDATE knowledge_graph_edges
                SET active = 0, updated_at = ?
                WHERE book_id = ? AND active = 1
                  AND verification_status <> 'user_confirmed'
                  AND source_node_id NOT IN ({placeholders})
                  AND target_node_id NOT IN ({placeholders})""",
            (_now(), book_id, *values, *values),
        )
        conn.execute(
            f"UPDATE knowledge_graph_nodes SET active = 1, updated_at = ? "
            f"WHERE node_id IN ({placeholders})",
            (_now(), *values),
        )
    else:
        conn.execute(
            """UPDATE knowledge_graph_edges SET active = 0, updated_at = ?
               WHERE book_id = ? AND active = 1
                 AND verification_status <> 'user_confirmed'""",
            (_now(), book_id),
        )

    protected_node_ids = set(board_node_ids)
    rows = conn.execute(
        """SELECT source_node_id, target_node_id
           FROM knowledge_graph_edges WHERE book_id = ? AND active = 1""",
        (book_id,),
    ).fetchall()
    for row in rows:
        protected_node_ids.add(row["source_node_id"])
        protected_node_ids.add(row["target_node_id"])

    if protected_node_ids:
        placeholders = ",".join("?" for _ in protected_node_ids)
        conn.execute(
            f"""UPDATE knowledge_graph_nodes SET active = 0, updated_at = ?
                WHERE book_id = ? AND node_type <> 'book'
                  AND node_id NOT IN ({placeholders})""",
            (_now(), book_id, *protected_node_ids),
        )
    else:
        conn.execute(
            """UPDATE knowledge_graph_nodes SET active = 0, updated_at = ?
               WHERE book_id = ? AND node_type <> 'book'""",
            (_now(), book_id),
        )

    return protected_node_ids


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    raw = item.pop("metadata_json", "{}")
    try:
        item["metadata"] = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        item["metadata"] = {}
    return item

def get_graph(book_id: str | None = None) -> dict[str, Any]:
    initialize_graph_tables()
    with _connect() as conn:
        if book_id:
            edge_rows = conn.execute("SELECT * FROM knowledge_graph_edges WHERE book_id = ? AND active = 1 ORDER BY updated_at DESC", (book_id,)).fetchall()
            node_ids = {_stable_id("book", book_id)}
        else:
            edge_rows = conn.execute("SELECT * FROM knowledge_graph_edges WHERE active = 1 ORDER BY updated_at DESC").fetchall()
            node_ids = {row["node_id"] for row in conn.execute("SELECT node_id FROM knowledge_graph_nodes WHERE node_type = 'book' AND active = 1").fetchall()}
        for edge in edge_rows:
            node_ids.add(edge["source_node_id"])
            node_ids.add(edge["target_node_id"])
        node_ids.update(_get_board_referenced_node_ids(conn, book_id))
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            node_rows = conn.execute(f"SELECT * FROM knowledge_graph_nodes WHERE node_id IN ({placeholders})", tuple(node_ids)).fetchall()
        else:
            node_rows = []
    nodes = [_row_to_dict(row) for row in node_rows]
    edges = [_row_to_dict(row) for row in edge_rows]
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "book_count": len({node["book_id"] for node in nodes if node["node_type"] == "book"}),
            "suggested_relationships": sum(1 for edge in edges if edge["verification_status"] == "suggested" and edge["relationship_type"] not in {"MENTIONS", "CONTAINS"}),
            "confirmed_relationships": sum(1 for edge in edges if edge["verification_status"] == "user_confirmed" and edge["relationship_type"] not in {"MENTIONS", "CONTAINS"}),
            "source_mentions": sum(1 for edge in edges if edge["relationship_type"] == "MENTIONS"),
            "structural_links": sum(1 for edge in edges if edge["relationship_type"] == "CONTAINS"),
        },
    }

def confirm_relationship(edge_id: str) -> bool:
    initialize_graph_tables()
    with _connect() as conn:
        cursor = conn.execute("UPDATE knowledge_graph_edges SET verification_status = 'user_confirmed', updated_at = ? WHERE edge_id = ? AND active = 1", (_now(), edge_id))
        conn.commit()
        return cursor.rowcount > 0

def delete_relationship(edge_id: str) -> bool:
    initialize_graph_tables()
    with _connect() as conn:
        cursor = conn.execute("UPDATE knowledge_graph_edges SET active = 0, updated_at = ? WHERE edge_id = ? AND active = 1", (_now(), edge_id))
        conn.commit()
        return cursor.rowcount > 0
