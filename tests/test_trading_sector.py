"""Industry board review: cleaning, ranking, fallback, cache."""

import tempfile
import unittest
from pathlib import Path

from dsh_auto_trade import sector

ROWS = [
    {"name": "半导体", "change_pct": 3.2, "leader": "中芯", "leader_pct": 9.9},
    {"name": "银行", "change_pct": -0.4, "leader": "招行", "leader_pct": 1.1},
    {"name": "煤炭", "change_pct": 1.5, "leader": "神华", "leader_pct": 4.2},
    {"name": "地产", "change_pct": -2.8, "leader": "万科", "leader_pct": -5.0},
    {"name": "", "change_pct": 1.0},
    {"name": "传媒", "change_pct": "坏数据"},
]


class CleanTests(unittest.TestCase):
    def test_empty_names_and_bad_numbers_are_dropped_or_nulled(self):
        value = sector.clean(ROWS)
        self.assertEqual(len(value), 5)
        names = [row["name"] for row in value]
        self.assertNotIn("", names)
        media = [row for row in value if row["name"] == "传媒"][0]
        self.assertIsNone(media["change_pct"])


class RankTests(unittest.TestCase):
    def test_strong_and_weak(self):
        value = sector.rank(sector.clean(ROWS), limit=2)
        self.assertEqual([row["name"] for row in value["strong"]], ["半导体", "煤炭"])
        self.assertEqual([row["name"] for row in value["weak"]], ["地产", "银行"])

    def test_rows_without_numbers_never_rank(self):
        value = sector.rank(sector.clean(ROWS), limit=10)
        self.assertNotIn("传媒", [row["name"] for row in value["strong"]])

    def test_overview_counts(self):
        value = sector.overview(sector.clean(ROWS))
        self.assertEqual((value["up"], value["down"]), (2, 2))
        self.assertEqual(value["boards"], 4)

    def test_empty_overview(self):
        self.assertEqual(sector.overview([]), {"boards": 0, "up": 0, "down": 0, "avg": None})


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cache = Path(self.folder.name)

    def _board(self, providers, now=1793400000):
        return sector.SectorBoard(self.cache, clock=lambda: now, providers=providers)

    def test_fallback_and_cache(self):
        calls = []

        def broken(board):
            calls.append("broken")
            raise RuntimeError("throttled")

        def good(board):
            calls.append("good")
            return ROWS

        board = self._board((("broken", broken), ("good", good)))
        review = board.review()
        self.assertEqual(review["provider"], "good")
        self.assertEqual(review["overview"]["boards"], 4)
        board.review()
        self.assertEqual(calls.count("good"), 1)

    def test_all_failing_is_explicit(self):
        def broken(board):
            raise RuntimeError("down")

        with self.assertRaises(ValueError) as ctx:
            self._board((("a", broken),)).review()
        self.assertIn("sector_data_unavailable", str(ctx.exception))


    def test_concept_failure_is_explicit(self):
        original = sector._ths_concepts
        sector._ths_concepts = lambda: (_ for _ in ()).throw(RuntimeError("down"))
        try:
            with self.assertRaises(ValueError) as ctx:
                sector.concept_catalysts()
            self.assertIn("concept_data_unavailable", str(ctx.exception))
        finally:
            sector._ths_concepts = original

    def test_concept_rows_drop_empty_names(self):
        original = sector._ths_concepts
        sector._ths_concepts = lambda: [{"name": ""}, {"name": "AI应用", "leader": "--", "driver": "x", "members": 3}]
        try:
            rows = sector.concept_catalysts()
            self.assertEqual([row["name"] for row in rows], ["AI应用"])
        finally:
            sector._ths_concepts = original


if __name__ == "__main__":
    unittest.main()
