"""Build one Phase-4 gist input bundle (metadata header + full transcript, with
[m:ss] marks and chapters when wl/details has them).

    python scripts/gist_input.py <video_id>
Writes wl/gistq/input-<rank>-<id>.txt and prints its path.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path("wl")
MARK_EVERY_S = 15  # close enough to point at a moment, about 8% more to read


def _ts(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def timed(video_id: str) -> tuple[str, str] | None:
    """(transcript with a time mark every 15 s, chapters line), or None without timings."""
    path = ROOT / "details" / f"{video_id}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    lines: list[list] = []
    for start, text in d.get("segments") or []:
        if not lines or start - lines[-1][0] >= MARK_EVERY_S:
            lines.append([start, text])
        else:
            lines[-1][1] += " " + text
    if not lines:
        return None
    chapters = "; ".join(f"{_ts(c['start'])} {c['title']}" for c in d.get("chapters") or [])
    return "\n".join(f"[{_ts(a)}] {t}" for a, t in lines), chapters


def index() -> Path:
    enriched = ROOT / "index_enriched.csv"
    return enriched if enriched.exists() else ROOT / "index.csv"


def main(video_id: str) -> int:
    idx = {r["video_id"]: r for r in csv.DictReader(index().open(newline="", encoding="utf-8-sig"))}
    tiers = {r["video_id"]: r for r in csv.DictReader(
        (ROOT / "tiers.csv").open(newline="", encoding="utf-8-sig"))}
    ratings = json.loads((ROOT / "ratings.json").read_text(encoding="utf-8"))

    r = idx.get(video_id)
    if not r or r.get("status") != "ok" or not r.get("transcript_file"):
        print(f"ERROR: no transcript for {video_id}")
        return 2
    t = tiers.get(video_id, {})
    u = ratings.get(video_id, {})
    dur = float(r["duration_s"]) if r.get("duration_s") else 0
    words = int(r["words"]) if r.get("words") else 0
    wpm = round(words / (dur / 60), 1) if dur and words else "?"

    text = (ROOT / r["transcript_file"]).read_text(encoding="utf-8")
    body = text.split("\n\n", 1)[1] if "\n\n" in text else text
    marks = timed(video_id)
    if marks:
        body = marks[0]
    w = body.split(" ") if marks else body.split()  # one line per mark must survive the cut
    if len(w) > 90000:
        body = " ".join(w[:90000]) + " [...transcript truncated at 90k words]"

    header = (
        f"VIDEO: {r.get('title') or '(unknown)'}\nCHANNEL: {r.get('channel') or '(unknown)'}\n"
        f"RUNTIME: {int(dur // 60)} min ({int(dur)}s)  |  WPM: {wpm}\n"
        f"UPLOADED: {r.get('upload_date') or '?'}  |  ADDED~: {r.get('inferred_added') or '?'}"
        f"  |  SOUGHT_OUT: {r.get('sought_out') or '?'}\n"
        f"PRE-GIST PREDICTION: grade {t.get('grade', '?')} | mode {t.get('mode', '?')}"
        f" | score {t.get('score', '?')} | reason {t.get('reason', '?')}\n"
        f"USER PRE-RATING: {u.get('rating') or '(none)'}"
        f"{(' | user mode: ' + u['mode']) if u.get('mode') else ''}\n"
        f"{('CHAPTERS: ' + marks[1] + chr(10)) if marks and marks[1] else ''}"
        f"VIDEO_ID: {video_id}\n"
    )
    rank = int(r["wl_rank"])
    out_dir = ROOT / "gistq"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"input-{rank:04d}-{video_id}.txt"
    out.write_text(header + "\n" + body, encoding="utf-8")
    print(str(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
