"""Strategy 1: youtube-transcript-api (direct innertube calls, no browser).

Fastest path; occasionally blocked by YouTube (IP/bot checks), which is why
the chain falls through to yt-dlp and then a real browser.
"""
from __future__ import annotations

import functools
import html

from ..models import Segment
from .base import StrategyError, StrategyOutput

_ERROR_CODES = {
    "TranscriptsDisabled": "no_captions",
    "NoTranscriptFound": "no_captions",
    "VideoUnavailable": "unavailable",
    "InvalidVideoId": "unavailable",
    "AgeRestricted": "age_restricted",
    "IpBlocked": "ip_blocked",
    "RequestBlocked": "blocked",
    "YouTubeRequestFailed": "api_failed",
}


def _map_error(e: Exception) -> StrategyError:
    name = type(e).__name__
    code = _ERROR_CODES.get(name, "api_failed")
    msg = str(e).strip().split("\n")[0][:300] or name
    return StrategyError(code, f"{name}: {msg}")


def fetch(video_id: str, langs: tuple[str, ...] = ("en",)) -> StrategyOutput:
    try:
        import requests   # its own dependency
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise StrategyError("missing_dep", "youtube-transcript-api is not installed")

    http = requests.Session()
    http.request = functools.partial(http.request, timeout=20)   # it sets none: one hung call held up every later link
    ytt = YouTubeTranscriptApi(http_client=http)
    try:
        listing = list(ytt.list(video_id))
    except Exception as e:  # noqa: BLE001 - mapped to friendly codes
        raise _map_error(e)

    manual = [t for t in listing if not t.is_generated]
    auto = [t for t in listing if t.is_generated]

    def pick(pool):
        for lang in langs:
            for t in pool:
                if t.language_code == lang or t.language_code.startswith(lang + "-"):
                    return t
        return None

    chosen = (
        pick(manual)
        or pick(auto)
        or (manual[0] if manual else None)
        or (auto[0] if auto else None)
    )
    if chosen is None:
        raise StrategyError("no_captions", "No caption tracks listed for this video")

    try:
        fetched = chosen.fetch()
    except Exception as e:  # noqa: BLE001
        raise _map_error(e)

    segments = []
    for sn in fetched:
        text = html.unescape(sn.text).replace("\n", " ").strip()
        if text:
            segments.append(Segment(start=float(sn.start), text=text))

    if not segments:
        raise StrategyError("empty", "API returned an empty transcript")

    return StrategyOutput(
        segments=segments,
        language=chosen.language_code,
        is_generated=bool(chosen.is_generated),
    )
