import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from src.gui.code_editor import Diagnostic
from src.gui.code_editor.dev_panel import DevPanelWidget, ProblemsWidget


class ProblemsWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = ProblemsWidget()

    def tearDown(self):
        self.widget.deleteLater()

    def test_lists_each_diagnostic_with_its_location(self):
        diagnostics = [
            Diagnostic(2, 5, "Unexpected token ';'", context="2 | a -> ;"),
            Diagnostic(4, 1, "Missing sentence end"),
        ]

        self.widget.show_diagnostics(diagnostics)

        self.assertEqual(self.widget.count(), 2)
        self.assertIn("Line 2, Col 5", self.widget.item(0).text())
        self.assertIn("Unexpected token", self.widget.item(0).text())
        self.assertIn("2 | a -> ;", self.widget.item(0).toolTip())
        self.assertEqual(
            self.widget.item(0).data(Qt.ItemDataRole.UserRole),
            diagnostics[0],
        )

    def test_empty_list_shows_a_non_selectable_placeholder(self):
        self.widget.show_diagnostics([])

        self.assertEqual(self.widget.count(), 1)
        item = self.widget.item(0)
        self.assertEqual(item.text(), "No syntax issues.")
        self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsSelectable)

    def test_activating_an_item_reports_its_diagnostic(self):
        diagnostic = Diagnostic(1, 2, "Broken")
        self.widget.show_diagnostics([diagnostic])
        received = []
        self.widget.diagnostic_activated.connect(received.append)

        self.widget.itemClicked.emit(self.widget.item(0))

        self.assertEqual(received, [diagnostic])


class DevPanelWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel = DevPanelWidget()

    def tearDown(self):
        self.panel.deleteLater()

    def test_problem_count_is_shown_on_the_button(self):
        self.panel.set_problem_count(0)
        self.assertEqual(self.panel.problems_btn.text(), "Problems")
        self.assertFalse(self.panel.problems_btn.property("hasProblems"))

        self.panel.set_problem_count(3)

        self.assertEqual(self.panel.problems_btn.text(), "Problems (3)")
        self.assertTrue(self.panel.problems_btn.property("hasProblems"))

    def test_show_diagnostics_updates_the_list_and_the_button(self):
        diagnostic = Diagnostic(1, 1, "Broken")

        self.panel.show_diagnostics([diagnostic])

        self.assertEqual(self.panel.problems_wgt.count(), 1)
        self.assertEqual(self.panel.problems_btn.text(), "Problems (1)")

        self.panel.show_diagnostics([])

        self.assertEqual(self.panel.problems_btn.text(), "Problems")
        self.assertEqual(self.panel.problems_wgt.item(0).text(), "No syntax issues.")


if __name__ == "__main__":
    unittest.main()
