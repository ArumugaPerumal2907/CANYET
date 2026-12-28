from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from app.services.library import DB_PATH
from app.services.knowledge_graph import initialize_graph_tables

CROSS_BOOK_SCOPE = "__cross_book__"
CROSS_BOOK_NODE_TYPE = "cross_book_concept"
CROSS_BOOK_SOURCE = "cross_book_index"
EXCLUDED_ENTITY_TYPES = {"DATE", "TIME", "MONEY", "PERCENT", "QUANTITY", "CARDINAL", "ORDINAL"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection and always close its file handle.

    sqlite3.Connection's built-in context manager commits/rolls back but does
    not close the connection. Explicit closure is required for Windows, where
    an open SQLite handle prevents temporary database files from being deleted.
    """
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _normalise_label(value: str) -> str:
    """Canonical Unicode/case/whitespace normalisation; no translation or stemming."""
    value = unicodedata.normalize("NFC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _cluster_id(entity_type: str, normalized_label: str) -> str:
    digest = hashlib.sha256(f"{entity_type}\0{normalized_label}".encode("utf-8")).hexdigest()[:32]
    return f"xbook-concept-{digest}"


def _edge_id(member_node_id: str, cluster_node_id: str) -> str:
    return uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"canyet:cross-book-surface-match:{member_node_id}:{cluster_node_id}",
    ).hex


def _decode_metadata(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _load_members(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT n.node_id, n.book_id, n.label, n.metadata_json,
               b.title AS book_title
        FROM knowledge_graph_nodes AS n
        INNER JOIN books AS b ON b.id = n.book_id
        WHERE n.node_type = 'concept' AND n.active = 1
        ORDER BY n.book_id, n.label
        """
    ).fetchall()

    members: list[dict[str, Any]] = []
    for row in rows:
        label = str(row["label"] or "").strip()
        metadata = _decode_metadata(row["metadata_json"])
        entity_type = str(metadata.get("entity_type") or "").strip().upper()
        normalized_label = _normalise_label(label)
        if not label or not normalized_label or not entity_type:
            continue
        if entity_type in EXCLUDED_ENTITY_TYPES:
            continue

        # A concept is eligible only when it still has at least one active,
        # source-grounded MENTIONS edge. This prevents orphaned suggestions.
        evidence_rows = conn.execute(
            """
            SELECT e.source_node_id, e.page_number, e.evidence_text,
                   s.source_type, s.label AS source_label
            FROM knowledge_graph_edges AS e
            LEFT JOIN knowledge_graph_nodes AS s ON s.node_id = e.source_node_id
            WHERE e.target_node_id = ?
              AND e.relationship_type = 'MENTIONS'
              AND e.active = 1
            ORDER BY e.page_number, e.created_at
            """,
            (row["node_id"],),
        ).fetchall()
        if not evidence_rows:
            continue

        members.append(
            {
                "node_id": str(row["node_id"]),
                "book_id": str(row["book_id"]),
                "book_title": str(row["book_title"] or "Untitled document"),
                "label": label,
                "entity_type": entity_type,
                "normalized_label": normalized_label,
                "evidence": [dict(item) for item in evidence_rows],
            }
        )
    return members


