import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.gui.search.query import (
    MODE_COMMANDS,
    MODE_FILES,
    MODE_GRAPH,
    MODE_NODE_CLASS,
    MODE_SYMBOLS,
    MODE_TEXT,
    parse_query,
)


class SearchQueryTests(unittest.TestCase):
    def test_plain_text_searches_files(self):
        parsed = parse_query("main window")

        self.assertEqual(parsed.mode, MODE_FILES)
        self.assertEqual(parsed.text, "main window")
        self.assertFalse(parsed.has_prefix)

    def test_percent_searches_text_in_a_text_editor(self):
        parsed = parse_query("%TODO", "scs")

        self.assertEqual(parsed.mode, MODE_TEXT)
        self.assertEqual(parsed.text, "TODO")
        self.assertEqual(parsed.prefix, "%")

    def test_percent_searches_nodes_in_a_graph_editor(self):
        parsed = parse_query("%concept", "gwf")

        self.assertEqual(parsed.mode, MODE_GRAPH)
        self.assertEqual(parsed.text, "concept")

    def test_node_class_prefix(self):
        parsed = parse_query("#var concept")

        self.assertEqual(parsed.mode, MODE_NODE_CLASS)
        self.assertEqual(parsed.text, "var concept")

    def test_symbols_and_commands(self):
        self.assertEqual(parse_query("@main").mode, MODE_SYMBOLS)
        self.assertEqual(parse_query(">theme").mode, MODE_COMMANDS)

    def test_mode_only_is_detected(self):
        self.assertTrue(parse_query("%").is_mode_only)
        self.assertTrue(parse_query("#").is_mode_only)
        self.assertFalse(parse_query("%x").is_mode_only)
        self.assertFalse(parse_query("").is_mode_only)


if __name__ == "__main__":
    unittest.main()
