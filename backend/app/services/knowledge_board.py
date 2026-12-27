from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.services.library import DB_PATH
from app.services.knowledge_graph import get_graph, initialize_graph_tables

# Day 3 is a local, single-reader prototype. Keep the owner boundary explicit;
# replace this constant with the authenticated user id before multi-user release.
LOCAL_OWNER_ID = "local-reader"

CARD_TYPES = {
    "note", "question", "insight", "hypothesis", "concept", "project", "decision"
}
RELATION_TYPES = {
    "BUILDS_ON", "CONTRADICTS", "INSPIRED_BY", "APPLIED_TO",
    "REVISITS", "SUPPORTS", "CHALLENGES", "RELATED_TO"
}
CARD_COLORS = {"sage", "cream", "yellow", "blue", "lavender", "rose"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_board_tables() -> None:
    initialize_graph_tables()
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_board_cards (
                card_id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                book_id TEXT,
                source_node_id TEXT,
                page_number INTEGER,
                card_type TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                color TEXT NOT NULL DEFAULT 'yellow',
                x REAL NOT NULL DEFAULT 40,
                y REAL NOT NULL DEFAULT 40,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_board_links (
                link_id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                target_ref TEXT NOT NULL,
                relationship_type TEXT NOT NULL,
                rationale TEXT NOT NULL DEFAULT '',
                verification_status TEXT NOT NULL DEFAULT 'user_confirmed',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(owner_id, source_ref, target_ref, relationship_type)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_board_positions (
                owner_id TEXT NOT NULL,
                node_ref TEXT NOT NULL,
                x REAL NOT NULL,
                y REAL NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(owner_id, node_ref)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_board_cards_owner ON knowledge_board_cards(owner_id, updated_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_board_links_owner ON knowledge_board_links(owner_id, created_at)")
        conn.commit()


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _valid_node_ref(conn: sqlite3.Connection, node_ref: str) -> bool:
    if node_ref.startswith("kg:"):
        node_id = node_ref[3:]
        found = conn.execute(
            "SELECT 1 FROM knowledge_graph_nodes WHERE node_id = ? AND active = 1",
            (node_id,),
        ).fetchone()
        return found is not None
    if node_ref.startswith("card:"):
        card_id = node_ref[5:]
        found = conn.execute(
            "SELECT 1 FROM knowledge_board_cards WHERE card_id = ? AND owner_id = ?",
            (card_id, LOCAL_OWNER_ID),
        ).fetchone()
        return found is not None
    return False


def get_board(book_id: str | None = None) -> dict[str, Any]:
    initialize_board_tables()
    graph = get_graph(book_id)
    with _connect() as conn:
        if book_id:
            card_rows = conn.execute("""
                SELECT * FROM knowledge_board_cards
                WHERE owner_id = ? AND (book_id = ? OR book_id IS NULL)
                ORDER BY created_at
            """, (LOCAL_OWNER_ID, book_id)).fetchall()
        else:
            card_rows = conn.execute("""
                SELECT * FROM knowledge_board_cards
                WHERE owner_id = ? ORDER BY created_at
            """, (LOCAL_OWNER_ID,)).fetchall()

        link_rows = conn.execute("""
            SELECT * FROM knowledge_board_links
            WHERE owner_id = ? ORDER BY created_at
        """, (LOCAL_OWNER_ID,)).fetchall()
        position_rows = conn.execute("""
            SELECT node_ref, x, y FROM knowledge_board_positions
            WHERE owner_id = ?
        """, (LOCAL_OWNER_ID,)).fetchall()

    return {
        "success": True,
        "nodes": graph.get("nodes", []),
        "edges": graph.get("edges", []),
        "cards": [_row(item) for item in card_rows],
        "board_links": [_row(item) for item in link_rows],
        "positions": {item["node_ref"]: {"x": item["x"], "y": item["y"]} for item in position_rows},
        "stats": graph.get("stats", {}),
    }


def create_card(
    *, title: str, content: str, card_type: str, book_id: str | None = None,
    source_node_id: str | None = None, page_number: int | None = None,
    x: float = 40, y: float = 40, color: str = "yellow",
) -> dict[str, Any]:
    initialize_board_tables()
    if card_type not in CARD_TYPES:
        raise ValueError("Unsupported card type.")
    if color not in CARD_COLORS:
        raise ValueError("Unsupported card color.")
    title = title.strip()
    content = content.strip()
    if not title:
        raise ValueError("Card title is required.")
    if len(title) > 120 or len(content) > 6000:
        raise ValueError("Card title or content exceeds the allowed length.")

    card_id = uuid.uuid4().hex
    now = _now()
    with _connect() as conn:
        if source_node_id:
            source = conn.execute("""
                SELECT book_id, page_number FROM knowledge_graph_nodes
                WHERE node_id = ? AND active = 1
            """, (source_node_id,)).fetchone()
            if not source:
                raise ValueError("The selected source node is no longer available.")
            if book_id and source["book_id"] and book_id != source["book_id"]:
                raise ValueError("The selected source node belongs to a different book.")
            if page_number is not None and source["page_number"] is not None and page_number != source["page_number"]:
                raise ValueError("The selected page number does not match the source node.")
            book_id = source["book_id"] or book_id
            page_number = source["page_number"]

        conn.execute("""
            INSERT INTO knowledge_board_cards (
                card_id, owner_id, book_id, source_node_id, page_number,
                card_type, title, content, color, x, y, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            card_id, LOCAL_OWNER_ID, book_id, source_node_id, page_number,
            card_type, title, content, color, float(x), float(y), now, now,
        ))
        conn.commit()
        result = conn.execute("SELECT * FROM knowledge_board_cards WHERE card_id = ?", (card_id,)).fetchone()
    return _row(result)


def update_card(card_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
    initialize_board_tables()
    allowed = {"title", "content", "card_type", "color"}
    payload = {key: value for key, value in changes.items() if key in allowed and value is not None}
    if not payload:
        with _connect() as conn:
            row = conn.execute("SELECT * FROM knowledge_board_cards WHERE card_id=? AND owner_id=?", (card_id, LOCAL_OWNER_ID)).fetchone()
        return _row(row) if row else None
    if "card_type" in payload and payload["card_type"] not in CARD_TYPES:
        raise ValueError("Unsupported card type.")
    if "color" in payload and payload["color"] not in CARD_COLORS:
        raise ValueError("Unsupported card color.")
    if "title" in payload:
        payload["title"] = str(payload["title"]).strip()
        if not payload["title"] or len(payload["title"]) > 120:
            raise ValueError("Card title must contain 1–120 characters.")
    if "content" in payload and len(str(payload["content"])) > 6000:
        raise ValueError("Card content must be 6000 characters or fewer.")

    assignments = ", ".join(f"{key} = ?" for key in payload)
    values = list(payload.values()) + [_now(), card_id, LOCAL_OWNER_ID]
    with _connect() as conn:
        cursor = conn.execute(
            f"UPDATE knowledge_board_cards SET {assignments}, updated_at = ? WHERE card_id = ? AND owner_id = ?",
            values,
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM knowledge_board_cards WHERE card_id=?", (card_id,)).fetchone()
    return _row(row)


def delete_card(card_id: str) -> bool:
    initialize_board_tables()
    with _connect() as conn:
        cursor = conn.execute(
            "DELETE FROM knowledge_board_cards WHERE card_id = ? AND owner_id = ?",
            (card_id, LOCAL_OWNER_ID),
        )
        if cursor.rowcount:
            conn.execute("DELETE FROM knowledge_board_links WHERE owner_id=? AND (source_ref=? OR target_ref=?)", (
                LOCAL_OWNER_ID, f"card:{card_id}", f"card:{card_id}"
            ))
            conn.execute("DELETE FROM knowledge_board_positions WHERE owner_id=? AND node_ref=?", (
                LOCAL_OWNER_ID, f"card:{card_id}"
            ))
        conn.commit()
        return cursor.rowcount > 0


def create_link(source_ref: str, target_ref: str, relationship_type: str, rationale: str = "") -> dict[str, Any]:
    initialize_board_tables()
    relationship_type = relationship_type.strip().upper()
    if relationship_type not in RELATION_TYPES:
        raise ValueError("Unsupported relationship type.")
    if source_ref == target_ref:
        raise ValueError("A card cannot connect to itself.")
    rationale = rationale.strip()
    if len(rationale) < 5:
        raise ValueError("Explain why these two items are connected (at least 5 characters).")
    if len(rationale) > 1000:
        raise ValueError("Connection explanation must be 1000 characters or fewer.")
    now = _now()
    link_id = uuid.uuid4().hex
    with _connect() as conn:
        if not _valid_node_ref(conn, source_ref) or not _valid_node_ref(conn, target_ref):
            raise ValueError("One or both selected board items no longer exist.")
        try:
            conn.execute("""
                INSERT INTO knowledge_board_links (
                    link_id, owner_id, source_ref, target_ref, relationship_type,
                    rationale, verification_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'user_confirmed', ?, ?)
            """, (link_id, LOCAL_OWNER_ID, source_ref, target_ref, relationship_type, rationale, now, now))
        except sqlite3.IntegrityError:
            row = conn.execute("""
                SELECT * FROM knowledge_board_links
                WHERE owner_id=? AND source_ref=? AND target_ref=? AND relationship_type=?
            """, (LOCAL_OWNER_ID, source_ref, target_ref, relationship_type)).fetchone()
            if row:
                return _row(row)
            raise
        conn.commit()
        row = conn.execute("SELECT * FROM knowledge_board_links WHERE link_id=?", (link_id,)).fetchone()
    return _row(row)


def delete_link(link_id: str) -> bool:
    initialize_board_tables()
    with _connect() as conn:
        cursor = conn.execute(
            "DELETE FROM knowledge_board_links WHERE link_id=? AND owner_id=?",
            (link_id, LOCAL_OWNER_ID),
        )
        conn.commit()
        return cursor.rowcount > 0


def save_position(node_ref: str, x: float, y: float) -> dict[str, Any]:
    initialize_board_tables()
    if not node_ref or len(node_ref) > 180:
        raise ValueError("Invalid board item reference.")
    x = max(0.0, min(float(x), 10000.0))
    y = max(0.0, min(float(y), 10000.0))
    now = _now()
    with _connect() as conn:
        if not _valid_node_ref(conn, node_ref):
            raise ValueError("Board item no longer exists.")
        conn.execute("""
            INSERT INTO knowledge_board_positions(owner_id, node_ref, x, y, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(owner_id, node_ref) DO UPDATE SET
                x=excluded.x, y=excluded.y, updated_at=excluded.updated_at
        """, (LOCAL_OWNER_ID, node_ref, x, y, now))
        if node_ref.startswith("card:"):
            conn.execute("""
                UPDATE knowledge_board_cards SET x=?, y=?, updated_at=?
                WHERE card_id=? AND owner_id=?
            """, (x, y, now, node_ref[5:], LOCAL_OWNER_ID))
        conn.commit()
    return {"success": True, "node_ref": node_ref, "x": x, "y": y}
