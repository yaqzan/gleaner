"""Manage the gist queue (wl/gist-queue.json).

    python scripts/gist_queue.py next        -> JSON of first pending, or NONE
                                              (passes over "Not for me" videos)
    python scripts/gist_queue.py done <id>   -> mark done; says which watch_parts the board won't show
    python scripts/gist_queue.py skip <id> "<reason>"
    python scripts/gist_queue.py add <id>    -> user-forced, inserts at FRONT
    python scripts/gist_queue.py stats
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rundown.gistparts import clean_parts  # noqa: E402

Q = Path("wl/gist-queue.json")


def check_parts(vid: str) -> None:
    """Print what the board will do with this gist's watch_parts."""
    for f in Path("wl/summaries").glob(f"*-{vid}.md"):
        fences = re.findall(r"```json\s*(.*?)```", f.read_text(encoding="utf-8"), re.S)
        try:
            raw = dict(json.loads(fences[-1]))
        except (IndexError, TypeError, ValueError):
            print("parts to watch: 0\n  NOT SHOWN: the RATINGS json can't be read")
            return
        rows = csv.DictReader(Path("wl/index_enriched.csv").open(newline="", encoding="utf-8-sig"))
        length = next((r["duration_s"] for r in rows if r["video_id"] == vid), "")
        good, bad = clean_parts(raw.get("watch_parts"), float(length or 0))
        print(f"parts to watch: {len(good)}")
        for why in bad:
            print(f"  NOT SHOWN: {why}")


def load() -> dict:
    if Q.exists():
        return json.loads(Q.read_text(encoding="utf-8"))
    return {"queue": [], "done": [], "skipped": []}


def save(data: dict) -> None:
    tmp = Q.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, Q)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "stats"
    data = load()

    if cmd == "next":
        rp = Path("wl/ratings.json")
        ratings = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
        pending = [e for e in data["queue"] if e.get("status") == "pending"
                   and not ratings.get(e["video_id"], {}).get("dropped")]
        print(json.dumps(pending[0]) if pending else "NONE")
        return 0

    if cmd in ("done", "skip"):
        vid = argv[1]
        for e in data["queue"]:
            if e["video_id"] == vid:
                e["status"] = "done" if cmd == "done" else "skipped"
                e["finished_at"] = datetime.now().isoformat(timespec="seconds")
                if cmd == "skip" and len(argv) > 2:
                    e["skip_reason"] = argv[2][:120]
        data["done" if cmd == "done" else "skipped"].append(vid)
        save(data)
        print(f"{cmd}: {vid}")
        if cmd == "done":
            check_parts(vid)
        return 0

    if cmd == "add":
        vid = argv[1]
        if any(e["video_id"] == vid for e in data["queue"]):
            print("already queued")
            return 0
        title = ""
        idxp = Path("wl/index_enriched.csv")
        if idxp.exists():
            for r in csv.DictReader(idxp.open(newline="", encoding="utf-8-sig")):
                if r["video_id"] == vid:
                    title = r.get("title") or ""
                    break
        data["queue"].insert(0, {"video_id": vid, "title": title,
                                 "added_by": "user", "status": "pending",
                                 "added_at": datetime.now().isoformat(timespec="seconds")})
        save(data)
        print(f"queued (front): {vid}")
        return 0

    pend = sum(1 for e in data["queue"] if e.get("status") == "pending")
    print(f"pending: {pend}  done: {len(data['done'])}  skipped: {len(data['skipped'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
