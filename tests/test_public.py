"""Rule (owner, 2026-12-25): the public address is read-only and shows a video's summary, nothing of the owner's.

Every write, and every read that isn't one video page, stays on the tailnet. A leak here would show
private ratings and notes, or let strangers spend Claude usage, without a trace.
"""
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from rundown import server

VID = "sample00001"
GIST = """**A title** — A channel · 14 min

It opens here with <script>alert(1)</script> and [a link](javascript:alert(1)).

**Worth watching yourself**

- [1:00-2:00] **The launch.** Look at it.

## CLAUDE'S TAKE

private-take

**One more thing: A story**

It ends here.

**RATINGS**

```json
{"predicted_user": {"enjoyment": 4}, "verdict_note": "private-verdict"}
```
"""
VIDEO = {"id": VID, "title": "A <b>title</b>", "channel": "A channel", "duration_s": 840, "rating": "S", "pitch": "private-pitch",
         "eval": {"note": "private-note"}, "tags": ["private-tag"],
         "post": {"grade": "B", "expect": "What to expect", "watch_need": "adds", "watch_why": "Real film", "verdict_note": "private-verdict",
                  "watch_parts": [{"start": 60, "end": 120, "why": "The launch"}]}}


class Public(unittest.TestCase):
    def setUp(self):
        for target, name, value in ((server.config, "public_host", lambda: "rundown.example.com"), (server.config, "api_key", lambda: "k"),
                                    (server, "wl_video", lambda vid: {"ok": True, "video": VIDEO, "gist": GIST} if vid == VID else
                                     server.JSONResponse({}, status_code=404)), (server, "_rate_ok", lambda *a: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.web = TestClient(server.app, base_url="https://rundown.example.com", follow_redirects=False)

    def test_no_route_of_the_app_answers_there_even_with_the_key(self):
        for route in server.app.routes:
            path = getattr(route, "path", "")
            if path in ("/", "/api/health", "/static"):
                continue
            for method in ("GET", "POST"):
                got = self.web.request(method, path, headers={"X-API-Key": "k"})
                self.assertEqual(got.status_code, 404 if method == "GET" else 405, f"{method} {path}")
        self.assertEqual(self.web.get("/static/wl.html").status_code, 404)
        self.assertEqual(self.web.get("/wl", headers={"Host": "Rundown.example.com:"}).status_code, 404)  # a port left empty
        self.assertEqual(self.web.post("/watch?v=" + VID).status_code, 405)

    def test_a_youtube_address_shows_the_summary_and_nothing_private(self):
        for path in ("/watch?v=" + VID + "&t=90s", "/shorts/" + VID, "/live/" + VID + "?si=x", "/" + VID):
            got = self.web.get(path)
            self.assertEqual(got.status_code, 200, path)
            for shown in ("It opens here", "The launch", "start=60", "A story", "It ends here", "What to expect"):
                self.assertIn(shown, got.text)
            for hidden in ("private-", "predicted_user", "RATINGS", "grade", "One more thing", "<script", "javascript:", "<b>title"):
                self.assertNotIn(hidden, got.text)
        self.assertEqual(self.web.get("/watch?v=AAAAAAAAAAA").status_code, 404)


if __name__ == "__main__":
    unittest.main()
