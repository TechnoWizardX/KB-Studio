import logging
from pathlib import Path
from typing import NamedTuple

from lark.exceptions import (
    LexError,
    ParseError,
    UnexpectedCharacters,
    UnexpectedEOF,
    UnexpectedToken,
)
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QShortcut,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QTextEdit,
    QToolTip,
    QWidget,
)

from src.core.signals import signals
from src.lark_syntax.parser import SCSParser
from src.gui.code_editor.diagnostics import Diagnostic
from src.gui.syntax_highlighter import SCSHighlighter
from src.utils.config_manager import ConfigManager
from src.utils.security import get_project_root, safe_path
from src.utils.theme_manager import ThemeManager

logger = logging.getLogger(__name__)


class _ErrorInfo(NamedTuple):
    """Everything needed to render one parser diagnostic."""

    summary: str
    expected: set[str]
    start: int | None
    end: int | None
    line: int | None
    column: int | None
    code: str = "syntax"


TERMINAL_LABELS = {
    "ID": "identifier",
    "ALIAS": "alias",
    "STRING": "string",
    "EDGE_T": "connector",
    "LPAREN": "'('",
    "RPAREN": "')'",
    "LPAREN_STAR": "'(*'",
    "STAR_RPAREN": "'*)'",
    "LBRACE": "'{'",
    "RBRACE": "'}'",
    "LANGLE": "'<'",
    "RANGLE": "'>'",
    "LBRACKET": "'['",
    "RBRACKET": "']'",
    "LBRACKET_STAR": "'[*'",
    "STAR_RBRACKET": "'*]'",
    "ELLIPSIS": "'...'",
    "EQUALS": "'='",
    "COLON": "':'",
    "DCOLON": "'::'",
    "SEP": "';'",
    "END_SENTENCE": "';;'",
    "UNDERSCORE": "'_'",
    "DOT": "'.'",
    "DOTDOT": "'..'",
    "$END": "end of input",
}


