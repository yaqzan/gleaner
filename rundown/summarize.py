"""Summaries on demand: a pasted or shared link goes through scripts/gist_write.py right away.

One background thread runs the script for whatever is waiting, so a paste, the phone and
the 5:30 task all make summaries the same way. The task picks up what a restart drops.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from .config import ROOT

SCRIPT = ROOT / "scripts" / "gist_write.py"
MIN_WORDS, MAX_TRIES = 150, 3   # gist_write's own limits (todo), said out loud here

_lock = threading.Lock()
_one_fetch = threading.Lock()   # pasted links ask YouTube one after the other
_fetching: set[str] = set()
_waiting: list[str] = []
_running: set[str] = set()
_failed: dict[str, str] = {}
_thread: threading.Thread | None = None


def has_summary(root: Path, video_id: str) -> bool:
    return any((root / "summaries").glob(f"*-{video_id}.md"))


def why_not(root: Path, row: dict) -> str:
    """Why the script would pass this index row over, or "" if it will write it."""
    if row.get("status") != "ok" or not row.get("transcript_file"):
        return "There is no transcript for this one."
    if int(row.get("words") or 0) < MIN_WORDS:
        return "Too little talk in this one to summarize."
    tries = root / "gist-tries.json"
    if tries.exists() and json.loads(tries.read_text(encoding="utf-8")).get(row.get("video_id"), 0) >= MAX_TRIES:
        return "Claude failed on this one three times, so it is left alone (wl/gist-tries.json)."
    return ""


def queue(root: Path, video_id: str) -> None:
    global _thread
    with _lock:
        if video_id in _running or video_id in _waiting or has_summary(root, video_id):
            return
        _failed.pop(video_id, None)
        _waiting.append(video_id)
        if _thread is None:
            _thread = threading.Thread(target=_work, args=(root,), daemon=True, name="summarize")
            _thread.start()


def ask(root: Path, video_id: str, fetch) -> None:
    """Get the transcript in the background, then the summary. fetch() returns why there can't be one, or ""."""
    with _lock:
        if video_id in _fetching:
            return
        _failed.pop(video_id, None)
        _fetching.add(video_id)
    threading.Thread(target=_fetch, args=(root, video_id, fetch), daemon=True, name="fetch").start()


def _fetch(root: Path, video_id: str, fetch) -> None:
    try:
        with _one_fetch:
            why = fetch()
        if not why:
            queue(root, video_id)   # before it leaves _fetching: the page must never see it as nowhere
    except Exception as e:  # noqa: BLE001 - whoever pasted it must hear that it didn't work
        print(f"fetch {video_id}: {type(e).__name__}: {e}", file=sys.stderr)
        why = f"Rundown couldn't fetch it ({type(e).__name__}). Try again."
    with _lock:
        _fetching.discard(video_id)
        if why:
            _failed[video_id] = why


def state(root: Path, video_id: str) -> tuple[str, str]:
    """("done" | "writing" | "fetching" | "failed" | "none", what went wrong)."""
    with _lock:
        if video_id in _running or video_id in _waiting:   # first: the file is there before the script is done
            return "writing", ""
        if video_id in _fetching:
            return "fetching", ""
        if has_summary(root, video_id):
            return "done", ""
        return ("failed", _failed[video_id]) if video_id in _failed else ("none", "")


def _run(root: Path, ids: list[str]) -> str:
    """The script over these videos; what it printed (also added to wl/gist-write.log)."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--apply", "--", *ids], cwd=root.parent,   # it works in ./wl
        env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True,
        encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    said = done.stdout + done.stderr
    with (root / "gist-write.log").open("a", encoding="utf-8") as log:
        log.write(f"--- {datetime.now():%Y-%m-%d %H:%M} asked for {' '.join(ids)}\n{said}")
    return said


def _why(said: str, video_id: str) -> str:
    failed = re.search(rf"^FAILED {re.escape(video_id)}: (\w+)", said, re.M)
    if failed and failed[1] == "ClaudeDown":
        return "Claude didn't answer (signed out, or over its limit). Try again later."
    return "The summary didn't come out. wl/gist-write.log says why."


def _work(root: Path) -> None:
    global _thread
    while True:
        with _lock:
            if not _waiting:
                _thread = None
                return
            ids = list(_waiting)
            _waiting.clear()
            _running.update(ids)
        try:
            said = _run(root, ids)
        except Exception as e:  # noqa: BLE001 - the thread must come back for the next one
            said = f"{type(e).__name__}: {e}"
            print(f"summarize: {said}", file=sys.stderr)
        with _lock:
            for video_id in ids:
                _running.discard(video_id)
                if not has_summary(root, video_id):
                    _failed[video_id] = _why(said, video_id)
