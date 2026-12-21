"""Code-editing widgets used by the DSL Designer plugin."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QRegularExpression, QStringListModel
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import QCompleter, QPlainTextEdit, QTextEdit, QToolTip, QWidget

try:
    from .help_content import EDITOR_FUNCTION_HELP, EDITOR_FUNCTION_HELP_ZH, EDITOR_FUNCTION_NAMES
    from .compiler import (
        native_completion_candidates,
        native_declared_symbols,
        native_editor_identifier_ranges,
        native_editor_is_identifier,
        native_editor_matching_bracket,
    )
except ImportError:
    from help_content import EDITOR_FUNCTION_HELP, EDITOR_FUNCTION_HELP_ZH, EDITOR_FUNCTION_NAMES
    from compiler import (
        native_completion_candidates,
        native_declared_symbols,
        native_editor_identifier_ranges,
        native_editor_is_identifier,
        native_editor_matching_bracket,
    )
BUILTIN_NAMES = EDITOR_FUNCTION_NAMES
FUNCTION_HELP = EDITOR_FUNCTION_HELP
_BUILTIN_HELP_ZH = EDITOR_FUNCTION_HELP_ZH


class _LineNumberArea(QWidget):
    def __init__(self, editor: "DslCodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_number_area(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            block = self._editor.block_at_line_number_y(event.pos().y())
            if block.isValid() and "{" in block.text():
                self._editor.setTextCursor(QTextCursor(block))
                self._editor.toggle_current_fold()
                event.accept()
                return
        super().mousePressEvent(event)


class DslSyntaxHighlighter(QSyntaxHighlighter):
    """Provides a compact HLSL-style syntax palette for DSL source."""

    def __init__(self, document) -> None:
        super().__init__(document)
        self._rules: list[tuple[QRegularExpression, QTextCharFormat]] = []
        self._add_rule(
            r"\b(bool|int|int2|int3|int4|float|float2|float3|float4|float2x2|float3x3|float4x4|string)\b",
            QColor("#61AFEF"),
            bold=True,
        )
        self._add_rule(r"\b(return)\b", QColor("#C678DD"), bold=True)
        self._add_rule(
            r"\b(" + "|".join(re.escape(name) for name in BUILTIN_NAMES) + r")\b",
            QColor("#E5C07B"),
        )
        self._add_rule(r"\b\d+(?:\.\d+)?\b", QColor("#98C379"))
        self._add_rule(r'"(?:\\.|[^"\\])*"', QColor("#D19A66"))
        self._comment_format = QTextCharFormat()
        self._comment_format.setForeground(QColor("#7F9F73"))
        self._comment_expression = QRegularExpression(r"//[^\n]*")

    def _add_rule(self, expression: str, color: QColor, bold: bool = False) -> None:
        text_format = QTextCharFormat()
        text_format.setForeground(color)
        if bold:
            text_format.setFontWeight(QFont.Weight.Bold)
        self._rules.append((QRegularExpression(expression), text_format))

    def highlightBlock(self, text: str) -> None:
        for expression, text_format in self._rules:
            match_iterator = expression.globalMatch(text)
            while match_iterator.hasNext():
                match = match_iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), text_format)
        comment_iterator = self._comment_expression.globalMatch(text)
        while comment_iterator.hasNext():
            match = comment_iterator.next()
            self.setFormat(match.capturedStart(), match.capturedLength(), self._comment_format)


class DslCodeEditor(QPlainTextEdit):
    """Plain-text DSL editor with line numbers and focused editing helpers."""

    _INDENT = " " * 4
    _BRACKETS = {"(": ")", "[": "]", "{": "}"}

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._line_number_area = _LineNumberArea(self)
        self._highlighter = DslSyntaxHighlighter(self.document())
        self._diagnostics: tuple[dict[str, object], ...] = ()
        self._language = "en"
        self._completion_model = QStringListModel(self)
        self._completer = QCompleter(self._completion_model, self)
        self._completer.setWidget(self)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        self._completer.activated.connect(self._insert_completion)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._update_extra_selections)
        self._update_line_number_area_width(0)
        self._update_extra_selections()

    def set_language(self, language: str) -> None:
        self._language = language if language == "zh" else "en"

    def line_number_area_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        # Reserve separate space for the fold marker and a small right margin.
        return 24 + self.fontMetrics().horizontalAdvance("9") * digits

    def paint_line_number_area(self, event) -> None:
        painter = QPainter(self._line_number_area)
        palette = self.palette()
        painter.fillRect(event.rect(), palette.base())
        painter.setPen(QColor("#8A8A8A"))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                marker = "v" if "{" in block.text() and block.next().isVisible() else ">"
                if "{" in block.text():
                    painter.drawText(3, top, 10, self.fontMetrics().height(), Qt.AlignmentFlag.AlignLeft, marker)
                painter.drawText(
                    15,
                    top,
                    self._line_number_area.width() - 18,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def block_at_line_number_y(self, y: int):
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        while block.isValid():
            bottom = top + round(self.blockBoundingRect(block).height())
            if top <= y < bottom:
                return block
            block = block.next()
            top = bottom
        return self.document().findBlock(-1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        content_rect = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(content_rect.left(), content_rect.top(), self.line_number_area_width(), content_rect.height())
        )
        if self.property("fitContent"):
            self.fit_content_height()

    def fit_content_height(self) -> None:
        """Measure after Qt applies the parent style and display scale."""
        self.ensurePolished()
        block = self.document().firstBlock()
        height = 0.0
        while block.isValid():
            height += self.blockBoundingRect(block).height()
            block = block.next()
        margins = self.contentsMargins()
        height += 2 * self.document().documentMargin() + margins.top() + margins.bottom()
        height += self.horizontalScrollBar().sizeHint().height() + 4
        target = round(height)
        if self.minimumHeight() != target or self.maximumHeight() != target:
            self.setFixedHeight(target)

    def keyPressEvent(self, event) -> None:
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Space:
            self._show_completions(force=True)
            return
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._completer.popup().isVisible():
            self._accept_current_completion()
            return
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            self._indent_selection(-1)
            return
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_M:
            self.toggle_current_fold()
            return
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Slash:
            self.toggle_line_comment()
            return
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_D:
            self.duplicate_current_line()
            return
        if event.modifiers() == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            if event.key() == Qt.Key.Key_Up:
                self.move_current_line(-1)
                return
            if event.key() == Qt.Key.Key_Down:
                self.move_current_line(1)
                return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._insert_indented_newline()
            return
        if event.key() == Qt.Key.Key_Tab and not event.modifiers():
            if self.textCursor().hasSelection():
                self._indent_selection(1)
            else:
                self.textCursor().insertText(self._INDENT)
            return
        if event.text() in self._BRACKETS:
            cursor = self.textCursor()
            selected = cursor.selectedText()
            cursor.insertText(event.text() + selected + self._BRACKETS[event.text()])
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)
            return
        if event.text() in self._BRACKETS.values() and self.document().characterAt(self.textCursor().position()) == event.text():
            cursor = self.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Right)
            self.setTextCursor(cursor)
            return
        super().keyPressEvent(event)
        if event.text().isalnum() or event.text() == "_":
            self._show_completions(force=False)

    def _indent_selection(self, direction: int) -> None:
        cursor = self.textCursor()
        start = cursor.block()
        end = cursor.block() if not cursor.hasSelection() else self.document().findBlock(cursor.selectionEnd())
        if cursor.hasSelection() and end.position() == cursor.selectionEnd() and end != start:
            end = end.previous()
        positions: list[int] = []
        block = start
        while block.isValid():
            positions.append(block.position())
            if block == end:
                break
            block = block.next()
        edit = QTextCursor(self.document())
        edit.beginEditBlock()
        for position in reversed(positions):
            edit.setPosition(position)
            if direction > 0:
                edit.insertText(self._INDENT)
            else:
                text = self.document().findBlock(position).text()
                remove = min(len(text) - len(text.lstrip(" \t")), len(self._INDENT))
                if remove:
                    edit.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, remove)
                    edit.removeSelectedText()
        edit.endEditBlock()

    def toggle_line_comment(self) -> None:
        """Toggle // on the selected lines, or on the current line."""
        cursor = self.textCursor()
        start = cursor.block()
        end = cursor.block() if not cursor.hasSelection() else cursor.document().findBlock(cursor.selectionEnd())
        if cursor.hasSelection() and end.position() == cursor.selectionEnd() and end != start:
            end = end.previous()
        blocks = []
        block = start
        while block.isValid():
            blocks.append(block)
            if block == end:
                break
            block = block.next()
        non_empty = [block.text() for block in blocks if block.text().strip()]
        uncomment = bool(non_empty) and all(text.lstrip().startswith("//") for text in non_empty)
        edit = QTextCursor(self.document())
        edit.beginEditBlock()
        for block in blocks:
            edit.setPosition(block.position())
            text = block.text()
            indent = len(text) - len(text.lstrip(" \t"))
            edit.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, indent)
            if uncomment:
                if text[indent:indent + 2] == "//":
                    edit.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 2)
                    if len(text) > indent + 2 and text[indent + 2] == " ":
                        edit.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
                    edit.removeSelectedText()
            else:
                edit.insertText("// ")
        edit.endEditBlock()

    def duplicate_current_line(self) -> None:
        cursor = self.textCursor()
        block = cursor.block()
        text = block.text()
        edit = QTextCursor(block)
        edit.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        edit.insertText("\n" + text)

    def move_current_line(self, offset: int) -> None:
        if offset not in (-1, 1):
            return
        cursor = self.textCursor()
        block = cursor.block()
        target = block.previous() if offset < 0 else block.next()
        if not target.isValid():
            return
        text = block.text()
        edit = QTextCursor(block)
        edit.select(QTextCursor.SelectionType.LineUnderCursor)
        edit.removeSelectedText()
        edit.deleteChar()
        if offset < 0:
            insert = QTextCursor(target)
            insert.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            insert.insertText(text + "\n")
        else:
            insert = QTextCursor(target)
            insert.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            insert.insertText("\n" + text)
        self.setTextCursor(insert)

    def toggle_current_fold(self) -> None:
        block = self.textCursor().block()
        if "{" not in block.text():
            return
        next_block = block.next()
        if next_block.isValid() and not next_block.isVisible():
            self._unfold_after(block)
            return
        depth = block.text().count("{") - block.text().count("}")
        end = next_block
        while end.isValid() and depth > 0:
            depth += end.text().count("{") - end.text().count("}")
            end = end.next()
        if depth != 0:
            return
        hidden = next_block
        while hidden != end:
            hidden.setVisible(False)
            hidden.setLineCount(0)
            hidden = hidden.next()
        self.document().markContentsDirty(block.position(), max(0, end.position() - block.position()))
        self.document().adjustSize()
        self.document().documentLayout().requestUpdate()
        self.viewport().update()
        self._line_number_area.update()

    def _unfold_after(self, block) -> None:
        """Restore every block in the folded brace range, including nested blocks."""
        depth = block.text().count("{") - block.text().count("}")
        hidden = block.next()
        end = hidden
        while end.isValid() and depth > 0:
            depth += end.text().count("{") - end.text().count("}")
            end = end.next()
        if depth != 0:
            return
        hidden = block.next()
        while hidden.isValid() and hidden != end:
            hidden.setVisible(True)
            hidden.setLineCount(1)
            hidden = hidden.next()
        self.document().markContentsDirty(block.position(), max(0, end.position() - block.position()))
        self.document().adjustSize()
        self.document().documentLayout().requestUpdate()
        self.viewport().update()
        self._line_number_area.update()

    def _show_completions(self, force: bool) -> None:
        prefix = self._completion_prefix()
        if not force and len(prefix) < 2:
            self._completer.popup().hide()
            return
        self._completion_model.setStringList(self._completion_candidates(prefix))
        self._completer.setCompletionPrefix(prefix)
        popup = self._completer.popup()
        popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
        rectangle = self.cursorRect()
        rectangle.setWidth(popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width())
        self._completer.complete(rectangle)

    def _accept_current_completion(self) -> None:
        popup = self._completer.popup()
        current_index = popup.currentIndex()
        completion = self._completer.completionModel().data(current_index)
        if isinstance(completion, str):
            self._insert_completion(completion)
        popup.hide()

    def _completion_prefix(self) -> str:
        text_before_cursor = self.toPlainText()[: self.textCursor().position()]
        match = re.search(r"[A-Za-z_$][A-Za-z0-9_$]*$", text_before_cursor)
        return match.group(0) if match else ""

    def _completion_candidates(self, prefix: str) -> list[str]:
        native_candidates = native_completion_candidates(self.toPlainText(), prefix)
        if native_candidates is None:
            raise RuntimeError("The native DSL language service is unavailable.")
        return native_candidates

    def _declared_identifiers(self) -> set[str]:
        return set(self._declared_identifier_types())

    def _declared_identifier_types(self) -> dict[str, str]:
        native_symbols = native_declared_symbols(self.toPlainText())
        if native_symbols is None:
            raise RuntimeError("The native DSL language service is unavailable.")
        return {name: type_name for name, type_name, _line in native_symbols}

    def _insert_completion(self, completion: str) -> None:
        if not completion:
            return
        cursor = self.textCursor()
        prefix_length = len(self._completion_prefix())
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, prefix_length)
        cursor.insertText(completion)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.FontChange and hasattr(self, "_line_number_area"):
            self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
            self._update_line_number_area_width(0)
            self._line_number_area.update()
        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                cursor = self.cursorForPosition(event.position().toPoint())
                cursor.select(QTextCursor.SelectionType.WordUnderCursor)
                if self.go_to_definition(cursor.selectedText()):
                    event.accept()
                    return True
        return super().event(event)

    def viewportEvent(self, event) -> bool:
        # QPlainTextEdit delivers hover events through its viewport.
        if event.type() == QEvent.Type.ToolTip:
            position = event.position().toPoint() if hasattr(event, "position") else event.pos()
            cursor = self.cursorForPosition(position)
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            identifier = cursor.selectedText()
            help_text = self._hover_help(identifier)
            if help_text is None and identifier:
                type_name = self._declared_identifier_types().get(identifier)
                if type_name:
                    declared = "在当前 DSL 源码中声明。" if self._language == "zh" else "Declared in this DSL source."
                    help_text = f"{identifier}: {type_name}\n{declared}"
            if help_text:
                QToolTip.showText(event.globalPos(), help_text, self.viewport())
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(event)

    def _hover_help(self, identifier: str) -> str | None:
        help_text = FUNCTION_HELP.get(identifier)
        if help_text is None or self._language != "zh":
            return help_text
        signature, _separator, _description = help_text.partition("\n")
        return f"{signature}\n{_BUILTIN_HELP_ZH.get(identifier, _description)}"

    def symbol_entries(self) -> list[tuple[str, str, int]]:
        """Return declarations in source order for the optional symbol outline."""
        native_symbols = native_declared_symbols(self.toPlainText())
        if native_symbols is None:
            raise RuntimeError("The native DSL language service is unavailable.")
        return native_symbols

    def go_to_definition(self, identifier: str) -> bool:
        for name, _type_name, line in self.symbol_entries():
            if name != identifier:
                continue
            block = self.document().findBlockByNumber(line - 1)
            if not block.isValid():
                return False
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.StartOfWord)
            self.setTextCursor(cursor)
            self.centerCursor()
            self.setFocus()
            return True
        return False

    def _insert_indented_newline(self) -> None:
        cursor = self.textCursor()
        block_text = cursor.block().text()
        leading_space_count = len(block_text) - len(block_text.lstrip(" \t"))
        indentation = block_text[:leading_space_count]
        preceding_character = self.document().characterAt(max(0, cursor.position() - 1))
        following_character = self.document().characterAt(cursor.position())
        if preceding_character == "{":
            indentation += self._INDENT
        cursor.insertText("\n" + indentation)
        if preceding_character == "{" and following_character == "}":
            cursor.insertText("\n" + block_text[:leading_space_count])
            cursor.movePosition(QTextCursor.MoveOperation.Up)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfLine)
            self.setTextCursor(cursor)

    def _update_line_number_area_width(self, _new_block_count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect, vertical_offset: int) -> None:
        if vertical_offset:
            self._line_number_area.scroll(0, vertical_offset)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def _update_extra_selections(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = []
        if not self.isReadOnly():
            current_line = QTextEdit.ExtraSelection()
            current_line.format.setBackground(QColor("#2D2D2D"))
            current_line.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            current_line.cursor = self.textCursor()
            current_line.cursor.clearSelection()
            selections.append(current_line)
        selections.extend(self._bracket_selections())
        selections.extend(self._word_occurrence_selections())
        selections.extend(self._diagnostic_selections())
        self.setExtraSelections(selections)

    def _word_occurrence_selections(self) -> list[QTextEdit.ExtraSelection]:
        cursor = self.textCursor()
        probe = QTextCursor(cursor)
        probe.select(QTextCursor.SelectionType.WordUnderCursor)
        word = probe.selectedText()
        valid = native_editor_is_identifier(word, True)
        if not word or valid is not True:
            return []
        selections: list[QTextEdit.ExtraSelection] = []
        ranges = native_editor_identifier_ranges(self.toPlainText(), word)
        if ranges is None:
            raise RuntimeError("The native DSL editor service is unavailable.")
        for start, length in ranges:
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor("#3A4D68"))
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, False)
            selection.cursor = QTextCursor(self.document())
            selection.cursor.setPosition(start)
            selection.cursor.movePosition(
                QTextCursor.MoveOperation.Right,
                QTextCursor.MoveMode.KeepAnchor,
                length,
            )
            selections.append(selection)
        return selections

    def rename_identifier(self, old_name: str, new_name: str) -> int:
        valid = native_editor_is_identifier(new_name, False)
        if valid is not True or old_name == new_name:
            return 0
        source = self.toPlainText()
        matches = native_editor_identifier_ranges(source, old_name)
        if matches is None:
            raise RuntimeError("The native DSL editor service is unavailable.")
        if not matches:
            return 0
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        for start, length in reversed(matches):
            cursor.setPosition(start)
            cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, length)
            cursor.insertText(new_name)
        cursor.endEditBlock()
        return len(matches)

    def set_diagnostics(self, diagnostics: tuple[dict[str, object], ...]) -> None:
        self._diagnostics = diagnostics
        self._update_extra_selections()

    def go_to_diagnostic(self, diagnostic: dict[str, object]) -> None:
        line = max(1, int(diagnostic.get("line", 1)))
        column = max(1, int(diagnostic.get("column", 1)))
        block = self.document().findBlockByNumber(line - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, column - 1)
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    def _diagnostic_selections(self) -> list[QTextEdit.ExtraSelection]:
        selections: list[QTextEdit.ExtraSelection] = []
        for diagnostic in self._diagnostics:
            severity = diagnostic.get("severity")
            if severity not in {"Error", "Warning"}:
                continue
            line = max(1, int(diagnostic.get("line", 1)))
            column = max(1, int(diagnostic.get("column", 1)))
            block = self.document().findBlockByNumber(line - 1)
            if not block.isValid():
                continue
            selection = QTextEdit.ExtraSelection()
            selection.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            selection.format.setUnderlineColor(
                QColor("#f14c4c") if severity == "Error" else QColor("#cca700")
            )
            selection.cursor = QTextCursor(block)
            selection.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, column - 1)
            selection.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
            selections.append(selection)
        return selections

    def _bracket_selections(self) -> list[QTextEdit.ExtraSelection]:
        cursor_position = self.textCursor().position()
        candidates = (cursor_position - 1, cursor_position)
        for position in candidates:
            character = self.document().characterAt(position)
            if character in self._BRACKETS:
                match_position = self._find_matching_bracket(position, character, self._BRACKETS[character], 1)
            elif character in self._BRACKETS.values():
                opening = next(opening for opening, closing in self._BRACKETS.items() if closing == character)
                match_position = self._find_matching_bracket(position, character, opening, -1)
            else:
                continue
            if match_position is not None:
                return [self._bracket_selection(position), self._bracket_selection(match_position)]
        return []

    def _find_matching_bracket(self, start: int, bracket: str, matching: str, direction: int) -> int | None:
        result = native_editor_matching_bracket(self.toPlainText(), start)
        if result is None:
            return None
        return result

    def _bracket_selection(self, position: int) -> QTextEdit.ExtraSelection:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(QColor("#466A8F"))
        selection.cursor = QTextCursor(self.document())
        selection.cursor.setPosition(position)
        selection.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
        return selection
