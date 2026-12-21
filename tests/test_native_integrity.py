"""Host-side checks for native compiler integrity validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

import compiler  # noqa: E402
from compiler import native_editor_startup_error, native_integrity_error  # noqa: E402


class NativeIntegrityTests(unittest.TestCase):
    def _write_manifest(self, directory: Path, *, module_data: bytes = b"native", **overrides: str | int) -> None:
        module_path = directory / "dsl_compiler.pyd"
        module_path.write_bytes(module_data)
        manifest = {
            "module": "dsl_compiler.pyd",
            "sha256": hashlib.sha256(module_data).hexdigest().upper(),
            "plugin_version": "0.1.0",
            "python_version": "3.13",
            "native_api_version": 1,
        }
        manifest.update(overrides)
        (directory / "native_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_accepts_matching_native_manifest(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self._write_manifest(directory)
            self.assertIsNone(
                native_integrity_error(directory, plugin_version="0.1.0", python_version="3.13")
            )

    def test_accepts_manifest_with_utf8_bom(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self._write_manifest(directory)
            manifest_path = directory / "native_manifest.json"
            # Windows PowerShell 5.1 "Set-Content -Encoding utf8" writes a BOM.
            manifest_path.write_bytes(b"\xef\xbb\xbf" + manifest_path.read_bytes())
            self.assertIsNone(
                native_integrity_error(directory, plugin_version="0.1.0", python_version="3.13")
            )

    def test_rejects_undecodable_manifest(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self._write_manifest(directory)
            (directory / "native_manifest.json").write_bytes(b"\xff\xfe\x00\x00")
            diagnostic = native_integrity_error(directory, plugin_version="0.1.0", python_version="3.13")
            self.assertEqual(diagnostic["code"], "DSL9003")

    def test_rejects_missing_or_modified_native_module(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self._write_manifest(directory)
            (directory / "dsl_compiler.pyd").write_bytes(b"modified")
            diagnostic = native_integrity_error(directory, plugin_version="0.1.0", python_version="3.13")
            self.assertEqual(diagnostic["code"], "DSL9004")

    def test_rejects_plugin_version_or_python_abi_mismatch(self) -> None:
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self._write_manifest(directory)
            version_error = native_integrity_error(directory, plugin_version="0.2.0", python_version="3.13")
            abi_error = native_integrity_error(directory, plugin_version="0.1.0", python_version="3.14")
            self.assertEqual(version_error["code"], "DSL9005")
            self.assertIn("plugin: 0.2.0; native: 0.1.0", version_error["message"])
            self.assertEqual(abi_error["code"], "DSL9006")

    def test_editor_startup_rejects_version_mismatch_before_importing_native(self) -> None:
        diagnostic = {"code": "DSL9005", "message": "Version mismatch", "suggestion": "Rebuild"}
        with patch.object(compiler, "native_integrity_error", return_value=diagnostic), \
             patch.object(compiler.importlib, "import_module") as load:
            self.assertEqual(native_editor_startup_error(), diagnostic)
            load.assert_not_called()

    def test_editor_startup_reports_unloadable_or_outdated_native(self) -> None:
        with patch.object(compiler, "native_integrity_error", return_value=None):
            with patch.object(compiler.importlib, "import_module", side_effect=ImportError("DLL unavailable")):
                self.assertEqual(native_editor_startup_error()["code"], "DSL9001")
            with patch.object(compiler.importlib, "import_module", return_value=SimpleNamespace()):
                self.assertEqual(native_editor_startup_error()["code"], "DSL9007")


if __name__ == "__main__":
    unittest.main()
