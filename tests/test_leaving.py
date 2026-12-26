"""Rule (owner): nothing comes off YouTube's Watch Later unless they finished and graded that video (2026-12-25) or said Remove for it (2026-12-23).

Taking one off can't be undone from here: its place in the list is gone.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rundown import leaving, server, wlsync


class TestLeaving(unittest.TestCase):
    def test_only_a_finished_or_confirmed_video_leaves(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        done = {"new": {"watched": True, "rating": "B", "stage": "post"}, "bare": {"watched": True, "rating": "A", "stage": "pre"},
                "yes": {"watched": True, "rating": "B", "stage": "post"}, "no": {"dropped": True}, "phone": {"watched": True},
                "open": {"rating": "S"}}
        leaving.decide(root, ["yes"], "confirmed")
        leaving.decide(root, ["no"], "kept")
        self.assertEqual(leaving.states(root, done, ["phone"]), {"new": "confirmed", "bare": "staged", "yes": "confirmed", "no": "kept"})
        self.assertEqual(leaving.states(root, {"aside": {"dropped": True}}, []), {"aside": "staged"})   # not finished
        leaving.decide(root, ["new"], "kept")   # "Don't remove" outlasts the finish
        self.assertEqual(leaving.states(root, done, [])["new"], "kept")
        # the mark taken back: whatever was said before, it stays on YouTube
        self.assertNotIn("yes", leaving.states(root, {**done, "yes": {"watched": False}}, []))
        leaving.decide(root, ["yes"], None)
        self.assertEqual(leaving.states(root, done, [])["yes"], "confirmed")

    def test_the_extension_gets_and_reports_only_confirmed_videos(self):
        videos = [{"id": "staged", "leaving": "staged"}, {"id": "kept", "leaving": "kept"}, {"id": "yes", "leaving": "confirmed"}]
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.object(server, "_WL_ROOT", root), patch.object(server, "_wl_payload", lambda: {"videos": videos}):
            self.assertEqual(server.wl_leaving_next()["ids"], ["yes"])
            self.assertEqual(server.wl_leaving_done(server._WlLeftBody(id="staged")).status_code, 409)
            self.assertEqual(leaving.load(root), {})
            wlsync.fail(root, "YouTube refused the read", quiet=True)   # left alone for hours
            self.assertEqual(server.wl_leaving_next()["ids"], [])


if __name__ == "__main__":
    unittest.main()
