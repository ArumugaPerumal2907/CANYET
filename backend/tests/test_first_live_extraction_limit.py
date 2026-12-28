from __future__ import annotations

import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.routes.knowledge_graph import GraphBuildRequest
from app.services import sarvam_graph
from app.services.sarvam_graph import DEFAULT_MAX_SOURCES, MAX_ALLOWED_SOURCES


class FirstLiveExtractionLimitTests(unittest.TestCase):
    def test_backend_default_and_product_ceiling_remain_twenty_five(self):
        self.assertEqual(DEFAULT_MAX_SOURCES, 25)
        self.assertEqual(MAX_ALLOWED_SOURCES, 25)

    def test_graph_build_request_preserves_product_api_default(self):
        request = GraphBuildRequest(confirm_sarvam_processing=True)
        self.assertEqual(request.max_sources, 25)

    def test_frontend_explicitly_submits_one_source_for_first_test(self):
        project_root = __import__("pathlib").Path(__file__).resolve().parents[2]
        service_source = (project_root / "frontend/src/services/knowledgeGraph.ts").read_text(encoding="utf-8")
        graph_source = (project_root / "frontend/src/Graph.tsx").read_text(encoding="utf-8")
        self.assertIn("maxSources = 1", service_source)
        self.assertIn("const maxSourcesPerBook = 1", graph_source)

    def test_request_contract_retains_twenty_five_source_product_ceiling(self):
        request = GraphBuildRequest(max_sources=25, confirm_sarvam_processing=True)
        self.assertEqual(request.max_sources, 25)
        with self.assertRaises(ValidationError):
            GraphBuildRequest(max_sources=26, confirm_sarvam_processing=True)

    def test_operational_cap_can_be_set_to_one_for_live_smoke_test(self):
        with patch.object(sarvam_graph, "get_backend_setting", return_value="1"):
            self.assertEqual(sarvam_graph.get_configured_max_sources(), 1)

    def test_operational_cap_defaults_to_product_ceiling(self):
        with patch.object(sarvam_graph, "get_backend_setting", return_value="25"):
            self.assertEqual(sarvam_graph.get_configured_max_sources(), 25)

    def test_invalid_operational_cap_is_rejected(self):
        for value in ("0", "26", "many"):
            with self.subTest(value=value):
                with patch.object(sarvam_graph, "get_backend_setting", return_value=value):
                    with self.assertRaises(ValueError):
                        sarvam_graph.get_configured_max_sources()

    def test_service_rejects_more_than_configured_operational_cap(self):
        with patch.object(sarvam_graph, "initialize_graph_tables"), \
             patch.object(sarvam_graph, "get_book", return_value={"title": "Test"}), \
             patch.object(sarvam_graph, "get_backend_setting", return_value="1"), \
             patch.object(sarvam_graph, "_collect_sources") as collect:
            with self.assertRaisesRegex(ValueError, "limited to 1 source"):
                sarvam_graph.build_sarvam_book_graph("book-1", max_sources=2)
            collect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
