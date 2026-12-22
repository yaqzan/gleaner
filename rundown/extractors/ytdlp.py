"""Strategy 2: yt-dlp caption tracks (json3), no browser.

yt-dlp emulates YouTube clients well and is aggressively maintained, so it
survives most anti-bot changes. Bonus: gives us title/channel/duration.
"""
from __future__ import annotations

import json
import re

from ..models import Segment
from ..videoid import canonical_url
from .base import StrategyError, StrategyOutput


def _pick_lang(tracks: dict, prefs: tuple[str, ...]):
    keys = list(tracks.keys())
    for p in prefs:
        for k in keys:
            if k == p or k.startswith(p + "-"):
                return k
    return None


def fetch(video_id: str, langs: tuple[str, ...] = ("en",)) -> StrategyOutput:
    try:
        import yt_dlp
    except ImportError:
        raise StrategyError("missing_dep", "yt-dlp is not installed")

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    from .. import config

    # Live-browser cookies beat the exported file for age-gated videos
    # (mirrors Archivist: on Windows only Firefox is readable; Chrome/Edge
    # use app-bound encryption yt-dlp can't decrypt).
    browser = config.get("RUNDOWN_COOKIES_BROWSER")
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    else:
        cookies = config.cookies_path()
        if cookies:
            opts["cookiefile"] = str(cookies)
    with yt_dlp.YoutubeDL(opts) as ydl:
        try:
            info = ydl.extract_info(canonical_url(video_id), download=False)
        except Exception as e:  # noqa: BLE001
            raise StrategyError("ytdlp_failed", str(e).strip().split("\n")[0][:300])

        subs = info.get("subtitles") or {}
        autos = info.get("automatic_captions") or {}

        lang_key, pool, generated = None, None, None
        k = _pick_lang(subs, langs)
        if k:
            lang_key, pool, generated = k, subs, False
        else:
            # '<lang>-orig' is the original-language ASR track; plain '<lang>'
            # may be an auto-translation, which is still useful.
            auto_prefs = tuple(f"{l}-orig" for l in langs) + tuple(langs)
            k = _pick_lang(autos, auto_prefs)
            if k:
                lang_key, pool, generated = k, autos, True
            elif subs:
                lang_key, pool, generated = next(iter(subs)), subs, False
            elif autos:
                orig = [key for key in autos if key.endswith("-orig")]
                lang_key = orig[0] if orig else next(iter(autos))
                pool, generated = autos, True

        if not lang_key:
            raise StrategyError("no_captions", "yt-dlp found no caption tracks")

        entry = next((e for e in pool[lang_key] if e.get("ext") == "json3"), None)
        if entry is None or not entry.get("url"):
            raise StrategyError("no_captions", f"no json3 caption format for '{lang_key}'")

        try:
            raw = ydl.urlopen(entry["url"]).read().decode("utf-8")
        except Exception as e:  # noqa: BLE001
            raise StrategyError("ytdlp_failed", f"caption download failed: {e}")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise StrategyError("ytdlp_failed", "caption track was not valid json3")

    segments = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        text = "".join(s.get("utf8", "") for s in segs).replace("\n", " ").strip()
        if text:
            segments.append(Segment(start=ev.get("tStartMs", 0) / 1000.0, text=text))

    if not segments:
        raise StrategyError("empty", "yt-dlp caption track contained no text")

    # yt-dlp keys some manual tracks as e.g. 'en-<trackId>'; strip the id but
    # keep real variants like 'en-US' / 'en-orig'.
    display_lang = re.sub(r"-[A-Za-z0-9_-]{6,}$", "", lang_key)

    return StrategyOutput(
        segments=segments,
        language=display_lang,
        is_generated=generated,
        meta={
            "title": info.get("title") or "",
            "channel": info.get("channel") or info.get("uploader") or "",
            "duration": info.get("duration"),
            "upload_date": info.get("upload_date") or "",
            "details": {
                "description": info.get("description"),
                "chapters": [{"start": c.get("start_time"), "title": c.get("title")}
                             for c in info.get("chapters") or []] or None,
                "heatmap": [[h.get("start_time"), h.get("value")]
                            for h in info.get("heatmap") or []] or None,
                "tags": info.get("tags") or [],
                "category": (info.get("categories") or [None])[0],
                "view_count": info.get("view_count"),
                "like_count": info.get("like_count"),
            },
        },
    )
