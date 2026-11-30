import os
import re
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.gui.search.text_search import TextSearchJob
from src.utils.search.file_index import IndexedFile
from src.utils.search.text_search import (
    TextMatch,
    compile_query,
    is_probably_text,
    make_snippet,
    rank_text_matches,
)


def indexed(path: Path, rel: str | None = None) -> IndexedFile:
    stat = path.stat()
    return IndexedFile(
        path=path,
        rel=rel or path.name,
        name=path.name,
        suffix=path.suffix.lower(),
        size=stat.st_size,
        mtime=stat.st_mtime,
    )


class TextSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.alpha = self.root / "alpha.scs"
        self.alpha.write_text(
            "first line\nTODO: write docs\nlast TODO\n", encoding="utf-8"
        )
        self.beta = self.root / "beta.scs"
        self.beta.write_text("nothing here\n", encoding="utf-8")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_compile_query_literal_is_case_insensitive(self):
        pattern = compile_query("todo")

        self.assertEqual(len(pattern.findall("TODO todo ToDo")), 3)

    def test_compile_query_respects_case_and_whole_word(self):
        case_pattern = compile_query("TODO", case_sensitive=True)
        word_pattern = compile_query("todo", whole_word=True)

        self.assertEqual(len(case_pattern.findall("TODO todo")), 1)
        self.assertEqual(len(word_pattern.findall("todo todos")), 1)

    def test_compile_query_regex(self):
        pattern = compile_query(r"T\w+", regex=True, case_sensitive=True)

        self.assertEqual(pattern.findall("TODO TASK todo"), ["TODO", "TASK"])

    def test_binary_detection(self):
        binary = self.root / "image.bin"
        binary.write_bytes(b"\x00\x01\x02")

        self.assertFalse(is_probably_text(binary, ".bin"))
        self.assertTrue(is_probably_text(self.alpha, ".scs"))

    def test_job_reports_line_and_column(self):
        files = [indexed(self.alpha), indexed(self.beta)]
        job = TextSearchJob(1, compile_query("TODO"), files)
        captured = []
        job.signals.finished.connect(lambda generation, matches: captured.append(matches))

        job.run()

        self.assertEqual(len(captured), 1)
        matches = captured[0]
        self.assertEqual([match.line for match in matches], [2, 3])
        self.assertEqual(matches[0].column, 1)
        self.assertEqual(matches[1].column, 6)

    def test_job_stops_at_the_result_limit(self):
        files = [indexed(self.alpha)]
        job = TextSearchJob(1, compile_query("TODO"), files, max_results=1)
        captured = []
        job.signals.finished.connect(lambda generation, matches: captured.append(matches))

        job.run()

        self.assertEqual(len(captured[0]), 1)

    def test_cancelled_job_emits_nothing(self):
        files = [indexed(self.alpha)]
        job = TextSearchJob(1, compile_query("TODO"), files)
        captured = []
        job.signals.finished.connect(lambda generation, matches: captured.append(matches))
        job.cancel()

        job.run()

        self.assertEqual(captured, [])

    def test_rank_orders_by_file_name_relevance_then_line(self):
        beta_match = TextMatch(
            path=self.beta,
            rel="beta.scs",
            line=1,
            column=1,
            length=4,
            line_text="beta",
        )
        alpha_matches = [
            TextMatch(
                path=self.alpha,
                rel="alpha.scs",
                line=3,
                column=1,
                length=4,
                line_text="TODO",
            ),
            TextMatch(
                path=self.alpha,
                rel="alpha.scs",
                line=2,
                column=1,
                length=4,
                line_text="TODO",
            ),
        ]

        ordered = rank_text_matches(
            [beta_match, *alpha_matches], "beta", limit=10
        )

        self.assertEqual(ordered[0].path, self.beta)
        self.assertEqual([match.line for match in ordered[1:]], [2, 3])

    def test_make_snippet_highlights_the_match(self):
        text = "x" * 200 + "needle" + "y" * 200

        snippet, (start, length) = make_snippet(text, 201, 6, width=80)

        self.assertEqual(snippet[start : start + length], "needle")
        self.assertLessEqual(len(snippet), 82)


if __name__ == "__main__":
    unittest.main()
