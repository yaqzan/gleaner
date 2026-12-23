"""Phase-1 sweep over a Watch Later URL list: transcripts + excerpts + a
resumable index.csv, so an interrupted run can be re-launched against the
same --out dir without redoing finished work.

    rundown wlrun --file wl.txt --out wl
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path

from .details import write_details
from .extractors import ExtractionError, extract
from .prompt import build_header, build_output
from .videoid import canonical_url, parse_video_id

FIELDS = [
    "wl_rank", "video_id", "url", "title", "channel", "upload_date", "duration_s",
    "language", "generated", "strategy", "words", "est_tokens", "hints", "status",
    "note", "transcript_file", "excerpt_file", "extracted_at",
]

# Statuses that are done for good; anything else (blocked/error, or a status
# from some future version) gets retried on the next run.
_TERMINAL = {"ok", "no_captions", "unavailable", "age_restricted", "bad_url"}

_BACKOFF_STREAK = 6      # consecutive "blocked" results that trigger a cooldown
_BACKOFF_SECONDS = 900
_BACKOFF_LIMIT = 3       # cooldowns in one run before giving up


def _classify(notes: list[str]) -> str:
    """Bucket a failed extraction from its notes. Order matters - checked top to bottom."""
    blob = " ".join(notes).lower()
    if "not a bot" in blob or "rate-limited" in blob:  # whatever else the other strategy said
        return "blocked"
    if "no_captions" in blob or "captions are disabled" in blob:
        return "no_captions"
    if "age_restricted" in blob or "age-restricted" in blob or "confirm your age" in blob:
        return "age_restricted"
    if "unavailable" in blob or "private" in blob or "removed" in blob or "terminated" in blob:
        return "unavailable"
    if ("ip_blocked" in blob or "blocked" in blob or "429" in blob
            or "too many requests" in blob):
        return "blocked"
    return "error"


def _excerpt(text: str) -> str:
    """First 500 + 150 middle + 150 last words; short transcripts pass through whole."""
    words = text.split()
    if len(words) <= 850:
        return text
    mid = len(words) // 2
    first = " ".join(words[:500])
    middle = " ".join(words[mid - 75: mid + 75])
    last = " ".join(words[-150:])
    return first + " [...] " + middle + " [...] " + last


def _read_sources(path: Path) -> list[tuple[int, str, str | None]]:
    """(wl_rank, raw_token, video_id-or-None). wl_rank is the 1-based position
    among non-blank/non-comment lines in the file as written (1 = newest),
    independent of --order below."""
    text = path.read_text(encoding="utf-8-sig")
    out: list[tuple[int, str, str | None]] = []
    rank = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rank += 1
        token = line.split()[0]
        try:
            vid = parse_video_id(token)
        except ValueError:
            vid = None
        out.append((rank, token, vid))
    return out


def _load_resume(index_path: Path) -> dict[str, str]:
    status_by_id: dict[str, str] = {}
    with index_path.open("r", newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = row.get("video_id") or ""
            if key:
                status_by_id[key] = row.get("status", "")  # rows are in file order - last wins
    return status_by_id


def _append_row(index_path: Path, row: dict) -> None:
    """Open, write one row, close - crash-safe. Header is written only on creation."""
    is_new = not index_path.exists()
    with index_path.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, restval="", extrasaction="ignore")
        if is_new:
            w.writeheader()
        w.writerow(row)


def store_ok(out_dir: Path, rank: int, r) -> dict:
    """Write one fetched video's files (transcript, excerpt, details); returns its index row."""
    fname = f"{rank:04d}-{r.video_id}.txt"
    for folder, text in (("transcripts", build_output(r, timestamps=False, header=True)),
                         ("excerpts", build_header(r) + "\n\n" + _excerpt(r.text))):
        (out_dir / folder).mkdir(parents=True, exist_ok=True)
        (out_dir / folder / fname).write_text(text, encoding="utf-8")
    write_details(out_dir, r.video_id, r.strategy, r.details, r.segments)
    return {
        "wl_rank": rank, "video_id": r.video_id, "url": canonical_url(r.video_id),
        "title": r.title, "channel": r.channel, "upload_date": r.upload_date,
        "duration_s": int(r.duration_est) if r.duration_est else "",
        "language": r.language,
        "generated": "" if r.is_generated is None else r.is_generated,
        "strategy": r.strategy, "words": r.words, "est_tokens": r.est_tokens,
        "hints": "; ".join(r.quality_hints()), "status": "ok", "note": "",
        "transcript_file": f"transcripts/{fname}", "excerpt_file": f"excerpts/{fname}",
        "extracted_at": datetime.now().isoformat(timespec="seconds"),
    }


