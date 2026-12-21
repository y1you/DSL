"""Generated-source comment contract tests."""

from pathlib import Path
import re
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from DSL.source_guidance import sample_input_annotation_issues  # noqa: E402


class SampleAnnotationTests(unittest.TestCase):
    def test_every_sampled_port_needs_role_image_purpose_and_notes(self):
        source = (
            "// Agent texture slots: 0=颜色, 2=高度\n"
            "// Input 0: connect=底色贴图; purpose=提供混合颜色; notes=使用线性颜色值.\n"
            "// Input 2: connect=灰度高度图; purpose=控制纹理起伏; notes=数值范围为 0 到 1.\n"
            "float4 color = sample_color(uv, 0, 0);\n"
            "return color;\n"
        )
        self.assertEqual(sample_input_annotation_issues(source, {0, 2}), [])
        self.assertEqual(sample_input_annotation_issues("return 1.0;", set()), [])

    def test_missing_or_late_comments_are_rejected(self):
        source = (
            "// Agent texture slots: 0=base, 1=height\n"
            "// Input 0: connect=color image; purpose=base color; notes=linear values.\n"
            "float4 color = sample_color(uv, 0, 0);\n"
            "// Input 1: connect=height image; purpose=bump; notes=0 to 1.\n"
        )
        self.assertIn("Input 1", " ".join(sample_input_annotation_issues(source, {0, 1})))
        self.assertTrue(sample_input_annotation_issues("// Input 0: connect=x; purpose=y; notes=z\nreturn 1.0;", {0}))
        self.assertTrue(sample_input_annotation_issues(
            "// Agent texture slots: 0=TODO\n// Input 0: connect=?; purpose=TODO; notes=?\nreturn 1.0;", {0}
        ))
        self.assertTrue(sample_input_annotation_issues(
            "// Agent texture slots: 0=role\n"
            "// Input 0: connect=required image; purpose=how the sample is used; "
            "notes=range, color space, or assumptions\nreturn 1.0;", {0}
        ))

    def test_shipped_sampler_examples_follow_same_contract(self):
        for folder in (ROOT / "examples", ROOT / "designer_plugin" / "DSL" / "DSL" / "examples"):
            for path in folder.glob("*.dsl"):
                source = path.read_text(encoding="utf-8")
                slots = {int(value) for value in re.findall(r"sample_(?:gray|color)\([^\n]*?,\s*(\d+)\s*,", source)}
                self.assertEqual(sample_input_annotation_issues(source, slots), [], str(path))


if __name__ == "__main__":
    unittest.main()