class CodeEditor(QPlainTextEdit):
    syntax_status_changed = Signal(object)
    diagnostics_changed = Signal(object)
    cursor_moved = Signal(int, int)
    saved_as = Signal(str)

    parser = SCSParser()
    bracket_pairs = {"(": ")", "[": "]", "{": "}"}
    closing_brackets = {
        closing: opening for opening, closing in bracket_pairs.items()
    }

    def __init__(self, path: str | Path | None = None):
        super().__init__()
        self.setObjectName("codeEditor")
        self.abs_path = Path(path).resolve() if path else None
        self.deleted_on_disk = False
        self.syntax_error: str | None = None
        self.diagnostics: list[Diagnostic] = []
        self.error_ranges: list[tuple[int, int]] = []
        self.error_lines: set[int] = set()
        self._error_summary: str | None = None
        self._error_format = QTextCharFormat()
        self._error_format.setUnderlineStyle(
            QTextCharFormat.UnderlineStyle.SpellCheckUnderline
        )
        self._error_line_format = QTextCharFormat()
        self._update_error_colors()
        self.setViewportMargins(20, 0, 0, 0)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        self.line_number_area = LineNumberArea(self)
        self.shortcut_zoom_in = QShortcut(QKeySequence("Ctrl++"), self)
        self.shortcut_zoom_in.activated.connect(self.zoom_in)
        self.shortcut_zoom_out = QShortcut(QKeySequence("Ctrl+-"), self)
        self.shortcut_zoom_out.activated.connect(self.zoom_out)
        self.shorcut_save_changes = QShortcut(QKeySequence("Ctrl+S"), self)
        self.shorcut_save_changes.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self.shorcut_save_changes.activated.connect(self.save_changes)

        self.line_highlight = ThemeManager.get_color("line_highlight_color")
        self._search_ranges: list[tuple[int, int]] = []
        self._search_current = -1
        self.highlighter = SCSHighlighter(self.document(), self.parser)
        self.blockCountChanged.connect(self.update_line_area_width)
        self.updateRequest.connect(self.update_line_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.textChanged.connect(self._clear_stale_search_highlights)

        self.parse_timer = QTimer(self)
        self.parse_timer.timeout.connect(self.parse_syntax)
        self.parse_timer.setSingleShot(True)
        self.parse_timer.setInterval(500)
        self.textChanged.connect(self.reset_changed_timer)
        self._parsing_syntax = False
        self._loading_file = False

        self.save_timer = QTimer(self)
        self.save_timer.timeout.connect(self.save_changes)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(400)
        self.textChanged.connect(self.reset_changed_timer)

        signals.theme_changed.connect(self.on_theme_changed)
        signals.auto_save_changed.connect(self.on_auto_save_changed)
        if self.abs_path is not None:
            self.load_file(self.abs_path)

        self.cursorPositionChanged.connect(self._emit_cursor_position)

    def _emit_cursor_position(self) -> None:
        cursor = self.textCursor()
        self.cursor_moved.emit(
            cursor.blockNumber() + 1,
            cursor.positionInBlock() + 1,
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cursor = self.textCursor()
        text = event.text()

        modifiers = event.modifiers()
        shortcut_modifiers = (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        if not self.isReadOnly() and text in self.bracket_pairs and not modifiers & shortcut_modifiers:
            closing = self.bracket_pairs[text]
            selected_text = cursor.selectedText()
            if selected_text:
                selected_text = selected_text.replace("\u2029", "\n")
                cursor.insertText(f"{text}{selected_text}{closing}")
                cursor.setPosition(cursor.position() - 1)
            else:
                cursor.insertText(f"{text}{closing}")
                cursor.movePosition(QTextCursor.MoveOperation.PreviousCharacter)
            self.setTextCursor(cursor)
            return

        if not self.isReadOnly() and text == "*" and not modifiers & shortcut_modifiers and not cursor.hasSelection():
            position = cursor.position()
            content = self.toPlainText()
            if (position > 0 and position < len(content)
                and content[position - 1] == "(" and content[position] == ")"
                ):
                cursor.setPosition(position - 1)
                cursor.setPosition(position + 1, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText("(**)")
                cursor.setPosition(position + 1)
                self.setTextCursor(cursor)
                return

        if (
            not self.isReadOnly()
            and (text in self.closing_brackets or text == "*")
            and not modifiers & shortcut_modifiers
            and not cursor.hasSelection()
        ):
            content = self.toPlainText()
            if cursor.position() < len(content):
                next_character = content[cursor.position()]
                if next_character == text or (
                    text == "*"
                    and content[cursor.position() : cursor.position() + 2] == "*)"
                ):
                    cursor.movePosition(QTextCursor.MoveOperation.NextCharacter)
                    self.setTextCursor(cursor)
                    return

        if (
            not self.isReadOnly()
            and event.key() == Qt.Key.Key_Backspace
            and not modifiers & shortcut_modifiers
            and not cursor.hasSelection()
        ):
            position = cursor.position()
            content = self.toPlainText()
            if content[position - 2 : position] == "(*" and content[position : position + 2] == "*)":
                cursor.setPosition(position - 2)
                cursor.setPosition(position + 2, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                self.setTextCursor(cursor)
                return
            if position > 0 and position < len(content):
                previous_character = content[position - 1]
                next_character = content[position]
                if self.bracket_pairs.get(previous_character) == next_character:
                    cursor.setPosition(position - 1)
                    cursor.setPosition(
                        position + 1, QTextCursor.MoveMode.KeepAnchor
                    )
                    cursor.removeSelectedText()
                    self.setTextCursor(cursor)
                    return

        super().keyPressEvent(event)

    def reset_changed_timer(self) -> None:
        if self._parsing_syntax or self._loading_file:
            return
        # The old underline points at offsets from the previous text; hide it
        # until the debounced parse reports the new diagnostic.
        self._clear_stale_error_visuals()
        self.parse_timer.start()
        if self.abs_path is not None and ConfigManager.get("auto_save"):
            self.save_timer.start()
        else:
            self.save_timer.stop()
    def on_auto_save_changed(self, enabled: bool) -> None:
        if enabled and self.abs_path is not None and self.document().isModified():
            self.save_timer.start()
        else:
            self.save_timer.stop()

    def line_number_area_width(self) -> int:
        digits = 1
        count = max(1, self.blockCount())
        while count >= 10:
            count //= 10
            digits += 1
        return 20 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_area_width(self) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_area(self, rect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(
                0, rect.y(), self.line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self.update_line_area_width()

    def highlight_current_line(self) -> None:
        self._refresh_extra_selections()

    def _refresh_extra_selections(self) -> None:
        """Merge current-line, error and find/search highlights."""
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(self.line_highlight))
            selection.format.setProperty(
                QTextFormat.Property.FullWidthSelection, True
            )
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)

        if self.error_lines:
            for line in sorted(self.error_lines):
                block = self.document().findBlockByNumber(line)
                if not block.isValid():
                    continue
                selection = QTextEdit.ExtraSelection()
                selection.format = QTextCharFormat(self._error_line_format)
                selection.format.setProperty(
                    QTextFormat.Property.FullWidthSelection, True
                )
                selection.cursor = QTextCursor(block)
                extra_selections.append(selection)

        if self._search_ranges:
            match_color = QColor(ThemeManager.get_color("selection"))
            current_color = QColor(ThemeManager.get_color("accent"))
            length = self.document().characterCount()
            for index, (start, size) in enumerate(self._search_ranges):
                start = max(0, min(start, length - 1))
                end = max(start, min(start + size, length - 1))
                if end <= start:
                    continue
                selection = QTextEdit.ExtraSelection()
                selection.format.setBackground(
                    current_color if index == self._search_current else match_color
                )
                cursor = QTextCursor(self.document())
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                selection.cursor = cursor
                extra_selections.append(selection)

        if self.error_ranges:
            document_length = max(0, self.document().characterCount() - 1)
            for start, end in self.error_ranges:
                start = max(0, min(start, document_length))
                end = max(start, min(end, document_length))
                if end <= start:
                    continue
                selection = QTextEdit.ExtraSelection()
                selection.format = QTextCharFormat(self._error_format)
                cursor = QTextCursor(self.document())
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                selection.cursor = cursor
                extra_selections.append(selection)

        self.setExtraSelections(extra_selections)

    def set_search_highlights(
        self, ranges: list[tuple[int, int]], current_index: int = -1
    ) -> None:
        """Highlight all find matches, with a stronger colour for the current."""
        self._search_ranges = list(ranges)
        self._search_current = current_index
        self._refresh_extra_selections()

    def clear_search_highlights(self) -> None:
        if not self._search_ranges:
            return
        self._search_ranges = []
        self._search_current = -1
        self._refresh_extra_selections()

    def _clear_stale_search_highlights(self) -> None:
        # Editing changes offsets; the find controller recomputes matches.
        self.clear_search_highlights()

    def goto_range(
        self, start: int, length: int = 0, *, focus: bool = True
    ) -> None:
        """Reveal a document range without losing the find bar's focus."""
        document_length = max(0, self.document().characterCount() - 1)
        start = max(0, min(start, document_length))
        end = max(start, min(start + length, document_length))
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        if end > start:
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.centerCursor()
        if focus:
            self.setFocus()

    def goto_line(
        self,
        line: int,
        column: int = 1,
        length: int = 0,
        *,
        focus: bool = True,
    ) -> None:
        """Jump to a 1-based line/column and optionally select a range."""
        block = self.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        start = block.position() + max(0, column - 1)
        self.goto_range(start, length, focus=focus)

    def zoom_in(self, amount: int = 2) -> None:
        self.zoomIn(amount)
        self.line_number_area.setFont(self.font())
        self.update_line_area_width()

    def zoom_out(self, amount: int = 2) -> None:
        self.zoomOut(amount)
        self.line_number_area.setFont(self.font())
        self.update_line_area_width()

    def load_file(self, file_path: str | Path) -> None:
        safe_file = safe_path(get_project_root(), str(file_path))
        text = safe_file.read_text(encoding="utf-8")
        self.abs_path = safe_file
        self.deleted_on_disk = False
        self._reset_diagnostics()
        self._loading_file = True
        try:
            self.setPlainText(text)
            self.document().setModified(False)
        finally:
            self._loading_file = False
        self.parse_timer.start()
        self.save_timer.stop()
        self.update_line_area_width()

    def save_as(self) -> bool:
        """Ask for a path and save the document there."""
        try:
            project_root = get_project_root()
            suggested = project_root / (
                self.abs_path.name if self.abs_path else "untitled.scs"
            )
        except ValueError:
            project_root = Path.cwd()
            suggested = project_root / "untitled.scs"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save file",
            str(suggested),
            "SCS files (*.scs);;All files (*)",
        )
        if not selected:
            return False
        try:
            safe_file = safe_path(project_root, selected)
            safe_file.write_text(self.toPlainText(), encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as error:
            QMessageBox.critical(
                self, "Cannot save file", f"{selected}\n\n{error}"
            )
            return False
        self.abs_path = safe_file
        self.deleted_on_disk = False
        self.document().setModified(False)
        self.saved_as.emit(str(safe_file))
        return True

    def save_changes(self) -> bool:
        file_path = self.abs_path
        if not file_path:
            return self.save_as()
        if not self.document().isModified():
            return True
        try:
            safe_file = safe_path(get_project_root(), str(file_path))
            safe_file.write_text(self.toPlainText(), encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as error:
            QMessageBox.critical(
                self, "Cannot save file", f"{file_path}\n\n{error}"
            )
            return False
        self.document().setModified(False)
        return True

    def parse_syntax(self):
        self._parsing_syntax = True
        try:
            return self._parse_syntax()
        finally:
            self._parsing_syntax = False

    def _parse_syntax(self):
        text = self.toPlainText()
        if not text:
            self._reset_diagnostics()
            return
        try:
            tree = self.parser.parse(text)
        except UnexpectedToken as error:
            self._apply_error_info(self._describe_error(error, text), text)
        except UnexpectedCharacters as error:
            self._apply_error_info(self._describe_error(error, text), text)
        except UnexpectedEOF as error:
            self._apply_error_info(self._describe_error(error, text), text)
        except LexError as error:
            self._apply_error_info(
                _ErrorInfo(f"Lexer error: {error}", set(), None, None, None, None),
                text,
            )
        except ParseError as error:
            self._apply_error_info(
                _ErrorInfo(f"Parse error: {error}", set(), None, None, None, None),
                text,
            )
        except Exception as error:
            logger.exception("Internal parser error")
            self._apply_error_info(
                _ErrorInfo(
                    f"Internal parser error: {type(error).__name__}",
                    set(),
                    None,
                    None,
                    None,
                    None,
                ),
                text,
            )
        else:
            self._reset_diagnostics()
            self.highlighter.apply_parse_result(tree)
            return tree

    def _set_syntax_error(self, error: str | None) -> None:
        self.syntax_error = error
        self.syntax_status_changed.emit(error)

    def _reset_diagnostics(self) -> None:
        """Remove every error marker and clear the Problems message."""
        self.error_ranges = []
        self.error_lines = set()
        self._error_summary = None
        self._set_syntax_error(None)
        self._set_diagnostics([])
        self.line_number_area.update()
        self._refresh_extra_selections()

    def _set_diagnostics(self, diagnostics: list[Diagnostic]) -> None:
        self.diagnostics = list(diagnostics)
        self.diagnostics_changed.emit(self.diagnostics)

    def _clear_stale_error_visuals(self) -> None:
        """Hide markers whose offsets no longer match the edited text.

        The message stays in the Problems panel until the debounced parse
        reports the new state, so the panel does not flicker on every key.
        """
        if not self.error_ranges and not self.error_lines:
            return
        self.error_ranges = []
        self.error_lines = set()
        self._error_summary = None
        self.line_number_area.update()
        self._refresh_extra_selections()

    def _describe_error(self, error, text: str) -> _ErrorInfo:
        """Turn a Lark exception into a readable, navigable diagnostic."""
        expected = set(getattr(error, "expected", ()) or ())
        token = getattr(error, "token", None)
        token_type = getattr(token, "type", "")
        line = getattr(error, "line", None)
        column = getattr(error, "column", None)
        pos = getattr(error, "pos_in_stream", None)
        code = "syntax"

        if isinstance(error, UnexpectedToken):
            if token_type == "$END":
                summary = "Unexpected end of input"
                code = "unexpected-eof"
                start, end = self._end_of_input_range(text)
                if end is not None:
                    line, column = self._line_column_for_offset(text, end)
            else:
                value = getattr(token, "value", "")
                summary = f"Unexpected token {self._shorten_repr(value)}"
                code = "unexpected-token"
                start = getattr(token, "start_pos", None)
                end = getattr(token, "end_pos", None)
                if start is None:
                    start = pos
                if end is None and start is not None:
                    end = start + max(1, len(str(value)))
                start, end = self._clamp_range(text, start, end)
        elif isinstance(error, UnexpectedCharacters):
            char = getattr(error, "char", "?")
            summary = f"Invalid character {self._shorten_repr(char)}"
            code = "invalid-character"
            start = pos
            end = None if start is None else start + max(1, len(str(char)))
            start, end = self._clamp_range(text, start, end)
        elif isinstance(error, UnexpectedEOF):
            summary = "Unexpected end of input"
            code = "unexpected-eof"
            start, end = self._end_of_input_range(text)
            if end is not None:
                line, column = self._line_column_for_offset(text, end)
        else:
            summary = str(error) or type(error).__name__
            start, end = self._clamp_range(
                text, pos, None if pos is None else pos + 1
            )

        if start is not None and end is not None and line is None:
            line, column = self._line_column_for_offset(text, end)
        if line is not None:
            line = max(1, int(line))
        if column is not None:
            column = max(1, int(column))
        return _ErrorInfo(
            summary, expected, start, end, line, column, code
        )

    def _apply_error_info(self, info: _ErrorInfo, text: str) -> None:
        self._error_summary = self._format_summary(info)
        self._set_syntax_error(self._format_message(info, text))
        if info.start is not None and info.end is not None:
            start = self._to_qt_offset(text, info.start)
            end = self._to_qt_offset(text, info.end)
            self.error_ranges = [(start, end)]
            self.error_lines = self._lines_for_range(text, info.start, info.end)
        else:
            self.error_ranges = []
            self.error_lines = set()
        self._set_diagnostics([self._make_diagnostic(info, text)])
        self.highlighter.apply_parse_error()
        self.line_number_area.update()
        self._refresh_extra_selections()

    def _make_diagnostic(self, info: _ErrorInfo, text: str) -> Diagnostic:
        line = info.line or 1
        column = info.column or 1
        end_line = end_column = None
        if info.end is not None:
            end_line, end_column = self._line_column_for_offset(text, info.end)
        return Diagnostic(
            line=line,
            column=column,
            message=info.summary + self._format_expected(info.expected),
            code=info.code,
            end_line=end_line,
            end_column=end_column,
            context=self._format_context(text, info.line, info.column) or None,
        )

    def go_to_diagnostic(self, diagnostic: Diagnostic) -> None:
        """Move the cursor to a diagnostic and reveal its line."""
        if not isinstance(diagnostic, Diagnostic):
            return
        block = self.document().findBlockByNumber(
            max(0, diagnostic.line - 1)
        )
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        column = max(0, diagnostic.column - 1)
        cursor.movePosition(
            QTextCursor.MoveOperation.Right,
            QTextCursor.MoveMode.MoveAnchor,
            min(column, block.length() - 1),
        )
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    def _format_summary(self, info: _ErrorInfo) -> str:
        location = ""
        if info.line is not None:
            location = f"Line {info.line}, col {info.column or 1}: "
        return location + info.summary + self._format_expected(info.expected)

    def _format_message(self, info: _ErrorInfo, text: str) -> str:
        message = self._format_summary(info)
        context = self._format_context(text, info.line, info.column)
        if context:
            message += "\n\n" + context
        return message

    @staticmethod
    def _format_expected(expected: set[str]) -> str:
        if not expected:
            return ""
        labels = sorted({TERMINAL_LABELS.get(name, name) for name in expected})
        shown = labels[:6]
        suffix = ", ..." if len(labels) > len(shown) else ""
        if len(shown) == 1:
            return f", expected {shown[0]}{suffix}"
        return ", expected one of: " + ", ".join(shown) + suffix

    @staticmethod
    def _format_context(
        text: str, line: int | None, column: int | None
    ) -> str:
        if line is None:
            return ""
        lines = text.splitlines()
        if line < 1 or line > len(lines):
            return ""
        raw = lines[line - 1]
        column = max(1, column or 1)
        prefix = raw[: max(0, column - 1)].expandtabs(4)
        source = raw.expandtabs(4)
        caret = len(prefix)
        max_length = 160
        if len(source) > max_length:
            window_start = max(0, caret - max_length // 2)
            window_end = min(len(source), window_start + max_length)
            source = source[window_start:window_end]
            caret -= window_start
        gutter = f"{line:>4} | "
        padding = " " * len(gutter)
        return f"{gutter}{source}\n{padding}{' ' * caret}^"

    @staticmethod
    def _shorten_repr(value, limit: int = 24) -> str:
        text = str(value)
        if len(text) > limit:
            text = text[: limit - 3] + "..."
        return repr(text)

    @staticmethod
    def _end_of_input_range(
        text: str,
    ) -> tuple[int | None, int | None]:
        """Underline the last token when the parser runs out of input."""
        end = len(text)
        while end > 0 and text[end - 1].isspace():
            end -= 1
        if end == 0:
            return None, None
        start = end
        while start > 0 and not text[start - 1].isspace():
            start -= 1
        return start, end

    @staticmethod
    def _clamp_range(
        text: str, start: int | None, end: int | None
    ) -> tuple[int | None, int | None]:
        if start is None:
            return None, None
        length = len(text)
        start = max(0, min(int(start), length))
        if end is None:
            end = start + 1
        end = max(start, min(int(end), length))
        if end <= start:
            if start < length:
                end = start + 1
            elif start > 0:
                start -= 1
                end = start + 1
            else:
                return None, None
        return start, end

    @staticmethod
    def _to_qt_offset(text: str, offset: int) -> int:
        """Convert a Python string offset to a UTF-16 document offset."""
        offset = max(0, min(offset, len(text)))
        return len(text[:offset].encode("utf-16-le")) // 2

    @staticmethod
    def _lines_for_range(
        text: str, start: int | None, end: int | None
    ) -> set[int]:
        if start is None or end is None or end <= start:
            return set()
        start_line = text.count("\n", 0, start)
        end_line = text.count("\n", 0, end)
        return set(range(start_line, end_line + 1))

    @staticmethod
    def _line_column_for_offset(text: str, offset: int) -> tuple[int, int]:
        offset = max(0, min(offset, len(text)))
        line = text.count("\n", 0, offset) + 1
        last_newline = text.rfind("\n", 0, offset)
        column = offset - last_newline
        return line, column

    def _update_error_colors(self) -> None:
        # ThemeManager may not have a palette yet during early construction.
        error_color = QColor(ThemeManager.colors.get("error", "#f14c4c"))
        self._error_format.setUnderlineColor(error_color)
        tint = QColor(error_color)
        tint.setAlpha(28)
        self._error_line_format.setBackground(tint)

    def on_theme_changed(self, theme_name: str) -> None:
        self.highlighter.set_theme(theme_name)
        self.line_highlight = ThemeManager.get_color("line_highlight_color")
        self.line_number_area.background = ThemeManager.get_color("editor_bg")
        self.line_number_area.number_col = ThemeManager.get_color("number_line_fg")
        self.line_number_area.error_col = ThemeManager.colors.get(
            "error", "#f14c4c"
        )
        self._update_error_colors()
        self.line_number_area.update()
        self._refresh_extra_selections()
        self.viewport().update()

    def update_theme_colors(self) -> None:
        self.on_theme_changed(ConfigManager.get("theme"))

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            if self._show_error_tooltip(event):
                return True
        return super().viewportEvent(event)

    def _show_error_tooltip(self, event) -> bool:
        if not self.error_ranges:
            return False
        position = self.cursorForPosition(event.pos()).position()
        for start, end in self.error_ranges:
            if start <= position < end:
                QToolTip.showText(
                    event.globalPos(),
                    self._error_summary or self.syntax_error or "Syntax error",
                    self,
                )
                return True
        QToolTip.hideText()
        return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        content_rect = self.contentsRect()
        self.line_number_area.setGeometry(
            content_rect.left(),
            content_rect.top(),
            self.line_number_area_width(),
            content_rect.height(),
        )


class LineNumberArea(QWidget):
    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.editor = editor
        self.setObjectName("lineNumberArea")
        self.background = ThemeManager.get_color("editor_bg")
        self.number_col = ThemeManager.get_color("number_line_fg")
        self.error_col = ThemeManager.colors.get("error", "#f14c4c")

    def getFirstVisibleBlock(self) -> int:
        return self.editor.firstVisibleBlock().blockNumber() + 1

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), self.background)

        block = self.editor.firstVisibleBlock()
        block_number = block.blockNumber()
        top = (
            self.editor.blockBoundingGeometry(block)
            .translated(self.editor.contentOffset())
            .top()
        )
        bottom = top + self.editor.blockBoundingRect(block).height()
        height = self.editor.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                is_error = block_number in self.editor.error_lines
                if is_error:
                    painter.fillRect(0, top, 3, height, QColor(self.error_col))
                painter.setPen(self.error_col if is_error else self.number_col)
                painter.drawText(
                    0,
                    top,
                    self.width(),
                    height,
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + self.editor.blockBoundingRect(block).height()
            block_number += 1
