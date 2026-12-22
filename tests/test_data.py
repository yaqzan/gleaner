"""Sample-data fallback, `init`, and the read-only guard on the sample corpus."""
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


    def test_init_never_touches_existing_data(self):
        self.target.mkdir()
        (self.target / "ratings.json").write_text('{"keep": 1}', encoding="utf-8")
        self.assertEqual(data.init([]), 1)
        self.assertEqual((self.target / "ratings.json").read_text(encoding="utf-8"), '{"keep": 1}')


if __name__ == "__main__":
    unittest.main()
