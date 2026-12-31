import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gemini_request_diagnostics import classify_rejection, request_summary
from gemini_background_translation import follow_translation


class ProviderError(Exception):
    def __init__(self, message, code=400, details=None):
        super().__init__(message)
        self.code = code
        self.details = details


class DiagnosticTests(unittest.TestCase):
    def test_structured_field_over_message(self):
        error = ProviderError("invalid argument", details={"error": {"details": [
            {"fieldViolations": [{"field": "generation_config.thinking_level",
                                 "description": "invalid value"}]}]}})
        self.assertEqual(classify_rejection(error), "GENERATION_CONFIG_REJECTED")

    def test_known_hints_and_fallback(self):
        for message, expected in [
            ("Invalid response_format schema", "SCHEMA_REJECTED"),
            ("Malformed PDF", "DOCUMENT_REJECTED"),
            ("Request too large", "PAYLOAD_TOO_LARGE"),
            ("Unknown field background", "API_OPTION_REJECTED"),
            ("Invalid argument", "INVALID_REQUEST"),
        ]:
            with self.subTest(message=message):
                self.assertEqual(classify_rejection(ProviderError(message)), expected)

    def test_metadata_has_only_counts_and_flags(self):
        self.assertEqual(request_summary(size=3100000, pages=36, schema=True,
                                         generation=True, background=True),
                         {"pdf_bytes": 3100000, "pages": 36, "schema": True,
                          "generation_config": True, "background": True})

    def test_definite_rejection_removes_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / "job.json"
            def rejected():
                raise ProviderError("bad request")
            with self.assertRaises(ProviderError):
                follow_translation(None, checkpoint, b"pdf", rejected)
            self.assertFalse(checkpoint.exists())

    def test_uncertain_submission_keeps_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / "job.json"
            def uncertain():
                raise TimeoutError("no response")
            with self.assertRaises(TimeoutError):
                follow_translation(None, checkpoint, b"pdf", uncertain)
            self.assertTrue(checkpoint.exists())


if __name__ == "__main__":
    unittest.main()
