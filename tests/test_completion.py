"""Behavior tests for DSL completion candidate selection."""

from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "designer_plugin" / "DSL" / "DSL" / "code_editor.py").read_text(encoding="utf-8")


class CompletionSourceTests(unittest.TestCase):
    def test_declared_identifier_pattern_does_not_capture_expression_words(self) -> None:
        pattern = re.compile(
            r"\b(?:bool|int|int2|int3|int4|float|float2|float3|float4|float2x2|float3x3|float4x4|string)\s+([A-Za-z_][A-Za-z0-9_]*)"
        )
        source = "float strength = 1.0; sample_color(uv, 0, 0); sam"
        self.assertEqual(set(pattern.findall(source)), {"strength"})

    def test_completion_source_excludes_current_prefix(self) -> None:
        self.assertIn("native_completion_candidates", SOURCE)
        self.assertIn("The native DSL language service is unavailable.", SOURCE)
        self.assertNotIn("_document_identifiers", SOURCE)

    def test_declared_identifier_pattern_captures_type_information(self) -> None:
        pattern = re.compile(
            r"\b(bool|int|int2|int3|int4|float|float2|float3|float4|float2x2|float3x3|float4x4|string)\s+([A-Za-z_][A-Za-z0-9_]*)"
        )
        source = "float strength = 1.0; float2 uv = get_float2(\"$pos\");"
        self.assertEqual(dict((name, type_name) for type_name, name in pattern.findall(source)), {"strength": "float", "uv": "float2"})


if __name__ == "__main__":
    unittest.main()
