"""Shared status bar shown at the bottom of the main window.

The bar only displays state. Document state is pushed by
:class:`~src.gui.editor_workspace.EditorWorkspace`, transient notifications
arrive through ``signals.status_message``.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QStatusBar

from src.gui.widgets import ElidedLabel


class _ClickableLabel(QLabel):
    """A QLabel that reports left-button clicks."""

    clicked = Signal()

    def mouseReleaseEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.isVisible()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class AppStatusBar(QStatusBar):
    """Status bar for the whole window: document, cursor, save and zoom."""

    problems_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("appStatusBar")
        # Keep the bar flat and VS Code-like: the window is still resizable
        # from its edges, so the grip is only visual noise here.
        self.setSizeGripEnabled(False)

        self.path_label = ElidedLabel("No file open")
        self.path_label.setObjectName("statusPath")
        self.path_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.addWidget(self.path_label, 1)

        self.kind_label = self._make_label("statusKind")
        self.addPermanentWidget(self.kind_label)

        self.cursor_label = self._make_label("statusCursor")
        self.cursor_label.setMinimumWidth(110)
        self.cursor_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.addPermanentWidget(self.cursor_label)

        self.zoom_label = self._make_label("statusZoom")
        self.zoom_label.setMinimumWidth(52)
        self.zoom_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.addPermanentWidget(self.zoom_label)

        self.problems_label = _ClickableLabel("")
        self.problems_label.setObjectName("statusProblems")
        self.problems_label.clicked.connect(self.problems_clicked)
        self.addPermanentWidget(self.problems_label)

        self.save_label = self._make_label("statusSave")
        self.addPermanentWidget(self.save_label)

        self.set_document("", "")

    @staticmethod
    def _make_label(object_name: str) -> QLabel:
        label = QLabel("")
        label.setObjectName(object_name)
        return label

    # ------------------------------------------------------------------
    # Document state
    # ------------------------------------------------------------------
    def set_document(self, path: str, kind: str) -> None:
        """Show the active document path and the editor kind."""
        self.path_label.setText(path or "No file open")
        self.kind_label.setText({"scs": "SCS", "gwf": "SCg"}.get(kind, ""))
        self.kind_label.setVisible(bool(kind))
        self.cursor_label.setVisible(kind == "scs")
        self.zoom_label.setVisible(kind == "gwf")
        self.save_label.setVisible(bool(kind))
        if kind != "scs":
            self.cursor_label.clear()
        if kind != "gwf":
            self.zoom_label.clear()
        if not kind:
            self.set_save_state(False)
            self.set_problems(False)

    def set_cursor(self, line: int, column: int) -> None:
        """Show the 1-based cursor position of the active text editor."""
        self.cursor_label.setText(f"Ln {line}, Col {column}")

    def set_save_state(self, modified: bool) -> None:
        """Show whether the active document has unsaved changes."""
        self.save_label.setText("Unsaved" if modified else "Saved")
        self.save_label.setToolTip(
            "The active document has unsaved changes"
            if modified
            else "The active document is saved"
        )
        if bool(self.save_label.property("modified")) != modified:
            self.save_label.setProperty("modified", modified)
            self._repolish(self.save_label)

    def set_problems(self, problems) -> None:
        """Show the number of problems in the active text editor.

        Accepts a list of diagnostics, a count, or a boolean. The boolean
        form keeps older callers working.
        """
        if isinstance(problems, bool):
            count = 1 if problems else 0
            diagnostics = []
        elif isinstance(problems, int):
            count = max(0, problems)
            diagnostics = []
        else:
            diagnostics = list(problems or [])
            count = len(diagnostics)

        if count:
            self.problems_label.setText(
                f"{count} problem{'s' if count != 1 else ''}"
            )
            tooltip = "\n".join(
                getattr(item, "label", str(item))
                for item in diagnostics[:5]
            )
            if len(diagnostics) > 5:
                tooltip += f"\n...and {len(diagnostics) - 5} more"
            self.problems_label.setToolTip(
                tooltip or "The active file has a syntax problem"
            )
            self.problems_label.setCursor(
                Qt.CursorShape.PointingHandCursor
            )
        else:
            self.problems_label.setText("")
            self.problems_label.setToolTip("")
            self.problems_label.unsetCursor()
        self.problems_label.setVisible(bool(count))

    def set_zoom(self, percent: int) -> None:
        """Show the graph zoom level in percent (hidden for text files)."""
        self.zoom_label.setText(f"{percent}%" if percent > 0 else "")

    # ------------------------------------------------------------------
    # Transient messages
    # ------------------------------------------------------------------
    def flash(self, message: str, timeout: int = 2000) -> None:
        """Show a temporary message without hiding the permanent sections."""
        if message:
            self.showMessage(message, timeout)

    @staticmethod
    def _repolish(widget: QLabel) -> None:
        """Apply a changed dynamic property to the widget's stylesheet."""
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()
