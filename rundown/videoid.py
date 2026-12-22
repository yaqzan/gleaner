"""Parse YouTube URLs (or bare 11-char IDs) into a video id."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PATH_RE = re.compile(r"^/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})")

# Fallback: find a YouTube link anywhere in arbitrary text (iOS share sheets
# often hand over "Video Title https://youtu.be/... more text" as one blob).
_ANYWHERE_RE = re.compile(
    r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?\S*?v=|shorts/|live/|embed/|v/))"
    r"([A-Za-z0-9_-]{11})",
    re.IGNORECASE,
)

_YT_HOSTS = {
    "youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
}


def parse_video_id(raw: str) -> str:
    """Accepts watch/shorts/live/embed/youtu.be URLs or a bare video id."""
    raw = (raw or "").strip().strip('"').strip("'")
    if _ID_RE.match(raw):
        return raw

    candidate = raw if "://" in raw else "https://" + raw
    u = urlparse(candidate)
    host = (u.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if host == "youtu.be":
        m = re.match(r"^/([A-Za-z0-9_-]{11})", u.path)
        if m:
            return m.group(1)

    if host in _YT_HOSTS:
        v = parse_qs(u.query).get("v", [None])[0]
        if v and _ID_RE.match(v):
            return v
        m = _PATH_RE.match(u.path)
        if m:
            return m.group(1)

    m = _ANYWHERE_RE.search(raw)
    if m:
        return m.group(1)

    raise ValueError(f"Could not find a YouTube video id in: {raw!r}")


def canonical_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"
