"""Backfill title/channel for failed sweep rows via oEmbed, and fix two
classification gaps (members-only / unplayable -> unavailable).

Run ONLY after the wlrun sweep has finished - this rewrites wl/index.csv
in place (atomically) and must not race the appender.
"""
from __future__ import annotations

import csv
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gleaner.metadata import fetch_oembed  # noqa: E402


def main(index: str = "wl/index.csv") -> int:
    path = Path(index)
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        rows = list(reader)

    filled = reclassed = 0
    for r in rows:
        note = (r.get("note") or "").lower()
        if r.get("status") in ("no_captions", "error") and (
            "members" in note or "unplayable" in note or "join this channel" in note
        ):
            r["status"] = "unavailable"
            reclassed += 1
        if r.get("status") != "ok" and not (r.get("title") or "").strip():
            meta = fetch_oembed(r["video_id"])
            if meta.get("title"):
                r["title"] = meta.get("title", "")
                r["channel"] = meta.get("channel", "")
                filled += 1
            time.sleep(0.3)

    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)
    print(f"{len(rows)} rows; titles filled: {filled}; reclassified: {reclassed}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
