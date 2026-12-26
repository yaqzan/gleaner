"""New adds on YouTube's Watch Later, read by the browser extension (extension/sync.js).

The extension reads the list newest first, a page at a time, and sends every id read
so far until this says it has reached what the library already holds. Only then are
the new ones above that point added, oldest first: a run cut short leaves no gap, because what is
still missing is newer than what got in. wl/sync.json keeps when the next read is
due and why the last one failed.
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import saved

EVERY = timedelta(minutes=30)
QUIET = timedelta(hours=6)     # after YouTube says no, or the list read isn't this library's
QUIETEST = timedelta(hours=48)
RUN = 10                       # this many held in a row: the rest of the list is already in

STALE_DAYS = 3

_lock = threading.Lock()


def state(root: Path) -> dict:
    try:
        return json.loads((root / "sync.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _write(root: Path, data: dict) -> None:
    tmp = root / "sync.json.tmp"
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    saved._replace(tmp, root / "sync.json")


def report(root: Path) -> dict:
    """state(), with a problem also when reads have stopped arriving: a switched-off extension
    can't say so itself."""
    data = state(root)
    if not data.get("problem") and data.get("ok_at"):
        days = (datetime.now() - datetime.fromisoformat(data["ok_at"])).days
        if days >= STALE_DAYS:
            data["problem"] = f"nothing read for {days} days"
    return data


def due(root: Path) -> bool:
    """True to one asker per EVERY, so that several open tabs read the list once."""
    with _lock:
        data, now = state(root), datetime.now().replace(microsecond=0)
        if data.get("next", "") > now.isoformat():
            return False
        _write(root, {**data, "next": (now + EVERY).isoformat()})
        return True


def quiet(root: Path) -> bool:
    """YouTube said no, or the list read wasn't this library's, and the wait isn't over."""
    data = state(root)
    return bool(data.get("quiet_times")) and data.get("next", "") > datetime.now().isoformat()


def fail(root: Path, problem: str, quiet: bool = False) -> None:
    """A read that didn't work. quiet: stay away for hours, twice as long each time in a row."""
    with _lock:
        data, now = state(root), datetime.now().replace(microsecond=0)
        times = data.get("quiet_times", 0) + 1 if quiet else 0
        wait = min(QUIET * 2 ** min(times - 1, 3), QUIETEST) if quiet else EVERY
        _write(root, {**data, "problem": problem[:200], "quiet_times": times, "next": (now + wait).isoformat()})


def _reached(ids: list[str], ours: set[str]) -> int | None:
    """Where the list read turns into what the library already holds: RUN held in a row.
    One alone is not enough: an old video saved again moves to the top, above the new ones."""
    in_a_row = 0
    for i, v in enumerate(ids):
        in_a_row = in_a_row + 1 if v in ours else 0
        if in_a_row == RUN:
            return i + 1 - RUN
    return None


def take(root: Path, ids: list[str], end: bool) -> dict:
    """ids: the list from the top, as far as it has been read. end: there is no more of it."""
    ids = list(dict.fromkeys(ids))
    with saved._lock:
        rows = saved._ids(root / "index.csv")
        data = saved.load(root)
        ours = set(rows) - saved.off_list(data)   # held, and known to be from this list
        reached = _reached(ids, ours)
        if reached is None and not end:
            return {"ok": True, "more": True}
        # No run even in the whole list (a short one): all of it was read, so where they sit doesn't matter
        if reached is None and sum(v in ours for v in ids) * 2 < len(ids):
            # another account's list, or a library that never had its first grab (INSTALL.md, step 4)
            problem = "most of the videos on the list read are not in your library"
            fail(root, problem, quiet=True)
            return {"ok": False, "message": problem}
        shared = [v for v in ids if v in data["videos"] and not data["videos"][v].get("listed")]
        new = [v for v in ids[:reached] if v not in rows]   # below that run is old list, not a new add
    with _lock:
        kept = {k: v for k, v in state(root).items() if k not in ("problem", "quiet_times")}
        _write(root, {**kept, "ok_at": datetime.now().isoformat(timespec="seconds"), "added": len(new)})
    if new or shared:   # a title each takes a while, and the extension can't wait long for its answer
        threading.Thread(target=_add, args=(root, new, shared), daemon=True, name="wlsync").start()
    return {"ok": True, "more": False, "added": len(new)}


def _add(root: Path, new: list[str], shared: list[str]) -> None:
    for video_id in reversed(new):   # each goes on top: the newest ends up first
        try:
            saved.add(root, video_id, listed=True)
        except Exception as e:  # noqa: BLE001 - stop here: going on would leave a gap under the newer ones
            print(f"wlsync {video_id}: {type(e).__name__}: {e}", file=sys.stderr)
            fail(root, f"couldn't write {video_id} to the library")
            return
    # Came by the share button and are on YouTube's list too. Marked last: marked first, a run of
    # them would count as already held and hide the new ones below after a restart.
    if shared:
        with saved._lock:
            data = saved.load(root)
            for video_id in shared:
                data["videos"][video_id]["listed"] = datetime.now().isoformat(timespec="seconds")
            saved._write(root, data)
