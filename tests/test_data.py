"""Sample-data fallback, `init`, and the read-only guard on the sample corpus."""
import importlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gleaner import data


class TestInit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.target = self.tmp / "wl"
        patcher = mock.patch.object(data, "DATA_DIR", self.target)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reads_fall_back_to_sample(self):
        self.assertEqual(data.wl_root(), data.EXAMPLE_DIR)
        self.assertTrue(data.using_examples())

    def test_init_creates_templates_and_empty_stores(self):
        self.assertEqual(data.init([]), 0)
        for name in ("taste.md", "channels.md"):
            self.assertEqual((self.target / name).read_text(encoding="utf-8"),
                             (data.EXAMPLE_DIR / name).read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.target / "ratings.json").read_text()), {})
        self.assertEqual(json.loads((self.target / "gist-queue.json").read_text())["queue"], [])
        self.assertFalse((self.target / "index_enriched.csv").exists())
        self.assertEqual(data.wl_root(), self.target)
        self.assertFalse(data.using_examples())

    def test_init_sample_copies_corpus(self):
        self.assertEqual(data.init(["--sample"]), 0)
        self.assertTrue((self.target / "index_enriched.csv").exists())
        self.assertTrue(any((self.target / "summaries").glob("*.md")))

    def test_init_never_touches_existing_data(self):
        self.target.mkdir()
        (self.target / "ratings.json").write_text('{"keep": 1}', encoding="utf-8")
        self.assertEqual(data.init([]), 1)
        self.assertEqual((self.target / "ratings.json").read_text(encoding="utf-8"), '{"keep": 1}')


class TestServerOnSample(unittest.TestCase):
    """Boots the app against examples/wl and checks reads work, writes refuse."""

    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
        except Exception as e:  # noqa: BLE001 - httpx missing
            raise unittest.SkipTest(f"fastapi TestClient unavailable: {e}")
        cls._patch = mock.patch.object(data, "wl_root", return_value=data.EXAMPLE_DIR)
        cls._patch.start()
        import gleaner.server as server
        cls.server = importlib.reload(server)
        cls.client = TestClient(cls.server.app)

    @classmethod
    def tearDownClass(cls):
        cls._patch.stop()
        import gleaner.server as server
        importlib.reload(server)

    def test_health_reports_sample(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["sample_data"])

    def test_board_lists_sample(self):
        with mock.patch.object(self.server.config, "api_key", return_value=None):
            r = self.client.get("/api/wl/list")
        self.assertEqual(r.status_code, 200)
        videos = r.json()["videos"]
        self.assertEqual(len(videos), 8)
        gisted = [v for v in videos if v.get("post")]
        self.assertEqual(len(gisted), 5)

    def test_writes_refused(self):
        r = self.client.post("/api/wl/rate", json={"video_id": "sample00004", "rating": "S"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"], "sample_data")


if __name__ == "__main__":
    unittest.main()
