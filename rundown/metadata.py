"""Video metadata via YouTube oEmbed (no API key required). Best-effort."""
from __future__ import annotations

from .videoid import canonical_url

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def fetch_oembed(video_id: str) -> dict:
    try:
        import requests

        r = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": canonical_url(video_id), "format": "json"},
            headers={"User-Agent": _UA},
            timeout=6,
        )
        if r.ok:
            d = r.json()
            return {
                "title": d.get("title", ""),
                "channel": d.get("author_name", ""),
            }
    except Exception:  # noqa: BLE001 - metadata is optional
        pass
    return {}
