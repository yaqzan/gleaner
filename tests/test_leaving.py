"""Rule (owner, 2026-12-23): nothing comes off YouTube's Watch Later before they confirmed that video.

Taking one off can't be undone from here: its place in the list is gone.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rundown import leaving, server, wlsync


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
