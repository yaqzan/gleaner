"""Write summaries with one `claude -p` call per video, on the Claude subscription.

    python scripts/gist_write.py --saved             # what the phone saved and has no summary yet
    python scripts/gist_write.py --saved --apply     # write them (the "Rundown Gists" task, once a day)
    python scripts/gist_write.py <video_id>... --apply

Without --apply it only lists. It never touches a summary that exists. The prompt is
rundown/prompts/gist-prose.md plus the owner's own files: wl/taste.md, wl/channels.md,
wl/prose/style.md ("Rules") and wl/prose/models/*.md, whichever are there.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import csv
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

import gist_input  # noqa: E402
from rundown.gistparts import clean_parts  # noqa: E402

ROOT = Path("wl")
MODEL = "opus"
PER_RUN = 30     # a day of heavy sharing must not eat the usage window in one go
MAX_TRIES = 3    # then it waits for a person


class ClaudeDown(Exception):
    """No answer: signed out, over the usage limit, overloaded. Never held against the video."""


def _score(low: int, high: int, kind: str = "integer") -> dict:
    return {"type": kind, "minimum": low, "maximum": high}


def _object(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TEXT = {"type": "string"}
SCHEMA = _object(
    subtitle=TEXT, text=TEXT,
    ratings=_object(
        claude_interest=_score(1, 5), claude_score=_score(0, 100),
        predicted_user=_object(enjoyment=_score(1, 5), interest=_score(1, 5), utility=_score(1, 5)),
        post_grade={"enum": ["S", "A", "B", "C", "D"]}, post_mode={"enum": ["watch", "either", "gist"]},
        watch_need={"enum": ["essential", "adds", "unnecessary"]}, watch_why=TEXT,
        watch_parts={"type": "array", "items": _object(start=TEXT, end=TEXT, why=TEXT)},
        verdict_note=TEXT, expect=TEXT,
        purpose={"type": "array", "items": {"enum": ["learning", "practical", "entertainment"]}},
        visual_reconstructible={"enum": ["yes", "partial", "no"]}, confidence=_score(0, 1, "number")))


def system_prompt() -> str:
    def read(path: Path) -> str:
        return path.read_text(encoding="utf-8").strip() if path.exists() else ""

    style = read(ROOT / "prose" / "style.md")
    rules = re.search(r"^## Rules\n(.*?)(?=^## |\Z)", style, re.S | re.M)
    parts = {
        "": read(REPO / "rundown" / "prompts" / "gist-prose.md"),
        "TASTE": read(ROOT / "taste.md"), "CHANNELS": read(ROOT / "channels.md"),
        "STYLE": rules.group(1).strip() if rules else "",
        "EXAMPLES": "\n\n~~~\n\n".join(read(p) for p in sorted((ROOT / "prose" / "models").glob("*.md"))),
    }
    return "\n\n".join((f"===== {name} =====\n\n" if name else "") + text for name, text in parts.items() if text)


def pictures(video_id: str) -> list[bytes]:
    """The cover and three frames YouTube keeps for every video: a transcript never says what is on screen."""
    found = []
    for name in ("hqdefault", "hq1", "hq2", "hq3"):
        with contextlib.suppress(OSError, http.client.HTTPException):   # a missing one only makes the verdict less sure
            with urllib.request.urlopen(f"https://i.ytimg.com/vi/{video_id}/{name}.jpg", timeout=10) as r:
                found.append(r.read())
    return found


def ask(system: str, user: str, images: list[bytes] = ()) -> dict:
    """No tools, no MCP, no settings and an empty folder: the transcript is a stranger's text."""
    with tempfile.TemporaryDirectory() as folder:
        prompt = Path(folder) / "system.md"
        prompt.write_text(system, encoding="utf-8")
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                "data": base64.b64encode(i).decode()}} for i in images]
        content.append({"type": "text", "text": user})
        r = subprocess.run(
            ["claude", "-p", "--model", MODEL, "--system-prompt-file", str(prompt), "--tools", "",
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--disable-slash-commands",
             "--setting-sources", "", "--no-session-persistence", "--input-format", "stream-json",
             "--output-format", "stream-json", "--verbose", "--json-schema", json.dumps(SCHEMA)],
            input=json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n",
            capture_output=True, text=True, encoding="utf-8", cwd=folder, timeout=900,
            env={k: v for k, v in os.environ.items() if k != "CLAUDECODE"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    data = None
    for line in r.stdout.split("\n"):   # not splitlines(), which also cuts at U+2028 inside a text
        with contextlib.suppress(ValueError):
            event = json.loads(line)
            if event.get("type") == "result":
                data = event
    if data is None:
        raise ClaudeDown((r.stdout or r.stderr)[-300:])
    if data.get("is_error") or not data.get("structured_output"):
        raise ClaudeDown(str(data.get("result"))[:300])
    u = data.get("usage") or {}
    print("  tokens in", sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                                     "cache_creation_input_tokens")), "out", u.get("output_tokens"))
    return data["structured_output"]


