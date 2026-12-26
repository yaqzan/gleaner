"""Local web app + API, for you alone: over Tailscale, or behind a tunnel with a key.
With RUNDOWN_PUBLIC_HOST set, strangers get read-only video pages on that name (public.py).

Endpoints:
  GET /                    - UI (public)
  GET /api/health          - health probe (public)
  GET /manifest.webmanifest, /static/* - PWA assets (public)
  GET /api/transcript      - JSON extraction   (own devices, or API key)
  GET /go                  - plain text        (own devices, or API key)
  GET /wl                  - Watch Later board UI (public)
  GET /api/wl/list         - Watch Later board data      (own devices, or API key)
  POST /api/wl/rate        - set/clear rating/mode/stage/watched/dropped/user_score (own devices, or API key)
  GET /api/wl/gist         - per-video gist/summary text  (own devices, or API key)
  GET /api/wl/video        - one video and its summary, for the browser extension (own devices, or API key)
  GET /api/wl/excerpt      - per-video transcript excerpt (own devices, or API key)
  POST /api/wl/leaving     - say which watched videos may leave YouTube's Watch Later (own devices, or API key)
  POST /api/wl/review      - "still want it" for one video on the review list      (own devices, or API key)
  POST /api/wl/clear       - answer for one topic of old videos, or take it back   (own devices, or API key)
  GET /api/wl/page?name=   - one topic page               (own devices, or API key)
  GET /api/wl/search?q=    - words in the summaries and transcripts (own devices, or API key)
  GET/POST /api/wl/shown   - today's draw and what was passed over; note more, or shuffle (own devices, or API key)
  POST /api/wl/eval        - set/clear a gist evaluation (enjoyment/interest/utility/watch_need/note);
                             watched:true in the same body also marks the video consumed (increment 15)
  POST /api/wl/queue       - add/remove a video from wl/gist-queue.json's pending queue
  GET/POST /api/wl/run     - a pasted link end to end: keep the transcript, write the summary; how it is going
  GET/POST /api/wl/sync, POST /api/wl/sync/due - new adds on Watch Later, read by the browser extension
  GET /api/wl/rank-set          - a set of consumed videos to compare (increment 18b)
  POST /api/wl/rank-set-result  - submit a ranking round (ties allowed), refits rec-elo
  POST /api/wl/rank-set-undo    - drop one previously-submitted round, refits rec-elo
                             (rec_elo/rec_sigma are also merged into every /api/wl/list video)

Security model: bind 127.0.0.1. With RUNDOWN_API_KEY set, the endpoints that do work
need it (bearer/X-API-Key, constant-time compare). Without one they answer only this
machine and your tailnet (_own_device), so a missing key never opens a public address.
A request on RUNDOWN_PUBLIC_HOST never reaches a route: `guard` hands it to public.py.
Per-IP rate limits keyed on CF-Connecting-IP, and a small concurrency cap so a
burst can't fan out Edge instances via the browser strategy.
"""
from __future__ import annotations

import csv
import hmac
import json
import os
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

import anyio
from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, data, leaving, public, recelo, saved, search, shown, summarize, wlsync
from .extractors import ExtractionError, extract
from .models import Segment, TranscriptResult
from .gistparts import clean_parts
from .prompt import build_header, build_output, build_prompt
from .videoid import parse_video_id

app = FastAPI(title="Rundown", docs_url=None, redoc_url=None)

# no-cache (not no-store): refreshes revalidate the HTML instead of showing a stale copy.
# DENY: with no key, another site could frame the board and trick a click on it.
_PAGE_HEADERS = {"Cache-Control": "no-cache", "X-Frame-Options": "DENY"}

_STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=_STATIC), name="static")

# --- protection ---------------------------------------------------------------

_PROTECTED = ("/api/transcript", "/go")
_EXTRACT_LIMIT = 15      # extraction requests / minute / IP
_GLOBAL_LIMIT = 120      # any request / minute / IP
_extract_sem = threading.Semaphore(2)
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()
_hits_swept = 0.0
_public_threads = anyio.CapacityLimiter(2)  # a flood of strangers must not use up the threads the owner's board needs


def _client_ip(request: Request) -> str:
    return (
        request.headers.get("CF-Connecting-IP")
        or (request.client.host if request.client else "?")
    )


def _rate_ok(key: str, limit: int, window: float = 60.0) -> bool:
    global _hits_swept
    now = time.monotonic()
    with _hits_lock:
        if now - _hits_swept > 60:  # or every address that ever called stays in memory
            _hits_swept = now
            for old in [k for k, times in _hits.items() if not times or now - times[-1] > 60]:
                del _hits[old]
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def _host(request: Request) -> str:
    # the raw header: request.url swaps a malformed Host for 127.0.0.1. A bare ":" is a port left empty.
    return re.sub(r":\d*$", "", request.headers.get("host", "").lower())


def _own_device(request: Request) -> bool:
    """No key set: only this machine and your tailnet (`tailscale serve`) get in.

    Everything arrives from 127.0.0.1, so it goes by what the proxies and the browser
    say: no public tunnel or Funnel, a loopback or .ts.net address (a site whose name
    was re-pointed at 127.0.0.1 has its own), and not a request made by another site."""
    h = request.headers
    if "cf-connecting-ip" in h or "tailscale-funnel-request" in h:
        return False
    host = _host(request)
    if host not in ("127.0.0.1", "localhost", "[::1]") and not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", host):
        return False
    return h.get("sec-fetch-site", "none") in ("same-origin", "none")


def _authorized(request: Request) -> bool:
    key = config.api_key()
    if not key:
        return _own_device(request)
    supplied = request.headers.get("X-API-Key", "")
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = supplied or auth[7:].strip()
    return bool(supplied) and hmac.compare_digest(supplied, key)


def _needs_auth(path: str) -> bool:
    """/api/transcript, /go, and the whole /api/wl surface."""
    return path in _PROTECTED or path.startswith("/api/wl")


@app.middleware("http")
async def guard(request: Request, call_next):
    ip = _client_ip(request)
    if not _rate_ok(f"g:{ip}", _GLOBAL_LIMIT):
        return JSONResponse(
            {"ok": False, "error": "rate_limited", "message": "Too many requests."},
            status_code=429,
        )
    path = request.url.path
    if config.public_host() and _host(request) == config.public_host():
        # A stranger, whoever they say they are: not even a key gets further than public.py on this name.
        return await anyio.to_thread.run_sync(
            public.reply, request.method, path, request.query_params.get("v", ""), config.public_host(), _public_video,
            limiter=_public_threads)
    if request.method == "POST" and path.startswith("/api/wl/") and data.using_examples(_WL_ROOT):
        return JSONResponse(
            {"ok": False, "error": "sample_data",
             "message": "The board is showing the sample corpus, which is read-only. "
                        "Run `python -m rundown init`, then restart the server."},
            status_code=409,
        )
    if _needs_auth(path):
        if not _authorized(request):
            if not config.api_key():
                return JSONResponse(
                    {"ok": False, "error": "own_devices_only",
                     "message": "Without RUNDOWN_API_KEY this only answers its own machine and your tailnet."},
                    status_code=403,
                )
            return JSONResponse(
                {"ok": False, "error": "unauthorized",
                 "message": "Missing or wrong API key (X-API-Key header)."},
                status_code=401,
            )
        # The 15/min extraction limiter guards the expensive strategy chain only (and the
        # POST that starts it for a pasted link); /api/wl reads are cheap (cached CSV/JSON),
        # so they get auth + the global limiter above but skip this one.
        fetches = path in _PROTECTED or (path == "/api/wl/run" and request.method == "POST")
        if fetches and not _rate_ok(f"x:{ip}", _EXTRACT_LIMIT):
            return JSONResponse(
                {"ok": False, "error": "rate_limited",
                 "message": "Extraction rate limit hit; wait a minute."},
                status_code=429,
            )
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"   # the /static copies of the pages too: a framed one invites a click
    return response


# --- routes -------------------------------------------------------------------


@app.get("/")
def index(request: Request):
    # /?url= starts a summary by itself, which spends Claude usage. When another website sent the
    # visit, mark it &ask=1 so the page waits for a click. Typed, bookmarked and our own say otherwise.
    q = request.query_params
    if "url" in q and "ask" not in q and request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        return RedirectResponse(f"/?{request.url.query}&ask=1", status_code=303)
    # no-cache (not no-store): browser refreshes always revalidate the HTML shell
    # against the server instead of serving a stale copy. /static/* stays cacheable.
    return FileResponse(_STATIC / "index.html", headers=_PAGE_HEADERS)


@app.get("/jobs.js")
def jobs_js():
    """Shared by both pages. Not from /static: a browser may keep an old copy of those."""
    return FileResponse(_STATIC / "jobs.js", media_type="text/javascript", headers=_PAGE_HEADERS)


