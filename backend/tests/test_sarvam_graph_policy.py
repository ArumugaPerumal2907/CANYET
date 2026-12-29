from __future__ import annotations

import json
import sqlite3
import tempfile
import types
import unittest
from contextlib import contextmanager, closing
from pathlib import Path
from unittest.mock import patch

import httpx

from app.services import knowledge_graph
from app.services import sarvam_graph


class FakeSemanticaEntity:
    def __init__(self, text, label, start_char, end_char, confidence=None, metadata=None):
        self.text = text
        self.label = label
        self.start_char = start_char
        self.end_char = end_char
        self.confidence = confidence
        self.metadata = dict(metadata or {})


class FakeSemanticaRelation:
    def __init__(self, subject, predicate, object, confidence=1.0, context="", metadata=None):
        self.subject = subject
        self.predicate = predicate
        self.object = object
        self.confidence = confidence
        self.context = context
        self.metadata = dict(metadata or {})


class FakeSemanticaGraphBuilder:
    def __init__(self):
        self.calls = []

    def build(self, source, **options):
        self.calls.append((source, options))
        entities = source["entities"]
        relationships = source["relationships"]
        return {
            "entities": [
                {
                    "id": entity.text,
                    "name": entity.text,
                    "type": entity.label,
                    "confidence": entity.confidence,
                    "metadata": dict(entity.metadata),
                }
                for entity in entities
            ],
            "relationships": [
                {
                    "source": relation.subject.text,
                    "target": relation.object.text,
                    "type": relation.predicate,
                    "confidence": relation.confidence,
                    "metadata": dict(relation.metadata),
                }
                for relation in relationships
            ],
            "metadata": {
                "num_entities": len(entities),
                "num_relationships": len(relationships),
            },
        }


