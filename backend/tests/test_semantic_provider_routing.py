import sys
import types
import unittest

# This routing-policy test does not exercise persistence. Keep it runnable in an
# isolated patch-validation environment where the application library module is
# intentionally not bundled. In the real CANYET backend, the real module wins.
try:
    from app.services.knowledge_graph import _resolve_extraction_mode
except ModuleNotFoundError as error:
    if error.name != "app.services.library":
        raise
    library_stub = types.ModuleType("app.services.library")
    library_stub.DB_PATH = ":memory:"
    library_stub.get_book = lambda book_id: None
    sys.modules["app.services.library"] = library_stub
    from app.services.knowledge_graph import _resolve_extraction_mode


class SemanticProviderRoutingTests(unittest.TestCase):
    def test_auto_uses_sarvam_only_when_enabled_and_approved(self):
        runtime = {"sarvam_ready": True, "ready": True}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, True), "sarvam_llm")

    def test_auto_uses_local_when_hosted_is_not_approved(self):
        runtime = {"sarvam_ready": True, "ready": True}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, False), "local_llm")

    def test_auto_never_enables_sarvam_from_api_key_alone(self):
        runtime = {"sarvam_ready": False, "sarvam_api_key_configured": True, "ready": True}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, True), "local_llm")

    def test_configured_but_disabled_sarvam_never_becomes_primary(self):
        runtime = {"sarvam_ready": False, "sarvam_api_key_configured": True, "ready": True}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, True), "local_llm")

    def test_auto_uses_local_when_sarvam_is_disabled(self):
        runtime = {"sarvam_ready": False, "ready": True}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, True), "local_llm")

    def test_auto_uses_pattern_only_when_both_models_are_unavailable(self):
        runtime = {"sarvam_ready": False, "ready": False}
        self.assertEqual(_resolve_extraction_mode("auto", runtime, False), "pattern")

    def test_explicit_mode_is_preserved(self):
        runtime = {"sarvam_ready": True, "ready": True}
        self.assertEqual(_resolve_extraction_mode("local_llm", runtime, True), "local_llm")
        self.assertEqual(_resolve_extraction_mode("sarvam_llm", runtime, True), "sarvam_llm")
        self.assertEqual(_resolve_extraction_mode("pattern", runtime, True), "pattern")


if __name__ == "__main__":
    unittest.main()
