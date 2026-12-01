import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenuBar,
    QPlainTextEdit,
    QWidget,
)

from src.gui.menu_bar import MenuBar


class MenuBarLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_menu_and_former_toolbar_controls_share_one_widget(self):
        menu_bar = MenuBar()

        self.assertIsInstance(menu_bar, QWidget)
        self.assertIsInstance(menu_bar.menu_bar, QMenuBar)
        self.assertEqual(len(menu_bar.menu_bar.actions()), 4)
        self.assertEqual(menu_bar.search_field.objectName(), "quickSearchField")
        self.assertIsNotNone(menu_bar.left_show_btn)
        self.assertIsNotNone(menu_bar.bottom_show_btn)
        self.assertIsNotNone(menu_bar.right_show_btn)

        menu_bar.deleteLater()
        self.app.processEvents()

    def test_composite_menu_widget_leaves_space_for_central_content(self):
        window = QMainWindow()
        menu_bar = MenuBar(parent=window)
        central = QWidget()
        window.setMenuWidget(menu_bar)
        window.setCentralWidget(central)
        window.resize(1200, 800)
        window.show()
        self.app.processEvents()

        self.assertTrue(menu_bar.isVisible())
        self.assertTrue(menu_bar.search_field.isVisible())
        self.assertTrue(central.isVisible())
        self.assertGreater(central.geometry().top(), menu_bar.geometry().top())

        window.close()
        window.deleteLater()
        self.app.processEvents()

    def test_save_action_requests_the_active_document_save(self):
        menu_bar = MenuBar()
        requested = QSignalSpy(menu_bar.save_requested)
        files_menu = menu_bar.menu_bar.actions()[0].menu()
        save_action = next(
            action for action in files_menu.actions() if action.text() == "Save"
        )

        save_action.trigger()

        self.assertEqual(requested.count(), 1)
        menu_bar.deleteLater()
        self.app.processEvents()

    def test_edit_menu_offers_standard_document_actions(self):
        menu_bar = MenuBar()
        menus = {
            action.text(): action.menu() for action in menu_bar.menu_bar.actions()
        }

        labels = [
            action.text()
            for action in menus["Edit"].actions()
            if not action.isSeparator()
        ]

        self.assertEqual(
            labels,
            ["Undo", "Redo", "Cut", "Copy", "Paste", "Select All"],
        )
        menu_bar.deleteLater()
        self.app.processEvents()

    def test_edit_actions_operate_on_the_focused_editor(self):
        window = QMainWindow()
        menu_bar = MenuBar(parent=window)
        editor = QPlainTextEdit()
        window.setMenuWidget(menu_bar)
        window.setCentralWidget(editor)
        window.resize(800, 600)
        window.show()
        editor.setFocus()
        self.app.processEvents()

        QTest.keyClicks(editor, "typed")
        self.app.processEvents()

        menus = {
            action.text(): action.menu() for action in menu_bar.menu_bar.actions()
        }
        edit_menu = menus["Edit"]
        edit_menu._update_actions()
        undo_action = next(
            action for action in edit_menu.actions() if action.text() == "Undo"
        )
        self.assertTrue(undo_action.isEnabled())

        undo_action.trigger()
        self.app.processEvents()
        self.assertEqual(editor.toPlainText(), "")

        edit_menu._update_actions()
        redo_action = next(
            action for action in edit_menu.actions() if action.text() == "Redo"
        )
        self.assertTrue(redo_action.isEnabled())
        redo_action.trigger()
        self.app.processEvents()
        self.assertEqual(editor.toPlainText(), "typed")

        window.close()
        window.deleteLater()
        self.app.processEvents()

    def test_help_menu_offers_about_dialog(self):
        menu_bar = MenuBar()
        menus = {
            action.text(): action.menu() for action in menu_bar.menu_bar.actions()
        }
        about_action = next(
            action
            for action in menus["Help"].actions()
            if action.text() == "About KB-Studio"
        )

        with patch("src.gui.menu_bar.QMessageBox.about") as about:
            about_action.trigger()

        about.assert_called_once()
        self.assertIn("KB-Studio", about.call_args.args[1])
        self.assertIn("1.6", about.call_args.args[2])
        menu_bar.deleteLater()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
