"""Batch mode: extract transcripts for a list of videos.

Sources: a text file (one URL/id per line), a Google Takeout playlist CSV
("Video ID" column), or the clipboard (--clip; pairs with scripts/wl-console.js).

Writes one prompt-ready .txt per video plus index.csv with stats and
"summarizable?" hints - the pre-triage signal for clearing a backlog even
before any AI is involved.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from .extractors import ExtractionError, extract
from .models import fmt_duration
from .prompt import build_output, build_prompt
from .videoid import parse_video_id


def read_sources(text: str) -> list[str]:
    """Parse URLs/ids out of raw text (txt lines or Takeout CSV)."""
    lines = [l.strip() for l in text.splitlines()]
    lines = [l for l in lines if l and not l.startswith("#")]
    if not lines:
        return []

    # Google Takeout playlist CSV: header contains "Video ID"
    if "video id" in lines[0].lower():
        ids = []
        for row in csv.reader(lines[1:]):
            if row and row[0].strip():
                ids.append(row[0].strip())
        return ids

    return lines


def _slug(title: str, max_len: int = 40) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
    return s[:max_len] or "video"


def run(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="rundown batch",
        description="Extract transcripts for a list of videos (file, Takeout CSV, or clipboard).",
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("file", nargs="?", help="txt (one URL per line) or Takeout playlist CSV")
    src.add_argument("--clip", action="store_true",
                     help="read the list from the clipboard (see scripts/wl-console.js)")
    p.add_argument("--out", default=None,
                   help="output dir (default: batches\\batch-<timestamp>)")
    p.add_argument("--raw", action="store_true",
                   help="write plain transcripts instead of full triage prompts")
    p.add_argument("--timestamps", action="store_true")
    p.add_argument("--strategy", choices=["auto", "api", "ytdlp", "browser"], default="auto")
    p.add_argument("--limit", type=int, default=0, help="stop after N videos")
    p.add_argument("--delay", type=float, default=1.5,
                   help="seconds to wait between videos (be polite; default 1.5)")
    a = p.parse_args(argv)

    if a.clip:
        import pyperclip

        text = pyperclip.paste() or ""
    else:
        text = Path(a.file).read_text(encoding="utf-8-sig")

    sources = read_sources(text)
    if a.limit:
        sources = sources[: a.limit]
    if not sources:
        print("no video URLs/ids found in input")
        return 2

    out_dir = Path(a.out) if a.out else (
        Path("batches") / f"batch-{datetime.now():%Y%m%d-%H%M%S}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.csv"

    print(f"batch: {len(sources)} videos -> {out_dir}")
    ok = failed = 0
    rows = []
    for i, source in enumerate(sources, 1):
        try:
            vid = parse_video_id(source)
        except ValueError:
            print(f"[{i}/{len(sources)}] SKIP (not a video): {source[:60]}")
            rows.append({"n": i, "video_id": "", "title": source[:80], "status": "bad_url"})
            failed += 1
            continue

        print(f"[{i}/{len(sources)}] {vid} ...", end=" ", flush=True)
        try:
            r = extract(vid, strategy=a.strategy)
        except ExtractionError as e:
            reason = e.notes[-1] if e.notes else "unknown"
            print(f"FAILED ({reason[:70]})")
            rows.append({"n": i, "video_id": vid, "title": "", "status": "no_transcript",
                         "notes": " | ".join(e.notes)})
            failed += 1
            time.sleep(a.delay)
            continue

        text_out = (
            build_output(r, timestamps=a.timestamps, header=True)
            if a.raw else build_prompt(r, timestamps=a.timestamps)
        )
        fname = f"{i:03d}-{vid}-{_slug(r.title)}.txt"
        (out_dir / fname).write_text(text_out, encoding="utf-8")
        hints = "; ".join(r.quality_hints())
        rows.append({
            "n": i, "video_id": vid, "title": r.title, "channel": r.channel,
            "duration": fmt_duration(r.duration_est), "words": r.words,
            "est_tokens": r.est_tokens, "captions": r.language or "?",
            "generated": r.is_generated, "strategy": r.strategy,
            "hints": hints, "status": "ok", "file": fname,
        })
        flag = f"  [!] {hints}" if hints else ""
        print(f"ok - {r.words:,}w via {r.strategy}{flag}")
        ok += 1
        if i < len(sources):
            time.sleep(a.delay)

    fields = ["n", "video_id", "title", "channel", "duration", "words", "est_tokens",
              "captions", "generated", "strategy", "hints", "status", "file", "notes"]
    with index_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    print(f"\ndone: {ok} ok, {failed} failed -> {out_dir}\\index.csv")
    print("each .txt is a paste-ready Claude prompt" if not a.raw
          else "each .txt is a raw transcript")
    return 0 if ok else 1
