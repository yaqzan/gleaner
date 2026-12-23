"""What the feed has shown, for the daily "For you" order.

Each day a video is on screen and isn't opened adds one to its count, and the page sinks it by that
much; opening it clears the count, and an old count fades by half every 30 days, so nothing good is
buried for good. The order must hold still through a day (Back has to find the same list), so what
happens today only counts from tomorrow, or from the next Shuffle.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

HALF_LIFE = 30  # days
_lock = threading.Lock()


def today() -> str:
    """The day turns at 5 in the morning, not in the middle of a late evening."""
    return (datetime.now() - timedelta(hours=5)).date().isoformat()


def _load(root: Path) -> dict:
    try:
        d = json.loads((root / "shown.json").read_text(encoding="utf-8"))
        return {"day": str(d["day"]), "shuffles": int(d["shuffles"]), "videos": dict(d["videos"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"day": "", "shuffles": 0, "videos": {}}


def _count(e: dict, day: str) -> float:
    """What a video carried into today."""
    if e["last"] == day:
        return e["was"]
    return e["days"] * 0.5 ** ((date.fromisoformat(day) - date.fromisoformat(e["last"])).days / HALF_LIFE)


def state(root: Path, day: str | None = None) -> dict:
    """{draw, sunk}: the seed of today's order and the days each video has been passed over."""
    day = day or today()
    with _lock:  # Windows can't read a file while it is being replaced
        d = _load(root)
    sunk = {v: round(n, 2) for v, e in d["videos"].items() if (n := _count(e, day)) >= 0.05}
    return {"draw": f"{day}.{d['shuffles'] if d['day'] == day else 0}", "sunk": sunk}


def note(root: Path, passed: list[str] = (), opened: str | None = None, shuffle: bool = False,
         day: str | None = None) -> dict:
    day = day or today()
    with _lock:
        d = _load(root)
        videos = d["videos"]
        if d["day"] != day:
            d["day"], d["shuffles"] = day, 0
        for v in passed:
            if v not in videos or videos[v]["last"] != day:  # once a day
                was = _count(videos[v], day) if v in videos else 0
                videos[v] = {"days": round(was + 1, 3), "last": day, "was": was}  # unrounded: today's order may not budge
        if opened:
            was = _count(videos[opened], day) if opened in videos else 0
            videos[opened] = {"days": 0, "last": day, "was": was}
        if shuffle:
            d["shuffles"] += 1
            for e in videos.values():
                if e["last"] == day:
                    e["was"] = e["days"]
        tmp = root / "shown.json.tmp"
        tmp.write_text(json.dumps(d, sort_keys=True), encoding="utf-8")
        os.replace(tmp, root / "shown.json")
    return state(root, day)
