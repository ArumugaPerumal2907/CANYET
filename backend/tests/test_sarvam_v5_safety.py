from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import closing
import unittest
from pathlib import Path
from unittest.mock import patch

from app.routes.knowledge_graph import GraphBuildRequest
from app.services import knowledge_graph, sarvam
from app.services.sarvam_graph import MAX_ALLOWED_SOURCES


class UnicodeEvidenceBoundaryTests(unittest.TestCase):
    def test_short_entity_does_not_match_inside_longer_word(self):
        self.assertFalse(knowledge_graph._contains_literal("The chair is wooden.", "AI"))
        self.assertIsNone(knowledge_graph._find_mention_evidence("The chair is wooden.", "AI"))

    def test_short_entity_matches_as_a_separate_token(self):
        self.assertTrue(knowledge_graph._contains_literal("AI improves retrieval.", "AI"))
        self.assertIsNotNone(knowledge_graph._find_mention_evidence("AI improves retrieval.", "AI"))

    def test_whitespace_wrapped_multiword_entity_is_supported(self):
        text = "Knowledge\n graphs organize evidence."
        self.assertTrue(knowledge_graph._contains_literal(text, "Knowledge graphs"))
        self.assertIsNotNone(knowledge_graph._find_mention_evidence(text, "Knowledge graphs"))

    def test_unicode_combining_mark_is_treated_as_part_of_word(self):
        self.assertFalse(knowledge_graph._contains_literal("தமிழ்அறம்", "அறம்"))

    def test_relationship_does_not_accept_embedded_short_entity(self):
        evidence = knowledge_graph._find_relation_evidence(
            "The chair supports retrieval.", "AI", "retrieval"
        )
        self.assertIsNone(evidence)

    def test_relationship_accepts_boundary_safe_entities(self):
        evidence = knowledge_graph._find_relation_evidence(
            "AI supports retrieval.", "AI", "retrieval"
        )
        self.assertEqual(evidence, "AI supports retrieval.")


class BlackboardReferencePreservationTests(unittest.TestCase):
    def _seed(self, db_path: Path) -> None:
        knowledge_graph.initialize_graph_tables()
        with closing(sqlite3.connect(db_path)) as raw:
            raw.executescript("""
            CREATE TABLE knowledge_board_cards (
              card_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
              book_id TEXT, source_node_id TEXT
            );
            CREATE TABLE knowledge_board_links (
              link_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
              source_ref TEXT NOT NULL, target_ref TEXT NOT NULL
            );
            """)
            for node_id, book, typ in (
                ("card-node", "book-1", "concept"),
                ("link-node", "book-1", "concept"),
                ("passage-node", "book-1", "passage"),
                ("stale-node", "book-1", "concept"),
                ("other-node", "book-2", "concept"),
            ):
                raw.execute("""INSERT INTO knowledge_graph_nodes
                  (node_id, book_id, node_type, label, verification_status,
                   metadata_json, active, created_at, updated_at)
                  VALUES (?, ?, ?, ?, 'suggested', '{}', 1, 'now', 'now')""",
                  (node_id, book, typ, node_id))
            raw.execute("INSERT INTO knowledge_board_cards(card_id, owner_id, book_id, source_node_id) VALUES ('c1','local-reader','book-1','card-node')")
            raw.execute("INSERT INTO knowledge_board_links(link_id, owner_id, source_ref, target_ref) VALUES ('l1','local-reader','kg:link-node','card:personal-card')")
            raw.execute("""INSERT INTO knowledge_graph_edges
              (edge_id, book_id, source_node_id, target_node_id, relationship_type,
               verification_status, metadata_json, active, created_at, updated_at)
              VALUES ('e1','book-1','passage-node','card-node','MENTIONS',
                      'source_grounded','{}',1,'now','now')""")
            raw.commit()

    def test_get_graph_includes_nodes_referenced_by_cards_and_links(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "board.db"
            with patch.object(knowledge_graph, "DB_PATH", db):
                self._seed(db)
                graph = knowledge_graph.get_graph("book-1")
                ids = {node["node_id"] for node in graph["nodes"]}
                self.assertIn("card-node", ids)
                self.assertIn("link-node", ids)
                self.assertNotIn("other-node", ids)

    def test_connection_scope_closes_sqlite_handle(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "close-check.db"
            with patch.object(knowledge_graph, "DB_PATH", db):
                with knowledge_graph._connect() as conn:
                    conn.execute("SELECT 1")
                with self.assertRaises(sqlite3.ProgrammingError):
                    conn.execute("SELECT 1")

    def test_stale_deactivation_keeps_blackboard_node_and_evidence_edge(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "board.db"
            with patch.object(knowledge_graph, "DB_PATH", db):
                self._seed(db)
                with knowledge_graph._connect() as conn:
                    protected = knowledge_graph.deactivate_stale_graph_records(conn, "book-1")
                self.assertIn("card-node", protected)
                self.assertIn("link-node", protected)
                with closing(sqlite3.connect(db)) as raw:
                    active_nodes = {r[0] for r in raw.execute("SELECT node_id FROM knowledge_graph_nodes WHERE active=1")}
                    active_edges = {r[0] for r in raw.execute("SELECT edge_id FROM knowledge_graph_edges WHERE active=1")}
                self.assertIn("card-node", active_nodes)
                self.assertIn("passage-node", active_nodes)
                self.assertNotIn("stale-node", active_nodes)
                self.assertIn("e1", active_edges)


class BackendEnvironmentSettingTests(unittest.TestCase):
    def test_process_value_precedes_backend_env_file(self):
        with patch.dict(os.environ, {"CANYET_ENABLE_PAID_OCR": "false"}):
            with patch.object(sarvam, "dotenv_values") as read_dotenv:
                self.assertEqual(sarvam.get_backend_setting("CANYET_ENABLE_PAID_OCR", "true"), "false")
                read_dotenv.assert_not_called()

    def test_paid_ocr_flag_can_be_read_from_backend_env_file(self):
        with patch.dict(os.environ, {"CANYET_ENABLE_PAID_OCR": ""}):
            with patch.object(sarvam, "dotenv_values", return_value={"CANYET_ENABLE_PAID_OCR": "true"}):
                self.assertEqual(sarvam.get_backend_setting("CANYET_ENABLE_PAID_OCR", "false"), "true")

    def test_missing_value_uses_safe_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(sarvam, "dotenv_values", return_value={}):
                self.assertEqual(sarvam.get_backend_setting("CANYET_ENABLE_PAID_OCR", "false"), "false")


class ServerSideSourceLimitTests(unittest.TestCase):
    def test_server_limit_matches_user_consent_limit(self):
        self.assertEqual(MAX_ALLOWED_SOURCES, 25)
        self.assertEqual(GraphBuildRequest().max_sources, 25)
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            GraphBuildRequest(max_sources=26, confirm_sarvam_processing=True)


if __name__ == "__main__":
    unittest.main()
