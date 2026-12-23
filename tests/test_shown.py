"""Rule: a video passed over sinks from the next day, once a day, and opening it clears that.

If the count silently stopped, the feed would go stale again and nothing would show why.
"""
import tempfile
import unittest
from pathlib import Path

from rundown import shown


class TestPassedOver(unittest.TestCase):
    def test_counts_once_a_day_from_the_next(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        first = shown.note(root, ["a", "b"], day="2026-01-01")
        shown.note(root, ["a"], day="2026-01-01")
        self.assertEqual(first["sunk"], {})  # today's order holds still
        self.assertEqual(shown.state(root, "2026-01-01"), first)
        nextday = shown.state(root, "2026-01-02")
        self.assertNotEqual(nextday["draw"], first["draw"])
        self.assertAlmostEqual(nextday["sunk"]["a"], 1, delta=.05)
        shown.note(root, ["b"], day="2026-01-02")
        self.assertEqual(shown.note(root, opened="a", day="2026-01-02")["sunk"], nextday["sunk"])
        after = shown.state(root, "2026-01-03")["sunk"]
        self.assertNotIn("a", after)
        self.assertAlmostEqual(after["b"], 2, delta=.1)
        self.assertLess(shown.state(root, "2026-07-01")["sunk"].get("b", 0), .1)  # and it fades

    def test_shuffle_uses_todays_count(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        before = shown.note(root, ["a"], day="2026-01-01")
        now = shown.note(root, shuffle=True, day="2026-01-01")
        self.assertNotEqual(now["draw"], before["draw"])
        self.assertEqual(now["sunk"], {"a": 1})
        shown.note(root, ["a"], day="2026-01-01")
        self.assertAlmostEqual(shown.state(root, "2026-01-02")["sunk"]["a"], 1, delta=.05)
