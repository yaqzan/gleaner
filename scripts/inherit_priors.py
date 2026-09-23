"""Zero-token pre-fill: untiered videos inherit a provisional grade/mode from
their channel's already-judged videos (user ratings override agent grades).

Rules: a channel needs >=2 judged videos; channels with wildly split scores
(spread > 35 across >=3 videos) are skipped as mixed-bag. Inherited rows get
reason=channel-prior, confidence 0.3, and a pitch that says what they are.

Appends to wl/tiers.csv. Idempotent per video (skips already-tiered ids).
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

BAND_MID = {"S": 88, "A": 70, "B": 50, "C": 32, "D": 15}


def band(score: float) -> str:
    if score >= 80:
        return "S"
    if score >= 60:
        return "A"
    if score >= 40:
        return "B"
    if score >= 25:
        return "C"
    return "D"


def main() -> int:
    root = Path("wl")
    tiers_path = root / "tiers.csv"
    tiers = {r["video_id"]: r for r in csv.DictReader(
        tiers_path.open(newline="", encoding="utf-8-sig"))}
    ratings = json.loads((root / "ratings.json").read_text(encoding="utf-8"))
    idx = {}
    for r in csv.DictReader((root / "index_enriched.csv").open(newline="", encoding="utf-8-sig")):
        idx[r["video_id"]] = r

    # effective judgment per judged video
    by_channel: dict[str, list[tuple[float, str]]] = defaultdict(list)
    judged = set(tiers) | {k for k, v in ratings.items() if v.get("rating")}
    for vid in judged:
        row = idx.get(vid)
        ch = (row.get("channel") or "").strip() if row else ""
        if not ch:
            continue
        t = tiers.get(vid, {})
        u = ratings.get(vid, {})
        grade = u.get("rating") or t.get("grade")
        if not grade:
            continue
        score = u.get("user_score")
        if score is None:
            s = t.get("score")
            score = float(s) if s else BAND_MID[grade]
            # clamp agent score into the user's band when user rated
            if u.get("rating"):
                lo = {"S": 80, "A": 60, "B": 40, "C": 25, "D": 0}[grade]
                hi = {"S": 100, "A": 79.9, "B": 59.9, "C": 39.9, "D": 24.9}[grade]
                score = min(max(score, lo), hi)
        mode = u.get("mode") or t.get("mode") or ""
        by_channel[ch].append((float(score), mode))

    added = skipped_mixed = 0
    rows_out = []
    for vid, row in idx.items():
        if vid in tiers:
            continue
        if row["status"] not in ("ok", "no_captions"):
            continue
        if row["status"] == "no_captions" and not (row.get("title") or "").strip():
            continue
        ch = (row.get("channel") or "").strip()
        pool = by_channel.get(ch, [])
        if len(pool) < 2:
            continue
        scores = [s for s, _ in pool]
        if len(pool) >= 3 and (max(scores) - min(scores)) > 35:
            skipped_mixed += 1
            continue
        med = statistics.median(scores)
        modes = [m for _, m in pool if m]
        mode = Counter(modes).most_common(1)[0][0] if modes else "either"
        rows_out.append({
            "video_id": vid, "grade": band(med), "mode": mode,
            "score": round(med, 1), "reason": "channel-prior",
            "pitch": f"Provisional: median of {len(pool)} judged videos from this channel.",
            "confidence": 0.3,
        })
        added += 1

    with tiers_path.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["video_id", "grade", "mode", "score",
                                          "reason", "pitch", "confidence"])
        w.writerows(rows_out)

    dist = Counter(r["grade"] for r in rows_out)
    print(f"inherited: {added} videos from {sum(1 for c in by_channel.values() if len(c) >= 2)} "
          f"channels; skipped (mixed-bag): {skipped_mixed}")
    print("inherited grades:", dict(sorted(dist.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
