import os
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from src.gui.graph_editor import GraphEditorWidget
from src.gui.search.graph_search import (
    available_filters,
    resolve_node_filter,
    search_nodes,
    score_node,
)


class NodeClassFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = GraphEditorWidget()
        self.variable = self.editor.scene.add_node(
            "concept_alpha", QPoint(10, 10), gwf_type="node/var/general_node"
        )
        self.constant = self.editor.scene.add_node(
            "concept_beta", QPoint(20, 10), gwf_type="node/const/general_node"
        )
        self.nrel = self.editor.scene.add_node(
            "nrel_relation", QPoint(30, 10), gwf_type="node/const/perm/relation"
        )
        self.rrel = self.editor.scene.add_node(
            "rrel_role", QPoint(40, 10), gwf_type="node/const/perm/attribute"
        )
        self.other = self.editor.scene.add_node(
            "my_domain_thing", QPoint(50, 10)
        )

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def _matches(self, text: str) -> list[str]:
        resolved = resolve_node_filter(text)
        self.assertIsNotNone(resolved)
        nodes = search_nodes(
            self.editor.scene.nodes.values(),
            resolved.query,
            predicate=resolved.predicate,
        )
        return [node.identifier for node in nodes]

    def test_variable_and_constant_filters(self):
        self.assertEqual(self._matches("var"), ["concept_alpha"])
        self.assertEqual(
            self._matches("const"),
            ["concept_beta", "nrel_relation", "rrel_role", "my_domain_thing"],
        )

    def test_relation_and_role_filters(self):
        self.assertIn("nrel_relation", self._matches("nrel"))
        self.assertIn("rrel_role", self._matches("rrel"))
        self.assertNotIn("concept_alpha", self._matches("nrel"))

    def test_concept_filter_and_free_text(self):
        self.assertEqual(self._matches("concept beta"), ["concept_beta"])

    def test_custom_prefix_filter(self):
        self.assertEqual(
            self._matches("prefix:my_"), ["my_domain_thing"]
        )

    def test_custom_type_filter(self):
        self.assertEqual(
            self._matches("type:node/var"), ["concept_alpha"]
        )

    def test_unknown_filter_falls_back_to_identifier_prefix(self):
        self.assertEqual(self._matches("my_"), ["my_domain_thing"])

    def test_available_filters_lists_extension_points(self):
        keys = {key for key, _label, _hint in available_filters()}

        self.assertIn("var", keys)
        self.assertIn("nrel", keys)
        self.assertIn("prefix:", keys)
        self.assertIn("type:", keys)


class GraphNodeSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = GraphEditorWidget()
        self.low = self.editor.scene.add_node("target_low", QPoint(10, 300))
        self.high = self.editor.scene.add_node("target_high", QPoint(10, 10))
        self.exact = self.editor.scene.add_node("target", QPoint(20, 20))

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_score_prefers_exact_identifier(self):
        self.assertGreater(
            score_node(self.exact, "target"),
            score_node(self.low, "target"),
        )

    def test_relevance_search_puts_exact_match_first(self):
        nodes = search_nodes(self.editor.scene.nodes.values(), "target")

        self.assertEqual(nodes[0].identifier, "target")

    def test_find_bar_uses_visual_order(self):
        nodes = self.editor.search_nodes("target")

        self.assertEqual(
            [node.identifier for node in nodes],
            ["target_high", "target", "target_low"],
        )

    def test_search_reads_node_content(self):
        element = ET.fromstring(
            '<node><content type="1" mime_type="content/term">'
            "deep thought</content></node>"
        )
        node = self.editor.scene.add_node(
            "plain_name", QPoint(0, 0), gwf_element=element
        )

        self.assertIn(node, self.editor.search_nodes("deep thought"))

    def test_case_sensitivity_is_optional(self):
        self.assertTrue(self.editor.search_nodes("TARGET"))
        self.assertEqual(
            self.editor.search_nodes("TARGET", case_sensitive=True), []
        )
        self.assertTrue(self.editor.search_nodes("Target", case_sensitive=False))


if __name__ == "__main__":
    unittest.main()
