import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.gui.main_window import MainWindow
from src.utils.config_manager import ConfigManager
from src.utils.theme_manager import ThemeManager


class MainWindowStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.file = self.root / "main.scs"
        self.file.write_text("// sample", encoding="utf-8")
        self._previous_config = ConfigManager._current_config
        self._config_path_patch = patch.object(
            ConfigManager,
            "get_config_path",
            return_value=self.root / "config.json",
        )
        self._config_path_patch.start()
        ConfigManager._current_config = ConfigManager.DEFAULT_CONFIG.copy()
        ConfigManager._current_config.update(
            {
                "project_dir": str(self.root),
                "last_viewed_file": str(self.file),
                "last_viewed_files": [str(self.file)],
                "auto_save": False,
                "show_bottom_bar": False,
            }
        )
        self.window = MainWindow(ThemeManager())
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self._config_path_patch.stop()
        ConfigManager._current_config = self._previous_config
        self.temp_dir.cleanup()

    def test_startup_does_not_open_the_quick_open_popup(self):
        controller = self.window.search_controller

        self.assertFalse(controller.popup.isVisible())
        self.assertFalse(controller.field.hasFocus())

    def test_startup_focuses_the_open_document(self):
        editor = self.window.editor_workspace.tabs.currentWidget()

        self.assertIsNotNone(editor)
        self.assertTrue(editor.hasFocus())

    def test_ctrl_p_still_opens_quick_open(self):
        controller = self.window.search_controller

        self.window.quick_open_shortcut.activated.emit()
        self.app.processEvents()

        self.assertTrue(controller.popup.isVisible())
        self.assertTrue(controller.field.hasFocus())


if __name__ == "__main__":
    unittest.main()