def render(video_id: str, row: dict, out: dict) -> str:
    """The summary file, or ValueError for one that shouldn't be stored."""
    text, ratings = out["text"].strip(), dict(out["ratings"])
    if len(text.split()) < 150:
        raise ValueError(f"only {len(text.split())} words")
    if "```" in json.dumps(out) or re.search(r"^(#|[-*] |\d+\. )", text, re.M):
        raise ValueError("headings, lists or code in the text")
    length = float(row.get("duration_s") or 0)
    good, bad = clean_parts(ratings["watch_parts"], length)
    if ratings["watch_need"] != "adds" and ratings["watch_parts"]:
        bad = ["parts on a video that doesn't need them"]
    if bad:
        raise ValueError("; ".join(bad))
    minutes = f" · {round(length / 60)} min" if length else ""
    pace = f" · {round(int(row['words']) / (length / 60))} wpm" if length and row.get("words") else ""
    return (f"**{row['title']}** — {row['channel']}{minutes}{pace}\n\n{out['subtitle'].strip()}\n\n"
            f"**GIST**\n\n{text}\n\n**RATINGS**\n\n```json\n"
            f"{json.dumps({'video_id': video_id, **ratings}, ensure_ascii=False)}\n```\n")


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def todo(ids: list[str], saved: bool) -> list[tuple[str, dict]]:
    """(id, index row) for each video that has a transcript and no summary; newest first."""
    with (ROOT / "index_enriched.csv").open(newline="", encoding="utf-8-sig") as f:
        rows = {r["video_id"]: r for r in csv.DictReader(f)}
    ratings, tries = _json(ROOT / "ratings.json"), _json(ROOT / "gist-tries.json")
    done = {p.stem.split("-", 1)[1] for p in (ROOT / "summaries").glob("*-*.md")}
    if saved:
        ids = [v for v in _json(ROOT / "saved.json").get("videos", {})
               if not (ratings.get(v, {}).get("dropped") or ratings.get(v, {}).get("watched"))
               and tries.get(v, 0) < MAX_TRIES]
    ready = [(v, rows[v]) for v in ids if v in rows and v not in done
             and rows[v]["status"] == "ok" and rows[v]["transcript_file"]]
    return sorted(ready, key=lambda x: int(x[1]["wl_rank"] or 0))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ids", nargs="*")
    p.add_argument("--saved", action="store_true")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    videos = todo(a.ids, a.saved)[:PER_RUN]
    for vid, row in videos:
        print(f"{vid}  {row['title'][:70]}")
    if not a.apply or not videos:
        print(f"{len(videos)} to write" + ("" if a.apply else " (DRY RUN, --apply to write)"))
        return 0

    system, failed, down = system_prompt(), 0, 0
    for vid, row in videos:
        try:
            with contextlib.redirect_stdout(None):
                if gist_input.main(vid):
                    raise RuntimeError("no transcript")
            source = next((ROOT / "gistq").glob(f"input-*-{vid}.txt"))
            page = render(vid, row, ask(system, source.read_text(encoding="utf-8"), pictures(vid)))
            (ROOT / "summaries").mkdir(exist_ok=True)
            path = ROOT / "summaries" / f"{int(row['wl_rank']):04d}-{vid}.md"
            with path.open("x", encoding="utf-8", newline="\n") as f:
                f.write(page)
            print(f"  wrote {path}")
            down = 0
        except (ClaudeDown, subprocess.TimeoutExpired, OSError) as e:
            print(f"  no answer from Claude: {e}")
            down += 1
            if down == 2:   # one can be the video, two is Claude: the next run carries on
                return 3
        except Exception as e:  # noqa: BLE001 - the next video may be fine
            failed += 1
            tries = _json(ROOT / "gist-tries.json")
            tries[vid] = tries.get(vid, 0) + 1
            (ROOT / "gist-tries.json").write_text(json.dumps(tries, indent=1), encoding="utf-8")
            print(f"  FAILED {vid}: {type(e).__name__}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.stdout is None:   # pythonw, from the scheduled task
        os.chdir(REPO)
        sys.stdout = sys.stderr = open(ROOT / "gist-write.log", "a", encoding="utf-8", buffering=1)
        print(f"--- {datetime.now():%Y-%m-%d %H:%M}")
    sys.exit(main())
