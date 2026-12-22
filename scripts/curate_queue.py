"""Curate the initial gist queue: diverse, high-value, cheap-to-tune videos.

Rules: transcript exists; no gist yet; not marked "Not for me"; runtime <= 30 min (long videos wait
until the engine is tuned); effective mode gist/either only (visual-required
watch content is skipped - the board's force-queue button overrides); user
ratings >= B lead; provisionals fill by score; diversity caps (max 2/channel,
era spread).
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path("wl")
CAP = 50
MAX_PER_CHANNEL = 2
MAX_RUNTIME_S = 1800
ORD = {"S": 4, "A": 3, "B": 2, "C": 1, "D": 0}


def main() -> int:
    gisted = {p.stem.split("-", 1)[1] for p in (ROOT / "summaries").glob("*-*.md")} \
        if (ROOT / "summaries").exists() else set()
    idx = {r["video_id"]: r for r in csv.DictReader(
        (ROOT / "index_enriched.csv").open(newline="", encoding="utf-8-sig"))}
    tiers = {r["video_id"]: r for r in csv.DictReader(
        (ROOT / "tiers.csv").open(newline="", encoding="utf-8-sig"))}
    ratings = json.loads((ROOT / "ratings.json").read_text(encoding="utf-8"))

    cands = []
    for vid, t in tiers.items():
        r = idx.get(vid)
        if not r or r["status"] != "ok" or not r.get("transcript_file"):
            continue
        if vid in gisted or ratings.get(vid, {}).get("dropped"):
            continue
        dur = float(r["duration_s"]) if r.get("duration_s") else 0
        if not dur or dur > MAX_RUNTIME_S:
            continue
        u = ratings.get(vid, {})
        mode = u.get("mode") or t["mode"]
        if mode not in ("gist", "either"):
            continue
        grade = u.get("rating") or t["grade"]
        if grade in ("C", "D") and not u.get("rating"):
            continue  # low provisionals wait
        rank = int(r["wl_rank"])
        cands.append({
            "video_id": vid, "rank": rank, "title": (r.get("title") or "")[:80],
            "channel": r.get("channel") or "", "grade": grade,
            "score": float(t["score"] or 0), "user_rated": bool(u.get("rating")),
            "era": 0 if rank <= 732 else (1 if rank <= 1464 else 2),
        })

    # Phase 1: up to 35 user-rated >= B (their gate leads). Phase 2: 15
    # provisional slots with era quotas (5/5/5) so old-era Haiku guesses get
    # calibrated too; any shortfall tops up by score.
    picked, per_ch = [], {}

    def take(pool, limit):
        n = 0
        for c in pool:
            if n >= limit or len(picked) >= CAP:
                return n
            if c in picked or per_ch.get(c["channel"], 0) >= MAX_PER_CHANNEL:
                continue
            picked.append(c)
            per_ch[c["channel"]] = per_ch.get(c["channel"], 0) + 1
            n += 1
        return n

    by_value = sorted(cands, key=lambda c: (-ORD.get(c["grade"], 0), -c["score"]))
    take([c for c in by_value if c["user_rated"]], 35)
    for era in (2, 1, 0):
        take([c for c in by_value if not c["user_rated"] and c["era"] == era], 5)
    take(by_value, CAP - len(picked))

    # gist_queue.py passes over "Not for me" videos; keep their place in case one comes back.
    qp = ROOT / "gist-queue.json"
    old = json.loads(qp.read_text(encoding="utf-8"))["queue"] if qp.exists() else []
    held = [e for e in old if e.get("status") == "pending" and ratings.get(e["video_id"], {}).get("dropped")]
    data = {"queue": [{"video_id": c["video_id"], "title": c["title"],
                       "added_by": "curated", "status": "pending"} for c in picked] + held,
            "done": [], "skipped": [],
            "curated_at": datetime.now().isoformat(timespec="seconds")}
    qp.write_text(json.dumps(data, indent=1), encoding="utf-8")

    from collections import Counter
    print(f"queued: {len(picked)} (user-rated: {sum(1 for c in picked if c['user_rated'])})")
    print("grades:", dict(sorted(Counter(c['grade'] for c in picked).items())))
    print("eras:", dict(sorted(Counter(c['era'] for c in picked).items())))
    print(f"channels: {len(per_ch)} distinct")
    return 0


if __name__ == "__main__":
    sys.exit(main())
