"""Generate wl/channels-worksheet.md: channels by video count, for bulk
labeling into channels.md. Run after the sweep (reads the index)."""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path


def main(index: str = "wl/index_enriched.csv", top: int = 80) -> int:
    p = Path(index)
    if not p.exists():
        p = Path("wl/index.csv")
    with p.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    latest: dict[str, dict] = {}
    for r in rows:
        latest[r["video_id"]] = r
    counts = Counter(
        (r.get("channel") or "").strip() for r in latest.values()
        if (r.get("channel") or "").strip()
    )
    out = Path("wl/channels-worksheet.md")
    lines = [
        "# Channel worksheet - label leans, then merge into channels.md",
        "",
        "lean: gist | either | watch   assess: text | prior-only",
        "",
        "| videos | channel | lean | assess | notes |",
        "|---|---|---|---|---|",
    ]
    for ch, n in counts.most_common(top):
        lines.append(f"| {n} | {ch} |  |  |  |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(counts)} distinct channels; top {min(top, len(counts))} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
