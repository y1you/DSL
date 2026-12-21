"""Checks that the editor registry names are implemented by Rust semantics."""

from pathlib import Path
import re
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from builtin_registry import BUILTIN_NAMES  # noqa: E402


class RegistryConsistencyTests(unittest.TestCase):
    def test_registered_functions_exist_in_rust_builtin_dispatch(self) -> None:
        semantics = (ROOT / "native" / "dsl_compiler" / "src" / "semantics.rs").read_text(encoding="utf-8")
        rust_names = set(re.findall(r'"([a-z][a-z0-9_]*)"\s*=>', semantics))
        missing = sorted(set(BUILTIN_NAMES) - rust_names)
        self.assertEqual(missing, [], f"Registry entries missing from Rust semantics: {missing}")

    def test_registry_designer_suffixes_exist_in_lowering_mapping(self) -> None:
        lowering = (ROOT / "designer_plugin" / "DSL" / "DSL" / "lowering.py").read_text(encoding="utf-8")
        for name in BUILTIN_NAMES:
            if name.startswith("get_"):
                self.assertIn(f'"{name}"', lowering)
        self.assertIn('"samplecol"', lowering)
        self.assertIn('"samplelum"', lowering)
