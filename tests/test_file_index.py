import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.gui.search.providers import FileSearchProvider, SearchContext
from src.utils.search.file_index import FileIndex, iter_project_files
from src.utils.search.fuzzy import fuzzy_match


class FuzzyMatchTests(unittest.TestCase):
    def test_direct_substring_beats_scattered_match(self):
        direct = fuzzy_match("window", "main_window.py")
        scattered = fuzzy_match("mw", "main_window.py")

        self.assertIsNotNone(direct)
        self.assertIsNotNone(scattered)
        self.assertGreater(direct.score, scattered.score)
        self.assertEqual(direct.positions, (5, 6, 7, 8, 9, 10))

    def test_subsequence_matches(self):
        match = fuzzy_match("mw", "main_window.py")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (0, 5))

    def test_missing_characters_do_not_match(self):
        self.assertIsNone(fuzzy_match("xyz", "main_window.py"))

    def test_empty_query_matches_everything(self):
        match = fuzzy_match("", "anything")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, ())


class FileIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "main_window.py").write_text("print('hi')", encoding="utf-8")
        (self.root / "notes.md").write_text("# notes", encoding="utf-8")
        nested = self.root / "src"
        nested.mkdir()
        (nested / "main_window.py").write_text("nested", encoding="utf-8")
        ignored = self.root / ".git"
        ignored.mkdir()
        (ignored / "config").write_text("secret", encoding="utf-8")
        cache = self.root / "__pycache__"
        cache.mkdir()
        (cache / "module.pyc").write_bytes(b"\x00\x01")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_refresh_indexes_files_and_skips_ignored_directories(self):
        index = FileIndex()
        index.refresh(self.root)

        rels = {item.rel for item in index.files}
        self.assertEqual(
            rels, {"main_window.py", "notes.md", "src/main_window.py"}
        )
        self.assertEqual(index.root, self.root.resolve())
        self.assertTrue(index.contains(self.root / "notes.md"))
        self.assertFalse(index.contains(self.root / ".git" / "config"))

    def test_iter_project_files_does_not_enter_ignored_dirs(self):
        names = {path.name for path in iter_project_files(self.root)}

        self.assertNotIn("config", names)
        self.assertNotIn("module.pyc", names)
        self.assertIn("notes.md", names)

    def test_file_search_prefers_name_matches(self):
        index = FileIndex()
        index.refresh(self.root)
        provider = FileSearchProvider(index)

        results = provider.search("main", SearchContext(project_root=self.root))

        self.assertTrue(results)
        self.assertEqual(results[0].title, "main_window.py")
        self.assertTrue(all("main" in result.title for result in results))

    def test_empty_query_returns_recent_files_first(self):
        index = FileIndex()
        index.refresh(self.root)
        provider = FileSearchProvider(index)
        recent = [self.root / "notes.md"]

        results = provider.search(
            "", SearchContext(project_root=self.root, recent_files=recent)
        )

        self.assertEqual(results[0].title, "notes.md")
        self.assertEqual(results[0].group, "Recent files")

    def test_empty_query_falls_back_to_project_files(self):
        index = FileIndex()
        index.refresh(self.root)
        provider = FileSearchProvider(index)

        results = provider.search("", SearchContext(project_root=self.root))

        self.assertTrue(results)
        self.assertEqual(results[0].group, "Project files")


if __name__ == "__main__":
    unittest.main()
