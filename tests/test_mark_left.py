"""Leaving Watch Later marks a video watched for good, so the two ways that could be wrong are pinned."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import mark_left  # noqa: E402


class TestMarkLeft(unittest.TestCase):
    def test_half_loaded_list_is_refused(self):
        """Rule: a truncated grab must never mark the rest of the backlog watched."""
        known = [f"video{i:06d}" for i in range(500)]
        with self.assertRaises(ValueError):
            mark_left.plan(known, set(known[:100]), {})
        with self.assertRaises(ValueError):
            mark_left.plan(known[:5], set(), {})
        with self.assertRaises(ValueError):  # last page of 5 never loaded
            mark_left.plan(known, set(known[:-5]), {})
        self.assertEqual(mark_left.plan(known, set(known[1:]), {}), known[:1])

    def test_only_removed_counts_as_watched_and_the_users_value_wins(self):
        """Rule (owner 2026-12-22): removed = watched, private/deleted = gone, human edits win.
        "Not for me" is not watched either, also once it is off the list."""
        left, ratings = {}, {"mine": {"watched": False}, "rated": {"rating": "B"}, "nope": {"dropped": True}}
        mark_left.apply_labels(
            {"mine": "removed", "rated": "removed", "nope": "removed", "dead": "gone", "odd": "unknown"},
            left, ratings, "2026-12-22")
        self.assertEqual(ratings, {"mine": {"watched": False}, "rated": {"rating": "B", "watched": True},
                                   "nope": {"dropped": True}})
        self.assertEqual({k: v["state"] for k, v in left.items()},
                         {"mine": "removed", "rated": "removed", "nope": "removed", "dead": "gone"})
        # Re-added to the list: only the mark this script made is taken back.
        ratings["mine"]["watched"] = True
        mark_left.undo_labels(["mine", "rated", "nope", "dead"], left, ratings)
        self.assertEqual((left, ratings), ({}, {"mine": {"watched": True}, "rated": {"rating": "B"},
                                                "nope": {"dropped": True}}))

    def test_one_we_took_off_ourselves_is_not_missing(self):
        """Rule: our own removals neither count as news nor add up to a "half-loaded" refusal."""
        rows = {v: {"wl_rank": n} for n, v in enumerate("abc", 1)}
        self.assertEqual(mark_left.grabbed(rows, {}, {"c": {"state": "removed"}, "b": {"state": "confirmed"}}), ["a", "b"])

    def test_a_video_shared_from_the_phone_is_not_watched_for_missing_the_list(self):
        """Rule (2026-12-22): the share button saves to Rundown only, so YouTube's list never has it."""
        rows = {f"video{i:06d}": {"wl_rank": str(i + 1)} for i in range(5)}
        known = mark_left.grabbed(rows, {"video000000": {"saved_at": "2026-12-22T12:00:00"}})
        self.assertEqual(mark_left.plan(known, set(rows) - {"video000000"}, {}), [])

    def test_a_video_synced_after_the_list_was_copied_is_not_watched_for_missing_it(self):
        """Rule (2026-12-25): the extension adds videos without a new wl.txt, and an old one never has them."""
        saved = {"after": {"listed": "2026-12-25T10:00:00"}, "before": {"listed": "2026-12-20T10:00:00"}, "shared": {}}
        self.assertEqual(set(mark_left.not_expected(saved, datetime(2026, 12, 22))), {"after", "shared"})


if __name__ == "__main__":
    unittest.main()
