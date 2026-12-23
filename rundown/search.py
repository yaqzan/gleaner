"""Search inside the summaries and transcripts: a SQLite full-text index over the wl/ files.

The index (wl/search.db) is only a cache: delete it and the next search builds it again (a few
seconds for 2,400 videos). It follows the files by their times, checked when a folder or the index
CSV has changed, which is the board's own rule: a file edited in place shows up after the next one
is added.
"""
from __future__ import annotations

import csv
import re
import sqlite3
import tempfile
import threading
from contextlib import closing
from pathlib import Path

from . import data

MARK, END = "\x01", "\x02"  # around each hit in a snippet; the page turns them into bold
_lock = threading.Lock()
_fresh: dict[Path, tuple] = {}


def _db(root: Path) -> Path:
    # The sample corpus belongs to the repo: nothing is written there.
    return Path(tempfile.gettempdir()) / "rundown-sample-search.db" if data.using_examples(root) else root / "search.db"


def _time(p: Path) -> int:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def _refresh(root: Path, db: Path) -> None:
    index = next((p for p in (root / "index_enriched.csv", root / "index.csv") if p.exists()), None)
    now = tuple(_time(p) for p in (root / "summaries", root / "transcripts", index or root))
    if _fresh.get(db) == now and db.exists():
        return
    rows = []
    if index:
        with index.open(newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    pages = {p.stem.split("-", 1)[1]: p for p in (root / "summaries").glob("*-*.md")}
    with closing(sqlite3.connect(db, timeout=30)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS seen (n INTEGER PRIMARY KEY, id TEXT UNIQUE, sig TEXT)")
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(title, summary, transcript, "
                    "tokenize='unicode61 remove_diacritics 2')")
        seen = {i: (n, sig) for n, i, sig in con.execute("SELECT n, id, sig FROM seen")}
        for r in {r["video_id"]: r for r in rows}.values():
            vid, page = r["video_id"], pages.get(r["video_id"])
            words = root / r["transcript_file"] if r.get("transcript_file") else None
            title = f"{r.get('title') or ''} {r.get('channel') or ''}"
            sig = f"{_time(page) if page else 0} {_time(words) if words else 0} {title}"
            n, old = seen.pop(vid, (None, None))
            if old == sig:
                continue
            if n is None:
                n = con.execute("INSERT INTO seen (id, sig) VALUES (?, ?)", (vid, sig)).lastrowid
            else:
                con.execute("UPDATE seen SET sig = ? WHERE n = ?", (sig, n))
                con.execute("DELETE FROM docs WHERE rowid = ?", (n,))
            con.execute("INSERT INTO docs (rowid, title, summary, transcript) VALUES (?, ?, ?, ?)",
                        (n, title, _summary(page), _transcript(words)))
        for n, _ in seen.values():  # no longer on the list
            con.execute("DELETE FROM docs WHERE rowid = ?", (n,))
            con.execute("DELETE FROM seen WHERE n = ?", (n,))
    _fresh[db] = now


def _summary(p: Path | None) -> str:
    if not p or not p.exists():
        return ""
    text = p.read_text(encoding="utf-8", errors="replace")
    text = re.split(r"\n\W*RATINGS\b", text)[0]  # scores and flags, not words to find
    text = re.sub(r"\*\*One more thing(?:: (.*?))?\*\*", r"\1", text)  # the page shows only its own headline
    return re.sub(r"\]\([^)\s]*\)|\[\d+:[\d:–-]+\]|[*#_`\[]", " ", text.split("\n", 1)[-1])


def _transcript(p: Path | None) -> str:
    if not p or not p.exists():
        return ""
    return re.sub(r"\[\d+:[\d:]+\]", " ", p.read_text(encoding="utf-8", errors="replace").split("\n\n", 1)[-1])


def search(root: Path, q: str, limit: int = 500) -> list[dict]:
    """[{id, where, text, tier}], the exact phrase first. Tier 0 is the phrase in the summary, 1 its words there,
    2 and 3 the same for the transcript: the page puts the best videos first within one. Every word has to be there, or the start of a longer one:
    "sleep" finds sleeping, and a half-typed word finds something. (A stemmer loses the half-typed ones.)"""
    words = re.findall(r"\w+", q)[:10]
    if not words:
        return []
    star = ["*" if len(w) > 2 else "" for w in words]  # the start of nearly every word is slow, and no use
    asked = dict.fromkeys(('"' + " ".join(words) + '"' + star[-1], " ".join(f'"{w}"{s}' for w, s in zip(words, star))))
    db = _db(root)
    with _lock:
        try:
            _refresh(root, db)
        except sqlite3.DatabaseError:  # a damaged cache: start over, once
            db.unlink(missing_ok=True)
            _refresh(root, db)
    snip = ", ".join(f"snippet(docs, {col}, '{MARK}', '{END}', '…', 18)" for col in (1, 2))
    with closing(sqlite3.connect(db, timeout=30)) as con:
        found = [(*row, n) for n, match in enumerate(asked) for row in con.execute(
            f"SELECT seen.id, {snip} FROM docs JOIN seen ON seen.n = docs.rowid "
            "WHERE docs MATCH ? ORDER BY bm25(docs, 10, 5, 1) LIMIT ?", (match, limit))]
    first: dict[str, tuple] = {}
    for row in found:
        first.setdefault(row[0], row)
    out = []
    for vid, summary, transcript, loose in list(first.values())[:limit]:
        where, text = ("summary", summary) if MARK in (summary or "") else \
            ("transcript", transcript) if MARK in (transcript or "") else ("title", "")
        out.append({"id": vid, "where": where, "text": " ".join(text.split()),
                    "tier": loose + 2 * (where == "transcript")})
    return out


def warm(root: Path) -> None:
    """Build the index ahead of the first search."""
    threading.Thread(target=search, args=(root, "warm"), daemon=True).start()
