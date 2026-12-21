"""Consistency checks for editor-facing builtin metadata."""

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from builtin_registry import (  # noqa: E402
    BUILTINS,
    COMPLETIONS,
    DESIGNER_VARIABLES,
    FUNCTION_HELP,
    KEYWORDS,
    TYPE_NAMES,
    builtin_definition,
    builtin_documentation,
)


class BuiltinRegistryTests(unittest.TestCase):
    def test_registry_names_are_unique_and_complete(self) -> None:
        names = [spec.name for spec in BUILTINS]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(set(names).issubset(COMPLETIONS))
        self.assertEqual(set(FUNCTION_HELP), set(names))

    def test_registry_contains_editor_language_metadata(self) -> None:
        self.assertTrue(set(TYPE_NAMES).issubset(COMPLETIONS))
        self.assertIn("return", KEYWORDS)
        self.assertIn("$pos", DESIGNER_VARIABLES)
        self.assertEqual(builtin_definition("sample_color"), "samplecol")
        self.assertIsNone(builtin_definition("unknown"))

    def test_every_function_help_contains_signature_and_return_type(self) -> None:
        for spec in BUILTINS:
            self.assertIn(spec.signature, FUNCTION_HELP[spec.name])
            self.assertIn(spec.return_type, FUNCTION_HELP[spec.name])

    def test_registry_has_complete_designer_and_documentation_metadata(self) -> None:
        document = builtin_documentation()
        for spec in BUILTINS:
            self.assertIn(f"### `{spec.name}`", document)
            self.assertTrue(spec.output_property)
            if spec.designer_definition:
                self.assertIn(spec.designer_definition, document)


if __name__ == "__main__":
    unittest.main()
