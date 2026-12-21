"""Checks that shipped documentation and examples stay aligned with the DSL."""

from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class DocumentationTests(unittest.TestCase):
    def test_required_documentation_exists(self) -> None:
        for relative in (
            "docs/DSL_LANGUAGE.md",
            "docs/BUILTINS.md",
            "docs/EXAMPLES.md",
            "docs/PLUGIN_DEVELOPMENT.md",
            "docs/TEST_REPORT_TEMPLATE.md",
            "skills/dsl-plugin-development/SKILL.md",
            "scripts/package-plugin.ps1",
        ):
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_examples_have_typed_declarations_and_single_return(self) -> None:
        declaration = re.compile(r"\b(?:bool|int|int2|int3|int4|float|float2|float3|float4|float2x2|float3x3|float4x4|string)\s+[A-Za-z_][A-Za-z0-9_]*\s*=")
        for path in sorted(EXAMPLES.glob("*.dsl")):
            source = path.read_text(encoding="utf-8")
            self.assertRegex(source, declaration, path.name)
            self.assertEqual(len(re.findall(r"\breturn\b", source)), 1, path.name)
            self.assertTrue(source.strip().endswith(";"), path.name)

    def test_docs_link_to_install_and_development_guides(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/DSL_LANGUAGE.md", readme)
        self.assertIn("docs/EXAMPLES.md", readme)
        self.assertIn("docs/PLUGIN_DEVELOPMENT.md", readme)
        self.assertIn("docs/INSTALL.md", readme)
        self.assertIn("docs/BUILTINS.md", readme)

    def test_generated_builtin_reference_is_current(self) -> None:
        import subprocess

        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_language_docs.py")],
            check=True,
            cwd=ROOT,
        )
        content = (ROOT / "docs" / "BUILTINS.md").read_text(encoding="utf-8")
        self.assertIn("### `sample_color`", content)
        self.assertIn("Designer inputs:", content)

    def test_generator_preserves_reference_when_native_service_is_unavailable(self) -> None:
        import runpy
        import compiler

        reference = ROOT / "docs" / "BUILTINS.md"
        before = reference.read_bytes()
        with patch.object(compiler, "language_metadata", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "原生语言服务不可用"):
                runpy.run_path(str(ROOT / "scripts" / "generate_language_docs.py"), run_name="__main__")
        self.assertEqual(reference.read_bytes(), before)

    def test_plugin_development_skill_documents_plugin_boundaries(self) -> None:
        development = (ROOT / "skills" / "dsl-plugin-development" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("compatibility_report", development)
        self.assertIn("main thread", development)
        self.assertIn("SHA-256", development)

    def test_packager_uses_designer_sdplugin_extension(self) -> None:
        script = (ROOT / "scripts" / "package-plugin.ps1").read_text(encoding="utf-8")
        self.assertIn('".sdplugin"', script)
        self.assertIn("$packagePath", script)
        self.assertIn("$temporaryZip", script)
        self.assertIn("$packageRoot", script)
        self.assertIn("$moduleDirectory.Name", script)
        self.assertIn("ZipArchiveMode]::Create", script)
        self.assertIn(".Replace('\\', '/')", script)
        self.assertIn("Refusing to package internal or debug files", script)


if __name__ == "__main__":
    unittest.main()
