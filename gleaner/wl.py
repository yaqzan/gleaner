"""Fetch your Watch Later playlist (needs YouTube cookies - WL is private).

The official YouTube Data API has deliberately returned an empty list for WL
since ~2016, so cookies + yt-dlp is the sanctioned-adjacent path. Export
cookies once (see README "Watch Later"), set GLEANER_COOKIES in .env, then:

    gleaner wl                # list + write wl-<date>.txt
    gleaner wl --batch        # ...and extract every transcript immediately
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from . import config

WL_URL = "https://www.youtube.com/playlist?list=WL"


def fetch_wl(cookies: Path, limit: int = 0) -> list[dict]:
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "cookiefile": str(cookies),
    }
    if limit:
        opts["playlist_items"] = f"1:{limit}"
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(WL_URL, download=False)
    entries = info.get("entries") or []
    return [
        {"id": e["id"], "title": e.get("title") or "", "url": f"https://youtu.be/{e['id']}"}
        for e in entries
        if e and e.get("id")
    ]


def run(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="gleaner wl",
        description="List your Watch Later playlist via cookies; optionally batch-extract it.",
    )
    p.add_argument("--cookies", help="path to cookies.txt (default: GLEANER_COOKIES from .env)")
    p.add_argument("--limit", type=int, default=0, help="only the first N videos")
    p.add_argument("--batch", action="store_true",
                   help="immediately run 'gleaner batch' on the fetched list")
    p.add_argument("--out", help="where to write the URL list (default wl-<date>.txt)")
    a = p.parse_args(argv)

    cookies = Path(a.cookies) if a.cookies else config.cookies_path()
    if not cookies or not cookies.exists():
        print("Watch Later is private, so this needs your YouTube cookies:")
        print("  1. Install a 'Get cookies.txt LOCALLY'-style browser extension")
        print("  2. On youtube.com (logged in), export cookies.txt")
        print("  3. Save it as .secrets/cookies.txt in this folder (gitignored)")
        print("  4. Add to .env:  GLEANER_COOKIES=.secrets/cookies.txt")
        print("(No-setup alternative: scripts\\wl-console.js + 'gleaner batch --clip')")
        return 2

    print(f"fetching Watch Later (cookies: {cookies}) ...")
    try:
        entries = fetch_wl(cookies, a.limit)
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {str(e)[:300]}")
        print("cookies may be expired - re-export and try again")
        return 1

    if not entries:
        print("Watch Later came back empty - cookies may be stale or from the wrong account")
        return 1

    out = Path(a.out) if a.out else Path(f"wl-{datetime.now():%Y%m%d}.txt")
    out.write_text(
        "\n".join(f"{e['url']}  # {e['title']}" for e in entries) + "\n",
        encoding="utf-8",
    )
    print(f"{len(entries)} videos -> {out}")
    for e in entries[:10]:
        print(f"  - {e['title'][:70]}")
    if len(entries) > 10:
        print(f"  ... and {len(entries) - 10} more")

    if a.batch:
        from .batch import run as batch_run

        return batch_run([str(out)])
    print(f"\nnext: gleaner batch {out}")
    return 0
