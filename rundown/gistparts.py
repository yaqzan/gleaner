"""The parts of a video a gist says are worth watching (RATINGS key `watch_parts`).

Used by the board, which shows only what passes, and by `gist_queue.py done`, which
says what did not.
"""
from __future__ import annotations

import re

_TS = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$")
MAX_PARTS = 5


def seconds(ts) -> int | None:
    m = _TS.match(ts.strip()) if isinstance(ts, str) else None
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def clean_parts(raw, duration_s) -> tuple[list[dict], list[str]]:
    """(parts in order as {start, end, why} in seconds, reasons for the ones left out)."""
    good: list[dict] = []
    bad: list[str] = []
    found = []
    for p in raw if isinstance(raw, list) else []:
        start, end = (seconds(p.get("start")), seconds(p.get("end"))) if isinstance(p, dict) else (None, None)
        if start is None or end is None or end <= start:
            bad.append(f"no usable times: {p}")
        elif not duration_s or end > duration_s + 5:
            bad.append(f"{p['start']}-{p['end']} runs past the end of the video")
        else:
            found.append({"start": start, "end": end, "why": str(p.get("why") or "").strip()[:120]})
    for p in sorted(found, key=lambda p: p["start"]):
        if good and p["start"] < good[-1]["end"]:
            bad.append(f"{p['start']}s overlaps the part before it")
        elif len(good) == MAX_PARTS:
            bad.append(f"more than {MAX_PARTS} parts")
        else:
            good.append(p)
    if good and sum(p["end"] - p["start"] for p in good) > duration_s / 2:
        return [], bad + ["the parts are over half the video: that is watch_need essential"]
    return good, bad