class SarvamGraphEvidencePolicyTests(unittest.TestCase):
    def _fake_semantica_components(self):
        return FakeSemanticaEntity, FakeSemanticaRelation, FakeSemanticaGraphBuilder()
    def test_accepts_only_literal_entities_and_grounded_relationship(self):
        passage = "Evidence retrieval supports grounded answers."
        response = {
            "entities": [
                {"text": "Evidence retrieval", "type": "CONCEPT", "confidence": 0.91},
                {"text": "grounded answers", "type": "CONCEPT", "confidence": 0.88},
                {"text": "Invented framework", "type": "CONCEPT", "confidence": 0.99},
            ],
            "relationships": [
                {"subject": "Evidence retrieval", "predicate": "SUPPORTS", "object": "grounded answers", "confidence": 0.93}
            ],
        }

        result = sarvam_graph._validated_extraction(response, passage)

        self.assertEqual({item["name"] for item in result["entities"]}, {"Evidence retrieval", "grounded answers"})
        self.assertEqual(len(result["relationships"]), 1)
        self.assertIn(("evidence retrieval", "SUPPORTS", "grounded answers"), result["relation_evidence"])
        self.assertEqual(result["diagnostics"]["candidate_entities"], 3)
        self.assertEqual(result["diagnostics"]["accepted_entities"], 2)
        self.assertEqual(result["diagnostics"]["candidate_relationships"], 1)
        self.assertEqual(result["diagnostics"]["accepted_relationships"], 1)
        self.assertEqual(result["diagnostics"]["rejected_counts"]["ungrounded_entity"], 1)
        self.assertEqual(result["diagnostics"]["rejected_relations"]["ungrounded_entity"], 1)

    def test_rejects_generic_relationship_predicates(self):
        passage = "Evidence retrieval supports grounded answers."
        response = {
            "entities": [
                {"text": "Evidence retrieval", "type": "CONCEPT", "confidence": 0.9},
                {"text": "grounded answers", "type": "CONCEPT", "confidence": 0.9},
            ],
            "relationships": [
                {"subject": "Evidence retrieval", "predicate": "RELATED_TO", "object": "grounded answers", "confidence": 0.99}
            ],
        }

        result = sarvam_graph._validated_extraction(response, passage)

        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["diagnostics"]["rejected_relations"]["invalid_relationship"], 1)

    def test_rejects_relationship_without_same_source_evidence(self):
        passage = "Knowledge graphs organize concepts. Audio narration supports accessibility."
        response = {
            "entities": [
                {"text": "Knowledge graphs", "type": "CONCEPT", "confidence": 0.9},
                {"text": "Audio narration", "type": "CONCEPT", "confidence": 0.9},
            ],
            "relationships": [
                {"subject": "Knowledge graphs", "predicate": "SUPPORTS", "object": "Audio narration", "confidence": 0.95}
            ],
        }

        result = sarvam_graph._validated_extraction(response, passage)

        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["diagnostics"]["rejected_relations"]["ungrounded_relationship"], 1)

    def test_rejects_low_confidence_entity_and_relationship(self):
        passage = "Graph reasoning supports evidence validation."
        response = {
            "entities": [
                {"text": "Graph reasoning", "type": "CONCEPT", "confidence": 0.4},
                {"text": "evidence validation", "type": "CONCEPT", "confidence": 0.95},
            ],
            "relationships": [
                {"subject": "Graph reasoning", "predicate": "SUPPORTS", "object": "evidence validation", "confidence": 0.99}
            ],
        }

        result = sarvam_graph._validated_extraction(response, passage)

        self.assertEqual([item["name"] for item in result["entities"]], ["evidence validation"])
        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["diagnostics"]["rejected_relations"]["low_confidence_entity"], 1)
        self.assertEqual(result["diagnostics"]["rejected_relations"]["ambiguous_endpoint"], 1)

    def test_semantica_preflight_uses_typed_objects_before_paid_requests(self):
        captured = {"builder_kwargs": None, "build_calls": []}

        class PreflightBuilder(FakeSemanticaGraphBuilder):
            def __init__(self, **kwargs):
                super().__init__()
                captured["builder_kwargs"] = kwargs

            def build(self, source, **options):
                captured["build_calls"].append((source, options))
                return super().build(source, **options)

        semantica_module = types.ModuleType("semantica")
        kg_module = types.ModuleType("semantica.kg")
        kg_module.GraphBuilder = PreflightBuilder
        semantic_extract_module = types.ModuleType("semantica.semantic_extract")
        types_module = types.ModuleType("semantica.semantic_extract.types")
        types_module.Entity = FakeSemanticaEntity
        types_module.Relation = FakeSemanticaRelation
        with patch.dict("sys.modules", {
            "semantica": semantica_module,
            "semantica.kg": kg_module,
            "semantica.semantic_extract": semantic_extract_module,
            "semantica.semantic_extract.types": types_module,
        }):
            entity_class, relation_class, builder = sarvam_graph._create_semantica_components()

        self.assertIs(entity_class, FakeSemanticaEntity)
        self.assertIs(relation_class, FakeSemanticaRelation)
        self.assertEqual(captured["builder_kwargs"]["merge_entities"], False)
        self.assertEqual(captured["builder_kwargs"]["resolve_conflicts"], False)
        self.assertEqual(captured["builder_kwargs"]["enable_temporal"], False)
        self.assertEqual(len(captured["build_calls"]), 1)
        supplied, options = captured["build_calls"][0]
        self.assertEqual(len(supplied["entities"]), 2)
        self.assertEqual(len(supplied["relationships"]), 1)
        self.assertTrue(all(isinstance(item, FakeSemanticaEntity) for item in supplied["entities"]))
        self.assertTrue(all(isinstance(item, FakeSemanticaRelation) for item in supplied["relationships"]))
        self.assertFalse(options["extract"])
        self.assertFalse(options["extract_relations"])
        self.assertFalse(options["extract_triplets"])
        self.assertIsInstance(builder, PreflightBuilder)

    def test_semantica_projection_uses_typed_objects_and_never_extracts_text(self):
        passage = "Evidence retrieval supports grounded answers."
        raw = {
            "entities": [
                {"text": "Evidence retrieval", "type": "CONCEPT", "confidence": 0.91},
                {"text": "grounded answers", "type": "CONCEPT", "confidence": 0.88},
                {"text": "Invented framework", "type": "CONCEPT", "confidence": 0.99},
            ],
            "relationships": [
                {"subject": "Evidence retrieval", "predicate": "SUPPORTS", "object": "grounded answers", "confidence": 0.93}
            ],
        }
        validated = sarvam_graph._validated_extraction(raw, passage)
        builder = FakeSemanticaGraphBuilder()
        source = {
            "source_type": "ocr_page",
            "source_id": "1",
            "page_number": 1,
            "normalization_method": "html_cleanup_nfc",
        }

        result = sarvam_graph._build_semantica_projection(
            validated,
            passage,
            source,
            "book-1",
            FakeSemanticaEntity,
            FakeSemanticaRelation,
            builder,
        )

        self.assertEqual(len(builder.calls), 1)
        supplied, options = builder.calls[0]
        self.assertTrue(all(isinstance(item, FakeSemanticaEntity) for item in supplied["entities"]))
        self.assertTrue(all(isinstance(item, FakeSemanticaRelation) for item in supplied["relationships"]))
        self.assertEqual(options, {
            "extract": False,
            "extract_relations": False,
            "extract_triplets": False,
        })
        self.assertEqual({item["name"] for item in result["entities"]}, {"Evidence retrieval", "grounded answers"})
        self.assertEqual(len(result["relationships"]), 1)
        self.assertEqual(result["diagnostics"]["candidate_entities"], 3)
        entity_meta = next(item["metadata"] for item in result["entities"] if item["name"] == "Evidence retrieval")
        self.assertEqual(entity_meta["source_span"], {"start_char": 0, "end_char": 18})
        self.assertEqual(entity_meta["source_provenance"]["source_id"], "1")
        self.assertEqual(result["relation_evidence"][("evidence retrieval", "SUPPORTS", "grounded answers")], passage)

    def test_semantica_projection_preserves_missing_confidence(self):
        passage = "Pandas supports data manipulation."
        raw = {
            "entities": [
                {"text": "Pandas", "type": "TECHNOLOGY"},
                {"text": "data manipulation", "type": "CONCEPT"},
            ],
            "relationships": [
                {
                    "subject": "Pandas",
                    "predicate": "SUPPORTS",
                    "object": "data manipulation",
                }
            ],
        }

        validated = sarvam_graph._validated_extraction(raw, passage)
        builder = FakeSemanticaGraphBuilder()

        result = sarvam_graph._build_semantica_projection(
            validated,
            passage,
            {
                "source_type": "ocr_page",
                "source_id": "1",
                "page_number": 1,
                "normalization_method": "html_cleanup_nfc",
            },
            "book-1",
            FakeSemanticaEntity,
            FakeSemanticaRelation,
            builder,
        )

        self.assertEqual(len(result["entities"]), 2)
        self.assertEqual(len(result["relationships"]), 1)
        self.assertTrue(all(item["confidence"] is None for item in result["entities"]))
        self.assertIsNone(result["relationships"][0]["confidence"])
        self.assertEqual(result["relationships"][0]["type"], "SUPPORTS")

    def test_prompt_contract_matches_successful_direct_extraction_style(self):
        messages = sarvam_graph._model_prompt(
            "Sample book",
            {"text": "Python is a programming language."},
        )
        system_prompt = messages[0]["content"]
        self.assertIn("information extraction system", system_prompt)
        self.assertIn("Entity extraction is independent", system_prompt)
        self.assertIn('"entities"', system_prompt)
        self.assertIn('"relationships"', system_prompt)
        self.assertNotIn("Allowed entity types:", system_prompt)
        self.assertNotIn("Allowed relationship predicates:", system_prompt)

    def test_direct_sarvam_labels_are_normalized_without_fabricating_confidence(self):
        passage = "Pandas supports data manipulation."
        raw = {
            "entities": [
                {"text": "Pandas", "type": "software library"},
                {"text": "data manipulation", "type": "capability"},
            ],
            "relationships": [
                {
                    "subject": "Pandas",
                    "predicate": "supports",
                    "object": "data manipulation",
                }
            ],
        }

        result = sarvam_graph._validated_extraction(raw, passage)

        self.assertEqual(result["diagnostics"]["candidate_entities"], 2)
        self.assertEqual(result["diagnostics"]["accepted_entities"], 2)
        self.assertEqual(result["diagnostics"]["candidate_relationships"], 1)
        self.assertEqual(result["diagnostics"]["accepted_relationships"], 1)
        self.assertEqual(
            {item["type"] for item in result["entities"]},
            {"TECHNOLOGY", "CONCEPT"},
        )
        self.assertTrue(all(item["confidence"] is None for item in result["entities"]))
        self.assertIsNone(result["relationships"][0]["confidence"])
        self.assertEqual(result["relationships"][0]["type"], "SUPPORTS")

    def test_unknown_provider_predicate_is_not_guessed(self):
        passage = "Pandas supports data manipulation."
        raw = {
            "entities": [
                {"text": "Pandas", "type": "software library"},
                {"text": "data manipulation", "type": "capability"},
            ],
            "relationships": [
                {
                    "subject": "Pandas",
                    "predicate": "is a software library for",
                    "object": "data manipulation",
                }
            ],
        }
        result = sarvam_graph._validated_extraction(raw, passage)
        self.assertEqual(result["relationships"], [])
        self.assertEqual(
            result["diagnostics"]["rejected_counts"]["invalid_relationship"], 1
        )

    def test_sarvam_request_uses_v2_header_model_and_one_call(self):
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            body = json.loads(request.content.decode("utf-8"))
            self.assertEqual(request.url.host, "api.sarvam.ai")
            self.assertEqual(request.url.path, "/v2/chat/completions")
            self.assertEqual(request.headers.get("api-subscription-key"), "test-key")
            self.assertEqual(body["model"], "sarvam-105b")
            self.assertEqual(body["temperature"], 0.2)
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertIn("reasoning_effort", body)
            self.assertIsNone(body["reasoning_effort"])
            return httpx.Response(200, json={
                "id": "request-1",
                "model": "sarvam-105b",
                "choices": [{"finish_reason": "stop", "message": {"content": '{"entities": [], "relationships": []}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
            })

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = sarvam_graph._extract_source(
                client,
                "test-key",
                "Sample book",
                {"label": "Page 1", "source_type": "ocr_page", "page_number": 1, "text": "This is a source passage."},
                0,
            )

        self.assertEqual(len(calls), 1)
        self.assertEqual(result["model"], "sarvam-105b")
        self.assertEqual(result["usage"]["total_tokens"], 14)

    def test_rate_limit_is_reported_without_retry(self):
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return httpx.Response(429, json={"error": {"message": "Rate limit reached", "code": "rate_limit"}})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(sarvam_graph.SarvamGraphError) as raised:
                sarvam_graph._extract_source(
                    client,
                    "test-key",
                    "Sample book",
                    {"label": "Page 1", "source_type": "ocr_page", "page_number": 1, "text": "This is a source passage."},
                    0,
                )

        self.assertEqual(len(calls), 1)
        self.assertEqual(raised.exception.status_code, 429)
        self.assertIn("No local model or pattern fallback", str(raised.exception))

    def _seed_existing_graph(self, db_path: Path) -> None:
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                """INSERT INTO knowledge_graph_nodes (
                    node_id, book_id, node_type, label, source_type, excerpt,
                    verification_status, metadata_json, active, created_at, updated_at
                ) VALUES ('old-node', 'book-1', 'concept', 'Existing concept', 'sarvam',
                          'Existing evidence', 'suggested', '{}', 1, 'now', 'now')"""
            )
            conn.execute(
                """INSERT INTO knowledge_graph_edges (
                    edge_id, book_id, source_node_id, target_node_id, relationship_type,
                    source_type, source_id, evidence_text, extraction_method,
                    verification_status, metadata_json, active, created_at, updated_at
                ) VALUES ('old-edge', 'book-1', 'source-1', 'old-node', 'MENTIONS',
                          'ocr_page', '1', 'Existing evidence', 'sarvam_105b',
                          'suggested', '{}', 1, 'now', 'now')"""
            )
            conn.commit()
        finally:
            conn.close()

    def test_no_eligible_sources_leave_existing_graph_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "canyet-test.db"

            @contextmanager
            def managed_connection():
                conn = sqlite3.connect(db_path, timeout=20)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()

            with patch.object(knowledge_graph, "DB_PATH", db_path), \
                 patch.object(knowledge_graph, "_connect", managed_connection), \
                 patch.object(sarvam_graph, "_connect", managed_connection):
                knowledge_graph.initialize_graph_tables()
                self._seed_existing_graph(db_path)
                with patch.object(sarvam_graph, "get_book", return_value={"title": "Sample", "author": "", "page_count": 1}), \
                     patch.object(sarvam_graph, "_collect_sources", return_value=[{"text": "too short", "source_type": "ocr_page", "source_id": "1", "node_type": "passage", "label": "Page 1", "page_number": 1}]), \
                     patch.object(sarvam_graph, "get_sarvam_api_key") as get_key:
                    with self.assertRaises(sarvam_graph.SarvamGraphError) as raised:
                        sarvam_graph.build_sarvam_book_graph("book-1")
                    get_key.assert_not_called()

                self.assertEqual(raised.exception.status_code, 422)
                with closing(sqlite3.connect(db_path)) as conn:
                    active = conn.execute("SELECT active FROM knowledge_graph_edges WHERE edge_id='old-edge'").fetchone()[0]
                self.assertEqual(active, 1)

    def test_provider_failure_after_partial_processing_keeps_previous_graph(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "canyet-test.db"
            calls = []

            @contextmanager
            def managed_connection():
                conn = sqlite3.connect(db_path, timeout=20)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()

            def handler(request: httpx.Request) -> httpx.Response:
                calls.append(request)
                if len(calls) == 1:
                    return httpx.Response(200, json={
                        "id": "request-1",
                        "model": "sarvam-105b",
                        "choices": [{"finish_reason": "stop", "message": {"content": '{"entities": [], "relationships": []}'}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
                    })
                return httpx.Response(429, json={"error": {"message": "Rate limit reached", "code": "rate_limit"}})

            real_client = httpx.Client
            def make_client(*args, **kwargs):
                return real_client(transport=httpx.MockTransport(handler), timeout=kwargs.get("timeout"))

            sources = [
                {"text": "First source passage contains enough text.", "source_type": "ocr_page", "source_id": "1", "node_type": "passage", "label": "Page 1", "page_number": 1},
                {"text": "Second source passage contains enough text.", "source_type": "ocr_page", "source_id": "2", "node_type": "passage", "label": "Page 2", "page_number": 2},
            ]

            with patch.object(knowledge_graph, "DB_PATH", db_path), \
                 patch.object(knowledge_graph, "_connect", managed_connection), \
                 patch.object(sarvam_graph, "_connect", managed_connection):
                knowledge_graph.initialize_graph_tables()
                self._seed_existing_graph(db_path)
                with patch.object(sarvam_graph, "get_book", return_value={"title": "Sample", "author": "", "page_count": 2}), \
                     patch.object(sarvam_graph, "_collect_sources", return_value=sources), \
                     patch.object(sarvam_graph, "get_sarvam_api_key", return_value="test-key"), \
                     patch.object(sarvam_graph, "_create_semantica_components", side_effect=self._fake_semantica_components), \
                     patch.object(sarvam_graph.httpx, "Client", side_effect=make_client):
                    with self.assertRaises(sarvam_graph.SarvamGraphError) as raised:
                        sarvam_graph.build_sarvam_book_graph("book-1", max_sources=2)

                self.assertEqual(len(calls), 2)
                self.assertEqual(raised.exception.status_code, 429)
                self.assertIn("No local model or pattern fallback", str(raised.exception))
                with closing(sqlite3.connect(db_path)) as conn:
                    active = conn.execute("SELECT active FROM knowledge_graph_edges WHERE edge_id='old-edge'").fetchone()[0]
                    node_count = conn.execute("SELECT COUNT(*) FROM knowledge_graph_nodes").fetchone()[0]
                self.assertEqual(active, 1)
                self.assertEqual(node_count, 1)

    def test_successful_build_uses_one_sarvam_request_and_persists_semantica_graph(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "canyet-test.db"
            calls = []

            @contextmanager
            def managed_connection():
                conn = sqlite3.connect(db_path, timeout=20)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()

            def handler(request: httpx.Request) -> httpx.Response:
                calls.append(request)
                return httpx.Response(200, json={
                    "id": "request-success-1",
                    "model": "sarvam-105b",
                    "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                        "entities": [
                            {"text": "Evidence retrieval", "type": "CONCEPT", "confidence": 0.91},
                            {"text": "grounded answers", "type": "CONCEPT", "confidence": 0.88},
                        ],
                        "relationships": [
                            {"subject": "Evidence retrieval", "predicate": "SUPPORTS", "object": "grounded answers", "confidence": 0.93}
                        ],
                    })}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
                })

            real_client = httpx.Client
            def make_client(*args, **kwargs):
                return real_client(transport=httpx.MockTransport(handler), timeout=kwargs.get("timeout"))

            sources = [{
                "text": "Evidence retrieval supports grounded answers.",
                "source_type": "ocr_page",
                "source_id": "1",
                "node_type": "passage",
                "label": "Page 1",
                "page_number": 1,
            }]

            with patch.object(knowledge_graph, "DB_PATH", db_path), \
                 patch.object(knowledge_graph, "_connect", managed_connection), \
                 patch.object(sarvam_graph, "_connect", managed_connection):
                knowledge_graph.initialize_graph_tables()
                with patch.object(sarvam_graph, "get_book", return_value={"title": "Sample", "author": "", "page_count": 1}), \
                     patch.object(sarvam_graph, "_collect_sources", return_value=sources), \
                     patch.object(sarvam_graph, "get_sarvam_api_key", return_value="test-key"), \
                     patch.object(sarvam_graph, "_create_semantica_components", side_effect=self._fake_semantica_components), \
                     patch.object(sarvam_graph.httpx, "Client", side_effect=make_client):
                    result = sarvam_graph.build_sarvam_book_graph("book-1", max_sources=1)

                self.assertEqual(len(calls), 1)
                self.assertEqual(result["sarvam_api_calls"], 1)
                self.assertEqual(result["entities_extracted"], 2)
                self.assertEqual(result["relationships_extracted"], 1)
                self.assertEqual(result["entity_candidates"], 2)
                self.assertEqual(result["relationship_candidates"], 1)
                self.assertEqual(result["semantica"]["graph_builder_runs"], 1)
                self.assertFalse(result["semantica"]["local_inference"])
                self.assertEqual(result["source_diagnostics"][0]["request_id"], "request-success-1")
                self.assertEqual(result["source_diagnostics"][0]["finish_reason"], "stop")
                self.assertEqual(result["source_diagnostics"][0]["semantica_graph"]["entities"], 2)

                with closing(sqlite3.connect(db_path)) as conn:
                    concept_labels = {
                        row[0] for row in conn.execute(
                            "SELECT label FROM knowledge_graph_nodes WHERE node_type='concept' AND active=1"
                        )
                    }
                    relation_types = {
                        row[0] for row in conn.execute(
                            "SELECT relationship_type FROM knowledge_graph_edges WHERE relationship_type='SUPPORTS' AND active=1"
                        )
                    }
                self.assertEqual(concept_labels, {"Evidence retrieval", "grounded answers"})
                self.assertEqual(relation_types, {"SUPPORTS"})



if __name__ == "__main__":
    unittest.main()
