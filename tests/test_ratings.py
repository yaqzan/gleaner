"""Rule: a grade given after reading never erases the guess made before it.

The guesses calibrate Claude's pre-gist grades (watch-later.md). The reader's grade
buttons write the same `rating` field, so without this they'd be lost for good.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rundown import server

VID = "abcdefghijk"


class TestGuessSurvivesVerdict(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.store = tmp / "ratings.json"
        for name, value in {"_WL_ROOT": tmp, "_WL_RATINGS": self.store, "_WL_EVALS": tmp / "evals.json",
                            "_wl_payload": lambda: {"videos": [{"id": VID}]}}.items():
            patcher = mock.patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def entry(self):
        return json.loads(self.store.read_text(encoding="utf-8"))[VID]

    def test_guess_survives_verdict(self):
        for stage in ("pre", None):  # older guesses carry no stage
            self.store.write_text(json.dumps({VID: {"rating": "S", "user_score": 91, "stage": stage}}), encoding="utf-8")
            # finishing it is not a verdict on the guess
            server.wl_eval(server._WlEvalBody(video_id=VID, watched=True, consumed_via="gisted"))
            self.assertNotEqual(self.entry()["stage"], "post")
            for letter in ("C", "B"):  # changing your mind keeps the first guess
                server.wl_rate(server._WlRateBody(video_id=VID, rating=letter, user_score=32, stage="post"))
            self.assertEqual((self.entry()["rating"], self.entry()["pre_rating"], self.entry()["pre_user_score"]), ("B", "S", 91))
            server.wl_rate(server._WlRateBody(video_id=VID, rating=None, user_score=None, stage=None, watched=None))
            self.assertEqual(self.entry()["pre_rating"], "S")
            # clearing the guess itself after reading (the page sends stage post) files it too
            self.store.write_text(json.dumps({VID: {"rating": "A", "stage": stage}}), encoding="utf-8")
            server.wl_rate(server._WlRateBody(video_id=VID, rating=None, user_score=None, stage="post"))
            self.assertEqual(self.entry()["pre_rating"], "A")


if __name__ == "__main__":
    unittest.main()
