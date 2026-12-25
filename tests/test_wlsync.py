"""Rule (2026-12-25): a Watch Later read adds only what is new above the videos already held, and
nothing from a list that isn't this library's.

Either mistake queues a summary for every stray video and leaves them on the board for good.
"""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rundown import wlsync

HELD = [f"held{n:07d}" for n in range(20)]


class TestTake(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (self.root / "index.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, ["wl_rank", "video_id"])
            w.writeheader()
            w.writerows({"wl_rank": n, "video_id": v} for n, v in enumerate(HELD, 1))
        self.added = []
        patch = mock.patch.object(wlsync, "_add", lambda root, new, shared: self.added.extend(new))
        patch.start()
        self.addCleanup(patch.stop)
        sync = mock.patch.object(wlsync.threading, "Thread",
                                 lambda target, args, **kw: mock.Mock(start=lambda: target(*args)))
        sync.start()
        self.addCleanup(sync.stop)

    def test_stops_at_the_held_run(self):
        # an old video saved again sits above the new ones; an unknown one sits below the run
        ids = ["new00000001", HELD[19], "new00000002", *HELD[:12], "older000001"]
        self.assertEqual(wlsync.take(self.root, ids[:5], end=False), {"ok": True, "more": True})
        wlsync.take(self.root, ids, end=False)
        self.assertEqual(self.added, ["new00000001", "new00000002"])

    def test_another_list_adds_nothing(self):
        self.assertFalse(wlsync.take(self.root, ["else0000001", "else0000002", HELD[0]], end=True)["ok"])
        self.assertEqual(self.added, [])
