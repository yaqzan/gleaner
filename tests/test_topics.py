"""Rule (2026-12-24): sorting new saves into topics only adds. A video already under a topic is never moved.

wl/topics.json was sorted once and a video moved by hand stays where it was put; a wrong entry stays for good.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import gist_write  # noqa: E402


class TestSortTopics(unittest.TestCase):
    def test_only_videos_without_a_topic_are_placed(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "topics.json").write_text(json.dumps({"Cooking": ["old"], "Space": []}), encoding="utf-8")
        rows = {v: {"title": v, "channel": "c"} for v in ("old", "new", "odd", "made-up")}
        answers = [{"n": 0, "topic": "Space"}, {"n": 1, "topic": "none"}, {"n": 2, "topic": "Gardening"},
                   {"n": 9, "topic": "Space"}, {"n": -1, "topic": "Cooking"}]
        with mock.patch.object(gist_write, "ROOT", root), mock.patch.object(gist_write, "ask") as ask:
            ask.return_value = {"videos": answers}
            gist_write.sort_topics(rows)
            self.assertEqual(json.loads((root / "topics.json").read_text(encoding="utf-8")),
                             {"Cooking": ["old"], "Space": ["new"]})
            ask.return_value = {"videos": []}
            gist_write.sort_topics(rows)
        self.assertNotIn(". odd (c)", ask.call_args.args[1])   # said to fit nothing: not asked again
        self.assertIn("0. made-up (c)", ask.call_args.args[1])  # an answer that named no topic is asked again


if __name__ == "__main__":
    unittest.main()
