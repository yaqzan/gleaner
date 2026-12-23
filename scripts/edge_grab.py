"""Transcripts through a signed-out browser, for when YouTube blocks wlrun.

    python scripts/edge_grab.py run [-n 25]         # all of it: opens a hidden Edge of its own, stores each
    python scripts/edge_grab.py next [-n 25]        # ids for rundownGrab.run
    python scripts/edge_grab.py take FILE           # store a saved batch
    python scripts/edge_grab.py status
    python scripts/edge_grab.py import [--apply]    # into index.csv + transcripts/

scripts/edge-grab.js does the reading, in a YouTube tab, and refuses a signed-in one: what is opened there
lands in the owner's watch history. `run` and `take` check each
result and files it as wl/edge/<id>.json. Those files are the resume state: a
finished video is not handed out again (see pending for the one exception). `import` writes the same files and
index rows wlrun would have.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rundown.details import FIELDS, write_details  # noqa: E402
from rundown.extractors.browser import _ts_to_seconds  # noqa: E402
from rundown.models import Segment, TranscriptResult  # noqa: E402
from rundown.prompt import build_header, build_output  # noqa: E402
from rundown.videoid import canonical_url  # noqa: E402
from rundown.wlrun import _TERMINAL, _append_row, _excerpt, _load_resume, _read_sources  # noqa: E402

ROOT = Path("wl")
EDGE = ROOT / "edge"
INDEX = ROOT / "index.csv"
_ID = re.compile(r"^[\w-]{11}$")


def grabbed() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in EDGE.glob("*.json")}


def pending() -> list[str]:
    """Still on the list and not finished here or in the index; newest first. A
    transcript grabbed before descriptions were kept is handed out once more."""
    got = grabbed()
    done = {v for v, s in _load_resume(INDEX).items() if s in _TERMINAL}
    done |= {v for v, r in got.items() if r["status"] in _TERMINAL}
    done -= {v for v, r in got.items() if r["status"] == "ok" and "description" not in r}
    return [v for _, _, v in _read_sources(Path("wl.txt")) if v and v not in done]


def _chars(r: dict) -> int:
    return sum(len(s["text"]) for s in r["segments"])


def save(res: dict) -> str | None:
    """Store one result; returns why not, if refused."""
    vid = res.get("id") or ""
    if not _ID.match(vid) or vid not in pending():
        return f"not a pending video: {vid[:20]}"
    if res.get("status") == "ok":
        segs = res.get("segments") or []
        if not segs:
            return "ok without segments"
        if res.get("duration") and _ts_to_seconds(segs[-1]["ts"]) > res["duration"] + 5:
            return "transcript runs past the end of the video (another video's text?)"
        at = [_ts_to_seconds(s["ts"]) for s in segs]
        if any(b < a for a, b in zip(at, at[1:])):
            return "timestamps go backwards (two transcripts in one?)"
        text = [s["text"] for s in segs]
        for other, r in grabbed().items():
            if other != vid and [s["text"] for s in r.get("segments") or []] == text:
                return f"same transcript as {other}"
    old = grabbed().get(vid)
    if old and old["status"] == "ok":
        # A second read is for the details; it never costs a stored transcript.
        if res["status"] not in _TERMINAL:
            return f"kept the transcript already stored; this try said {res['status']}"
        if res["status"] != "ok":
            res = {**old, "description": res.get("description")}
        elif _chars(res) < 0.9 * _chars(old):
            res = {**res, "segments": old["segments"]}
    tmp = EDGE / f"{vid}.tmp"
    tmp.write_text(json.dumps(res), encoding="utf-8")
    os.replace(tmp, EDGE / f"{vid}.json")
    return None


def run(ids: list[str]) -> int:
    """edge-grab.js in a fresh, hidden Edge with no account, 25 to 55 s a video."""
    from playwright.sync_api import sync_playwright

    if not ids:
        print("nothing to fetch")
        return 0
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(locale="en-US", viewport={"width": 1280, "height": 900})
        page.goto(canonical_url(ids[0]), wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("() => window.ytcfg && document.querySelector('ytd-app')", timeout=30000)
        page.evaluate((Path(__file__).parent / "edge-grab.js").read_text(encoding="utf-8"))
        page.evaluate("ids => { rundownGrab.run(ids); }", ids)
        said, refused = 0, 0
        while True:
            page.wait_for_timeout(2000)
            try:
                state, log, new = page.evaluate(
                    "n => [rundownGrab.state, rundownGrab.log, Object.values(rundownGrab.results).slice(n)]", said)
            except Exception as e:  # noqa: BLE001 - the page reloaded or died; what came in is stored
                state, log, new = f"STOPPED: the page is gone ({str(e)[:80]})", [], []
            for r in new:   # one at a time: nothing is lost if the browser goes
                print(f"{r['id']} {r['status']} {len(r.get('segments') or []) or r.get('note', '')}", flush=True)
                refused += store([r], quiet=True)
            said += len(new)
            if state != "running":
                break
        browser.close()
    print(state)
    return 0 if state == "chunk done" and not refused else 1


def take(path: Path) -> int:
    return 1 if store(json.loads(path.read_text(encoding="utf-8"))) else 0


def store(results: list[dict], quiet: bool = False) -> int:
    counts: Counter = Counter()
    for res in results:
        if (EDGE / f"{res.get('id')}.json").exists() and res.get("id") not in pending():
            counts["already stored"] += 1
            continue
        err = save(res)
        counts["REFUSED" if err else res["status"]] += 1
        if err:
            print(f"  REFUSED {res.get('id')}: {err}")
    if not quiet:
        print(dict(counts))
    return counts["REFUSED"]


def doubts(r: dict) -> str:
    """Why an ok transcript deserves a look before import (listed, not refused)."""
    at = [_ts_to_seconds(s["ts"]) for s in r["segments"]]
    out = []
    if r.get("duration") and r["duration"] - at[-1] > max(60, 0.1 * r["duration"]):
        out.append(f"ends at {r['segments'][-1]['ts']} of {r['duration'] // 60} min")
    if not (r.get("language") or "").startswith("en"):
        out.append(f"language {r.get('language')}")
    return ", ".join(out)


def _segments(r: dict) -> list[Segment]:
    return [Segment(_ts_to_seconds(s["ts"]), " ".join(s["text"].split())) for s in r.get("segments") or []]


def do_import(apply: bool) -> None:
    status = _load_resume(INDEX)
    ranks = {v: rank for rank, _, v in _read_sources(Path("wl.txt")) if v}
    todo = {v: r for v, r in grabbed().items()
            if r["status"] in _TERMINAL and status.get(v) not in _TERMINAL and v in ranks}
    extra = {v: r for v, r in grabbed().items()
             if r["status"] in _TERMINAL and "description" in r and not (ROOT / "details" / f"{v}.json").exists()}
    print(f"{len(todo)} to import: {dict(Counter(r['status'] for r in todo.values()))}; "
          f"{len(extra)} details files to write")
    for vid, r in todo.items():
        why = doubts(r) if r["status"] == "ok" else r.get("note") if r["status"] == "unavailable" else ""
        if why:
            print(f"  look: {vid} {why}")
    if not apply:
        print("DRY RUN - nothing written (--apply to write)")
        return
    for vid, r in extra.items():
        write_details(ROOT, vid, "edge", {k: r[k] for k in FIELDS if k in r}, _segments(r))
    if not todo:
        return
    shutil.copy2(INDEX, ROOT / f"index-before-edge-{datetime.now():%Y%m%d-%H%M%S}.csv")
    for vid in sorted(todo, key=ranks.get):
        r = todo[vid]
        row = {"wl_rank": ranks[vid], "video_id": vid, "url": canonical_url(vid), "title": r.get("title", ""),
               "channel": r.get("channel", ""), "upload_date": r.get("upload_date", ""),
               "duration_s": r.get("duration") or "", "status": r["status"], "note": (r.get("note") or "")[:160],
               "extracted_at": datetime.fromisoformat(r["grabbed_at"]).astimezone().strftime("%Y-%m-%dT%H:%M:%S")}
        if r["status"] == "ok":
            t = TranscriptResult(
                video_id=vid, url=row["url"], strategy="edge", language=r.get("language", ""),
                is_generated=r.get("generated"), title=row["title"], channel=row["channel"],
                upload_date=row["upload_date"], duration=r.get("duration"),
                segments=_segments(r))
            fname = f"{ranks[vid]:04d}-{vid}.txt"
            (ROOT / "transcripts" / fname).write_text(build_output(t), encoding="utf-8")
            (ROOT / "excerpts" / fname).write_text(build_header(t) + "\n\n" + _excerpt(t.text), encoding="utf-8")
            row.update(language=t.language, generated="" if t.is_generated is None else t.is_generated,
                       strategy="edge", words=t.words, est_tokens=t.est_tokens, hints="; ".join(t.quality_hints()),
                       transcript_file=f"transcripts/{fname}", excerpt_file=f"excerpts/{fname}")
        _append_row(INDEX, row)
    print("written; run scripts/infer_added.py next")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["run", "next", "take", "status", "import"])
    p.add_argument("file", nargs="?")
    p.add_argument("-n", type=int, default=25)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    EDGE.mkdir(parents=True, exist_ok=True)
    if a.cmd == "run":
        sys.exit(run(pending()[:a.n]))
    elif a.cmd == "next":
        print(json.dumps(pending()[:a.n]))
    elif a.cmd == "take":
        sys.exit(take(Path(a.file)))
    elif a.cmd == "import":
        do_import(a.apply)
    else:
        got = grabbed()
        newest = max((r.get("grabbed_at", "") for r in got.values()), default="never")
        print(f"grabbed {len(got)} {dict(Counter(r['status'] for r in got.values()))}, "
              f"{len(pending())} pending, last save {newest}")


if __name__ == "__main__":
    main()
