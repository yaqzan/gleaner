"""Curate the Phase-4 pilot slate: 8 videos across the evaluation spectrum,
one input bundle each (metadata header + FULL transcript) for gist agents.

Slots: user-watch, user-gist, long-video, visual-sparse (low wpm), suspected
hollow, list/recs content, atmosphere watch, practical/health.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path("wl")
OUT = ROOT / "pilot"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    idx = {}
    for r in csv.DictReader((ROOT / "index_enriched.csv").open(newline="", encoding="utf-8-sig")):
        idx[r["video_id"]] = r
    tiers = {r["video_id"]: r for r in csv.DictReader(
        (ROOT / "tiers.csv").open(newline="", encoding="utf-8-sig"))}
    ratings = json.loads((ROOT / "ratings.json").read_text(encoding="utf-8"))

    pool = []
    for vid, t in tiers.items():
        r = idx.get(vid)
        if not r or r["status"] != "ok" or not r.get("transcript_file"):
            continue
        dur = float(r["duration_s"]) if r.get("duration_s") else 0
        words = int(r["words"]) if r.get("words") else 0
        wpm = round(words / (dur / 60), 1) if dur and words else None
        u = ratings.get(vid, {})
        pool.append({
            "vid": vid, "rank": int(r["wl_rank"]), "title": r.get("title") or "",
            "channel": r.get("channel") or "", "dur": dur, "wpm": wpm,
            "grade": u.get("rating") or t["grade"], "mode": u.get("mode") or t["mode"],
            "score": float(t["score"] or 0), "reason": t["reason"],
            "urated": u.get("rating") or "", "umode": u.get("mode") or "",
            "row": r, "tier": t,
        })

    used_vids: set[str] = set()
    used_ch: set[str] = set()

    def pick(label, pred, sort_key=lambda p: -p["score"]):
        for p in sorted(filter(pred, pool), key=sort_key):
            if p["vid"] in used_vids or p["channel"] in used_ch:
                continue
            used_vids.add(p["vid"])
            used_ch.add(p["channel"])
            p["slot"] = label
            return p
        return None

    slate = [x for x in [
        pick("user-watch", lambda p: p["urated"] in ("S", "A") and p["mode"] == "watch"),
        pick("user-gist", lambda p: p["urated"] in ("S", "A") and p["mode"] == "gist"),
        pick("long-video", lambda p: p["dur"] >= 2400 and p["grade"] in ("S", "A", "B")),
        pick("visual-sparse", lambda p: p["wpm"] is not None and p["wpm"] < 90
             and p["grade"] in ("S", "A", "B"), sort_key=lambda p: p["wpm"]),
        pick("suspected-hollow", lambda p: p["reason"] in ("substance-hollow", "rage-bait")),
        pick("list-recs", lambda p: re.search(
            r"tier list|top \d|best .{0,20}(games|board|books|movies)", p["title"], re.I)),
        pick("atmosphere-watch", lambda p: p["reason"] == "atmosphere" and p["mode"] == "watch"),
        pick("practical-health", lambda p: re.search(
            r"health|sleep|protocol|anti.?aging|longevity|habit|belly|diet", p["title"], re.I)
             and p["mode"] in ("gist", "either")),
    ] if x]

    for p in slate:
        r = p["row"]
        text = (ROOT / r["transcript_file"]).read_text(encoding="utf-8")
        body = text.split("\n\n", 1)[1] if "\n\n" in text else text
        words = body.split()
        if len(words) > 30000:
            body = " ".join(words[:30000]) + " [...transcript truncated at 30k words]"
        mins = int(p["dur"] // 60)
        header = (
            f"VIDEO: {p['title']}\nCHANNEL: {p['channel']}\n"
            f"RUNTIME: {mins} min ({int(p['dur'])}s)  |  WPM: {p['wpm']}\n"
            f"UPLOADED: {r.get('upload_date')}  |  ADDED~: {r.get('inferred_added')}"
            f"  |  SOUGHT_OUT: {r.get('sought_out')}\n"
            f"PRE-GIST PREDICTION: grade {p['tier']['grade']} | mode {p['tier']['mode']}"
            f" | score {p['tier']['score']} | reason {p['tier']['reason']}\n"
            f"USER PRE-RATING: {p['urated'] or '(none)'}"
            f"{(' | user mode: ' + p['umode']) if p['umode'] else ''}\n"
            f"VIDEO_ID: {p['vid']}\nPILOT SLOT: {p['slot']}\n"
        )
        (OUT / f"input-{p['rank']:04d}-{p['vid']}.txt").write_text(
            header + "\n" + body, encoding="utf-8")

    print(f"slate: {len(slate)} videos")
    for p in slate:
        print(f"  [{p['slot']:>16}] {p['grade']}/{p['mode']:>6} score {p['score']:<4} "
              f"{int(p['dur'] // 60):>3}min wpm={p['wpm']}  {p['title'][:55]} "
              f"({p['channel'][:22]}) rank {p['rank']}")
    manifest = [{"video_id": p["vid"], "rank": p["rank"], "slot": p["slot"],
                 "title": p["title"], "channel": p["channel"]} for p in slate]
    (OUT / "slate.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
