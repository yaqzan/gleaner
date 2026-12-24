import unittest

from starlette.requests import Request

from rundown import server


def visit(query: str, site: str | None):
    headers = [(b"host", b"127.0.0.1:7778")] + ([(b"sec-fetch-site", site.encode())] if site else [])
    return server.index(Request({"type": "http", "method": "GET", "path": "/", "scheme": "http",
                                 "query_string": query.encode(), "headers": headers, "server": ("127.0.0.1", 7778)}))


class OtherSites(unittest.TestCase):
    def test_a_link_from_another_website_waits_for_a_click(self):
        """Rule (owner, 2026-12-23): /?url= starts a summary by itself, but not when another website sent it."""
        for site in ("cross-site", "same-site"):
            sent = visit("url=abc", site)
            self.assertEqual((sent.status_code, sent.headers["location"]), (303, "/?url=abc&ask=1"))
            self.assertEqual(visit("url=abc&ask=1", site).status_code, 200)   # and no loop
        for site in ("same-origin", "none", None):
            self.assertEqual(visit("url=abc", site).status_code, 200)


if __name__ == "__main__":
    unittest.main()
