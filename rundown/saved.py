"""Videos added one at a time (share button, pasted link, or wlsync.py), not from a Watch Later grab.

`add` puts the video on top of the list straight away; one background thread then
fetches its transcript. wl/saved.json remembers which videos came in this way:
those without `listed` were never on YouTube's list, so scripts/mark_left.py must
not take their absence from it for "watched".
Its fields: saved_at; listed (when it was first read off YouTube's list); tries + next_try while the transcript is still owed; and the
file-wide quiet_until, set when YouTube blocks us; blocked, when the next try is the browser's turn.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .extractors import ExtractionError, extract
from .metadata import fetch_oembed
from .videoid import canonical_url
from .wlrun import FIELDS, _classify, store_ok

QUIET = timedelta(hours=6)                    # after a block: nobody asks YouTube anything
RETRY_MINUTES = (10, 60, 6 * 60, 24 * 60)     # captions often come hours after an upload
_FINAL = {"ok", "unavailable", "age_restricted"}

_lock = threading.RLock()   # saved.json and both index files
_wake = threading.Event()
_thread: threading.Thread | None = None
then = None   # then(root, video_id) once a transcript is in; the server hangs the summary on it


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _replace(tmp: Path, path: Path) -> None:
    """os.replace, which Windows refuses while a page load has the file open."""
    for attempt in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def load(root: Path) -> dict:
    path = root / "saved.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"videos": {}}


def _write(root: Path, data: dict) -> None:
    tmp = root / "saved.json.tmp"
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    _replace(tmp, root / "saved.json")


def _edit_rows(path: Path, change) -> None:
    """Rewrite one index file through change(rows) -> rows, in one step."""
    fields, rows = list(FIELDS), []
    if path.exists():
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            fields = list(reader.fieldnames or FIELDS)
    rows = change(rows)
    tmp = path.with_name(path.name + ".saving")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)
    _replace(tmp, path)


def _put_on_top(root: Path, video_id: str, meta: dict) -> None:
    """Rank 1, everything else one down. Does nothing where the video already has a row."""
    row = {"wl_rank": 1, "video_id": video_id, "url": canonical_url(video_id),
           "title": meta.get("title", ""), "channel": meta.get("channel", ""), "status": "pending"}

    def on_top(rows: list[dict]) -> list[dict]:
        if any(r["video_id"] == video_id for r in rows):
            return rows
        for r in rows:
            r["wl_rank"] = int(r["wl_rank"] or 0) + 1
        return rows + [row]

    _edit_rows(root / "index.csv", on_top)
    if (root / "index_enriched.csv").exists():
        row = {**row, "inferred_added": f"{_now():%Y-%m}"}
        _edit_rows(root / "index_enriched.csv", on_top)


def off_list(data: dict) -> set[str]:
    """Of saved.json's videos, those never seen on YouTube's list (share button, pasted link)."""
    return {v for v, e in data["videos"].items() if not e.get("listed")}


def add(root: Path, video_id: str, listed: bool = False) -> str:
    """Put a new video on top of the list. Returns its title ("" if YouTube didn't say).
    listed: it was read off YouTube's Watch Later (wlsync.py); the entry keeps when."""
    meta = fetch_oembed(video_id)
    now = _now().isoformat()
    with _lock:
        data = load(root)
        entry = data["videos"].setdefault(video_id, {"saved_at": now, "tries": 0, "next_try": now})
        if listed:
            entry.setdefault("listed", now)
        _write(root, data)   # first: if the rest fails, _fetch_one still puts it on the list
        _put_on_top(root, video_id, meta)
    start(root)
    return meta.get("title", "")


def _fetch_one(root: Path, video_id: str) -> None:
    try:
        # Blocked last time, and hours have passed: ask the way a visitor would, in a signed-out browser.
        way = "browser" if load(root)["videos"].get(video_id, {}).get("blocked") else "ytdlp,api"
        result, status, new = extract(video_id, strategy=way), "ok", {}
    except ExtractionError as e:
        result, status = None, _classify(e.notes)
        new = {"status": status, "note": (e.notes[-1] if e.notes else "")[:160]}
        if status == "blocked":
            _settle(root, video_id, status, way)   # first: a locked index file must not cost us the quiet hours
        new = {**fetch_oembed(video_id), **new}
    with _lock:
        if not result and _ok(root, video_id):   # a pasted link got it while this try was out
            _settle(root, video_id, "ok")
            return
        _fill(root, video_id, result, new)
        if status != "blocked":
            _settle(root, video_id, status, way)
    if result and then:
        then(root, video_id)


def _ok(root: Path, video_id: str) -> bool:
    path = root / "index.csv"
    if not path.exists():
        return False
    with path.open(newline="", encoding="utf-8-sig") as f:
        return any(r["video_id"] == video_id and r.get("status") == "ok" for r in csv.DictReader(f))


def _ids(path: Path) -> dict[str, int]:
    """video_id -> wl_rank for every row of one index file."""
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {r["video_id"]: int(r["wl_rank"] or 0) for r in csv.DictReader(f)}


def _fill(root: Path, video_id: str, result, new: dict) -> None:
    """Write what a fetch found into the video's rows, adding one if it has none. Caller holds _lock."""
    _put_on_top(root, video_id, {})
    if result:
        new = store_ok(root, _ids(root / "index.csv")[video_id], result)

    def fill(rows: list[dict]) -> list[dict]:
        for r in rows:
            if r["video_id"] == video_id:
                # what a fetch didn't say must not blank what the save already knew
                r.update({k: v for k, v in new.items() if (v != "" or k == "note") and k != "wl_rank"})
        return rows

    for name in ("index.csv", "index_enriched.csv"):
        if (root / name).exists():
            _edit_rows(root / name, fill)


def keep(root: Path, result) -> None:
    """A transcript already fetched (a pasted link): onto the list if new, and into wl/."""
    video_id = result.video_id
    with _lock:
        data = load(root)
        if video_id not in _ids(root / "index.csv"):   # never on YouTube's list, as far as mark_left knows
            data["videos"].setdefault(video_id, {"saved_at": _now().isoformat(), "tries": 0})
            _write(root, data)
            _put_on_top(root, video_id, {"title": result.title, "channel": result.channel})
        _fill(root, video_id, result, {})
        if video_id in data["videos"]:
            _settle(root, video_id, "ok")


def _settle(root: Path, video_id: str, status: str, way: str = "") -> None:
    """Note how a try went, and when the next one is, if any."""
    now = _now()
    with _lock:
        data = load(root)
        entry = data["videos"][video_id]
        entry.pop("next_try", None)
        entry.pop("blocked", None)
        if status == "blocked":   # not this video's fault, so not one of its tries
            data["quiet_until"] = entry["next_try"] = (now + QUIET).isoformat()
            entry["blocked"] = way != "browser"   # the two ways take turns
        elif status not in _FINAL:
            entry["tries"] = tries = entry.get("tries", 0) + 1
            if tries <= len(RETRY_MINUTES):
                entry["next_try"] = (now + timedelta(minutes=RETRY_MINUTES[tries - 1])).isoformat()
        _write(root, data)


def _next(root: Path) -> tuple[str | None, float | None]:
    """(video to fetch now, or None; seconds until there is one, or None if nothing is owed)."""
    with _lock:
        data = load(root)
    owed = {v: e["next_try"] for v, e in data["videos"].items() if e.get("next_try")}
    if not owed:
        return None, None
    video_id = min(owed, key=owed.get)
    due = max(owed[video_id], data.get("quiet_until", ""))
    wait = (datetime.fromisoformat(due) - datetime.now()).total_seconds()
    return (video_id, 0) if wait <= 0 else (None, wait)


def _work(root: Path) -> None:
    while True:
        _wake.clear()
        try:
            video_id, wait = _next(root)
            if video_id:
                wait = 3
                try:
                    _fetch_one(root, video_id)
                except Exception as e:  # noqa: BLE001 - one bad video must not hold up the rest
                    print(f"saved: {video_id}: {type(e).__name__}: {e}", file=sys.stderr)
                    _settle(root, video_id, "error")
        except Exception as e:  # noqa: BLE001 - nor may a locked or damaged file end the thread
            print(f"saved: {type(e).__name__}: {e}", file=sys.stderr)
            wait = 600
        _wake.wait(wait)


def start(root: Path) -> None:
    """Fetch what is owed; safe to call again (it wakes the thread that is there)."""
    global _thread
    with _lock:
        if _thread is None and load(root)["videos"]:
            _thread = threading.Thread(target=_work, args=(root,), daemon=True, name="saved")
            _thread.start()
    _wake.set()
