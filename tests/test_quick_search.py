import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

from src.gui.code_editor import CodeEditor
from src.gui.editor_workspace import EditorWorkspace
from src.gui.search.providers import SearchResult
from src.gui.search.quick_search import QuickSearchController
from src.utils.config_manager import ConfigManager


class QuickSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "main_window.py").write_text(
            "def main():\n    return 'TODO'\n", encoding="utf-8"
        )
        (self.root / "notes.md").write_text(
            "line one\nTODO: docs\n", encoding="utf-8"
        )
        (self.root / "src").mkdir()
        (self.root / "src" / "main_window.py").write_text(
            "nested", encoding="utf-8"
        )

        self._previous_config = ConfigManager._current_config
        ConfigManager._current_config = ConfigManager.DEFAULT_CONFIG.copy()
        ConfigManager._current_config.update(
            {
                "project_dir": str(self.root),
                "last_viewed_files": [],
                "last_viewed_file": "",
                "show_bottom_bar": False,
            }
        )

        self.window = QWidget()
        self.window.resize(1200, 800)
        layout = QVBoxLayout(self.window)
        self.field = QLineEdit()
        layout.addWidget(self.field)
        self.workspace = EditorWorkspace()
        layout.addWidget(self.workspace)
        self.controller = QuickSearchController(
            self.window, self.field, self.workspace
        )

    def tearDown(self):
        self.controller.text_search.cancel()
        self.workspace.deleteLater()
        self.window.deleteLater()
        ConfigManager._current_config = self._previous_config
        self.temp_dir.cleanup()

    def _titles(self) -> list[str]:
        return [result.title for result in self.controller.popup.results]

    def test_empty_query_shows_recent_files_and_modes(self):
        ConfigManager.set(
            "last_viewed_files", [str(self.root / "notes.md")]
        )

        self.controller._search()

        self.assertIn("notes.md", self._titles())
        self.assertIn("Text in project files", self._titles())
        self.assertIn("Symbols in the current file", self._titles())
        self.assertIn("Commands", self._titles())
        # Node classes need an active graph.
        self.assertNotIn("Node class", self._titles())

    def test_showing_the_window_does_not_open_the_quick_open_popup(self):
        self.window.show()
        self.app.processEvents()

        self.assertFalse(self.controller.popup.isVisible())

    def test_file_name_search_ranks_the_root_file_first(self):
        self.field.setText("main")

        self.controller._search()

        self.assertEqual(self.controller.popup.results[0].title, "main_window.py")
        self.assertEqual(
            self.controller.popup.results[0].kind, "file"
        )

    def test_node_class_search_filters_the_active_graph(self):
        editor = self.workspace.new_graph()
        variable = editor.scene.add_node(
            "concept_alpha", QPoint(0, 0), gwf_type="node/var/general_node"
        )
        editor.scene.add_node(
            "concept_beta", QPoint(20, 0), gwf_type="node/const/general_node"
        )

        self.field.setText("#var")
        self.controller._search()

        titles = self._titles()
        self.assertIn(variable.identifier, titles)
        self.assertNotIn("concept_beta", titles)

    def test_percent_searches_nodes_in_the_active_graph(self):
        editor = self.workspace.new_graph()
        node = editor.scene.add_node("target_node", QPoint(0, 0))

        self.field.setText("%target")
        self.controller._search()

        self.assertIn(node.identifier, self._titles())
        result = next(
            item
            for item in self.controller.popup.results
            if item.kind == "node"
        )
        self.assertEqual(result.payload[1], editor)
        self.assertEqual(result.payload[2], node)

    def test_percent_searches_file_text_in_a_text_editor(self):
        self.field.setText("%TODO")
        self.controller._search()
        self.assertEqual(
            self.controller.popup.results[0].title, "Searching…"
        )

    def test_activating_a_file_result_opens_it(self):
        self.field.setText("notes")
        self.controller._search()
        result = next(
            item for item in self.controller.popup.results if item.kind == "file"
        )

        self.controller._activate(result)

        self.assertEqual(self.workspace.tabs.count(), 1)
        self.assertIsInstance(
            self.workspace.tabs.currentWidget(), CodeEditor
        )

    def test_activating_a_text_result_jumps_to_the_line(self):
        target = self.root / "notes.md"
        result = SearchResult(
            title="notes.md:2",
            kind="text",
            payload=("text", target, 2, 1, 4),
        )

        self.controller._activate(result)

        editor = self.workspace.tabs.currentWidget()
        self.assertIsInstance(editor, CodeEditor)
        self.assertEqual(editor.textCursor().blockNumber(), 1)

    def test_mode_suggestion_is_activated_by_setting_its_prefix(self):
        self.controller._search()
        mode = next(
            item
            for item in self.controller.popup.results
            if item.kind == "mode" and item.payload == "%"
        )

        self.controller._activate(mode)

        self.assertEqual(self.field.text(), "%")


if __name__ == "__main__":
    unittest.main()