def rebuild_cross_book_index() -> dict[str, Any]:
    """Create reviewable exact-surface candidates across books, without model calls."""
    initialize_graph_tables()
    now = _now()

    with _connect() as conn:
        members = _load_members(conn)
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for member in members:
            key = (member["entity_type"], member["normalized_label"])
            groups.setdefault(key, []).append(member)

        eligible_groups = [
            (key, values)
            for key, values in groups.items()
            if len({item["book_id"] for item in values}) >= 2
        ]

        # Candidate rows are reconciled after scanning the current groups.
        # This preserves explicit dismissals (inactive suggestions) as well as
        # reader-confirmed links while retiring candidates that are now stale.
        active_candidate_links = 0
        dismissed_candidate_links = 0
        groups_written = 0
        current_candidate_ids: set[str] = set()

        for (entity_type, normalized_label), group_members in eligible_groups:
            cluster_node_id = _cluster_id(entity_type, normalized_label)
            # A stable display label is selected for reproducible results.
            display_label = sorted(item["label"] for item in group_members)[0]
            book_titles = sorted({item["book_title"] for item in group_members})
            book_ids = sorted({item["book_id"] for item in group_members})
            excerpt = (
                f"Exact normalized surface-form match found in {len(book_ids)} documents. "
                "This is a review candidate, not a claim of semantic equivalence. "
                "No synonym, translation, or cross-language inference was performed."
            )
            metadata = {
                "entity_type": entity_type,
                "normalized_label": normalized_label,
                "resolution_method": "exact_surface_normalization",
                "book_count": len(book_ids),
                "member_count": len(group_members),
                "book_titles": book_titles,
                "review_required": True,
            }
            conn.execute(
                """
                INSERT INTO knowledge_graph_nodes (
                    node_id, book_id, node_type, label, page_number, source_type,
                    source_id, excerpt, extraction_method, confidence,
                    verification_status, metadata_json, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL, 'suggested', ?, 1, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    book_id = excluded.book_id,
                    node_type = excluded.node_type,
                    label = excluded.label,
                    source_type = excluded.source_type,
                    source_id = excluded.source_id,
                    excerpt = excluded.excerpt,
                    extraction_method = excluded.extraction_method,
                    metadata_json = excluded.metadata_json,
                    active = 1,
                    updated_at = excluded.updated_at
                """,
                (
                    cluster_node_id,
                    CROSS_BOOK_SCOPE,
                    CROSS_BOOK_NODE_TYPE,
                    display_label,
                    CROSS_BOOK_SOURCE,
                    cluster_node_id,
                    excerpt,
                    "exact_surface_normalization",
                    json.dumps(metadata, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            group_active_links = 0

            for member in group_members:
                edge_id = _edge_id(member["node_id"], cluster_node_id)
                existing = conn.execute(
                    "SELECT active, verification_status FROM knowledge_graph_edges WHERE edge_id = ?",
                    (edge_id,),
                ).fetchone()
                if existing and int(existing["active"] or 0) == 0 and existing["verification_status"] != "user_confirmed":
                    dismissed_candidate_links += 1
                    continue

                edge_metadata = {
                    "resolution_method": "exact_surface_normalization",
                    "entity_type": entity_type,
                    "normalized_label": normalized_label,
                    "member_book_id": member["book_id"],
                    "member_book_title": member["book_title"],
                    "review_required": True,
                    "semantic_equivalence_asserted": False,
                }
                conn.execute(
                    """
                    INSERT INTO knowledge_graph_edges (
                        edge_id, book_id, source_node_id, target_node_id,
                        relationship_type, source_type, source_id, page_number,
                        evidence_text, extraction_method, confidence,
                        verification_status, metadata_json, active, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'SAME_SURFACE_AS', ?, ?, NULL, ?, ?, NULL, 'suggested', ?, 1, ?, ?)
                    ON CONFLICT(edge_id) DO UPDATE SET
                        book_id = excluded.book_id,
                        source_node_id = excluded.source_node_id,
                        target_node_id = excluded.target_node_id,
                        relationship_type = excluded.relationship_type,
                        source_type = excluded.source_type,
                        source_id = excluded.source_id,
                        evidence_text = excluded.evidence_text,
                        extraction_method = excluded.extraction_method,
                        metadata_json = excluded.metadata_json,
                        active = 1,
                        verification_status = CASE
                            WHEN knowledge_graph_edges.verification_status = 'user_confirmed'
                            THEN 'user_confirmed'
                            ELSE 'suggested'
                        END,
                        updated_at = excluded.updated_at
                    """,
                    (
                        edge_id,
                        CROSS_BOOK_SCOPE,
                        member["node_id"],
                        cluster_node_id,
                        CROSS_BOOK_SOURCE,
                        member["node_id"],
                        member["label"],
                        "exact_surface_normalization",
                        json.dumps(edge_metadata, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                active_candidate_links += 1
                group_active_links += 1
                current_candidate_ids.add(edge_id)

            if group_active_links:
                groups_written += 1

        if current_candidate_ids:
            placeholders = ",".join("?" for _ in current_candidate_ids)
            conn.execute(
                f"""
                UPDATE knowledge_graph_edges
                SET active = 0, updated_at = ?
                WHERE source_type = ? AND active = 1
                  AND verification_status <> 'user_confirmed'
                  AND edge_id NOT IN ({placeholders})
                """,
                (now, CROSS_BOOK_SOURCE, *sorted(current_candidate_ids)),
            )
        else:
            conn.execute(
                """
                UPDATE knowledge_graph_edges
                SET active = 0, updated_at = ?
                WHERE source_type = ? AND active = 1
                  AND verification_status <> 'user_confirmed'
                """,
                (now, CROSS_BOOK_SOURCE),
            )

        conn.execute(
            """
            UPDATE knowledge_graph_nodes
            SET active = 0, updated_at = ?
            WHERE node_type = ? AND source_type = ?
              AND node_id NOT IN (
                  SELECT source_node_id FROM knowledge_graph_edges
                  WHERE source_type = ? AND active = 1
                  UNION
                  SELECT target_node_id FROM knowledge_graph_edges
                  WHERE source_type = ? AND active = 1
              )
            """,
            (now, CROSS_BOOK_NODE_TYPE, CROSS_BOOK_SOURCE, CROSS_BOOK_SOURCE, CROSS_BOOK_SOURCE),
        )
        conn.commit()

        documents_scanned = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        suggested_groups = conn.execute(
            "SELECT COUNT(*) FROM knowledge_graph_nodes WHERE node_type = ? AND active = 1",
            (CROSS_BOOK_NODE_TYPE,),
        ).fetchone()[0]
        active_links = conn.execute(
            "SELECT COUNT(*) FROM knowledge_graph_edges WHERE source_type = ? AND active = 1",
            (CROSS_BOOK_SOURCE,),
        ).fetchone()[0]
        confirmed_links = conn.execute(
            "SELECT COUNT(*) FROM knowledge_graph_edges WHERE source_type = ? AND active = 1 AND verification_status = 'user_confirmed'",
            (CROSS_BOOK_SOURCE,),
        ).fetchone()[0]

    return {
        "success": True,
        "documents_scanned": int(documents_scanned),
        "eligible_concept_groups": len(eligible_groups),
        "candidate_groups_written": groups_written,
        "active_candidate_links_written": active_candidate_links,
        "dismissed_links_preserved": dismissed_candidate_links,
        "active_cross_book_links": int(active_links),
        "user_confirmed_links": int(confirmed_links),
        "sarvam_api_calls": 0,
        "hosted_model_api_calls": 0,
        "llm_calls": 0,
        "matching_policy": (
            "Exact NFC-normalized, case-folded, whitespace-normalized label plus identical entity type. "
            "No stemming, synonym matching, translation, embedding similarity, or semantic equivalence is inferred. "
            "Every link remains a suggestion until reviewed."
        ),
    }


def get_cross_book_index() -> dict[str, Any]:
    """Return clusters and their document-level source evidence for inspection."""
    initialize_graph_tables()
    groups: list[dict[str, Any]] = []
    with _connect() as conn:
        cluster_rows = conn.execute(
            """
            SELECT * FROM knowledge_graph_nodes
            WHERE node_type = ? AND source_type = ? AND active = 1
            ORDER BY label COLLATE NOCASE
            """,
            (CROSS_BOOK_NODE_TYPE, CROSS_BOOK_SOURCE),
        ).fetchall()

        for cluster in cluster_rows:
            edges = conn.execute(
                """
                SELECT e.edge_id, e.verification_status AS match_status,
                       m.node_id, m.book_id, m.label, m.metadata_json,
                       b.title AS book_title
                FROM knowledge_graph_edges AS e
                INNER JOIN knowledge_graph_nodes AS m ON m.node_id = e.source_node_id
                LEFT JOIN books AS b ON b.id = m.book_id
                WHERE e.target_node_id = ?
                  AND e.relationship_type = 'SAME_SURFACE_AS'
                  AND e.source_type = ? AND e.active = 1
                ORDER BY b.title, m.label
                """,
                (cluster["node_id"], CROSS_BOOK_SOURCE),
            ).fetchall()

            members: list[dict[str, Any]] = []
            for edge in edges:
                evidence_rows = conn.execute(
                    """
                    SELECT page_number, evidence_text
                    FROM knowledge_graph_edges
                    WHERE target_node_id = ? AND relationship_type = 'MENTIONS' AND active = 1
                    ORDER BY page_number LIMIT 5
                    """,
                    (edge["node_id"],),
                ).fetchall()
                member_metadata = _decode_metadata(edge["metadata_json"])
                members.append(
                    {
                        "node_id": edge["node_id"],
                        "book_id": edge["book_id"],
                        "book_title": edge["book_title"] or "Untitled document",
                        "label": edge["label"],
                        "entity_type": member_metadata.get("entity_type"),
                        "edge_id": edge["edge_id"],
                        "verification_status": edge["match_status"],
                        "evidence": [dict(item) for item in evidence_rows],
                    }
                )

            metadata = _decode_metadata(cluster["metadata_json"])
            book_count = len({item["book_id"] for item in members})
            statuses = {item["verification_status"] for item in members}
            status = "user_confirmed" if statuses and statuses == {"user_confirmed"} else "suggested"
            groups.append(
                {
                    "node_id": cluster["node_id"],
                    "label": cluster["label"],
                    "entity_type": metadata.get("entity_type"),
                    "resolution_method": metadata.get("resolution_method"),
                    "verification_status": status,
                    "book_count": book_count,
                    "member_count": len(members),
                    "members": members,
                    "notice": "Exact surface-form match only; inspect the cited passages before treating these as the same concept.",
                }
            )

    return {
        "success": True,
        "groups": groups,
        "stats": {
            "candidate_groups": len(groups),
            "documents_represented": len({member["book_id"] for group in groups for member in group["members"]}),
            "member_links": sum(group["member_count"] for group in groups),
        },
    }
