from __future__ import annotations

import inspect
import unittest
from unittest.mock import patch

from app.routes import knowledge_graph as graph_routes
from app.services import knowledge_graph as graph_store
from app.services import sarvam_graph


class SarvamOnlyProviderRoutingTests(unittest.TestCase):
    def test_graph_build_route_calls_sarvam_service(self):
        request = graph_routes.GraphBuildRequest(max_sources=3, confirm_sarvam_processing=True)
        expected = {"success": True, "provider": "sarvam"}
        with patch.object(graph_routes, "build_sarvam_book_graph", return_value=expected) as build:
            result = graph_routes.build_graph("book-1", request)

        self.assertEqual(result, expected)
        build.assert_called_once_with(
            book_id="book-1",
            max_sources=3,
            include_notes=True,
            include_bookmarks=True,
        )

    def test_graph_build_route_requires_explicit_confirmation(self):
        from fastapi import HTTPException
        request = graph_routes.GraphBuildRequest(max_sources=1)
        with patch.object(graph_routes, "build_sarvam_book_graph") as build:
            with self.assertRaises(HTTPException) as raised:
                graph_routes.build_graph("book-1", request)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("Explicit Sarvam processing confirmation", raised.exception.detail)
        build.assert_not_called()

    def test_legacy_local_extraction_mode_is_not_an_api_field(self):
        fields = getattr(graph_routes.GraphBuildRequest, "model_fields", None)
        if fields is None:  # Pydantic v1 compatibility for test environments.
            fields = graph_routes.GraphBuildRequest.__fields__
        self.assertNotIn("extraction_mode", fields)
        self.assertNotIn("allow_local_fallback", fields)
        self.assertNotIn("allow_hosted_processing", fields)

    def test_local_model_entrypoints_are_removed_from_graph_store(self):
        self.assertFalse(hasattr(graph_store, "build_book_graph"))
        self.assertFalse(hasattr(graph_store, "get_semantic_engine_status"))
        self.assertFalse(hasattr(graph_store, "_semantic_settings"))
        self.assertFalse(hasattr(graph_store, "_run_semantica_extraction"))
        self.assertFalse(hasattr(graph_store, "_resolve_extraction_mode"))

    def test_graph_store_contains_no_local_inference_provider_references(self):
        source = inspect.getsource(graph_store).casefold()
        # "pattern" is also a normal regex variable in evidence validation.
        # Check provider identities and specific fallback entry points instead.
        for provider_term in (
            "ollama", "qwen3", "semantica", "local_llm",
            "_resolve_extraction_mode", "pattern_fallback",
            "_run_pattern_extraction", "_extract_with_patterns",
        ):
            with self.subTest(provider_term=provider_term):
                self.assertNotIn(provider_term, source)

    def test_cross_book_routes_are_retained(self):
        self.assertTrue(callable(graph_routes.cross_book_index))
        self.assertTrue(callable(graph_routes.rebuild_cross_book_index_route))

    def test_provider_service_is_explicitly_sarvam_105b(self):
        status = sarvam_graph.get_sarvam_graph_status()
        self.assertEqual(status["provider"], "sarvam")
        self.assertEqual(status["selected_model"], "sarvam-105b")
        self.assertEqual(status["endpoint"], "https://api.sarvam.ai/v2/chat/completions")
        self.assertEqual(status["sarvam_api_calls"], 0)


if __name__ == "__main__":
    unittest.main()
