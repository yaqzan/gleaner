"""Videos on their way out of YouTube's own Watch Later list, and the tags cleared from this one.

YouTube has no way in for programs, so removing happens on the signed-in list page
(extension/sync.js; by hand: scripts/wl-remove.js). Finishing a video with a grade is the owner's yes: it is
`confirmed`. Finished without a grade, or "Not for me", it is `staged` until they say remove or leave it there (`kept`).
Taking the mark back takes the video off the way out again, whatever was said before.

wl/leaving.json  {video id: {state: confirmed | kept | removed, at}}
wl/cleared.json  {tag: {answer: all | best | none, at}}; wl/tags.json {id: [tags]}, a video is asked about under its first
wl/review.json   {video id: {answer: keep | null, at}}  videos the owner wants to go through one by one
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

STATES = {"confirmed", "kept", "removed"}
ANSWERS = {"all", "best", "none"}
_lock = threading.Lock()


def load(root: Path, name: str = "leaving.json") -> dict:
    path = root / name
    for attempt in range(20):   # Windows can't read a file while it is being replaced
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


def _set(root: Path, name: str, keys: Iterable[str], entry: dict | None) -> None:
    with _lock:
        data = load(root, name)
        for k in keys:
            if entry is None:
                data.pop(k, None)
            else:
                data[k] = {**entry, "at": datetime.now().isoformat(timespec="seconds")}
        tmp = root / (name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, root / name)


def decide(root: Path, ids: Iterable[str], state: str | None) -> None:
    """None takes the answer back: finished and graded videos are confirmed again, the rest go back to staging."""
    _set(root, "leaving.json", ids, {"state": state} if state else None)


def unmarked(root: Path, ids: Iterable[str]) -> None:
    """No longer watched or put aside: an old yes must not count if it is marked again later."""
    old = load(root)
    ids = [v for v in ids if v in old and old[v]["state"] != "removed"]
    if ids:
        decide(root, ids, None)


def answer(root: Path, tag: str, said: str | None) -> None:
    _set(root, "cleared.json", [tag], {"answer": said} if said else None)


def reviewed(root: Path, video_id: str, said: str | None) -> bool:
    if video_id not in load(root, "review.json"):
        return False
    _set(root, "review.json", [video_id], {"answer": said})
    return True


def to_review(root: Path) -> set[str]:
    return {v for v, e in load(root, "review.json").items() if not e.get("answer")}


def _graded(r: dict) -> bool:
    """Finished with a grade. A guess made before reading it (stage "pre") is not one."""
    return bool(r.get("watched") and r.get("rating") and r.get("stage") == "post")


def states(root: Path, ratings: dict, not_there: Iterable[str]) -> dict[str, str]:
    """Where each video stands. `not_there`: never on YouTube's list (phone saves), or already gone from it."""
    decided, away = load(root), set(not_there)
    out = {v: "removed" for v, e in decided.items() if e["state"] == "removed"}
    for v, r in ratings.items():
        if (r.get("watched") or r.get("dropped")) and v not in away and v not in out:
            out[v] = decided[v]["state"] if v in decided else "confirmed" if _graded(r) else "staged"
    return out


def tags(root: Path) -> dict[str, list[str]]:
    """{video id: its tags, the most central first} (scripts/gist_write.py, or by hand)."""
    return {v: [t for t in ts if isinstance(t, str)] for v, ts in load(root, "tags.json").items() if isinstance(ts, list)}
