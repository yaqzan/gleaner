"""Rule: with no key set, only this machine and the owner's tailnet reach the data.

The live board has no key (owner, 2026-12-22: Tailscale-only). A tunnel, a Funnel or
another website getting in would expose or change private ratings without a trace.
"""
import unittest
from unittest import mock

from starlette.requests import Request

from rundown import server

TS = "box.tail0.ts.net:7778"


def request(host, **headers):
    pairs = {"host": host, **{k.replace("_", "-"): v for k, v in headers.items()}}
    return Request({"type": "http", "method": "POST", "scheme": "http", "path": "/api/wl/rate", "query_string": b"",
                    "server": ("127.0.0.1", 7778), "headers": [(k.encode(), v.encode()) for k, v in pairs.items()]})


class TestOwnDevice(unittest.TestCase):
    def test_without_a_key_only_own_devices_get_in(self):
        allowed = [request("127.0.0.1:7778"), request(TS), request(TS, sec_fetch_site="same-origin")]
        refused = [
            request("board.example.com"),                          # public name, or DNS rebinding
            request("evil-ts.net"),
            request("a{b.example.com:7778"),                       # malformed: Starlette calls it 127.0.0.1
            request(""),
            request(TS, cf_connecting_ip="1.2.3.4"),               # Cloudflare tunnel
            request(TS, tailscale_funnel_request="?1"),            # Funnel is public
            request(TS, sec_fetch_site="cross-site"),              # another website in my browser
            request("127.0.0.1:7778", sec_fetch_site="same-site"),  # another port on this machine
        ]
        with mock.patch.object(server.config, "api_key", lambda: None):
            self.assertEqual([server._authorized(r) for r in allowed], [True] * len(allowed))
            self.assertEqual([server._authorized(r) for r in refused], [False] * len(refused))


if __name__ == "__main__":
    unittest.main()
