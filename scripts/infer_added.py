"""Post-Phase-1 enrichment: infer when each video was ADDED to Watch Later.

Most saves happen within days of upload, so walking index.csv by wl_rank the
upload dates trace the add-date timeline. A rolling median over the nearest
dated neighbors gives inferred_added; a video uploaded >1y before that
projection was deliberately sought out (interest was high at add time).

Run AFTER the wlrun sweep completes. Reads wl/index.csv, writes
wl/index_enriched.csv - never mutates the live file.
"""
from __future__ import annotations

import csv
import statistics
import sys
from datetime import date
from pathlib import Path

WINDOW = 10            # dated neighbors each side feeding the rolling median
SOUGHT_OUT_DAYS = 365  # upload older than projection by this much = sought out


def _to_date(s: str | None) -> date | None:
    s = (s or "").strip()
    if len(s) == 8 and s.isdigit():
        try:
            return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def main(index: str = "wl/index.csv", out: str = "wl/index_enriched.csv") -> int:
    with Path(index).open(newline="", encoding="utf-8-sig") as f:
        raw = list(csv.DictReader(f))
    if not raw:
        print("index is empty")
        return 2

    # Retry semantics: the last row per video_id wins. Then order by rank.
    by_id: dict[str, dict] = {}
    for r in raw:
        by_id[r["video_id"]] = r
    rows = sorted(by_id.values(), key=lambda r: int(r["wl_rank"] or 0))

    dates = {i: d for i, r in enumerate(rows) if (d := _to_date(r.get("upload_date")))}
    dated_idx = sorted(dates)

    for pos, r in enumerate(rows):
        neigh = sorted(dated_idx, key=lambda i: abs(i - pos))[: 2 * WINDOW + 1]
        inferred = (
            date.fromordinal(int(statistics.median(dates[i].toordinal() for i in neigh)))
            if neigh else None
        )
        r["inferred_added"] = inferred.isoformat()[:7] if inferred else ""
        up = dates.get(pos)
        if up and inferred:
            gap = (inferred - up).days
            r["added_age_gap_days"] = str(max(gap, 0))
            r["sought_out"] = "yes" if gap > SOUGHT_OUT_DAYS else "no"
        else:
            r["added_age_gap_days"] = ""
            r["sought_out"] = ""

    fields = list(rows[0].keys())
    with Path(out).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    n = sum(1 for r in rows if r["sought_out"] == "yes")
    print(f"{len(rows)} videos -> {out}; sought_out: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