def run(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    p = argparse.ArgumentParser(
        prog="rundown wlrun",
        description="Phase-1 sweep over a Watch Later URL list: transcripts + excerpts "
                    "+ a resumable index.csv.",
    )
    p.add_argument("--file", default="wl.txt", help="URL list, one per line (default: wl.txt)")
    p.add_argument("--out", default="wl", help="output dir (default: wl)")
    p.add_argument("--limit", type=int, default=0, help="only consider the first N videos (0 = all)")
    p.add_argument("--delay", type=float, default=2.0,
                   help="seconds to wait between videos (default: 2.0)")
    p.add_argument("--strategies", default="ytdlp,api",
                   help="comma-separated strategy order passed to extract() (default: ytdlp,api)")
    p.add_argument("--order", choices=["newest-first", "oldest-first"], default="newest-first",
                   help="processing order; wl_rank always reflects file order (default: newest-first)")
    a = p.parse_args(argv)

    sources = _read_sources(Path(a.file))
    if not sources:
        print("no video URLs/ids found in input")
        return 2

    # Dedupe by video_id, keeping the first occurrence in file order. Parse
    # failures have no video_id to key on, so every one is kept as its own row.
    seen: set[str] = set()
    items: list[tuple[int, str, str | None]] = []
    dupes = 0
    for rank, token, vid in sources:
        if vid is not None:
            if vid in seen:
                dupes += 1
                continue
            seen.add(vid)
        items.append((rank, token, vid))

    if a.order == "oldest-first":
        items = list(reversed(items))
    if a.limit:
        items = items[: a.limit]

    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path = out_dir / "index.csv"

    resume_status = _load_resume(index_path) if index_path.exists() else {}
    to_process = []
    skipped = 0
    for rank, token, vid in items:
        if resume_status.get(vid or token) in _TERMINAL:
            skipped += 1
            continue
        to_process.append((rank, token, vid))

    total = len(to_process)
    print(f"wlrun: {len(sources)} lines, {dupes} dupes skipped, "
          f"{skipped} already done -> {total} to process")

    counts: dict[str, int] = {}
    blocked_streak = 0
    backoffs = 0
    t0 = time.monotonic()

    for i, (rank, token, vid) in enumerate(to_process, 1):
        now = datetime.now().isoformat(timespec="seconds")

        if vid is None:
            _append_row(index_path, {
                "wl_rank": rank, "video_id": token, "url": "", "status": "bad_url",
                "note": f"could not parse a video id from: {token}"[:160], "extracted_at": now,
            })
            counts["bad_url"] = counts.get("bad_url", 0) + 1
            blocked_streak = 0
            print(f"[{i}/{total}] {token[:40]} bad_url")
            continue

        try:
            r = extract(vid, strategy=a.strategies)
        except ExtractionError as e:
            status = _classify(e.notes)
            note = (e.notes[-1] if e.notes else "")[:160]
            # Failed rows still deserve title/channel on the board; oEmbed is
            # free and works for most non-deleted videos.
            meta = {}
            if status in ("no_captions", "age_restricted", "error", "blocked"):
                from .metadata import fetch_oembed

                meta = fetch_oembed(vid)
            _append_row(index_path, {
                "wl_rank": rank, "video_id": vid, "url": canonical_url(vid),
                "title": meta.get("title", ""), "channel": meta.get("channel", ""),
                "status": status, "note": note, "extracted_at": now,
            })
            counts[status] = counts.get(status, 0) + 1
            print(f"[{i}/{total}] {vid} {status}")

            if status == "blocked":
                blocked_streak += 1
                if blocked_streak >= _BACKOFF_STREAK:
                    backoffs += 1
                    print(f"  {_BACKOFF_STREAK} blocked in a row - cooling off "
                          f"{_BACKOFF_SECONDS}s ...")
                    if backoffs >= _BACKOFF_LIMIT:
                        print(f"  {backoffs} cooldowns this run - YouTube is likely rate-limiting "
                              f"this IP. Stop here and resume later with the same command "
                              f"(finished videos are skipped).")
                        return 3
                    time.sleep(_BACKOFF_SECONDS)
                    blocked_streak = 0
            else:
                blocked_streak = 0

            if i < total:
                time.sleep(a.delay)
            continue

        blocked_streak = 0
        _append_row(index_path, store_ok(out_dir, rank, r))
        counts["ok"] = counts.get("ok", 0) + 1
        print(f"[{i}/{total}] {vid} ok {r.words}w via {r.strategy}")

        if i < total:
            time.sleep(a.delay)

    elapsed = time.monotonic() - t0
    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "nothing to do"
    print(f"\ndone in {elapsed:.0f}s: {summary}")
    print(f"dupes skipped: {dupes}")
    print(f"index: {index_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
