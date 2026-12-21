"""Function-help coverage and real Qt viewport hover delivery."""

from pathlib import Path
import os
import re
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
DESIGNER = Path("C:/Program Files/Adobe/Adobe Substance 3D Designer")
_dll_directory = None
if sys.platform == "win32" and DESIGNER.is_dir():
    _dll_directory = os.add_dll_directory(str(DESIGNER))
    os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH", str(DESIGNER / "plugins/platforms"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtGui import QHelpEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolTip  # noqa: E402
from DSL import code_editor  # noqa: E402
from DSL.help_content import EDITOR_FUNCTIONS  # noqa: E402


class HoverHelpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_help_covers_every_compiler_builtin(self):
        native = (ROOT / "native" / "dsl_compiler" / "src" / "lib.rs").read_text(encoding="utf-8")
        start = native.index("    ) in [", native.index("fn get_language_metadata")) + len("    ) in [")
        end = native.index("    ] {", start)
        names = set(re.findall(r'\(\s*"([a-z][a-z0-9_]*)"\s*,\s*"[^"\n]+"\s*,\s*"[^"\n]+"\s*,', native[start:end]))
        self.assertEqual({item.name for item in EDITOR_FUNCTIONS}, names)

    def test_every_function_displays_hover_at_viewport_start(self):
        editor = code_editor.DslCodeEditor()
        editor.resize(700, 100)
        editor.show()
        self.app.processEvents()
        try:
            with patch.object(code_editor, "native_declared_symbols", return_value=[]):
                for item in EDITOR_FUNCTIONS:
                    editor.setPlainText(item.name + "(1);")
                    cursor = editor.textCursor()
                    cursor.setPosition(max(1, len(item.name) // 2))
                    editor.setTextCursor(cursor)
                    self.app.processEvents()
                    point = editor.cursorRect().center()
                    event = QHelpEvent(QEvent.Type.ToolTip, point, editor.viewport().mapToGlobal(point))
                    with patch.object(QToolTip, "showText") as show:
                        QCoreApplication.sendEvent(editor.viewport(), event)
                    self.assertTrue(show.called, item.name)
                    self.assertIn(item.name, show.call_args.args[1], item.name)
        finally:
            editor.close()

    def test_chinese_hover_uses_localized_description(self):
        editor = code_editor.DslCodeEditor()
        editor.set_language("zh")
        editor.setPlainText("sample_gray(uv, 0, 0);")
        editor.resize(500, 100)
        editor.show()
        self.app.processEvents()
        try:
            cursor = editor.textCursor()
            cursor.setPosition(5)
            editor.setTextCursor(cursor)
            self.app.processEvents()
            point = editor.cursorRect().center()
            event = QHelpEvent(QEvent.Type.ToolTip, point, editor.viewport().mapToGlobal(point))
            with patch.object(QToolTip, "showText") as show:
                QCoreApplication.sendEvent(editor.viewport(), event)
            self.assertIn("灰度输入", show.call_args.args[1])
            self.assertIn("每个采样端口", show.call_args.args[1])
        finally:
            editor.close()


if __name__ == "__main__":
    unittest.main()
