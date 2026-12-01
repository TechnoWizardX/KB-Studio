import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QApplication

from src.core.signals import signals
from src.gui.right_sidebar.chat import ChatBot, Message, MessagesBox
from src.utils.config_manager import ConfigManager


class ChatMessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_empty_state_is_hidden_when_a_message_arrives_and_returns_on_clear(self):
        box = MessagesBox()
        self.assertFalse(box._empty_state.isHidden())

        box.add_message("hello", "user")
        self.app.processEvents()

        self.assertTrue(box._empty_state.isHidden())

        box.clear_messages()
        self.app.processEvents()

        self.assertFalse(box._empty_state.isHidden())
        self.assertEqual(box.main_layout.count(), 2)

    def test_messages_are_tagged_by_author_and_show_a_role(self):
        user_message = Message("hello", "user")
        ai_message = Message("hi", "ai")

        self.assertEqual(user_message.objectName(), "messageUser")
        self.assertEqual(ai_message.objectName(), "messageAi")
        self.assertEqual(user_message.role.text(), "You")
        self.assertEqual(ai_message.role.text(), "AI")

    def test_message_width_tracks_available_chat_width_and_keeps_alignment(self):
        box = MessagesBox()
        box.resize(360, 480)
        box.show()
        ai_message = box.add_message("AI response", "ai")
        box.add_message("User prompt", "user")
        user_message = box.main_layout.itemAt(2).widget()
        self.app.processEvents()

        initial_max_width = ai_message.maximumWidth()
        expected_width = int(
            (
                box.viewport().width()
                - box.main_layout.contentsMargins().left()
                - box.main_layout.contentsMargins().right()
            )
            * box.MESSAGE_WIDTH_RATIO
        )
        self.assertEqual(initial_max_width, expected_width)
        self.assertEqual(user_message.maximumWidth(), expected_width)
        self.assertEqual(
            box.main_layout.itemAt(1).alignment(),
            Qt.AlignmentFlag.AlignLeft,
        )
        self.assertEqual(
            box.main_layout.itemAt(2).alignment(),
            Qt.AlignmentFlag.AlignRight,
        )

        box.resize(520, 480)
        self.app.processEvents()

        self.assertGreater(ai_message.maximumWidth(), initial_max_width)
        self.assertEqual(
            ai_message.maximumWidth(),
            user_message.maximumWidth(),
        )
        box.close()
        box.deleteLater()

    def test_links_open_in_the_default_browser_instead_of_inside_the_label(self):
        message = Message("see [docs](https://example.com)", "ai")

        self.assertFalse(message.label.openExternalLinks())
        with patch(
            "src.gui.right_sidebar.chat.QDesktopServices.openUrl"
        ) as open_url:
            message._open_link("https://example.com")

        open_url.assert_called_once_with(QUrl("https://example.com"))

    def test_streaming_chunks_update_content_and_notify_the_scroll_view(self):
        message = Message("", "ai")
        updates = []
        message.content_changed.connect(lambda: updates.append(message.content))

        message.add_chunk("Hello")
        message.add_chunk(" world")
        message.finish_streaming()

        self.assertEqual(message.content, "Hello world")
        self.assertEqual(updates, ["Hello", "Hello world"])
        self.assertEqual(message.label.text(), "Hello world")

    def test_long_streamed_message_is_not_clipped_at_the_bottom(self):
        box = MessagesBox()
        box.resize(340, 520)
        box.show()
        message = box.add_message("", "ai")
        self.app.processEvents()

        for index in range(20):
            message.add_chunk(
                f"Строка {index}. " + "Длинный текст ответа. " * 4 + "\n"
            )
            self.app.processEvents()
        self.app.processEvents()

        self.assertEqual(message.label.height(), self._required_height(message))
        self.assertGreaterEqual(
            box.container.height(),
            max(box.viewport().height(), box.main_layout.sizeHint().height()),
        )

        box.close()
        box.deleteLater()
        self.app.processEvents()

    def test_widening_the_chat_reflows_messages_and_removes_empty_space(self):
        box = MessagesBox()
        box.resize(340, 520)
        box.show()
        message = box.add_message(
            ("Длинный текст ответа ассистента. " * 6 + "\n\n") * 10, "ai"
        )
        self.app.processEvents()
        narrow_height = self._required_height(message)
        narrow_width = message.label.width()

        box.resize(700, 520)
        self.app.processEvents()
        self.app.processEvents()
        wide_height = self._required_height(message)

        self.assertGreater(message.label.width(), narrow_width)
        self.assertLess(wide_height, narrow_height)
        self.assertEqual(message.label.height(), wide_height)
        self.assertEqual(
            box.container.height(),
            max(box.viewport().height(), box.main_layout.sizeHint().height()),
        )

        box.resize(340, 520)
        self.app.processEvents()
        self.app.processEvents()
        self.assertEqual(message.label.height(), narrow_height)
        self.assertEqual(
            box.container.height(),
            max(box.viewport().height(), box.main_layout.sizeHint().height()),
        )

        box.close()
        box.deleteLater()
        self.app.processEvents()

    @staticmethod
    def _required_height(message) -> int:
        """Measure the label without the fixed height applied by the widget."""
        label = message.label
        label.setMinimumHeight(0)
        label.setMaximumHeight(16777215)
        height = label.heightForWidth(label.width())
        message._sync_label_height()
        return height


class ChatPromptContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "context.scs"
        self.path.write_text("// context", encoding="utf-8")
        self.resolved = str(self.path.resolve())
        self._set_patcher = patch.object(ConfigManager, "set")
        self._set_patcher.start()

        def fake_ai_setup(bot):
            bot._display_name = ""
            bot._model = ""
            bot._provider = ""
            bot._base_url = ""
            bot.models_list = []

        with patch.object(ChatBot, "init_ai_connect", fake_ai_setup), patch(
            "src.gui.right_sidebar.chat.HistoryManager"
        ):
            self.bot = ChatBot()

    def tearDown(self):
        for signal, slot in (
            (signals.add_file_to_context, self.bot.add_context_file),
            (signals.theme_changed, self.bot._refresh_icons),
            (
                signals.message_context_count_updated,
                self.bot._message_context_count_updated,
            ),
            (
                signals.startup_message_count_updated,
                self.bot._startup_message_count_updated,
            ),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self.bot.deleteLater()
        self.app.processEvents()
        self._set_patcher.stop()
        self.temp_dir.cleanup()

    def _add_via_signal(self):
        signals.add_file_to_context.emit(str(self.path))
        self.app.processEvents()

    def test_signal_attaches_the_file_to_the_prompt_context(self):
        self.assertEqual(self.bot._context_files, [])

        self._add_via_signal()

        self.assertEqual(self.bot._context_files, [self.resolved])
        self.assertEqual(list(self.bot.files_list._files), [self.resolved])
        self.assertFalse(self.bot.files_list.isHidden())

    def test_the_same_file_is_attached_only_once(self):
        self._add_via_signal()
        self._add_via_signal()

        self.assertEqual(self.bot._context_files, [self.resolved])
        self.assertEqual(len(self.bot.files_list._files), 1)

    def test_removing_the_row_drops_the_file_from_the_context(self):
        self._add_via_signal()

        self.bot.files_list._files[self.resolved].remove_requested.emit(
            self.resolved
        )
        self.app.processEvents()

        self.assertEqual(self.bot._context_files, [])
        self.assertTrue(self.bot.files_list.isHidden())

    def test_empty_paths_are_ignored(self):
        signals.add_file_to_context.emit("")
        self.app.processEvents()

        self.assertEqual(self.bot._context_files, [])
        self.assertTrue(self.bot.files_list.isHidden())
