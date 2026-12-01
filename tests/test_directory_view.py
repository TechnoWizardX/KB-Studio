import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from src.core.signals import signals
from src.gui.left_sidebar.directory_view import DirectoryTreeViewWidget
from src.utils.config_manager import ConfigManager


class DirectoryViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "src").mkdir()
        (self.root / "README.scs").write_text("// sample", encoding="utf-8")
        self._previous_config = ConfigManager._current_config
        ConfigManager._current_config = {
            "project_dir": str(self.root),
            "selected_dir": "",
            "selected_file": "",
            "last_viewed_file": "",
        }
        self._set_patcher = patch.object(ConfigManager, "set")
        self._set_patcher.start()
        self.widget = DirectoryTreeViewWidget(root_path=str(self.root))
        self.widget.resize(320, 480)
        self.widget.show()
        self.app.processEvents()

    def tearDown(self):
        self.widget.close()
        self.widget.deleteLater()
        self._set_patcher.stop()
        ConfigManager._current_config = self._previous_config
        self.temp_dir.cleanup()

    def _select_source_dir(self):
        index = self.widget.dir_view.tree_model.index(str(self.root / "src"))
        self.widget.dir_view.setCurrentIndex(index)
        self.widget.dir_view.clicked.emit(index)
        self.app.processEvents()
        return index

    def test_tree_header_is_hidden_and_buttons_explain_themselves(self):
        self.assertTrue(self.widget.dir_view.isHeaderHidden())
        self.assertEqual(self.widget.mk_file_btn.toolTip(), "New file")
        self.assertEqual(self.widget.mk_dir_btn.toolTip(), "New folder")
        self.assertEqual(
            self.widget.select_project_dir_btn.toolTip(), "Select project folder"
        )

    def test_inline_editor_is_placed_under_the_selected_folder(self):
        source_index = self._select_source_dir()

        self.widget.make_new_file()
        self.app.processEvents()

        editor = self.widget.name_edit
        row = self.widget.dir_view.visualRect(source_index)
        self.assertTrue(editor.isVisible())
        self.assertGreaterEqual(editor.y(), row.bottom())
        self.assertEqual(editor.x(), 0)
        self.assertEqual(
            editor.width(), self.widget.dir_view.viewport().width()
        )
        self.assertEqual(self.widget._creation_base_path, self.root / "src")

    def test_enter_creates_the_file_in_the_selected_folder(self):
        self._select_source_dir()
        self.widget.make_new_file()
        self.widget.name_edit.setText("new_module.scs")

        self.widget.name_edit.returnPressed.emit()
        self.app.processEvents()

        self.assertTrue((self.root / "src" / "new_module.scs").exists())
        self.assertFalse(self.widget.name_edit_status)

    def test_escape_cancels_creation_without_touching_the_filesystem(self):
        self._select_source_dir()
        self.widget.make_new_dir()

        QTest.keyClick(self.widget.name_edit, Qt.Key.Key_Escape)
        self.app.processEvents()

        self.assertFalse(self.widget.name_edit_status)
        self.assertTrue(self.widget.name_edit.isHidden())
        self.assertFalse(any((self.root / "src").iterdir()))

    def test_invalid_inline_name_keeps_the_row_open_and_selected(self):
        self._select_source_dir()
        self.widget.make_new_file()
        self.widget.name_edit.setText("bad/name")

        with patch(
            "src.gui.left_sidebar.directory_view.QMessageBox.warning"
        ) as warning:
            self.widget.name_edit.returnPressed.emit()
            self.app.processEvents()

        warning.assert_called_once()
        self.assertTrue(self.widget.name_edit_status)
        self.assertFalse(self.widget.name_edit.isHidden())
        self.assertEqual(self.widget.name_edit.text(), "bad/name")
        self.assertEqual(self.widget.name_edit.selectedText(), "bad/name")
        self.assertFalse((self.root / "src" / "bad").exists())
        self.widget._cancel_inline_creation()

    def test_duplicate_inline_name_keeps_the_row_open_and_selected(self):
        self._select_source_dir()
        (self.root / "src" / "taken.scs").write_text("", encoding="utf-8")
        self.widget.make_new_file()
        self.widget.name_edit.setText("taken.scs")

        with patch(
            "src.gui.left_sidebar.directory_view.QMessageBox.warning"
        ) as warning:
            self.widget.name_edit.returnPressed.emit()
            self.app.processEvents()

        warning.assert_called_once()
        self.assertTrue(self.widget.name_edit_status)
        self.assertFalse(self.widget.name_edit.isHidden())
        self.assertEqual(self.widget.name_edit.text(), "taken.scs")
        self.assertEqual(self.widget.name_edit.selectedText(), "taken.scs")
        self.widget._cancel_inline_creation()

    def test_context_menu_offers_chat_context_only_for_files(self):
        from src.core.signals import signals
        from src.gui.left_sidebar.directory_view import ProjectContextMenu

        model = self.widget.dir_view.tree_model
        file_index = model.index(str(self.root / "README.scs"))
        file_menu = ProjectContextMenu(self.widget.dir_view, file_index)
        add_action = next(
            action
            for action in file_menu.actions()
            if action.text() == "Add file to conversation"
        )

        emitted = QSignalSpy(signals.add_file_to_context)
        add_action.trigger()

        self.assertEqual(emitted.count(), 1)
        self.assertEqual(emitted.at(0)[0], str(self.root / "README.scs"))

        dir_index = model.index(str(self.root / "src"))
        dir_menu = ProjectContextMenu(self.widget.dir_view, dir_index)
        labels = [action.text() for action in dir_menu.actions()]
        self.assertNotIn("Add file to conversation", labels)

    def test_first_run_disables_creation_and_keeps_the_tree_empty(self):
        previous = ConfigManager._current_config
        ConfigManager._current_config = dict(
            previous,
            project_dir="",
            selected_dir="",
            selected_file="",
            last_viewed_file="",
        )
        widget = DirectoryTreeViewWidget()
        try:
            self.assertFalse(widget.mk_file_btn.isEnabled())
            self.assertFalse(widget.mk_dir_btn.isEnabled())
            self.assertFalse(widget.project_empty_label.isHidden())
            self.assertEqual(
                widget.project_dir_label.text(), "Project not selected"
            )
            self.assertFalse(widget.dir_view.rootIndex().isValid())

            with patch(
                "src.gui.left_sidebar.directory_view.QFileDialog.getExistingDirectory",
                return_value="",
            ):
                widget.make_new_file()

            self.assertFalse(widget.name_edit_status)
        finally:
            widget.deleteLater()
            ConfigManager._current_config = previous

    def test_cancelled_project_switch_changes_nothing(self):
        emitted = QSignalSpy(signals.selected_new_project_folder)
        with tempfile.TemporaryDirectory() as other:
            self.widget.set_project_switch_handler(lambda: False)
            with patch(
                "src.gui.left_sidebar.directory_view.QFileDialog.getExistingDirectory",
                return_value=other,
            ):
                self.widget.select_project()

        self.assertEqual(self.widget.project_path, str(self.root))
        self.assertEqual(self.widget.dir_view.root_path, str(self.root))
        self.assertEqual(emitted.count(), 0)

    def test_confirmed_project_switch_moves_the_tree(self):
        emitted = QSignalSpy(signals.selected_new_project_folder)
        with tempfile.TemporaryDirectory() as other:
            expected = str(Path(other).resolve())
            self.widget.set_project_switch_handler(lambda: True)
            with patch(
                "src.gui.left_sidebar.directory_view.QFileDialog.getExistingDirectory",
                return_value=other,
            ):
                self.widget.select_project()

            self.assertEqual(emitted.count(), 1)
            self.assertEqual(self.widget.project_path, expected)
            self.assertEqual(self.widget.dir_view.root_path, expected)

    def test_inline_rename_uses_rename_path_and_emits_signal(self):
        index = self.widget.dir_view.tree_model.index(
            str(self.root / "README.scs")
        )
        renamed = QSignalSpy(signals.project_path_renamed)

        self.widget._start_inline_rename(index)
        self.assertEqual(self.widget.name_edit.text(), "README.scs")
        self.widget.name_edit.setText("renamed.scs")
        self.widget.name_edit.returnPressed.emit()
        self.app.processEvents()

        self.assertTrue((self.root / "renamed.scs").exists())
        self.assertFalse((self.root / "README.scs").exists())
        self.assertEqual(renamed.count(), 1)

    def test_inline_rename_reports_a_name_conflict(self):
        (self.root / "taken.scs").write_text("", encoding="utf-8")
        index = self.widget.dir_view.tree_model.index(
            str(self.root / "README.scs")
        )
        self.widget._start_inline_rename(index)
        self.widget.name_edit.setText("taken.scs")

        with patch(
            "src.gui.left_sidebar.directory_view.QMessageBox.warning"
        ) as warning:
            self.widget.name_edit.returnPressed.emit()

        warning.assert_called_once()
        self.assertTrue((self.root / "README.scs").exists())
        self.assertEqual(
            (self.root / "taken.scs").read_text(encoding="utf-8"), ""
        )
        self.widget._cancel_inline_creation()

    def test_delete_emits_the_deleted_path(self):
        path = (self.root / "README.scs").resolve()
        index = self.widget.dir_view.tree_model.index(str(path))
        deleted = QSignalSpy(signals.project_path_deleted)

        with patch(
            "src.gui.left_sidebar.directory_view.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.widget.dir_view._delete_index(index)

        self.assertEqual(deleted.count(), 1)
        self.assertEqual(deleted.at(0)[0], str(path))
        self.assertFalse(path.exists())
