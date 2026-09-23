"""Validate and merge wl/meta/verdicts-*.json into wl/tiers.csv."""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

VALID_GRADES = {"S", "A", "B", "C", "D"}
VALID_MODES = {"watch", "either", "gist"}


def main() -> int:
    root = Path("wl")
    meta = root / "meta"
    expected = {r["video_id"] for r in csv.DictReader(
        (meta / "selection.csv").open(newline="", encoding="utf-8-sig"))}
    tiers_path = root / "tiers.csv"
    tiered = {r["video_id"] for r in csv.DictReader(
        tiers_path.open(newline="", encoding="utf-8-sig"))}

    rows, bad, dupes = [], [], 0
    seen: set[str] = set()
    for f in sorted(meta.glob("verdicts-*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            bad.append(f"{f.name}: invalid JSON ({e})")
            continue
        for v in data:
            vid = v.get("video_id", "")
            if vid not in expected:
                bad.append(f"{f.name}: unknown id {vid}")
                continue
            if vid in seen or vid in tiered:
                dupes += 1
                continue
            g = v.get("grade")
            m = v.get("mode")
            try:
                s = float(v.get("score"))
                c = float(v.get("confidence", 0.3))
            except (TypeError, ValueError):
                bad.append(f"{f.name}: bad numbers for {vid}")
                continue
            if g not in VALID_GRADES or m not in VALID_MODES or not 0 <= s <= 100:
                bad.append(f"{f.name}: bad values for {vid} ({g}/{m}/{s})")
                continue
            seen.add(vid)
            rows.append({
                "video_id": vid, "grade": g, "mode": m, "score": round(s, 1),
                "reason": (v.get("reason") or "")[:40], "pitch": "",
                "confidence": min(c, 0.5),
            })

    with tiers_path.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["video_id", "grade", "mode", "score",
                                          "reason", "pitch", "confidence"])
        w.writerows(rows)

    missing = expected - seen - tiered
    total = list(csv.DictReader(tiers_path.open(newline="", encoding="utf-8-sig")))
    print(f"merged: {len(rows)}  dupes skipped: {dupes}  "
          f"missing: {len(missing)}  bad: {len(bad)}")
    for b in bad[:8]:
        print("  !", b)
    if missing:
        print("  missing ids (first 8):", list(missing)[:8])
    corpus = {r["video_id"] for r in csv.DictReader(
        (root / "index_enriched.csv").open(newline="", encoding="utf-8-sig"))}
    print(f"total tiered: {len(total)} / {len(corpus)}")
    print("grades:", dict(sorted(Counter(r['grade'] for r in total).items())))
    print("modes:", dict(sorted(Counter(r['mode'] for r in total).items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
