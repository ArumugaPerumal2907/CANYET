from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from app.services import sarvam


class SarvamApiKeyResolutionTests(unittest.TestCase):
    def test_process_environment_takes_precedence_without_reading_dotenv(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": "process-key"}), \
             patch.object(sarvam, "dotenv_values") as read_dotenv:
            self.assertEqual(sarvam.get_sarvam_api_key(), "process-key")
            read_dotenv.assert_not_called()

    def test_backend_env_file_is_used_when_process_key_is_empty(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": ""}), \
             patch.object(sarvam, "dotenv_values", return_value={"SARVAM_API_KEY": "file-key"}) as read_dotenv:
            self.assertEqual(sarvam.get_sarvam_api_key(), "file-key")
            read_dotenv.assert_called_once_with(sarvam.BACKEND_ENV_FILE)

    def test_missing_key_fails_explicitly(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": ""}), \
             patch.object(sarvam, "dotenv_values", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "SARVAM_API_KEY is not configured"):
                sarvam.get_sarvam_api_key()


if __name__ == "__main__":
    unittest.main()
