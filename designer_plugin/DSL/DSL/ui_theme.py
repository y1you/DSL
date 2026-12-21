"""Window-scoped styling; use installed fonts without distributing font files."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QLabel, QSizePolicy


def interface_font() -> QFont:
    installed = set(QFontDatabase.families())
    families = [name for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI") if name in installed]
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if families:
        font.setFamilies(families)
    font.setPointSizeF(9.0)
    return font


def editor_style() -> str:
    # Explicitly scope UI typography: Qt style sheets do not inherit a parent's
    # font consistently. Leave code widgets free to retain their zoom/font.
    family = interface_font().family().replace("'", "")
    controls = ("QLabel", "QPushButton", "QToolButton", "QCheckBox", "QComboBox", "QLineEdit", "QMenu", "QHeaderView", "QTreeWidget", "QListWidget", "QTextBrowser", "QPlainTextEdit#agentInput")
    selectors = ", ".join("QWidget#dslWindow " + control for control in controls)
    return EDITOR_STYLE + selectors + " { font-family: '" + family + "'; font-size: 9pt; }"


def code_font() -> QFont:
    installed = set(QFontDatabase.families())
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    families = [name for name in ("Consolas", "Cascadia Mono", "Microsoft YaHei UI") if name in installed]
    if families:
        font.setFamilies(families)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(10.5)
    return font


class TranslatedLabel(QLabel):
    """Keep message identity separate from its rendered language and raw errors."""

    def __init__(self, translations, language, parent=None, *, elide=False):
        super().__init__(parent)
        self._translations = translations
        self._language = language
        self._message = None
        self._full_text = ""
        self._elide = elide
        self.setTextFormat(Qt.TextFormat.PlainText)
        if elide:
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_message(self, key, **values):
        self._message = (key, values)
        self._render()

    def set_language(self, language):
        self._language = language
        if self._message is not None:
            self._render()

    def setText(self, text):
        self._message = None
        self._show_text(text)

    def _render(self):
        key, values = self._message
        self._show_text(self._translations[self._language][key].format(**values))

    def _show_text(self, text):
        self._full_text = text
        if self._elide:
            self.setToolTip(text)
            text = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.contentsRect().width())
        super().setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._elide:
            self._show_text(self._full_text)


# Surfaces/states follow the Designer references; dividers use a softer gray.
# Unchecked buttons: #262626 at rest, #2d2d2d on hover.
# Checked buttons: #404040 at rest, #4d4d4d on hover.
# The host's #1a8dff is reserved for selection/focus, not filled surfaces.
EDITOR_STYLE = """
QWidget#dslWindow { background: #333333; color: #cccccc; }
QWidget#dslWindow QLabel { color: #cccccc; background: transparent; }
QWidget#dslWindow QPushButton, QWidget#dslWindow QToolButton {
    color: #cccccc; background: #262626; border: 1px solid #3e3e3e;
    border-radius: 2px; padding: 2px 7px; min-height: 18px; min-width: 0;
}
QWidget#dslWindow QPushButton:hover, QWidget#dslWindow QToolButton:hover { background: #2d2d2d; border-color: #4d4d4d; }
QWidget#dslWindow QPushButton:checked, QWidget#dslWindow QToolButton:checked { background: #404040; color: #e3e3e3; border-color: #808080; }
QWidget#dslWindow QPushButton:checked:hover, QWidget#dslWindow QToolButton:checked:hover { background: #4d4d4d; }
QWidget#dslWindow QPushButton:pressed, QWidget#dslWindow QToolButton:pressed { background: #404040; }
QWidget#dslWindow QPushButton:focus, QWidget#dslWindow QToolButton:focus,
QWidget#dslWindow QComboBox:focus { border-color: #1a8dff; }
QWidget#dslWindow QPushButton:disabled, QWidget#dslWindow QToolButton:disabled { background: #333333; color: #808080; }
QWidget#dslWindow QPushButton#compileButton, QWidget#dslWindow QPushButton#agentSend {
    color: #e5e5e5; border-color: #4d4d4d; font-weight: 600; padding-left: 10px; padding-right: 10px;
}
QWidget#dslWindow QPushButton#compileButton:disabled, QWidget#dslWindow QPushButton#agentSend:disabled { background: #333333; color: #666666; }
QWidget#dslWindow QWidget#editorToolbar { background: #333333; }
QWidget#dslWindow QWidget#editorToolbar QPushButton, QWidget#dslWindow QWidget#editorToolbar QToolButton { min-height: 0; padding: 0 7px; }
QWidget#dslWindow QPlainTextEdit, QWidget#dslWindow QTextBrowser, QWidget#dslWindow QLineEdit {
    background: #252525; color: #cccccc; border: 1px solid #4d4d4d;
    border-radius: 3px; padding: 6px; selection-background-color: #1a8dff;
}
QWidget#dslWindow QPlainTextEdit#dslEditor { border: none; border-radius: 0; padding: 6px 0; }
QWidget#dslWindow QPlainTextEdit:focus, QWidget#dslWindow QLineEdit:focus { border-color: #1a8dff; }
QWidget#dslWindow QComboBox {
    background: #2d2d2d; color: #cccccc; border: 1px solid #4d4d4d;
    border-radius: 3px; min-height: 20px; padding: 3px 6px;
}
QWidget#dslWindow QComboBox QAbstractItemView { background: #2d2d2d; color: #cccccc; selection-background-color: #1a8dff; }
QWidget#dslWindow QCheckBox { color: #cccccc; spacing: 6px; }
QWidget#dslWindow QTreeWidget, QWidget#dslWindow QListWidget { background: #333333; color: #cccccc; border: none; outline: none; }
QWidget#dslWindow QTreeWidget::item, QWidget#dslWindow QListWidget::item { padding: 3px 2px; }
QWidget#dslWindow QTreeWidget::item:selected, QWidget#dslWindow QListWidget::item:selected { background: #404040; border: 1px solid #1a8dff; }
QWidget#dslWindow QTreeWidget::item:hover, QWidget#dslWindow QListWidget::item:hover { background: #333333; }
QWidget#dslWindow QHeaderView::section { color: #999999; background: #333333; border: none; padding: 4px; }
QWidget#dslWindow QWidget#symbolsContainer, QWidget#dslWindow QWidget#agentPanel { background: #333333; }
QWidget#dslWindow QWidget#editorContainer { background: #333333; }
QWidget#dslWindow QWidget#panelHeader { background: #2b2b2b; border-bottom: 1px solid #202020; }
QWidget#dslWindow QWidget#panelHeader QToolButton { min-height: 0; padding: 0 4px; }
QWidget#dslWindow QLabel#panelTitle, QWidget#dslWindow QLabel#agentTitle { font-weight: 600; }
QWidget#dslWindow QLabel#agentStatus, QWidget#dslWindow QLabel#agentModel,
QWidget#dslWindow QLabel#agentTokenEstimate, QWidget#dslWindow QLabel#agentShortcut,
QWidget#dslWindow QLabel#cursorStatus { color: #a6a6a6; }
QWidget#dslWindow QWidget#statusBar { border-top: 1px solid #202020; }
QWidget#dslWindow QFrame#graphContextPopup { background: #333333; border: 1px solid #202020; border-radius: 0; }
QWidget#dslWindow QSplitter::handle { background: #202020; width: 1px; }
QWidget#dslWindow QSplitter::handle:hover { background: #202020; }
QWidget#dslWindow QScrollArea { border: none; background: #333333; }
QWidget#dslWindow QWidget#agentMessagesContainer { background: #333333; }
QWidget#dslWindow QWidget#agentInputContainer { background: #333333; border-top: 1px solid #202020; }
QWidget#dslWindow QWidget#agentMessageRow { background: #333333; }
QWidget#dslWindow QWidget#agentMessageCard { background: transparent; border: none; }
QWidget#dslWindow QWidget#agentMessageCard[messageStyle="user"] { background: #2d2d2d; border-radius: 2px; }
QWidget#dslWindow QWidget#agentMessageCard[messageStyle="error"] { background: #333333; border-left: 2px solid #b97878; }
QWidget#dslWindow QLabel#agentMessageRole { color: #cccccc; font-weight: 600; }
QWidget#dslWindow QWidget#agentResultCard { background: #333333; border: 1px solid #4d4d4d; border-radius: 2px; }
QWidget#dslWindow QWidget#agentReasoningCard { background: transparent; border: none; }
QWidget#dslWindow QPlainTextEdit#agentDslCode { border: 1px solid #4d4d4d; padding: 4px 0; }
QWidget#dslWindow QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QWidget#dslWindow QScrollBar::handle:vertical { background: #404040; border: 1px solid #202020; border-radius: 0; min-height: 24px; margin: 0; }
QWidget#dslWindow QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QWidget#dslWindow QScrollBar::handle:horizontal { background: #404040; border: 1px solid #202020; border-radius: 0; min-width: 24px; margin: 0; }
QWidget#dslWindow QScrollBar::add-line, QWidget#dslWindow QScrollBar::sub-line { width: 0; height: 0; }
QWidget#dslWindow QScrollBar::add-page, QWidget#dslWindow QScrollBar::sub-page { background: transparent; }
QWidget#dslWindow QMenu { background: #4d4d4d; color: #cccccc; border: 1px solid #333333; padding: 5px; }
QWidget#dslWindow QMenu::item { padding: 4px 24px 4px 8px; border-radius: 0; }
QWidget#dslWindow QMenu::item:selected { background: #666666; }
QWidget#dslWindow QMenu::separator { height: 1px; background: #333333; margin: 5px; }
"""
