"""Rule (owner, 2026-12-25): the voice rewrite changes who tells the summary and loses nothing else.

A page that lost a sentence, its grade or its times would look fine, and nothing would ever write it again.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import gist_voice as V  # noqa: E402

RATINGS = {"video_id": "v1", "funnel": 3, "post_grade": "S", "reader_score": 80, "expect": "What she found",
           "watch_parts": [{"start": "1:00", "end": "2:00", "why": "The day nobody knew her"}]}
PAGE = f"""**A title** \u2014 A channel \u00b7 14 min

Jane Doe opens with a lake. She says it froze. It never thawed again that whole long winter.

The lake is deep, and more gimmick than science. She measured it at 3 a.m. the next day.

**Worth watching yourself**

- [1:00-2:00] **The day nobody knew her.** She waits.

**One more thing: A story**

She was in the news.

**RATINGS**

```json
{json.dumps(RATINGS)}
```
"""


class Rewrite(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "summaries").mkdir()
        (self.root / "t.txt").write_text("head\n\nI found a lake and I measured it.", encoding="utf-8")
        self.page = self.root / "summaries" / "0001-v1.md"
        self.page.write_text(PAGE, encoding="utf-8", newline="\n")
        self.row = {"title": "A title", "channel": "A channel", "transcript_file": "t.txt"}
        self.enterContext(mock.patch.object(V.G, "ROOT", self.root))

    def rewrite(self, edits, voice_is="presenter", cuts=(), voices="one", interview=False):
        answers = [{"interview": interview}, {"speaker": "Jane", "voices": voices, "edits": [{"old": a, "new": b} for a, b in edits]},
                   {"fixes": [], "cuts": [{"quote": a, "replacement": b, "why": ""} for a, b in cuts], "voice_is": voice_is}]
        with mock.patch.object(V.G, "ask", side_effect=answers):
            V.one("v1", self.row, self.page)
        return self.page.read_text(encoding="utf-8")

    def test_only_the_named_words_change(self):
        got = self.rewrite([("Jane Doe opens", "I open"), ("She says it froze.", "It froze."), ("She measured", "I measured"),
                            ("nobody knew her", "nobody knew me"), ("She waits", "I wait"),
                            (" It never thawed again that whole long winter.", "")],   # a sentence gone: refused
                           cuts=[(", and more gimmick than science", "")])
        want = (PAGE.replace("Jane Doe opens", "I open").replace("She says it froze", "It froze").replace("She measured", "I measured")
                .replace(", and more gimmick than science", "").replace("She waits", "I wait").replace("nobody knew her", "nobody knew me"))
        self.assertEqual(got.split("```json")[0], want.split("```json")[0])
        parts = [{"start": "1:00", "end": "2:00", "why": "The day nobody knew me"}]
        self.assertEqual(V.G.ratings_in(self.page), {**RATINGS, "voice": V.G.VOICE, "watch_parts": parts})
        self.assertEqual((self.root / "summaries-before-voice1" / "0001-v1.md").read_text(encoding="utf-8"), PAGE)

    def test_the_words_stay_when_nobody_or_somebody_else_would_be_speaking(self):
        for how in ({"voice_is": "guest"}, {"voices": "none"}, {"interview": True}):
            self.page.write_text(PAGE, encoding="utf-8", newline="\n")
            got = self.rewrite([("Jane Doe opens", "I open")], **how)
            self.assertEqual(got.split("```json")[0], PAGE.split("```json")[0])

    def test_a_page_put_back_by_hand_is_not_queued_again(self):
        with mock.patch.object(V.G, "index_rows", return_value={"v1": self.row}):
            self.assertEqual(len(V.todo([], 9)), 1)
            self.rewrite([("Jane Doe opens", "I open")])
            self.page.write_text(PAGE, encoding="utf-8", newline="\n")
            self.assertEqual((V.todo([], 9), len(V.todo(["v1"], 0))), ([], 1))

    def test_a_rewrite_that_breaks_the_page_is_not_saved(self):
        with self.assertRaises(ValueError):
            self.rewrite([("[1:00-2:00]", "[1:00-3:00]")])
        self.assertEqual(self.page.read_text(encoding="utf-8"), PAGE)


if __name__ == "__main__":
    unittest.main()
