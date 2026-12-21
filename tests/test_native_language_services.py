"""Contract checks for Python glue around Rust language services."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from compiler import native_completion_candidates, native_declared_symbols  # noqa: E402


class NativeLanguageServiceTests(unittest.TestCase):
    def test_symbols_and_completions_use_native_service_when_staged(self) -> None:
        source = 'float strength = 1.0; float2 uv = get_float2("$pos");'
        symbols = native_declared_symbols(source)
        candidates = native_completion_candidates(source, "st")
        if symbols is not None:
            self.assertEqual(symbols, [("strength", "float", 1), ("uv", "float2", 1)])
        if candidates is not None:
            self.assertEqual(candidates, ["step", "strength", "string"])


if __name__ == "__main__":
    unittest.main()
