from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
)

from src.gui.code_editor.diagnostics import Diagnostic
from src.utils.theme_manager import ThemeManager


class DevPanelWidget(QFrame):
    diagnostic_activated = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("devPanelWidget")
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(8, 8, 8, 8)
        self.main_layout.setSpacing(6)

        self.buttons_layout = QHBoxLayout()
        self.buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.buttons_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.main_layout.addLayout(self.buttons_layout)

        self.problems_btn = QPushButton("Problems")
        self.problems_btn.setObjectName("devPanelBtn")
        self.problems_btn.setMaximumSize(160, 60)
        self.problems_btn.setToolTip("Show problems for the active file")
        self.buttons_layout.addWidget(self.problems_btn)

        self.problems_wgt = ProblemsWidget()
        self.problems_wgt.diagnostic_activated.connect(
            self.diagnostic_activated
        )
        self.stacked_widget = QStackedWidget()
        self.stacked_widget.addWidget(self.problems_wgt)
        self.main_layout.addWidget(self.stacked_widget)

        self.problems_btn.clicked.connect(self.show_problems)
        self.set_problem_count(0)

    def show_problems(self) -> None:
        """Reveal the Problems list, regardless of the active document."""
        self.stacked_widget.setCurrentWidget(self.problems_wgt)

    def show_diagnostics(self, diagnostics) -> None:
        """Render *diagnostics* and update the Problems button badge."""
        diagnostics = list(diagnostics or [])
        self.problems_wgt.show_diagnostics(diagnostics)
        self.set_problem_count(len(diagnostics))

    def set_problem_count(self, count: int) -> None:
        count = max(0, int(count))
        self.problems_btn.setText(
            f"Problems ({count})" if count else "Problems"
        )
        self.problems_btn.setToolTip(
            f"{count} problem{'s' if count != 1 else ''} in the active file"
            if count
            else "No problems in the active file"
        )
        has_problems = count > 0
        if bool(self.problems_btn.property("hasProblems")) != has_problems:
            self.problems_btn.setProperty("hasProblems", has_problems)
            style = self.problems_btn.style()
            style.unpolish(self.problems_btn)
            style.polish(self.problems_btn)
            self.problems_btn.update()


class ProblemsWidget(QListWidget):
    """List of structured diagnostics; activating an item navigates to it."""

    diagnostic_activated = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("problemsList")
        self.setAlternatingRowColors(False)
        self.setUniformItemSizes(True)
        self.setWordWrap(False)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.itemClicked.connect(self._activate_item)
        self.itemActivated.connect(self._activate_item)
        self._diagnostics: list[Diagnostic] = []
        self.show_diagnostics([])

    def show_diagnostics(self, diagnostics) -> None:
        self._diagnostics = list(diagnostics or [])
        self.clear()
        if not self._diagnostics:
            item = QListWidgetItem("No syntax issues.")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setForeground(QColor(ThemeManager.colors.get(
                "fg_muted", "#8b8b8b"
            )))
            self.addItem(item)
            return
        for diagnostic in self._diagnostics:
            item = QListWidgetItem(diagnostic.label)
            item.setData(Qt.ItemDataRole.UserRole, diagnostic)
            tooltip = diagnostic.label
            if diagnostic.context:
                tooltip += "\n\n" + diagnostic.context
            item.setToolTip(tooltip)
            self.addItem(item)

    def _activate_item(self, item: QListWidgetItem) -> None:
        diagnostic = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(diagnostic, Diagnostic):
            self.diagnostic_activated.emit(diagnostic)
