"""What the feed has shown, for the daily "For you" order.

Each day a video is on screen and isn't opened adds one to its count, and the page sinks it by that
much; opening it clears the count, and an old count fades by half every 30 days, so nothing good is
buried for good. The order must hold still through a day (Back has to find the same list), so what
happens today only counts from tomorrow, or from the next Shuffle.

wl/events.jsonl keeps what was shown, opened, finished, graded and put aside, one line each. `lean`
turns it into a few points for or against a channel and a topic, compared with how often anything gets
opened. It starts at nothing and needs a good number of showings to say much.
"""
from __future__ import annotations

import json
import math
import os
import threading
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HALF_LIFE = 30  # days
# What each thing says about wanting more like it. Being shown is what the rest is measured against. A C has
# to outweigh having opened and finished it.
WORTH = {"shown": 0, "opened": 1, "finished": 1, "dropped": -1, "S": 1.5, "A": 1, "B": 0, "C": -2.5, "D": -3}
DOUBT = 15      # showings' worth of "like everything else" that every channel and topic starts with
MOST = 6        # points a channel or a topic can give or take; a grade is 12 to 16 wide
_lock = threading.Lock()
_events = threading.Lock()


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


def log(root: Path, video_id: str, what: str | None, day: str | None = None, instead_of: set[str] = frozenset()) -> None:
    """Add a line. `instead_of` strikes out earlier ones of those kinds: a mark or grade that was changed or undone."""
    path = root / "events.jsonl"
    with _events:
        if instead_of and path.exists():
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            left = [x for x in lines if not (video_id in x and any(f'"what": "{w}"' in x for w in instead_of))]
            if len(left) < len(lines):
                tmp = root / "events.jsonl.tmp"
                tmp.write_text("".join(left), encoding="utf-8")
                os.replace(tmp, path)
        if what:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"day": day or today(), "id": video_id, "what": what}) + "\n")


def lean(root: Path, groups: dict[str, list[str]], day: str | None = None) -> dict[str, float]:
    """Points per group ("channel ..." or "topic ...") from everything before today. groups: {video id: its groups}."""
    day = day or today()
    try:
        with _events:
            lines = (root / "events.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    days: dict[tuple, set] = defaultdict(set)   # (video, day) -> what happened; twice in a day is once
    for line in lines:
        try:
            e = json.loads(line)
            if e["day"] < day and e["what"] in WORTH:
                days[e["id"], e["day"]].add(e["what"])
        except (ValueError, KeyError, TypeError):
            continue
    seen: dict[str, int] = defaultdict(int)
    liked: dict[str, float] = defaultdict(float)
    for (video, _), what in days.items():
        for g in ["", *groups.get(video, [])]:
            seen[g] += 1
            liked[g] += sum(WORTH[w] for w in what)
    if not seen[""]:
        return {}
    usual = max(liked[""] / seen[""], 0.02)
    out = {}
    for g, n in seen.items():
        rate = max((liked[g] + DOUBT * usual) / (n + DOUBT), usual / 8)
        points = max(-MOST, min(MOST, 2 * math.log2(rate / usual))) * n / (n + DOUBT)  # one event is no pattern
        if g and abs(points) >= 0.1:
            out[g] = round(points, 1)
    return out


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
                log(root, v, "shown", day)
                was = _count(videos[v], day) if v in videos else 0
                videos[v] = {"days": round(was + 1, 3), "last": day, "was": was}  # unrounded: today's order may not budge
        if opened:
            log(root, opened, "opened", day)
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
