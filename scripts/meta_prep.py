"""Metadata-only sweep prep: one compact line per untiered video, bundled
50 per chunk for the cheap-model pass. No excerpts, no thumbnails.

    python scripts/meta_prep.py wl/meta 50
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path


def main(out: str = "wl/meta", chunk: int = 50) -> int:
    chunk = int(chunk)
    root = Path("wl")
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)

    tiered = {r["video_id"] for r in csv.DictReader(
        (root / "tiers.csv").open(newline="", encoding="utf-8-sig"))}
    latest: dict[str, dict] = {}
    for r in csv.DictReader((root / "index_enriched.csv").open(newline="", encoding="utf-8-sig")):
        latest[r["video_id"]] = r
    rows = sorted(latest.values(), key=lambda r: int(r["wl_rank"] or 0))
    eligible = [
        r for r in rows
        if r["video_id"] not in tiered
        and (r["status"] == "ok"
             or (r["status"] == "no_captions" and (r.get("title") or "").strip()))
    ]

    n_chunks = (len(eligible) + chunk - 1) // chunk
    with (out_dir / "selection.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["chunk", "video_id", "wl_rank", "title",
                                          "channel", "status"], extrasaction="ignore")
        w.writeheader()
        for i, r in enumerate(eligible):
            w.writerow({"chunk": i // chunk + 1, **r})

    for c in range(n_chunks):
        part = eligible[c * chunk: (c + 1) * chunk]
        lines = []
        for i, r in enumerate(part, 1):
            nc = "  NO-TRANSCRIPT" if r["status"] == "no_captions" else ""
            hints = f"  hints: {r['hints']}" if (r.get("hints") or "").strip() else ""
            lines.append(
                f"{i} | {r['video_id']} | rank {r['wl_rank']} | "
                f"{(r.get('title') or '(unknown)')[:90]} | "
                f"{(r.get('channel') or '(unknown)')[:40]} | "
                f"{r.get('duration_s') or '?'}s | up {r.get('upload_date') or '?'} | "
                f"added~{r.get('inferred_added') or '?'} | "
                f"sought_out={r.get('sought_out') or '?'}{nc}{hints}"
            )
        (out_dir / f"bundle-{c + 1}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"meta sweep ready: {len(eligible)} videos in {n_chunks} chunks of {chunk} -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
