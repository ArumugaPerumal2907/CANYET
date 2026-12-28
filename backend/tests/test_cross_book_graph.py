from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from app.services import cross_book_graph, knowledge_graph


@contextmanager
def managed_connection(path: Path):
    """Close SQLite handles explicitly; Connection.__exit__ does not close."""
    conn = sqlite3.connect(path, timeout=20)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def managed_graph_connection():
    """Provide the production graph service with deterministic test cleanup."""
    conn = sqlite3.connect(knowledge_graph.DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


class CrossBookGraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "canyet-test.db"
        self.patches = [
            patch.object(cross_book_graph, "DB_PATH", self.db_path),
            patch.object(knowledge_graph, "DB_PATH", self.db_path),
            patch.object(knowledge_graph, "_connect", managed_graph_connection),
        ]
        for item in self.patches:
            item.start()

        with managed_connection(self.db_path) as conn:
            conn.execute(
                """CREATE TABLE books (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT,
                    filename TEXT NOT NULL, stored_filename TEXT NOT NULL,
                    page_count INTEGER NOT NULL, created_at TEXT NOT NULL
                )"""
            )
            for book_id, title in (("book-a", "Book A"), ("book-b", "Book B"), ("book-c", "Book C")):
                conn.execute(
                    "INSERT INTO books VALUES (?, ?, '', '', '', 1, '2026-12-28T00:00:00Z')",
                    (book_id, title),
                )
        knowledge_graph.initialize_graph_tables()
        self._seed_concept("concept-a", "book-a", "அறம்", "CONCEPT")
        self._seed_concept("concept-b", "book-b", " அறம் ", "CONCEPT")
        self._seed_concept("concept-c", "book-c", "aram", "CONCEPT")
        self._seed_concept("concept-d", "book-b", "Java", "CONCEPT")
        self._seed_concept("concept-e", "book-c", "Java", "ORG")

    def tearDown(self) -> None:
        for item in reversed(self.patches):
            item.stop()
        self.temp_dir.cleanup()

    def _seed_concept(self, node_id: str, book_id: str, label: str, entity_type: str) -> None:
        metadata = json.dumps({"entity_type": entity_type}, ensure_ascii=False)
        with managed_connection(self.db_path) as conn:
            conn.execute(
                """INSERT INTO knowledge_graph_nodes (
                    node_id, book_id, node_type, label, source_type, excerpt,
                    verification_status, metadata_json, active, created_at, updated_at
                ) VALUES (?, ?, 'concept', ?, 'semantica', ?, 'suggested', ?, 1, 'now', 'now')""",
                (node_id, book_id, label, f"Evidence containing {label}", metadata),
            )
            source_id = f"passage-{node_id}"
            conn.execute(
                """INSERT INTO knowledge_graph_edges (
                    edge_id, book_id, source_node_id, target_node_id, relationship_type,
                    source_type, source_id, evidence_text, extraction_method,
                    verification_status, metadata_json, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'MENTIONS', 'ocr_page', '1', ?, 'test',
                          'source_grounded', '{}', 1, 'now', 'now')""",
                (f"mention-{node_id}", book_id, source_id, node_id, f"Evidence containing {label}"),
            )

    def test_only_exact_surface_and_same_type_across_two_books_are_grouped(self) -> None:
        result = cross_book_graph.rebuild_cross_book_index()
        self.assertEqual(result["candidate_groups_written"], 1)
        self.assertEqual(result["active_candidate_links_written"], 2)
        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["sarvam_api_calls"], 0)

        index = cross_book_graph.get_cross_book_index()
        self.assertEqual(index["stats"]["candidate_groups"], 1)
        group = index["groups"][0]
        self.assertEqual(group["entity_type"], "CONCEPT")
        self.assertEqual(group["book_count"], 2)
        self.assertEqual({item["book_id"] for item in group["members"]}, {"book-a", "book-b"})

        global_graph = knowledge_graph.get_graph()
        self.assertTrue(any(edge["relationship_type"] == "SAME_SURFACE_AS" for edge in global_graph["edges"]))
        single_book_graph = knowledge_graph.get_graph("book-a")
        self.assertFalse(any(edge["relationship_type"] == "SAME_SURFACE_AS" for edge in single_book_graph["edges"]))

    def test_rebuild_is_idempotent_and_preserves_review_state(self) -> None:
        cross_book_graph.rebuild_cross_book_index()
        index = cross_book_graph.get_cross_book_index()
        edge_id = index["groups"][0]["members"][0]["edge_id"]
        with managed_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE knowledge_graph_edges SET verification_status='user_confirmed' WHERE edge_id=?",
                (edge_id,),
            )
            conn.commit()

        cross_book_graph.rebuild_cross_book_index()
        with managed_connection(self.db_path) as conn:
            status = conn.execute(
                "SELECT verification_status FROM knowledge_graph_edges WHERE edge_id=?",
                (edge_id,),
            ).fetchone()[0]
            total = conn.execute(
                "SELECT COUNT(*) FROM knowledge_graph_edges WHERE source_type='cross_book_index'",
            ).fetchone()[0]
        self.assertEqual(status, "user_confirmed")
        self.assertEqual(total, 2)

    def test_dismissed_candidate_is_not_reactivated_by_rebuild(self) -> None:
        cross_book_graph.rebuild_cross_book_index()
        index = cross_book_graph.get_cross_book_index()
        edge_id = index["groups"][0]["members"][0]["edge_id"]
        with managed_connection(self.db_path) as conn:
            conn.execute("UPDATE knowledge_graph_edges SET active=0 WHERE edge_id=?", (edge_id,))
            conn.commit()

        cross_book_graph.rebuild_cross_book_index()
        with managed_connection(self.db_path) as conn:
            active = conn.execute(
                "SELECT active FROM knowledge_graph_edges WHERE edge_id=?", (edge_id,)
            ).fetchone()[0]
        self.assertEqual(active, 0)


if __name__ == "__main__":
    unittest.main()
