"""Label videos that left Watch Later since the last grab.

    python scripts/mark_left.py            # dry run: say what each one is
    python scripts/mark_left.py --apply

Run after wl.txt is replaced with a fresh list. A video that is no longer on
the list is one of two things:
  removed  still on YouTube, so you took it off: counts as watched
  gone     private or deleted, so YouTube took it off: not watched
Labels go in wl/left.json; `removed` also sets watched:true in ratings.json,
unless that video already has a watched value (yours wins) or is marked
"Not for me" (taking it off the list is not watching it). Videos already
labelled are left alone. One that is back on the list loses its label, and the
watched mark too if this script was what set it. Videos saved with the phone's
share button or a pasted link (wl/saved.json, without `listed`) were never on YouTube's list, so they are
skipped, and so are the ones scripts/leaving.py took off it.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path("wl")
# More than this leaving at once looks like a half-loaded list, not viewing.
MAX_LEFT = 100


def probe(video_id: str) -> str:
    """'removed' (still up), 'gone', or 'unknown' (throttled/ambiguous: retry later)."""
    import requests

    try:
        o = requests.get("https://www.youtube.com/oembed", timeout=10, params={
            "url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
        # 401 = embedding switched off, the video itself is fine.
        if o.status_code in (200, 401):
            return "removed"
        thumb = requests.get(f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg", timeout=10)
    except requests.RequestException:
        return "unknown"
    if o.status_code in (400, 403, 404) and thumb.status_code == 404:
        return "gone"
    return "unknown"


def grabbed(rows: dict[str, dict], saved: dict, leaving: dict = {}) -> list[str]:  # noqa: B006 - only read
    """Ids that should be on YouTube's list, newest first."""
    return sorted((v for v in rows if v not in saved and leaving.get(v, {}).get("state") != "removed"), key=lambda v: int(rows[v]["wl_rank"] or 0))


def not_expected(saved: dict, copied: datetime) -> dict:
    """The saved.json videos whose absence from a list copied at `copied` says nothing: never on
    YouTube's list, or first read off it (`listed`: when) only after the list was copied."""
    return {v: e for v, e in saved.items() if not e.get("listed") or datetime.fromisoformat(e["listed"]) > copied}


def plan(known: list[str], listed: set[str], left: dict, max_left: int = MAX_LEFT,
         tail_ok: bool = False) -> list[str]:
    """Ids to classify, from `known` in list order (newest first). Refuses a list
    that looks truncated: a page that stopped loading always loses the oldest end."""
    expected = [v for v in known if v not in left]
    out = [v for v in expected if v not in listed]
    if out and out[-1] == expected[-1] and not tail_ok:
        raise ValueError(f"the oldest video ({out[-1]}) is missing, so the list may have stopped "
                         f"loading early. Nothing changed. If the page really ends there, --tail-ok")
    if not listed or len(out) > max_left:
        raise ValueError(f"{len(out)} videos missing from a {len(listed)}-video list: "
                         f"looks half-loaded, nothing changed (--max to override)")
    return out


def apply_labels(states: dict[str, str], left: dict, ratings: dict, today: str) -> None:
    for vid, state in states.items():
        if state not in ("removed", "gone"):
            continue
        left[vid] = {"state": state, "noticed": today}
        entry = ratings.get(vid, {})
        if state == "removed" and "watched" not in entry and not entry.get("dropped"):
            ratings.setdefault(vid, {})["watched"] = True
            left[vid]["set_watched"] = True


def undo_labels(back: list[str], left: dict, ratings: dict) -> None:
    """Back on the list: take back only what apply_labels itself set."""
    for vid in back:
        entry = ratings.get(vid, {})
        if left.pop(vid).get("set_watched") and entry.get("watched") is True:
            del entry["watched"]
            if not entry:
                del ratings[vid]


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", default="wl.txt", help="the current Watch Later list")
    p.add_argument("--max", type=int, default=MAX_LEFT, help="refuse if more than this many left")
    p.add_argument("--tail-ok", action="store_true", help="the oldest video really is off the list")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()

    with (ROOT / "index.csv").open(newline="", encoding="utf-8-sig") as f:
        rows = {r["video_id"]: r for r in csv.DictReader(f)}
    saved = not_expected(_read(ROOT / "saved.json").get("videos", {}),
                         datetime.fromtimestamp(Path(a.list).stat().st_mtime))
    known = grabbed(rows, saved, _read(ROOT / "leaving.json"))
    titles = {v: r.get("title") or "" for v, r in rows.items()}
    listed = set(re.findall(r"(?:youtu\.be/|[?&]v=)([\w-]{11})", Path(a.list).read_text(encoding="utf-8-sig")))
    left = _read(ROOT / "left.json")
    try:
        ids = plan(known, listed, left, a.max, a.tail_ok)
    except ValueError as e:
        print(f"REFUSED: {e}")
        return 2

    with ThreadPoolExecutor(3) as ex:
        states = dict(zip(ids, ex.map(probe, ids)))
    back = [v for v in left if v in listed]
    for vid, state in states.items():
        print(f"  {state:8} {vid}  {titles[vid][:70]}")
    for vid in back:
        print(f"  back     {vid}  {titles.get(vid, '')[:70]}")
    print(f"{len(ids)} left the list, {len(back)} came back")

    if not a.apply:
        print("DRY RUN - nothing written (--apply to write)")
        return 0
    if not states and not back:
        return 0
    ratings_path = ROOT / "ratings.json"
    if ratings_path.exists():
        shutil.copy2(ratings_path, ROOT / f"ratings-before-left-{datetime.now():%Y%m%d-%H%M%S}.json")
    ratings = _read(ratings_path)  # read last: the live board writes this file too
    apply_labels(states, left, ratings, f"{datetime.now():%Y-%m-%d}")
    undo_labels(back, left, ratings)
    _write(ratings_path, ratings)
    _write(ROOT / "left.json", left)
    print("written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
