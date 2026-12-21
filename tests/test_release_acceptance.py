import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.designer_release_check import CASES, validate


class ReleaseAcceptanceTests(unittest.TestCase):
    def test_pending_missing_evidence_and_package_change_block_release(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "DSL.sdplugin"
            package.write_bytes(b"package-v1")
            report = {"designer_version": "15", "package_sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
                      "cases": {key: {"status": "pending", "evidence": ""} for key in CASES}}
            self.assertTrue(validate(report, package))
            for case in report["cases"].values():
                case.update(status="passed", evidence="Verified with saved test evidence")
            self.assertEqual(validate(report, package), [])
            package.write_bytes(b"package-v2")
            self.assertTrue(validate(report, package))
