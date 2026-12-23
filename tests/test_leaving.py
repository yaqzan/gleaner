"""Rule (owner, 2026-12-23): nothing comes off YouTube's Watch Later before they confirmed that video.

Taking one off can't be undone from here: its place in the list is gone.
"""
import tempfile
import unittest
from pathlib import Path

from rundown import leaving


class TestLeaving(unittest.TestCase):
    def test_only_a_confirmed_video_leaves(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        done = {"new": {"watched": True}, "yes": {"watched": True}, "no": {"dropped": True}, "phone": {"watched": True},
                "open": {"rating": "S"}}
        leaving.decide(root, ["yes"], "confirmed")
        leaving.decide(root, ["no"], "kept")
        self.assertEqual(leaving.states(root, done, ["phone"]), {"new": "staged", "yes": "confirmed", "no": "kept"})
        # the mark taken back: whatever was said before, it stays on YouTube
        self.assertNotIn("yes", leaving.states(root, {**done, "yes": {"watched": False}}, []))
        leaving.decide(root, ["yes"], None)
        self.assertEqual(leaving.states(root, done, [])["yes"], "staged")


if __name__ == "__main__":
    unittest.main()
