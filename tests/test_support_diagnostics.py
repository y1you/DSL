import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "designer_plugin/DSL"))
from DSL.support_diagnostics import redact


class RedactionTests(unittest.TestCase):
    def test_nested_credentials_and_free_text_errors_are_redacted(self):
        report = {"token": "hidden", "nested": [{"api_key": "hidden-again"}],
                  "error": "Authorization: Bearer abc.def.xyz failed; api_key=unknown-token; /?token=foo",
                  "message": "provider failed with known-provider-secret"}
        cleaned = str(redact(report, ("known-provider-secret",)))
        for secret in ("hidden", "hidden-again", "abc.def.xyz", "unknown-token", "foo", "known-provider-secret"):
            self.assertNotIn(secret, cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_useful_target_and_job_metadata_survive(self):
        report = {"graph_id": "graph_a", "label": "HSL>Hue", "state": "conflict", "origin": "manual"}
        self.assertEqual(redact(report), report)
