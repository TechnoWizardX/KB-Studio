import logging
from pathlib import Path

from lark.exceptions import (
    LexError,
    ParseError,
    UnexpectedCharacters,
    UnexpectedEOF,
    UnexpectedToken,
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QTextEdit,
    QWidget,
)

from src.core.signals import signals
from src.lark_syntax.parser import SCSParser
from src.gui.syntax_highlighter import SCSHighlighter
from src.utils.config_manager import ConfigManager
from src.utils.security import get_project_root, safe_path
from src.utils.theme_manager import ThemeManager

logger = logging.getLogger(__name__)


class CodeEditor(QPlainTextEdit):
    syntax_status_changed = Signal(object)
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
        """Merge the current-line highlight with find/search highlights."""
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(self.line_highlight))
            selection.format.setProperty(0x06000, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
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
            self._set_syntax_error(None)
            self.highlighter.clear_errors()
            return
        try:
            tree = self.parser.parse(text)
            self._set_syntax_error(None)
            self.highlighter.apply_parse_result(tree)
            return tree
        except UnexpectedToken as error:
            line = getattr(error, "line", "?")
            column = getattr(error, "column", "?")
            expected = getattr(error, "expected", [])
            message = (
                f"Line {line}, col {column}: unexpected token '{error.token}'"
            )
            if expected:
                message += f", expected: {', '.join(expected)}"
            self._set_syntax_error(message)
            self._highlight_error_position(error)
        except UnexpectedCharacters as error:
            line = getattr(error, "line", "?")
            column = getattr(error, "column", "?")
            char = getattr(error, "char", "?")
            self._set_syntax_error(
                f"Line {line}, col {column}: invalid character '{char}'"
            )
            self._highlight_error_position(error)
        except UnexpectedEOF as error:
            expected = getattr(error, "expected", [])
            message = "Unexpected end of input"
            if expected:
                message += f", expected: {', '.join(expected)}"
            self._set_syntax_error(message)
            self._highlight_error_position(error)
        except LexError as error:
            self._set_syntax_error(f"Lexer error: {error}")
        except ParseError as error:
            self._set_syntax_error(f"Parse error: {error}")
        except Exception as error:
            logger.exception("Internal parser error")
            self._set_syntax_error(
                f"Internal parser error: {type(error).__name__}"
            )

    def _set_syntax_error(self, error: str | None) -> None:
        self.syntax_error = error
        self.syntax_status_changed.emit(error)

    def _highlight_error_position(self, exception) -> None:
        pos = getattr(exception, "pos_in_stream", None)
        if pos is None:
            self.highlighter.clear_errors()
            return
        text = self.toPlainText()
        if pos == len(text):
            if text:
                self.highlighter.set_error_positions(
                    [(len(text) - 1, len(text))]
                )
            return
        self.highlighter.set_error_positions([(pos, pos + 1)])

    def on_theme_changed(self, theme_name: str) -> None:
        self.highlighter.set_theme(theme_name)
        self.line_highlight = ThemeManager.get_color("line_highlight_color")
        self.line_number_area.background = ThemeManager.get_color("editor_bg")
        self.line_number_area.number_col = ThemeManager.get_color("number_line_fg")
        self.line_number_area.update()
        self.viewport().update()

    def update_theme_colors(self) -> None:
        self.on_theme_changed(ConfigManager.get("theme"))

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
                painter.setPen(self.number_col)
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
