import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QTabWidget, QVBoxLayout, QWidget

from src.gui.code_editor import CodeEditor
from src.gui.graph_editor import GraphEditorWidget
from src.gui.search.find_bar import EditorFindController


class FakeWorkspace(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs)

    def current_kind(self) -> str:
        widget = self.tabs.currentWidget()
        if isinstance(widget, CodeEditor):
            return "scs"
        if isinstance(widget, GraphEditorWidget):
            return "gwf"
        return ""


class EditorFindTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.workspace = FakeWorkspace()
        self.workspace.resize(900, 600)
        self.controller = EditorFindController(self.workspace)
        self.editor = CodeEditor()
        self.editor.setPlainText("alpha beta alpha\nGamma alpha")
        self.workspace.tabs.addTab(self.editor, "sample.scs")
        self.workspace.tabs.setCurrentWidget(self.editor)

    def tearDown(self):
        self.controller.close()
        self.workspace.deleteLater()

    def _search(self, query: str) -> None:
        self.controller.bar.set_query(query)
        self.controller._run_search()

    def test_search_counts_all_matches_and_wraps(self):
        self.controller.open_find()
        self._search("alpha")

        self.assertEqual(len(self.controller._matches), 3)
        self.assertEqual(self.controller.bar.counter.text(), "1 of 3")

        self.controller.next_match()
        self.assertEqual(self.controller.bar.counter.text(), "2 of 3")

        self.controller.next_match()
        self.controller.next_match()
        self.assertEqual(self.controller.bar.counter.text(), "1 of 3")

    def test_previous_match_wraps_backwards(self):
        self.controller.open_find()
        self._search("alpha")

        self.controller.previous_match()

        self.assertEqual(self.controller.bar.counter.text(), "3 of 3")

    def test_case_sensitive_search(self):
        self.controller.open_find()
        self.controller.bar.case_button.setChecked(True)
        self._search("Gamma")

        self.assertEqual(len(self.controller._matches), 1)

    def test_whole_word_search(self):
        self.controller.open_find()
        self.controller.bar.word_button.setChecked(True)
        self._search("alph")

        self.assertEqual(self.controller._matches, [])

    def test_invalid_regex_is_reported_inline(self):
        self.controller.open_find()
        self.controller.bar.regex_button.setChecked(True)
        self._search("(")

        self.assertFalse(self.controller.bar.error_label.isHidden())
        self.assertEqual(self.controller._matches, [])

    def test_replace_all_updates_the_document(self):
        self.controller.open_find()
        self.controller.bar.set_replace_visible(True)
        self.controller.bar.replace_edit.setText("X")
        self._search("alpha")

        self.controller.replace_all()

        self.assertEqual(
            self.editor.toPlainText(), "X beta X\nGamma X"
        )

    def test_replace_all_reports_an_invalid_backreference(self):
        self.controller.open_find()
        self.controller.bar.set_replace_visible(True)
        self.controller.bar.regex_button.setChecked(True)
        self.controller.bar.replace_edit.setText("\\9")
        self._search("(alpha)")

        self.controller.replace_all()

        self.assertEqual(
            self.editor.toPlainText(), "alpha beta alpha\nGamma alpha"
        )
        self.assertFalse(self.controller.bar.error_label.isHidden())
        self.assertIn(
            "Invalid replacement", self.controller.bar.error_label.text()
        )

    def test_replace_current_only_changes_one_match(self):
        self.controller.open_find()
        self.controller.bar.set_replace_visible(True)
        self.controller.bar.replace_edit.setText("X")
        self._search("alpha")

        self.controller.replace_current()

        self.assertEqual(
            self.editor.toPlainText(), "X beta alpha\nGamma alpha"
        )

    def test_closing_clears_highlights(self):
        self.controller.open_find()
        self._search("alpha")
        self.assertTrue(self.editor._search_ranges)

        self.controller.close()

        self.assertEqual(self.editor._search_ranges, [])
        self.assertTrue(self.controller.bar.isHidden())

    def test_graph_mode_searches_and_selects_nodes(self):
        graph = GraphEditorWidget()
        low = graph.scene.add_node("target_low", QPoint(0, 200))
        high = graph.scene.add_node("target_high", QPoint(0, 0))
        self.workspace.tabs.addTab(graph, "graph.gwf")
        self.workspace.tabs.setCurrentWidget(graph)

        self.controller.open_find()
        self._search("target")

        self.assertEqual(self.controller.bar.mode, "graph")
        self.assertTrue(self.controller.bar.replace_container.isHidden())
        self.assertEqual(len(self.controller._matches), 2)
        self.assertTrue(high.isSelected())

        self.controller.next_match()
        self.assertTrue(low.isSelected())

    def test_replace_all_with_empty_query_keeps_the_document(self):
        self.controller.open_find()
        self.controller.bar.set_replace_visible(True)
        self.controller.bar.replace_edit.setText("X")
        self._search("alpha")
        self.controller.bar.query_edit.clear()

        self.controller.replace_all()

        self.assertEqual(
            self.editor.toPlainText(), "alpha beta alpha\nGamma alpha"
        )

    def test_replace_current_with_empty_query_keeps_the_document(self):
        self.controller.open_find()
        self.controller.bar.set_replace_visible(True)
        self.controller.bar.replace_edit.setText("X")
        self._search("alpha")
        self.controller.bar.query_edit.clear()

        self.controller.replace_current()

        self.assertEqual(
            self.editor.toPlainText(), "alpha beta alpha\nGamma alpha"
        )

    def test_replace_buttons_are_disabled_without_a_query(self):
        self.controller.open_replace()

        self.assertFalse(self.controller.bar.replace_button.isEnabled())
        self.assertFalse(self.controller.bar.replace_all_button.isEnabled())

        self.controller.bar.set_query("alpha")

        self.assertTrue(self.controller.bar.replace_button.isEnabled())
        self.assertTrue(self.controller.bar.replace_all_button.isEnabled())

        self.controller.bar.query_edit.clear()

        self.assertFalse(self.controller.bar.replace_all_button.isEnabled())

    def test_replace_is_hidden_for_graphs(self):
        graph = GraphEditorWidget()
        self.workspace.tabs.addTab(graph, "graph.gwf")
        self.workspace.tabs.setCurrentWidget(graph)

        self.controller.open_replace()

        self.assertEqual(self.controller.bar.mode, "graph")
        self.assertTrue(self.controller.bar.replace_container.isHidden())


if __name__ == "__main__":
    unittest.main()
