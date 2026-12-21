"""Generate the public built-in reference from the editor language registry."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from builtin_registry import builtin_documentation  # noqa: E402
from compiler import language_metadata  # noqa: E402


def main() -> None:
    if language_metadata() is None:
        raise RuntimeError("原生语言服务不可用；请先构建匹配的原生模块。现有函数文档未修改。")
    (ROOT / "docs" / "BUILTINS.md").write_text(builtin_documentation(), encoding="utf-8")


if __name__ == "__main__":
    main()
