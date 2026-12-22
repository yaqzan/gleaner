"""A second read of a video, made only for its details, never costs a stored transcript."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import edge_grab  # noqa: E402

VID = "aaaaaaaaaaa"


class SecondRead(unittest.TestCase):
    def test_stored_transcript_survives(self):
        lines = [{"ts": f"0:{i:02d}", "text": f"line {i}"} for i in range(10)]
        cases = [({"status": "error"}, True), ({"status": "unavailable"}, False),
                 ({"status": "ok", "description": "d", "segments": lines[:2]}, False)]
        home = os.getcwd()
        for second, still_pending in cases:
            with self.subTest(second["status"]), tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)
                try:
                    Path("wl/edge").mkdir(parents=True)
                    Path("wl.txt").write_text(VID)
                    Path("wl/index.csv").write_text("video_id,status\n")
                    stored = Path(f"wl/edge/{VID}.json")
                    stored.write_text(json.dumps({"id": VID, "status": "ok", "segments": lines}))
                    edge_grab.save({"id": VID, **second})
                    self.assertEqual(json.loads(stored.read_text())["segments"], lines)
                    self.assertEqual(VID in edge_grab.pending(), still_pending)
                finally:
                    os.chdir(home)


if __name__ == "__main__":
    unittest.main()
