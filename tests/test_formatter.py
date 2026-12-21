"""Tests for the non-destructive DSL source formatter."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from formatter import format_source
from compiler import native_format_source


class FormatterTests(unittest.TestCase):
    def test_formats_declarations_calls_and_operators(self) -> None:
        source = 'float2 uv=get_float2("$pos");float strength=1.0;return sample_color(uv,0,0)*strength;'
        self.assertEqual(
            format_source(source),
            'float2 uv = get_float2("$pos");\nfloat strength = 1.0;\nreturn sample_color(uv, 0, 0) * strength;\n',
        )

    def test_preserves_strings_and_comments(self) -> None:
        source = 'string label = "a+b,  c"; // keep  spacing\nreturn 0.5;'
        self.assertEqual(
            format_source(source),
            'string label = "a+b,  c";\n// keep  spacing\nreturn 0.5;\n',
        )

    def test_uses_native_formatter_when_available(self) -> None:
        source = "float value=1.0;"
        native_result = native_format_source(source)
        if native_result is not None:
            self.assertEqual(format_source(source), native_result)

if __name__ == "__main__":
    unittest.main()