@app.get("/api/health")
def health():
    return {"ok": True, "auth": bool(config.api_key()), "sample_data": data.using_examples(_WL_ROOT)}


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(
        {
            "name": "Rundown",
            "short_name": "Rundown",
            "description": "YouTube transcripts, and your Watch Later list graded and gisted",
            "start_url": "/wl",  # the home-screen icon opens the list
            "scope": "/",
            "display": "standalone",
            "background_color": "#161412",
            "theme_color": "#161412",
            "icons": [
                {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        },
        media_type="application/manifest+json",
    )


def _saved_transcript(vid: str) -> TranscriptResult | None:
    """The one already in wl/, so that a pasted link needs no YouTube. None: not there, or unreadable."""
    row = _wl_index().get(vid) or {}
    try:
        words = (_WL_ROOT / row["transcript_file"]).read_text(encoding="utf-8").split("\n\n", 1)[1]
    except (KeyError, OSError, IndexError):
        return None
    lines, length, times = [x for x in words.splitlines() if x.strip()], _wl_parse_int(row.get("duration_s")), "estimated"
    try:
        segments = [Segment(at, text) for at, text in
                    json.loads((_WL_ROOT / "details" / f"{vid}.json").read_text(encoding="utf-8"))["segments"]]
        times = "real"
    except (OSError, ValueError, KeyError):
        # Older ones have no times: by place in the text, right to about 10 seconds (watch-later.md).
        total, before, segments = max(1, sum(map(len, lines))), 0, []
        for x in lines:
            segments.append(Segment(before / total * (length or 0), x))
            before += len(x)
    if not segments:
        return None
    return TranscriptResult(
        video_id=vid, url=row.get("url") or f"https://www.youtube.com/watch?v={vid}", strategy="saved",
        language=row.get("language") or "", is_generated={"True": True, "False": False}.get(row.get("generated") or ""),
        title=row.get("title") or "", channel=row.get("channel") or "", upload_date=row.get("upload_date") or "",
        duration=length, segments=segments, notes=[f"saved: from your list, {times} times, YouTube not asked"])


def _do_extract(url: str, strategy: str, lang: str):
    """Shared by /api/transcript and /go. Returns TranscriptResult or Response."""
    try:
        vid = parse_video_id(url)
    except ValueError as e:
        return JSONResponse(
            {"ok": False, "error": "bad_url", "message": str(e)}, status_code=400
        )

    if strategy == "auto" and lang == "en":
        kept = _saved_transcript(vid)
        if kept:
            return kept

    if not _extract_sem.acquire(timeout=90):
        return JSONResponse(
            {"ok": False, "error": "busy",
             "message": "Too many extractions in flight; try again shortly."},
            status_code=503,
        )
    try:
        langs = tuple(dict.fromkeys([lang, "en"]))
        return extract(vid, strategy=strategy, langs=langs)
    except ExtractionError as e:
        return JSONResponse(
            {"ok": False, "error": "extraction_failed",
             "message": "All extraction strategies failed.", "notes": e.notes},
            status_code=502,
        )
    finally:
        _extract_sem.release()


@app.get("/api/transcript")
def api_transcript(url: str, strategy: str = "auto", lang: str = "en"):
    r = _do_extract(url, strategy, lang)
    if isinstance(r, JSONResponse):
        return r
    return {
        "ok": True,
        **r.to_dict(),
        "transcript": r.text,
        "transcript_ts": r.text_with_timestamps,
        "header": build_header(r),
    }


@app.get("/go", response_class=PlainTextResponse)
def go(url: str, prompt: bool = False, timestamps: bool = False,
       strategy: str = "auto", lang: str = "en"):
    """Plain-text endpoint for curl / Apple Shortcuts."""
    r = _do_extract(url, strategy, lang)
    if isinstance(r, JSONResponse):
        return PlainTextResponse(
            f"error: {r.body.decode('utf-8', 'replace')}", status_code=r.status_code
        )
    if prompt:
        return build_prompt(r, timestamps=timestamps)
    return build_output(r, timestamps=timestamps, header=True)


# --- watch later board ---------------------------------------------------------

# <repo>/wl when it exists (your corpus, gitignored), else the read-only
# sample in examples/wl - decided once at startup, so restart after `init`.
# The board reads whatever the wlrun sweep (possibly running right now) is
# writing into wl/.
_WL_ROOT = data.wl_root()
_WL_RATINGS = _WL_ROOT / "ratings.json"
_WL_EVALS = _WL_ROOT / "evals.json"
_WL_GIST_QUEUE = _WL_ROOT / "gist-queue.json"
# Videos no longer on the list (scripts/mark_left.py): {id: {state: removed|gone}}
_WL_LEFT = _WL_ROOT / "left.json"
# rec-elo state (increment 18b) - unlike ratings/evals/gist-queue, Rundown OWNS
# these outright (no other process writes them), so no re-read-under-lock-for-
# concurrent-writer-tolerance is needed - just a lock against Rundown's own
# concurrent requests (endpoints run in a threadpool, see the sync-def note
# below).
_WL_REC_MATCHES = _WL_ROOT / "rec-matches.jsonl"
_WL_REC_ELO = _WL_ROOT / "rec-elo.json"
_WL_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_WL_RATING_LETTERS = {"S", "A", "B", "C", "D"}
_WL_MODE_VALUES = {"watch", "gist"}
_WL_STAGE_VALUES = {"pre", "post"}
_WL_EDITABLE_FIELDS = ("rating", "mode", "stage", "watched", "dropped", "user_score")
_WL_WATCH_NEED_VALUES = {"gist-was-enough", "watch-added", "watch-essential"}
_WL_EVAL_STAR_FIELDS = ("enjoyment", "interest", "utility")
# consumed_via (increment 16): "watched"|"gisted"|"both"|None - how they took the video
# in (the review's two toggles). Part of the same store/endpoint as the star
# fields, not a separate concept.
_WL_CONSUMED_VIA_VALUES = {"watched", "gisted", "both"}
_WL_EVAL_EDITABLE_FIELDS = _WL_EVAL_STAR_FIELDS + ("watch_need", "note", "consumed_via")
# "Has a real eval" for counting purposes deliberately excludes consumed_via
# itself (mirrors the client's own hasEval(), which never looks at it either)
# - a video isn't "evaluated" just because consumed_via got set somehow.
_WL_EVAL_CONTENT_FIELDS = _WL_EVAL_STAR_FIELDS + ("watch_need", "note")
_wl_ratings_lock = threading.Lock()
_wl_evals_lock = threading.Lock()
_wl_queue_lock = threading.Lock()
_wl_cache_lock = threading.Lock()
_wl_cache: tuple | None = None  # (sig, payload) - sig is a tuple of (path, mtime_ns|None)
_wl_gists_cache_lock = threading.Lock()
_wl_gists_cache: tuple | None = None  # (summaries_dir_mtime_ns|None, {video_id: post_dict})
# Guards BOTH rec-matches.jsonl (append) and rec-elo.json (refit + write) -
# one lock because a submission's append-then-refit must not interleave with
# another request's, and Rundown owns both files outright so a single lock
# covering both is simpler than mirroring ratings/evals' two-lock split
# (which exists there because those are TWO independent stores touched by
# unrelated endpoints - rec-matches and rec-elo are only ever touched together).
_wl_rec_lock = threading.Lock()

# Mirrors rundown/static/wl.html's GRADE_MIDPOINT - the 0-100 band midpoint
# used as a last-resort rec-elo prior seed when a consumed video has neither
# a real eval nor a predicted_user trio (see _wl_rec_seed_elo).
_WL_GRADE_MIDPOINT = {"S": 88, "A": 70, "B": 50, "C": 32, "D": 15}


def _wl_parse_int(s: str | None) -> int | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _wl_parse_float(s: str | None) -> float | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _wl_read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _wl_last_by_id(rows: list[dict]) -> dict[str, dict]:
    """Collapse to the last row per video_id, in file order (later rows win)."""
    by_id: dict[str, dict] = {}
    for r in rows:
        vid = (r.get("video_id") or "").strip()
        if vid:
            by_id[vid] = r
    return by_id


def _wl_load_ratings() -> dict:
    try:
        return json.loads(_WL_RATINGS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _wl_load_left() -> dict[str, str]:
    try:
        return {k: v.get("state") for k, v in json.loads(_WL_LEFT.read_text(encoding="utf-8")).items()}
    except (FileNotFoundError, json.JSONDecodeError, AttributeError):
        return {}


def _wl_write_ratings(data: dict) -> None:
    """Atomic write: temp file in the same dir, then os.replace."""
    _WL_RATINGS.parent.mkdir(parents=True, exist_ok=True)
    tmp = _WL_RATINGS.with_name(_WL_RATINGS.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, _WL_RATINGS)


def _wl_load_evals() -> dict:
    try:
        return json.loads(_WL_EVALS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _wl_write_evals(data: dict) -> None:
    """Atomic write: temp file in the same dir, then os.replace - same pattern
    as _wl_write_ratings."""
    _WL_EVALS.parent.mkdir(parents=True, exist_ok=True)
    tmp = _WL_EVALS.with_name(_WL_EVALS.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, _WL_EVALS)


def _wl_load_queue() -> dict:
    """Same schema as scripts/gist_queue.py's own load(): {queue, done,
    skipped} - queue is a LIST of {video_id,title,added_by,status,...}
    entries (front = index 0), not a dict keyed by id. Unknown top-level keys
    (e.g. curated_at, present in the real file) are preserved as-is since this
    loads the whole dict and only ever mutates the "queue" list."""
    try:
        data = json.loads(_WL_GIST_QUEUE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"queue": [], "done": [], "skipped": []}
    except (FileNotFoundError, json.JSONDecodeError):
        return {"queue": [], "done": [], "skipped": []}
    data.setdefault("queue", [])
    data.setdefault("done", [])
    data.setdefault("skipped", [])
    return data


def _wl_write_queue(data: dict) -> None:
    """Atomic write: temp file + os.replace. Mirrors gist_queue.py's own
    save() byte-for-byte (indent=1, no sort_keys, .with_suffix(".json.tmp"))
    so a script run manually against this file sees the same formatting."""
    _WL_GIST_QUEUE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _WL_GIST_QUEUE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, _WL_GIST_QUEUE)


# -- rec-elo state (increment 18b) -------------------------------------------
# rec-matches.jsonl: append-only, one row per PAIRWISE comparison - a ranking
# round of n videos (with ties) writes C(n,2) rows sharing one set_id, see
# rundown/recelo.py's docstring for how they must be scored.
# Reconstructing the weak ordering from these rows (recelo.tiers_from_pairs)
# rather than storing a tier column keeps the pairwise rows the single source
# of truth, so undoing/editing one round needs no separate cache to keep in
# sync.

def _wl_load_rec_matches() -> list[dict]:
    if not _WL_REC_MATCHES.exists():
        return []
    rows = []
    with _WL_REC_MATCHES.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a torn last line (e.g. crash mid-write) is skipped, not fatal
    return rows


def _wl_append_rec_matches(rows: list[dict]) -> None:
    """Append-only - never rewrites existing lines, so no os.replace dance is
    needed here (contrast _wl_rec_matches_delete_set, which DOES rewrite)."""
    _WL_REC_MATCHES.parent.mkdir(parents=True, exist_ok=True)
    with _WL_REC_MATCHES.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True))
            f.write("\n")


def _wl_rec_matches_delete_set(set_id: str) -> int:
    """Rewrites the whole file minus one set_id's rows (undo, increment 18b
    item 3's 'Z' shortcut) - atomic temp-file + os.replace, same pattern as
    every other store here, since this IS a full-file rewrite, unlike the
    append-only path above."""
    rows = _wl_load_rec_matches()
    kept = [r for r in rows if r.get("set_id") != set_id]
    removed = len(rows) - len(kept)
    if removed:
        tmp = _WL_REC_MATCHES.with_name(_WL_REC_MATCHES.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for row in kept:
                f.write(json.dumps(row, sort_keys=True))
                f.write("\n")
        os.replace(tmp, _WL_REC_MATCHES)
    return removed


def _wl_load_rec_elo() -> dict:
    try:
        return json.loads(_WL_REC_ELO.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _wl_write_rec_elo(data: dict) -> None:
    _WL_REC_ELO.parent.mkdir(parents=True, exist_ok=True)
    tmp = _WL_REC_ELO.with_name(_WL_REC_ELO.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, _WL_REC_ELO)


def _wl_set_or_clear(entry: dict, key: str, value) -> None:
    """None clears the field (pop); anything else - including False/0 - is stored
    as-is, so explicit falsy values are distinguishable from "never set"."""
    if value is None:
        entry.pop(key, None)
    else:
        entry[key] = value


def _wl_dir_ids(dir_path: Path, suffix: str) -> set[str]:
    """video_ids present as NNNN-<video_id><suffix> files in dir_path."""
    if not dir_path.is_dir():
        return set()
    out: set[str] = set()
    with os.scandir(dir_path) as entries:  # not iterdir: its is_file() asks the disk about every file (half a second)
        for entry in entries:
            name = entry.name
            if name.endswith(suffix) and "-" in name and entry.is_file():
                out.add(name[: -len(suffix)].split("-", 1)[1])
    return out


# --- gist RATINGS parsing (wl/summaries/*.md -> per-video "post" object) ------
# Real gist files aren't perfectly consistent: most use "## RATINGS" followed
# by a multi-line ```json fence, but some have NO heading directly before the
# fence at all, and at least one predates the "## RATINGS" convention entirely
# and uses bold "**RATINGS**" plus a single-line fence. The heading is
# therefore OPTIONAL here, and the match is anchored to the true end of the
# file (\Z, not $) so it's always the LAST fenced block that's picked up -
# mirrors the equivalent client-side parser in wl.html exactly.
_WL_RATINGS_FENCE_RE = re.compile(
    r"\n{0,2}(?:#{1,6}\s*RATINGS\s*\n+|\*\*RATINGS\*\*\s*\n*)?```json\s*\n?(.*?)```",
    re.IGNORECASE | re.DOTALL,
)
# Fallback used only for the pilot gists that predate explicit expect/watch_why
# keys in the RATINGS json itself - any FUTURE gist writes those keys directly.
_WL_HEADING_LINE_RE = re.compile(r"^(?:#{1,6}\s+\S.*|\*\*[^*\n]+\*\*\s*)$", re.MULTILINE)
# No trailing $ here (unlike _WL_HEADING_LINE_RE above) - at least one real
# file writes "**WATCH VERDICT**: Unnecessary. ..." with the verdict text
# starting inline on the SAME line as the heading, rather than the heading
# alone on its own line followed by a blank line and then the text.
_WL_WATCH_VERDICT_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s*WATCH VERDICT\s*:?\s*|\*\*WATCH VERDICT\*\*\s*:?\s*)",
    re.IGNORECASE | re.MULTILINE,
)
# Words that commonly precede a period without ending a sentence, so a naive
# split on "." doesn't fire mid-abbreviation ("Dr.", "vs.") or mid-initial.
_WL_ABBREVIATIONS = {
    "dr", "mr", "mrs", "ms", "vs", "approx", "eg", "ie", "etc", "no", "vol",
    "st", "jr", "sr", "prof", "capt", "gen", "sen", "rep", "gov", "inc", "co",
}


def _wl_first_substantial_sentence(text: str) -> str | None:
    """First sentence with more than 2 words, ending at the first "real"
    sentence-ending punctuation. Skips periods that are actually a decimal
    point (digit right after), an abbreviation, or a single initial (both
    checked against the word immediately before the period) - otherwise
    "29.4 lbs" or "Dr. Smith" would be mistaken for sentence boundaries. Also
    skips a bare one/two-word verdict lead-in ("Unnecessary.") in WATCH
    VERDICT sections, favoring the fuller explanation that follows it."""
    flat = " ".join(text.split())
    if not flat:
        return None
    start = 0
    for m in re.finditer(r"[.!?]", flat):
        pos = m.start()
        if m.group(0) == ".":
            nxt = flat[pos + 1: pos + 2]
            if nxt.isdigit():
                continue  # decimal point, e.g. "29.4"
            before = flat[:pos]
            wm = re.search(r"([A-Za-z]+)$", before)
            if wm and (len(wm.group(1)) == 1 or wm.group(1).lower() in _WL_ABBREVIATIONS):
                continue  # abbreviation or initial, not a real sentence end
        candidate = flat[start: pos + 1].strip()
        if len(candidate.split()) > 2:
            return candidate
        # Short candidate (e.g. a bare "Unnecessary." verdict lead-in) -
        # skipped, and the NEXT candidate starts fresh after it rather than
        # re-including it (otherwise the skipped fragment would just get
        # silently re-prepended onto whatever sentence follows it).
        start = pos + 1
    tail = flat[start:].strip()
    return tail or flat


def _wl_fallback_expect(text: str) -> str | None:
    """First non-heading sentence of the file - the description right after
    the "**Title** - Channel . Duration . WPM" byline line."""
    parts = text.split("\n", 1)
    body = parts[1].lstrip("\n") if len(parts) > 1 else ""
    m = _WL_HEADING_LINE_RE.search(body)
    lead = body[: m.start()] if m else body
    return _wl_first_substantial_sentence(lead)


def _wl_fallback_watch_why(text: str) -> str | None:
    """First sentence of the WATCH VERDICT section, truncated to 70 chars."""
    m = _WL_WATCH_VERDICT_HEADING_RE.search(text)
    if not m:
        return None
    rest = text[m.end():]
    nxt = _WL_HEADING_LINE_RE.search(rest)
    section = rest[: nxt.start()] if nxt else rest
    sentence = _wl_first_substantial_sentence(section)
    return sentence[:70] if sentence else None


def _wl_parse_gist_post(text: str) -> dict | None:
    """Extracts the trailing fenced ```json RATINGS block and shapes it into
    the client's "post" object. Returns None on ANY failure (missing fence,
    malformed json, unexpected shape) - a gist that fails to parse just has no
    "post" data merged into the payload, never a 500.

    Takes the LAST fence match, not "search()"'s first: the mass-production
    pipeline occasionally leaks trailing tool-call artifacts (literal
    "</content></invoke>" text) after the closing fence, which broke an
    earlier \\Z (true-end-of-string) anchor here entirely. Not anchoring to
    the end at all and instead preferring the last match is robust to both
    that trailing garbage AND the hypothetical case of an earlier, unrelated
    fenced block appearing before the real RATINGS one."""
    try:
        matches = list(_WL_RATINGS_FENCE_RE.finditer(text))
        if not matches:
            return None
        m = matches[-1]
        raw = json.loads(m.group(1).strip())
        if not isinstance(raw, dict):
            return None

        pu_raw = raw.get("predicted_user")
        if not isinstance(pu_raw, dict):
            pu_raw = {}
        predicted_user = {
            "enjoyment": pu_raw.get("enjoyment"),
            "interest": pu_raw.get("interest"),
            "utility": pu_raw.get("utility"),
        }

        purpose = raw.get("purpose")
        if not isinstance(purpose, list):
            purpose = []

        expect = raw.get("expect") or _wl_fallback_expect(text)
        watch_why = raw.get("watch_why") or _wl_fallback_watch_why(text)

        # Time-saved stat (increment 22 item 3, the salvage from the deleted
        # WATCH VERDICT prose section): read_min from the gist BODY's own
        # word count only - everything before the LAST (RATINGS) fence match,
        # so neither the json block itself nor any trailing tool-call
        # artifact garbage after it (see this function's docstring) inflates
        # the estimate. 230 wpm is a standard adult silent-reading rate.
        # saved_min needs this video's duration_s, which isn't known here -
        # finished in _wl_build_payload, which has both this dict and the
        # row's duration_s in scope.
        body_word_count = len(text[:m.start()].split())
        read_min = round(body_word_count / 230) if body_word_count else 0

        return {
            "grade": raw.get("post_grade"),
            "mode": raw.get("post_mode"),
            "watch_need": raw.get("watch_need"),
            "watch_why": watch_why,
            "watch_whole": raw.get("watch_whole") is True,
            "expect": expect,
            "claude_interest": raw.get("claude_interest"),
            "claude_score": raw.get("claude_score"),
            # How good it is for the reader, 0-100: what the grade is cut from, and the order inside one.
            "score": raw.get("reader_score"),
            "predicted_user": predicted_user,
            "purpose": purpose,
            "confidence": raw.get("confidence"),
            "read_min": read_min,
            # Optional (increment 22): overturn/worth-the-time reasoning for
            # long videos, salvaged from the same deleted section. Absent on
            # nearly all of the 435 already-stripped gists for now - None,
            # never an empty string, so the client's truthy check is simple.
            "verdict_note": raw.get("verdict_note") or None,
            # As written; checked against the video's length in _wl_build_payload.
            "watch_parts": raw.get("watch_parts"),
            "title_delivers": raw.get("title_delivers") if raw.get("title_delivers") in ("partly", "no") else None,
            "title_answer": str(raw.get("title_answer") or "")[:300] if raw.get("title_delivers") in ("partly", "no") else None,
        }
    except Exception:
        return None


def _wl_load_gist_posts() -> dict[str, dict]:
    """Parses every wl/summaries/*.md file's RATINGS block once, cached on the
    summaries directory's own mtime - same pattern _wl_sig() already relies on
    for has_gist membership (a dir's mtime changes when files are added inside
    it, which is the scenario that matters here: new gists appearing)."""
    global _wl_gists_cache
    summaries_dir = _WL_ROOT / "summaries"
    try:
        mtime = summaries_dir.stat().st_mtime_ns
    except FileNotFoundError:
        mtime = None

    with _wl_gists_cache_lock:
        if _wl_gists_cache is not None and _wl_gists_cache[0] == mtime:
            return _wl_gists_cache[1]

        posts: dict[str, dict] = {}
        if summaries_dir.is_dir():
            for entry in summaries_dir.iterdir():
                name = entry.name
                if not (entry.is_file() and name.endswith(".md") and "-" in name):
                    continue
                vid = name[: -len(".md")].split("-", 1)[1]
                try:
                    text = entry.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                post = _wl_parse_gist_post(text)
                if post is not None:
                    posts[vid] = post

        _wl_gists_cache = (mtime, posts)
        return posts


def _wl_effective_grade_row(grade, has_gist, post, rating):
    """Mirrors wl.html's effectiveGrade/agentGrade: user rating wins, else
    post-gist verdict, else pre-gist tiers.csv grade. Used as the discrete
    S/A/B/C/D BAND for rec-elo's select_set fencing (recelo.BAND_ORDER)."""
    if rating:
        return rating
    if has_gist and post and post.get("grade"):
        return post["grade"]
    return grade


def _wl_rec_seed_elo(eval_obj, post, effective_grade):
    """Prior seed for the rec-elo fit (recelo.PRIOR_SD centres on this): a
    real eval average, else a calibrated predicted-trio average, else the
    pre-grade band midpoint, else neutral - see rundown/recelo.py's docstring.
    Also used as the fallback DISPLAY value (see
    _wl_build_payload) for a consumed video no fit has processed yet -
    exactly what fit_scores would give it anyway (a video with zero
    comparisons lands exactly on its seed)."""
    star_vals = [eval_obj.get(f) for f in _WL_EVAL_STAR_FIELDS if eval_obj.get(f) is not None]
    if star_vals:
        return recelo.seed_from_1to5(sum(star_vals) / len(star_vals))
    predicted = (post or {}).get("predicted_user") or {}
    pred_vals = [predicted.get(f) for f in _WL_EVAL_STAR_FIELDS if predicted.get(f) is not None]
    if pred_vals:
        return recelo.seed_from_1to5(sum(pred_vals) / len(pred_vals))
    if effective_grade and effective_grade in _WL_GRADE_MIDPOINT:
        return recelo.seed_from_0to100(_WL_GRADE_MIDPOINT[effective_grade])
    return recelo.DEFAULT_SEED_ELO


def _wl_refit_rec_elo(videos: list[dict]) -> dict:
    """Rebuilds rec-elo.json from the FULL rec-matches.jsonl history plus the
    current consumed universe's seeds - an order-independent refit, not an
    incremental update (see rundown/recelo.py's module docstring for why).
    Runs over every CURRENTLY consumed video (not just ones that have been
    compared), so a video with zero comparisons still gets a real entry
    (exactly its seed, per the model's own guarantee) the moment it enters
    the pool - callers must hold _wl_rec_lock.
    """
    consumed = [v for v in videos if v.get("watched")]
    video_ids = [v["id"] for v in consumed]
    seeds = [
        _wl_rec_seed_elo(v["eval"], v["post"], _wl_effective_grade_row(v["grade"], v["has_gist"], v["post"], v["rating"]))
        for v in consumed
    ]

    rows = _wl_load_rec_matches()
    by_set: dict[str, list] = {}
    for row in rows:
        by_set.setdefault(row.get("set_id"), []).append(
            (row.get("winner_id"), row.get("loser_id"), bool(row.get("is_tie")))
        )

    all_sets, all_pairs = [], []
    for set_rows in by_set.values():
        tiers = recelo.tiers_from_pairs(set_rows)
        sets, pairs = recelo.decompose_ranking(tiers)
        all_sets.extend(sets)
        all_pairs.extend(pairs)

    fit = recelo.fit_scores(video_ids, seeds, pairs=all_pairs, sets=all_sets)
    data = {vid: {"elo": fit.scores[vid], "sigma": fit.sigmas[vid]} for vid in video_ids}
    _wl_write_rec_elo(data)
    return data


def _wl_rec_match_counts() -> dict[str, int]:
    """How many recorded rounds each video has actually been ranked in -
    "placed" vs "unplaced" (increment 19) needs this; rec-elo.json alone
    doesn't carry it (every consumed video gets an entry there the moment
    it's consumed, matched or not - see _wl_refit_rec_elo)."""
    counts: dict[str, int] = {}
    for row in _wl_load_rec_matches():
        for key in ("winner_id", "loser_id"):
            vid = row.get(key)
            if vid:
                counts[vid] = counts.get(vid, 0) + 1
    return counts


# Anchor priority for rank-set selection (increment 19 item 3). Pool
# membership alone does NOT steer selection, and sigma cannot discriminate on
# a thin corpus (a video with 0 rounds and one with 3 differ by ~1 Elo of posterior
# width), so an explicit priority signal is required or the boundary-hunting
# fill logic over-picks already-served videos). Three tiers, STRICTLY
# ordered by priority value (recelo.PRIORITY_WEIGHT=250 per point, so even
# the smallest gap here - 2.0 vs 1.0 vs 0.5 vs 0.0 - dwarfs any real sigma
# difference, ~50-105 Elo):
#   (a) zero recorded matches ("unplaced") - never looked at at all.
#   (b) matches>0 but sigma still above the settle threshold ("unsettled").
#   (c) a small 12% trickle of already-SETTLED videos, drawn from those
#       sitting closest to their own band boundary - keeps a settled video
#       from becoming permanently unfalsifiable.
_WL_REC_SETTLE_THRESHOLD = 0.85 * recelo.PRIOR_SD * recelo.ELO_PER_LOGIT  # ~88.6 Elo
_WL_REC_SPOT_CHECK_RATE = 0.12
_WL_REC_PRIORITY_UNPLACED = 2.0
_WL_REC_PRIORITY_UNSETTLED = 1.0
_WL_REC_PRIORITY_SPOT_CHECK = 0.5


def _wl_rec_priority(consumed: list[dict], match_counts: dict[str, int]) -> list[float]:
    """Priority array parallel to `consumed`, per the three-tier scheme above."""
    prio = [0.0] * len(consumed)
    settled_idx = []
    for i, v in enumerate(consumed):
        mc = match_counts.get(v["id"], 0)
        sigma = v.get("rec_sigma")
        if mc == 0:
            prio[i] = _WL_REC_PRIORITY_UNPLACED
        elif sigma is None or sigma > _WL_REC_SETTLE_THRESHOLD:
            prio[i] = _WL_REC_PRIORITY_UNSETTLED
        else:
            settled_idx.append(i)

    if settled_idx:
        def _abs_margin(i):
            v = consumed[i]
            band = _wl_effective_grade_row(v["grade"], v["has_gist"], v["post"], v["rating"])
            margin = recelo.boundary_margin(v.get("rec_elo"), band)
            return abs(margin) if margin is not None else float("inf")

        settled_idx.sort(key=_abs_margin)
        n_trickle = max(1, round(len(settled_idx) * _WL_REC_SPOT_CHECK_RATE))
        for i in settled_idx[:n_trickle]:
            prio[i] = _WL_REC_PRIORITY_SPOT_CHECK
    return prio


def _wl_is_unplaced_or_unsettled(v: dict, match_counts: dict[str, int]) -> bool:
    """"Needs placement" (increment 19 item 4's "N to place" badge) - tiers
    (a)+(b) of the priority scheme above, i.e. everything EXCEPT settled
    videos and the settled spot-check trickle (the trickle is a light nudge,
    not something the user should feel is "still owed" a placement)."""
    mc = match_counts.get(v["id"], 0)
    if mc == 0:
        return True
    sigma = v.get("rec_sigma")
    return sigma is None or sigma > _WL_REC_SETTLE_THRESHOLD


def _wl_index() -> dict[str, dict]:
    enriched = _WL_ROOT / "index_enriched.csv"
    return _wl_last_by_id(_wl_read_csv(enriched if enriched.exists() else _WL_ROOT / "index.csv"))


def _wl_sig() -> tuple:
    paths = (
        _WL_ROOT / "index_enriched.csv", _WL_ROOT / "index.csv", _WL_ROOT / "tiers.csv",
        _WL_RATINGS, _WL_EVALS, _WL_GIST_QUEUE, _WL_ROOT / "summaries", _WL_ROOT / "excerpts",
        _WL_REC_ELO, _WL_REC_MATCHES, _WL_LEFT,
        _WL_ROOT / "leaving.json", _WL_ROOT / "cleared.json", _WL_ROOT / "tags.json", _WL_ROOT / "saved.json",
        _WL_ROOT / "pages", _WL_ROOT / "review.json", _WL_ROOT / "tag-list.json", _WL_ROOT / "tag-icons.json", _WL_ROOT / "watch-whole.json",
    )
    sig = []
    for p in paths:
        try:
            sig.append((str(p), p.stat().st_mtime_ns))
        except FileNotFoundError:
            sig.append((str(p), None))
    return tuple(sig)


def _wl_build_payload() -> dict:
    tiers_path = _WL_ROOT / "tiers.csv"
    videos_by_id = _wl_index()
    tiers_by_id = _wl_last_by_id(_wl_read_csv(tiers_path))
    with _wl_ratings_lock:  # Windows can't replace a file while it is being read: a save would fail
        ratings = _wl_load_ratings()
    with _wl_evals_lock:
        evals = _wl_load_evals()
    gist_ids = _wl_dir_ids(_WL_ROOT / "summaries", ".md")
    excerpt_ids = _wl_dir_ids(_WL_ROOT / "excerpts", ".txt")
    gist_posts = _wl_load_gist_posts()
    try:  # watch-the-whole-thing, for summaries written before the verdict said so: {video id: why}
        watch_whole = set(json.loads((_WL_ROOT / "watch-whole.json").read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError):
        watch_whole = set()
    queue_data = _wl_load_queue()
    queued_ids = {
        e.get("video_id") for e in queue_data.get("queue", [])
        if e.get("status") == "pending" and e.get("video_id")
    }
    rec_elo_map = _wl_load_rec_elo()
    rec_match_counts = _wl_rec_match_counts()
    left = _wl_load_left()
    going, cleared, off_list, review = {}, {}, set(left), set()
    try:
        off_list |= saved.off_list(saved.load(_WL_ROOT))
        going = leaving.states(_WL_ROOT, ratings, off_list)
        cleared = leaving.load(_WL_ROOT, "cleared.json")
        review = leaving.to_review(_WL_ROOT)
    except (OSError, ValueError, KeyError) as e:  # a damaged side file must not take the board down
        print(f"clear out not available: {type(e).__name__}: {e}")
    tags, shelves = {}, {}
    try:
        tags = leaving.tags(_WL_ROOT)
        # tag-list.json {shelf: {tag: what it covers}}, by hand: the Topics tab needs the names
        shelves = {shelf: list(named) for shelf, named in leaving.load(_WL_ROOT, "tag-list.json").items()}
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(f"topics not available: {type(e).__name__}: {e}")
    tag_icons = {}
    try:  # tag-icons.json {tag: {icon, svg}}, by hand: a damaged one costs the icons, not the topics
        tag_icons = {tag: str(icon["svg"]) for tag, icon in leaving.load(_WL_ROOT, "tag-icons.json").items()}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print(f"topic icons not available: {type(e).__name__}: {e}")

    videos = []
    by_status: dict[str, int] = {}
    by_grade: dict[str, int] = {}
    by_mode: dict[str, int] = {}
    rated = 0
    watched_total = 0
    gisted = 0
    evaluated = 0
    backfill = 0
    queued_count = 0

    for vid, row in videos_by_id.items():
        status = row.get("status") or ""
        by_status[status] = by_status.get(status, 0) + 1

        # tiers.csv: video_id,grade,mode,score,reason,pitch,confidence - the agent verdict.
        agent_row = tiers_by_id.get(vid) or {}
        grade = (agent_row.get("grade") or "").strip() or None
        mode = (agent_row.get("mode") or "").strip() or None
        if grade:
            by_grade[grade] = by_grade.get(grade, 0) + 1
        if mode:
            by_mode[mode] = by_mode.get(mode, 0) + 1

        rating_entry = ratings.get(vid) or {}
        rating = rating_entry.get("rating") or None
        user_mode = rating_entry.get("mode") or None
        stage = rating_entry.get("stage") or None
        watched = rating_entry.get("watched") is True
        # user_score is stored as a real JSON number (not a CSV string), so it
        # comes back from ratings.json already numeric - no parsing needed.
        user_score = rating_entry.get("user_score")
        if not isinstance(user_score, (int, float)):
            user_score = None
        if rating:
            rated += 1
        if watched:
            watched_total += 1

        has_gist = vid in gist_ids
        if has_gist:
            gisted += 1

        eval_entry = evals.get(vid) or {}
        eval_obj = {field: eval_entry.get(field) for field in _WL_EVAL_EDITABLE_FIELDS}
        if any(f in eval_entry for f in _WL_EVAL_CONTENT_FIELDS):
            evaluated += 1
            # Backfill (increment 16 item 4): a real eval exists from before
            # consumed_via existed - a temporary pill lists these until each
            # one is re-saved through the dual-save flow.
            if not eval_entry.get("consumed_via"):
                backfill += 1

        is_queued = vid in queued_ids
        if is_queued:
            queued_count += 1

        duration_s = _wl_parse_int(row.get("duration_s"))
        words = _wl_parse_int(row.get("words"))
        wpm = None
        if words and words > 0 and duration_s and duration_s > 0:
            wpm = round(words / (duration_s / 60), 1)

        # Time-saved stat, part 2 (increment 22 item 3): read_min came from
        # _wl_parse_gist_post (cached, no duration_s in scope there);
        # saved_min is finished here, on a COPY - never mutating the shared
        # gist_posts cache dict in place, since it's reused across every
        # request until the summaries dir's mtime changes.
        post_for_vid = gist_posts.get(vid)
        if post_for_vid is not None:
            post_for_vid = dict(post_for_vid)
            read_min = post_for_vid.get("read_min")
            # All of it or nothing: the summary stays, no stretch stands for the video (owner, 2026-12-24).
            if vid in watch_whole:
                post_for_vid["watch_whole"] = True
            if post_for_vid.get("watch_whole"):
                # What it said under another verdict argues against this one.
                if post_for_vid.get("watch_need") != "essential":
                    post_for_vid["verdict_note"] = None
                if post_for_vid.get("watch_need") == "unnecessary":
                    post_for_vid["watch_why"] = ""
                post_for_vid["watch_need"], post_for_vid["mode"] = "essential", "watch"
            post_for_vid["watch_parts"] = (
                clean_parts(post_for_vid.get("watch_parts"), duration_s)[0]
                if post_for_vid.get("watch_need") in ("adds", "essential")  # else nothing to see
                and not post_for_vid.get("watch_whole") else []
            )
            post_for_vid["saved_min"] = (
                max(0, round(duration_s / 60) - read_min)
                if read_min is not None and duration_s and duration_s > 0
                else None
            )

        # rec-elo (increment 18b) - only meaningful for consumed videos (the
        # Compare pool). rec_elo is always present once watched (falls back
        # to the seed a fit would give it anyway if no fit has run since);
        # rec_sigma stays null until an actual fit has processed this video,
        # so the client can tell "just a guess" from "backed by comparisons".
        rec_elo = rec_sigma = None
        rec_matches = 0
        if watched:
            rec_entry = rec_elo_map.get(vid)
            if rec_entry:
                rec_elo = rec_entry.get("elo")
                rec_sigma = rec_entry.get("sigma")
            else:
                eff_grade = _wl_effective_grade_row(grade, has_gist, post_for_vid, rating)
                rec_elo = _wl_rec_seed_elo(eval_obj, post_for_vid, eff_grade)
            # "Placed" count (increment 19 item 4) - how many rounds this
            # video has actually been ranked in, regardless of whether a fit
            # has run since (rec_elo_map itself never goes stale here since
            # every match submission refits immediately).
            rec_matches = rec_match_counts.get(vid, 0)

        videos.append({
            "rank": _wl_parse_int(row.get("wl_rank")) or 0,
            "id": vid,
            "title": row.get("title") or "",
            "channel": row.get("channel") or "",
            "upload_date": row.get("upload_date") or "",
            "inferred_added": row.get("inferred_added") or "",
            "sought_out": row.get("sought_out") or "",
            "duration_s": duration_s,
            "words": words,
            "wpm": wpm,
            "status": status,
            # "removed" (owner took it off Watch Later) | "gone" (private/deleted) | None
            "left": left.get(vid),
            # on its way off YouTube's list (leaving.py): "staged" | "confirmed" | "kept" | "removed" | None
            "leaving": going.get(vid),
            "on_list": vid not in off_list and going.get(vid) != "removed",
            "tags": tags.get(vid, []),
            "review": vid in review,  # still to be gone through (Clear out)
            "hints": row.get("hints") or "",
            # agent verdict (tiers.csv), None until tiering has run for this video
            "grade": grade,
            "mode": mode,
            "score": _wl_parse_int(agent_row.get("score")),
            "reason": agent_row.get("reason") or "",
            "pitch": agent_row.get("pitch") or "",
            "confidence": _wl_parse_float(agent_row.get("confidence")),
            # user overrides (ratings.json) - effective grade/mode = these else the agent's
            "rating": rating,
            # the guess they made before reading, once a verdict has replaced it
            "pre_rating": rating_entry.get("pre_rating") or None,
            "user_mode": user_mode,
            "stage": stage,
            "watched": watched,
            "dropped": rating_entry.get("dropped") is True,
            "user_score": user_score,
            "has_gist": has_gist,
            "has_excerpt": vid in excerpt_ids,
            # gist evaluation (evals.json) - always a full {5 keys} object, null
            # sub-fields when unset, so the client never has to null-check v.eval
            # itself before drilling into a field.
            "eval": eval_obj,
            # post-gist verdict, parsed from the gist's own RATINGS json block
            # (wl/summaries/*.md) - None until gisted, or if the file failed to
            # parse. Prefer this over the pre-gist tiers.csv verdict wherever a
            # gist exists (see wl.html's agentGrade/agentScore). post_for_vid
            # is gist_posts[vid] plus this video's own saved_min merged in
            # (see above) - never the raw cached dict.
            "post": post_for_vid,
            # true only while a PENDING entry for this id exists in
            # wl/gist-queue.json (done/skipped entries don't count).
            "queued": is_queued,
            # rec-elo (increment 18b) - null unless watched; see above.
            "rec_elo": rec_elo,
            "rec_sigma": rec_sigma,
            # Placement count (increment 19) - 0 unless watched.
            "rec_matches": rec_matches,
        })

    videos.sort(key=lambda v: v["rank"])
    counts = {
        "total": len(videos), "by_status": by_status, "rated": rated, "watched": watched_total,
        "gists": gisted, "evaluated": evaluated, "backfill": backfill, "queued": queued_count,
    }
    if tiers_path.exists():
        # Agent-value breakdowns only - once tiers.csv exists, even a mid-sweep partial file.
        counts["by_grade"] = by_grade
        counts["by_mode"] = by_mode
    return {"ok": True, "videos": videos, "counts": counts, "cleared": cleared, "shelves": shelves, "tag_icons": tag_icons,
            "public_host": config.public_host(),
            "pages": sorted(p.stem for p in (_WL_ROOT / "pages").glob("*.json"))}


def _wl_payload() -> dict:
    global _wl_cache
    sig = _wl_sig()
    with _wl_cache_lock:
        if _wl_cache is not None and _wl_cache[0] == sig:
            return _wl_cache[1]
        payload = _wl_build_payload()
        _wl_cache = (sig, payload)
        return payload


class _WlRateBody(BaseModel):
    video_id: str
    rating: str | None = None
    mode: str | None = None
    stage: str | None = None
    watched: bool | None = None
    dropped: bool | None = None  # "Not for me": hidden, not watched, says nothing about the grade
    user_score: float | None = None


class _WlEvalBody(BaseModel):
    video_id: str
    # float (increment 17 item D): the Consumed studio's drag-to-reorder
    # writes fractional midpoints between neighbors' values; the star-button
    # eval form UI itself only ever produces clean integers, so this is a
    # widening (accepts everything the old int did, plus fractions from the
    # one new write path) - see the 1.0-5.0 range check below.
    enjoyment: float | None = None
    interest: float | None = None
    utility: float | None = None
    watch_need: str | None = None
    note: str | None = None
    # watched:true is the Finish button; saving an eval alone never marks it done.
    # Sent in the SAME request as the eval fields (one round trip, two stores
    # updated together) rather than a follow-up /api/wl/rate call.
    # Set-only by design - only True does anything below; this endpoint never
    # CLEARS watched (that stays the scorecard's separate "mark consumed"
    # toggle's job, via the existing /api/wl/rate watched field).
    watched: bool | None = None
    # consumed_via (increment 16): "watched"|"gisted"|"both"|None - null clears (used
    # by nothing today, but symmetric with every other editable field here).
    consumed_via: str | None = None


class _WlQueueBody(BaseModel):
    video_id: str
    queued: bool | None  # required (no default) - true or explicit null, never omitted


class _WlShownBody(BaseModel):
    passed: list[str] = []
    opened: str | None = None
    shuffle: bool = False


class _WlLeavingBody(BaseModel):
    ids: list[str]
    state: str | None   # required: confirmed, kept, or an explicit null (no answer)


class _WlLeftBody(BaseModel):
    id: str


class _WlReviewBody(BaseModel):
    video_id: str
    keep: bool | None  # required: true, or an explicit null to take it back


class _WlClearBody(BaseModel):
    topic: str
    answer: str | None  # all, best, none, or an explicit null to take it back
    ids: list[str] = []  # the videos it hides, or brings back


class _WlRankSetResultBody(BaseModel):
    # Best first; ids sharing a sublist are tied. The client sends the weak
    # ordering as placed - the server expands it into C(n,2) pairwise rows
    # (see wl_rank_set_result).
    tiers: list[list[str]]


class _WlRankSetUndoBody(BaseModel):
    set_id: str


@app.get("/wl")
def wl_page():
    return FileResponse(_STATIC / "wl.html", headers=_PAGE_HEADERS)


@app.get("/api/wl/list")
def wl_list():
    return _wl_payload()


@app.on_event("startup")
def _warm_search():
    search.warm(_WL_ROOT)


@app.on_event("startup")
def _finish_saves():
    if not data.using_examples(_WL_ROOT):
        saved.then = _summarize_saved   # a shared link gets its summary as soon as the transcript is in
        try:
            saved.start(_WL_ROOT)
        except (OSError, ValueError, KeyError) as e:  # a damaged saved.json must not keep the board down
            print(f"saved videos not picked up: {type(e).__name__}: {e}")


def _summarize_saved(root: Path, vid: str) -> None:
    entry = _wl_load_ratings().get(vid) or {}
    if not (entry.get("dropped") or entry.get("watched")):
        summarize.queue(root, vid)


@app.get("/api/wl/save", response_class=PlainTextResponse)
def wl_save(url: str = ""):
    """Put a video on the list from a phone's share button. Answers in words, for a notification.

    A GET, so the Shortcut is one plain action; `guard` still turns away other websites."""
    def say(text: str, status: int = 200):
        return PlainTextResponse(text, status_code=status, headers={"Cache-Control": "no-store"})

    if data.using_examples(_WL_ROOT):
        return say("Not saved: this is the sample list. Run `python -m rundown init` first.", 409)
    try:
        vid = parse_video_id(url)
    except ValueError:
        return say("Not saved: that isn't a link to a YouTube video.", 400)
    known = next((v for v in _wl_payload()["videos"] if v["id"] == vid), None)
    if known:
        where = ("under Done" if known["watched"] else
                 "marked Not for me" if known["dropped"] else "on your list")
        return say(f"Already {where}: {known['title'] or vid}")
    try:
        title = saved.add(_WL_ROOT, vid)
    except Exception as e:  # noqa: BLE001 - the phone must hear that it didn't work
        print(f"save {vid}: {type(e).__name__}: {e}")
        return say("Not saved: Rundown couldn't write its list. Try again.", 500)
    return say(f"Saved: {title}" if title else "Saved. The title comes with the transcript.")


class _WlSyncBody(BaseModel):
    ids: list[str] = []
    end: bool = False
    error: str = ""
    throttled: bool = False


@app.post("/api/wl/sync/due")
def wl_sync_due():
    """The extension asks before it reads YouTube's list (wlsync.py)."""
    return {"ok": True, "due": wlsync.due(_WL_ROOT)}


@app.post("/api/wl/sync")
def wl_sync(body: _WlSyncBody):
    """What the extension read off Watch Later, or why it couldn't."""
    if body.error:
        wlsync.fail(_WL_ROOT, body.error, quiet=body.throttled)
        return {"ok": True}
    if not body.ids or len(body.ids) > 6000 or not all(_WL_VIDEO_ID_RE.match(v) for v in body.ids):
        wlsync.fail(_WL_ROOT, "what was read off the list isn't video ids")
        return JSONResponse({"ok": False, "error": "bad_ids", "message": "not a list of video ids"}, status_code=400)
    return wlsync.take(_WL_ROOT, body.ids, body.end)


@app.get("/api/wl/sync")
def wl_sync_state():
    return {"ok": True, **wlsync.report(_WL_ROOT)}


@app.get("/api/wl/leaving/next")
def wl_leaving_next():
    """The videos the extension may take off Watch Later: those the owner finished and graded, or said Remove for. It asks again
    after each one, so a "Don't remove" counts up to its turn. None while YouTube is being left alone."""
    going = [] if wlsync.quiet(_WL_ROOT) else [v["id"] for v in _wl_payload()["videos"] if v["leaving"] == "confirmed"]
    return {"ok": True, "ids": going}


@app.post("/api/wl/leaving/done")
def wl_leaving_done(body: _WlLeftBody):
    """The extension: YouTube says this one is off the list."""
    if not any(v["id"] == body.id and v["leaving"] == "confirmed" for v in _wl_payload()["videos"]):
        return JSONResponse({"ok": False, "error": "not_confirmed", "message": "that video wasn't to be removed"},
                            status_code=409)
    leaving.decide(_WL_ROOT, [body.id], "removed")
    return {"ok": True}


class _WlRunBody(BaseModel):
    url: str
    strategy: str = "auto"


def _run_says(vid: str, state: str, message: str = "", index: dict | None = None) -> dict:
    row = (index or _wl_index()).get(vid) or {}
    return {"ok": True, "id": vid, "state": state, "message": message, "title": row.get("title") or "",
            "transcript": row.get("status") == "ok" and bool(row.get("transcript_file"))}


def _fetch_for_summary(vid: str, strategy: str) -> str:
    """Transcript into wl/. Returns why there will be no summary, or ""."""
    fetched = _do_extract(vid, strategy, "en")
    if isinstance(fetched, JSONResponse):
        said = json.loads(fetched.body)
        return " ".join(["No transcript.", *(said.get("notes") or [said["message"]])[-1:]])
    saved.keep(_WL_ROOT, fetched)
    return summarize.why_not(_WL_ROOT, _wl_index().get(vid) or {})


@app.post("/api/wl/run")
def wl_run(body: _WlRunBody):
    """A pasted link, end to end. Always answers at once, the work goes on behind it; GET says how it went."""
    try:
        vid = parse_video_id(body.url)
    except ValueError as e:
        return JSONResponse({"ok": False, "error": "bad_url", "message": str(e)}, status_code=400)
    state, _ = summarize.state(_WL_ROOT, vid)
    if state in ("done", "writing", "fetching"):
        return _run_says(vid, state)
    row = _wl_index().get(vid) or {}
    if row.get("status") != "ok" or not row.get("transcript_file"):
        summarize.ask(_WL_ROOT, vid, lambda: _fetch_for_summary(vid, body.strategy))
        return _run_says(vid, "fetching")
    why = summarize.why_not(_WL_ROOT, row)
    if why:
        return _run_says(vid, "failed", why)
    summarize.queue(_WL_ROOT, vid)
    return _run_says(vid, "writing")


@app.get("/api/wl/run")
def wl_run_state(id: list[str] = Query()):
    """How the asked-for videos are doing, all in one call: one each would run into the rate limit."""
    if not all(_WL_VIDEO_ID_RE.match(vid) for vid in id):
        return JSONResponse({"ok": False, "error": "bad_id", "message": "not a video id"}, status_code=400)
    index = _wl_index()
    return {"ok": True, "jobs": [
        _run_says(vid, *summarize.state(_WL_ROOT, vid), index=index) for vid in id]}


def _note_event(vid: str, what: str | None, instead_of: set[str] = frozenset()) -> None:
    try:
        shown.log(_WL_ROOT, vid, what, instead_of=instead_of)
    except OSError as e:  # the save itself went through
        print(f"event not kept: {e}")


@app.post("/api/wl/rate")
def wl_rate(body: _WlRateBody):
    vid = body.video_id or ""
    if not _WL_VIDEO_ID_RE.match(vid):
        return JSONResponse(
            {"ok": False, "error": "bad_id", "message": "video_id must be an 11-char id"},
            status_code=400,
        )

    # All editable fields are Optional with a None default, so "omitted" and "sent
    # as null" are indistinguishable via attribute access alone - model_fields_set
    # tells us which keys the client actually sent, null or not.
    fields_set = body.model_fields_set
    present = {f for f in _WL_EDITABLE_FIELDS if f in fields_set}
    if not present:
        return JSONResponse(
            {"ok": False, "error": "bad_body",
             "message": "at least one of rating/mode/stage/watched/dropped/user_score must be present"},
            status_code=400,
        )
    if "rating" in present and body.rating is not None and body.rating not in _WL_RATING_LETTERS:
        return JSONResponse(
            {"ok": False, "error": "bad_rating", "message": "rating must be S/A/B/C/D or null"},
            status_code=400,
        )
    if "mode" in present and body.mode is not None and body.mode not in _WL_MODE_VALUES:
        return JSONResponse(
            {"ok": False, "error": "bad_mode", "message": "mode must be watch/gist or null"},
            status_code=400,
        )
    if "stage" in present and body.stage is not None and body.stage not in _WL_STAGE_VALUES:
        return JSONResponse(
            {"ok": False, "error": "bad_stage", "message": "stage must be pre/post or null"},
            status_code=400,
        )
    if "user_score" in present and body.user_score is not None and not (0 <= body.user_score <= 100):
        return JSONResponse(
            {"ok": False, "error": "bad_user_score",
             "message": "user_score must be a number 0-100 or null"},
            status_code=400,
        )
    # watched and dropped are typed bool | None on the model itself, so pydantic already rejects
    # non-boolean JSON values (422) before this handler ever runs.

    if vid not in _wl_index():  # not the payload: the save before this one made that stale, and it is slow to build
        return JSONResponse(
            {"ok": False, "error": "not_found", "message": "video_id not in the index"},
            status_code=404,
        )

    with _wl_ratings_lock:
        # Re-read right before merging - production may be writing this file
        # concurrently (this is a live, in-use board), so last-writer-wins on a
        # fresh read is what keeps concurrent edits from clobbering each other's
        # unrelated fields.
        ratings = _wl_load_ratings()
        entry = dict(ratings.get(vid) or {})
        # A guess made before reading is calibration data (see watch-later.md):
        # a verdict takes its place on the board but never erases it.
        if ("rating" in present and body.stage == "post" and entry.get("rating")
                and entry.get("stage") != "post" and "pre_rating" not in entry):
            entry["pre_rating"] = entry["rating"]
            if entry.get("user_score") is not None:
                entry["pre_user_score"] = entry["user_score"]
        for field in present:
            _wl_set_or_clear(entry, field, getattr(body, field))
        if entry.get("watched"):
            entry.pop("dropped", None)  # a stale tab can send either; finished wins
        if any(f in entry for f in _WL_EDITABLE_FIELDS + ("pre_rating",)):
            entry["rated_at"] = datetime.now().isoformat(timespec="seconds")
            ratings[vid] = entry
        else:
            ratings.pop(vid, None)
        _wl_write_ratings(ratings)
    if not entry.get("watched") and not entry.get("dropped"):
        leaving.unmarked(_WL_ROOT, [vid])
    # What "For you" learns from. The tick on a card (watched, nothing else) says nothing about wanting more.
    if "rating" in present and body.stage == "post":
        _note_event(vid, body.rating, instead_of=_WL_RATING_LETTERS)
    if "watched" in present and not body.watched:
        _note_event(vid, None, instead_of={"finished"})
    if "dropped" in present:
        _note_event(vid, "dropped" if body.dropped else None, instead_of={"dropped"})

    return {"ok": True, "rated": len(ratings)}


@app.post("/api/wl/eval")
def wl_eval(body: _WlEvalBody):
    """Evaluate a gist (not the video): enjoyment/interest/utility are 1-5 star
    ratings, watch_need says whether the gist alone was enough, note is free
    text. Same shape/validation/atomic-write pattern as /api/wl/rate, just a
    separate store (wl/evals.json) since it's a conceptually different judgment
    - "was the gist good" rather than "how should this video be treated"."""
    vid = body.video_id or ""
    if not _WL_VIDEO_ID_RE.match(vid):
        return JSONResponse(
            {"ok": False, "error": "bad_id", "message": "video_id must be an 11-char id"},
            status_code=400,
        )

    fields_set = body.model_fields_set
    present = {f for f in _WL_EVAL_EDITABLE_FIELDS if f in fields_set}
    if not present:
        return JSONResponse(
            {"ok": False, "error": "bad_body",
             "message": "at least one of enjoyment/interest/utility/watch_need/note/consumed_via must be present"},
            status_code=400,
        )
    # 1.0-5.0 float (increment 17 item D loosened this from a strict 1-5 int
    # set): the eval FORM's star buttons only ever write clean integers, but
    # the Consumed studio's drag-to-reorder writes fractional midpoints
    # between neighbors - same field, same store, wider range.
    for field in _WL_EVAL_STAR_FIELDS:
        if field in present:
            val = getattr(body, field)
            if val is not None and not (1.0 <= val <= 5.0):
                return JSONResponse(
                    {"ok": False, "error": "bad_" + field, "message": field + " must be 1.0-5.0 or null"},
                    status_code=400,
                )
    if "watch_need" in present and body.watch_need is not None and body.watch_need not in _WL_WATCH_NEED_VALUES:
        return JSONResponse(
            {"ok": False, "error": "bad_watch_need",
             "message": "watch_need must be gist-was-enough/watch-added/watch-essential or null"},
            status_code=400,
        )
    if "note" in present and body.note is not None and len(body.note) > 500:
        return JSONResponse(
            {"ok": False, "error": "bad_note", "message": "note must be 500 characters or fewer"},
            status_code=400,
        )
    if "consumed_via" in present and body.consumed_via is not None and body.consumed_via not in _WL_CONSUMED_VIA_VALUES:
        return JSONResponse(
            {"ok": False, "error": "bad_consumed_via", "message": "consumed_via must be watched/gisted/both or null"},
            status_code=400,
        )

    if vid not in _wl_index():  # not the payload: the save before this one made that stale, and it is slow to build
        return JSONResponse(
            {"ok": False, "error": "not_found", "message": "video_id not in the index"},
            status_code=404,
        )

    with _wl_evals_lock:
        # Re-read right before merging, same reasoning as /api/wl/rate: this
        # store can be written concurrently too.
        evals = _wl_load_evals()
        entry = dict(evals.get(vid) or {})
        for field in present:
            _wl_set_or_clear(entry, field, getattr(body, field))
        if any(f in entry for f in _WL_EVAL_EDITABLE_FIELDS):
            entry["evaluated_at"] = datetime.now().isoformat(timespec="seconds")
            evals[vid] = entry
        else:
            evals.pop(vid, None)
        _wl_write_evals(evals)

    # Only watched:true (the Finish button) marks it done, never a score or a grade (owner, 2026-12-24).
    # Mirrors /api/wl/rate's own merge pattern (re-read under
    # lock right before merging, since production may write ratings.json
    # concurrently) but inline here so the client's one eval-save request
    # updates both stores.
    if "watched" in fields_set and body.watched is True:
        _note_event(vid, "finished")
        with _wl_ratings_lock:
            ratings = _wl_load_ratings()
            entry = dict(ratings.get(vid) or {})
            _wl_set_or_clear(entry, "watched", True)
            entry.pop("dropped", None)
            # stage says when the RATING was given: finishing a video doesn't turn
            # an earlier guess into a verdict.
            if not entry.get("rating"):
                entry["stage"] = "post"
            entry["rated_at"] = datetime.now().isoformat(timespec="seconds")
            ratings[vid] = entry
            _wl_write_ratings(ratings)

    return {"ok": True, "evaluated": len(evals)}


@app.post("/api/wl/queue")
def wl_queue(body: _WlQueueBody):
    """Maintains wl/gist-queue.json, same schema scripts/gist_queue.py uses
    (a top-level {queue: [...], done: [...], skipped: [...]} dict; queue is an
    ordered list of {video_id,title,added_by,status,...} entries, front =
    index 0). queued:true inserts a user-added pending entry at the front (no
    dupes, matching gist_queue.py's own "add" command); queued:null removes
    that video's PENDING entry only - done/skipped entries are never touched."""
    vid = body.video_id or ""
    if not _WL_VIDEO_ID_RE.match(vid):
        return JSONResponse(
            {"ok": False, "error": "bad_id", "message": "video_id must be an 11-char id"},
            status_code=400,
        )
    if body.queued not in (True, None):
        return JSONResponse(
            {"ok": False, "error": "bad_queued", "message": "queued must be true or null"},
            status_code=400,
        )

    videos_by_id = _wl_index()
    if vid not in videos_by_id:
        return JSONResponse(
            {"ok": False, "error": "not_found", "message": "video_id not in the index"},
            status_code=404,
        )

    with _wl_queue_lock:
        # Re-read right before merging - same reasoning as ratings/evals: this
        # is a live, in-use queue (curation + scripts/gist_queue.py may write
        # it concurrently), so a fresh read here keeps the race window tight.
        data = _wl_load_queue()
        queue = data["queue"]
        if body.queued:
            if not any(e.get("video_id") == vid for e in queue):
                queue.insert(0, {
                    "video_id": vid,
                    "title": videos_by_id[vid].get("title") or "",
                    "added_by": "user",
                    "status": "pending",
                    "added_at": datetime.now().isoformat(timespec="seconds"),
                })
        else:
            data["queue"] = [
                e for e in queue
                if not (e.get("video_id") == vid and e.get("status") == "pending")
            ]
        _wl_write_queue(data)

    pending_count = sum(1 for e in data["queue"] if e.get("status") == "pending")
    return {"ok": True, "queued": pending_count}


class _WlRecCandidate:
    """Row shape recelo.select_set expects (.id/.band/.elo_score/.elo_sigma) -
    see rundown/recelo.py."""
    __slots__ = ("id", "band", "elo_score", "elo_sigma")

    def __init__(self, vid, band, elo_score, elo_sigma):
        self.id, self.band = vid, band
        self.elo_score, self.elo_sigma = elo_score, elo_sigma


@app.get("/api/wl/rank-set")
def wl_rank_set(size: int = 6, anchor: str | None = None):
    """A set of consumed videos to rank against each other (increment 18b).
    Pool is consumed-only (watched:true) - the same universe rank-set-result
    fits over. `insufficient` tells the client the pool couldn't fill a full
    set (or is too small to compare at all, pool_size < 2), same graceful
    degradation recelo.select_set already does internally.

    Selection is priority-steered (increment 19 item 3), not sigma-only -
    see _wl_rec_priority. `anchor` (item 5's "Place it" shortcut) forces a
    specific just-saved video to anchor the FIRST set; ignored if it isn't
    in the consumed pool (e.g. raced by an eval-clear) rather than erroring."""
    if size < 2:
        return JSONResponse({"ok": False, "error": "bad_size", "message": "size must be >= 2"}, status_code=400)

    payload = _wl_payload()
    consumed = [v for v in payload["videos"] if v.get("watched")]
    pool_size = len(consumed)
    if pool_size < 2:
        return {"ok": True, "videos": [], "pool_size": pool_size, "insufficient": True}

    match_counts = _wl_rec_match_counts()
    priority = _wl_rec_priority(consumed, match_counts)
    candidates = [
        _WlRecCandidate(
            v["id"],
            _wl_effective_grade_row(v["grade"], v["has_gist"], v["post"], v["rating"]),
            v["rec_elo"], v["rec_sigma"],
        )
        for v in consumed
    ]
    anchor_id = anchor if anchor and _WL_VIDEO_ID_RE.match(anchor) else None
    chosen = recelo.select_set(candidates, size=size, boundary_bias=0.65, priority=priority, anchor_id=anchor_id)
    consumed_by_id = {v["id"]: v for v in consumed}
    videos_out = [consumed_by_id[c.id] for c in chosen]
    return {"ok": True, "videos": videos_out, "pool_size": pool_size, "insufficient": pool_size < size}


def _wl_rows_for_tiers(tiers: list[list[str]], set_id: str, created_at: str) -> list[dict]:
    """Every pair in the set (C(n,2) rows), is_tie for same-tier pairs -
    exactly the storage shape recelo.tiers_from_pairs reconstructs from (see
    rundown/recelo.py's module docstring: never store/read this any other way)."""
    rows = []
    for i in range(len(tiers)):
        for a in range(len(tiers[i])):
            for b in range(a + 1, len(tiers[i])):
                rows.append({"set_id": set_id, "winner_id": tiers[i][a], "loser_id": tiers[i][b],
                             "is_tie": True, "created_at": created_at})
        for j in range(i + 1, len(tiers)):
            for w in tiers[i]:
                for l in tiers[j]:
                    rows.append({"set_id": set_id, "winner_id": w, "loser_id": l,
                                 "is_tie": False, "created_at": created_at})
    return rows


@app.post("/api/wl/rank-set-result")
def wl_rank_set_result(body: _WlRankSetResultBody):
    """Submit a ranking round (ties allowed) over a rank-set's videos.
    Stores every pair, then refits rec-elo from the FULL history (order-
    independent - see rundown/recelo.py). Returns the updated elo/sigma for
    every video in this round so the client can show movement immediately."""
    tiers = [[vid for vid in tier if isinstance(vid, str) and _WL_VIDEO_ID_RE.match(vid)] for tier in body.tiers]
    tiers = [t for t in tiers if t]
    flat = [vid for tier in tiers for vid in tier]
    if len(flat) < 2 or len(set(flat)) != len(flat):
        return JSONResponse(
            {"ok": False, "error": "bad_tiers",
             "message": "tiers must contain at least 2 distinct, non-duplicate video ids"},
            status_code=400,
        )

    payload = _wl_payload()
    consumed_ids = {v["id"] for v in payload["videos"] if v.get("watched")}
    unknown = [vid for vid in flat if vid not in consumed_ids]
    if unknown:
        return JSONResponse(
            {"ok": False, "error": "not_consumed",
             "message": "not in the consumed pool: " + ", ".join(unknown[:5])},
            status_code=404,
        )

    set_id = uuid.uuid4().hex
    created_at = datetime.now().isoformat(timespec="seconds")
    rows = _wl_rows_for_tiers(tiers, set_id, created_at)

    with _wl_rec_lock:
        _wl_append_rec_matches(rows)
        # Re-read videos under the lock too - a concurrent eval-save could
        # have changed who's consumed since payload was fetched above.
        fresh_videos = _wl_payload()["videos"]
        fit_data = _wl_refit_rec_elo(fresh_videos)
        match_counts = _wl_rec_match_counts()

    # Full match-count map back too (increment 19 item 4), not just this
    # round's members - server-authoritative so the client never has to
    # re-derive "+= (round size - 1) per participant" itself.
    return {
        "ok": True, "set_id": set_id, "rows": len(rows),
        "elos": {vid: fit_data[vid]["elo"] for vid in flat if vid in fit_data},
        "sigmas": {vid: fit_data[vid]["sigma"] for vid in flat if vid in fit_data},
        "matches": match_counts,
    }


@app.post("/api/wl/rank-set-undo")
def wl_rank_set_undo(body: _WlRankSetUndoBody):
    """Drops one previously-submitted round entirely (increment 18b item 3's
    'Z' shortcut) and refits. Not partial - a ranking round is one atomic
    judgement."""
    with _wl_rec_lock:
        removed = _wl_rec_matches_delete_set(body.set_id)
        if not removed:
            return JSONResponse(
                {"ok": False, "error": "not_found", "message": "no rows for that set_id"},
                status_code=404,
            )
        fresh_videos = _wl_payload()["videos"]
        fit_data = _wl_refit_rec_elo(fresh_videos)
        match_counts = _wl_rec_match_counts()

    # Full map back (not just the undone set's members) - simplest way for
    # the client to keep its local video cache correct, and cheap: this is
    # the same dict _wl_refit_rec_elo just wrote to rec-elo.json.
    return {
        "ok": True, "removed_rows": removed,
        "elos": {vid: d["elo"] for vid, d in fit_data.items()},
        "sigmas": {vid: d["sigma"] for vid, d in fit_data.items()},
        "matches": match_counts,
    }


def _wl_text_file(vid: str, dir_path: Path, suffix: str):
    if not _WL_VIDEO_ID_RE.match(vid or ""):
        return JSONResponse({"ok": False, "error": "bad_id"}, status_code=400)
    matches = sorted(dir_path.glob(f"*-{vid}{suffix}")) if dir_path.is_dir() else []
    if not matches:
        return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
    return PlainTextResponse(matches[0].read_text(encoding="utf-8", errors="replace"))


@app.get("/api/wl/gist")
def wl_gist(id: str):
    return _wl_text_file(id, _WL_ROOT / "summaries", ".md")


@app.get("/api/wl/video")
def wl_video(id: str):
    """One video as the board has it, and its summary: for the browser extension (extension/)."""
    gist = wl_gist(id)
    video = next((v for v in _wl_payload()["videos"] if v["id"] == id), None)
    if gist.status_code != 200 or not video:
        return JSONResponse({"ok": False, "error": "not_found", "message": "There is no summary for this one."}, status_code=404)
    return {"ok": True, "video": video, "gist": gist.body.decode("utf-8")}


def _public_video(vid: str) -> dict | None:
    found = wl_video(vid)
    if not isinstance(found, dict):
        return None
    ratings = list(_WL_RATINGS_FENCE_RE.finditer(found["gist"]))
    return {**found, "gist": found["gist"][:ratings[-1].start()] if ratings else found["gist"]}


@app.post("/api/wl/leaving")
def wl_leaving(body: _WlLeavingBody):
    if body.state not in ("confirmed", "kept", None):  # "removed" is for what took it off, once it is true
        return JSONResponse({"ok": False, "error": "bad_state", "message": "state must be confirmed, kept or null"},
                            status_code=400)
    now = {v["id"]: v["leaving"] for v in _wl_payload()["videos"]}
    # Only from staging can a video be let go: a stale "Remove" must not override a "keep". (null is Undo.)
    ids = [v for v in body.ids if now.get(v) in (("staged",) if body.state == "confirmed" else ("staged", "confirmed", "kept"))]
    leaving.decide(_WL_ROOT, ids, body.state)
    return {"ok": True, "ids": ids}


@app.post("/api/wl/review")
def wl_review(body: _WlReviewBody):
    if not leaving.reviewed(_WL_ROOT, body.video_id, "keep" if body.keep else None):
        return JSONResponse({"ok": False, "error": "not_found", "message": "not on the review list"}, status_code=404)
    return {"ok": True}


@app.post("/api/wl/clear")
def wl_clear(body: _WlClearBody):
    if body.answer not in leaving.ANSWERS | {None}:
        return JSONResponse({"ok": False, "error": "bad_answer", "message": "answer must be all, best, none or null"},
                            status_code=400)
    ids = {v["id"] for v in _wl_payload()["videos"] if v["tags"][:1] == [body.topic] and v["id"] in set(body.ids)}
    changed = []
    with _wl_ratings_lock:
        ratings = _wl_load_ratings()
        for vid in ids:
            entry = dict(ratings.get(vid) or {})
            if body.answer is None and entry.pop("dropped", None) is None:
                continue
            if body.answer is not None:
                if entry.get("watched") or entry.get("dropped"):
                    continue
                entry["dropped"] = True
            entry["rated_at"] = datetime.now().isoformat(timespec="seconds")
            if set(entry) == {"rated_at"}:
                ratings.pop(vid, None)
            else:
                ratings[vid] = entry
            changed.append(vid)
        _wl_write_ratings(ratings)
    if body.answer is None:
        leaving.unmarked(_WL_ROOT, changed)
    leaving.answer(_WL_ROOT, body.topic, body.answer)
    return {"ok": True, "ids": changed}


def _wl_lean() -> dict[str, float]:
    return shown.lean(_WL_ROOT, {v["id"]: [f"channel {v['channel']}"] + [f"tag {t}" for t in v["tags"]]
                                 for v in _wl_payload()["videos"]})


@app.get("/api/wl/shown")
def wl_shown():
    return {"ok": True, **shown.state(_WL_ROOT), "lean": _wl_lean()}


@app.post("/api/wl/shown")
def wl_note_shown(body: _WlShownBody):
    known = {v["id"] for v in _wl_payload()["videos"]}
    return {"ok": True, **shown.note(_WL_ROOT, [v for v in body.passed if v in known],
                                     body.opened if body.opened in known else None, body.shuffle), "lean": _wl_lean()}


@app.get("/api/wl/search")
def wl_search(q: str = ""):
    return {"ok": True, "found": search.search(_WL_ROOT, q[:200])}


@app.get("/api/wl/page")
def wl_page_of(name: str):
    """One topic page (scripts/topic_page.py)."""
    pages = {p.stem: p for p in (_WL_ROOT / "pages").glob("*.json")}
    if name not in pages:
        return JSONResponse({"ok": False, "error": "not_found", "message": "no such page"}, status_code=404)
    return {"ok": True, "page": json.loads(pages[name].read_text(encoding="utf-8"))}


@app.get("/api/wl/excerpt")
def wl_excerpt(id: str):
    return _wl_text_file(id, _WL_ROOT / "excerpts", ".txt")


def run(host: str = "127.0.0.1", port: int = 7778) -> None:
    import uvicorn

    print(f"Rundown web app: http://{host}:{port}")
    if data.using_examples(_WL_ROOT):
        print(f"  data: sample corpus in {_WL_ROOT} (read-only; `python -m rundown init` makes your own)")
    else:
        print(f"  data: {_WL_ROOT}")
    if config.public_host():
        print(f"  public: read-only video pages on https://{config.public_host()}")
    print(f"  auth: {'ON (RUNDOWN_API_KEY set)' if config.api_key() else 'this machine and your tailnet only (no RUNDOWN_API_KEY)'}")
    uvicorn.run(app, host=host, port=port, log_level="warning")
