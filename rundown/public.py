"""The public address (RUNDOWN_PUBLIC_HOST): one read-only page per video, and nothing else.

A YouTube address with the domain swapped for ours opens the same video with its summary. The guard
in server.py sends every request on that name to `reply`, so no route of the app can be reached
there, one added later included. Only what `_page` names gets out: never the owner's own grades,
scores or notes, nor Claude's grade, which is a guess at the owner's taste (verdict.md).
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from .gistparts import seconds
from .videoid import canonical_url

_STATIC = Path(__file__).parent / "static"
_ICON = re.compile(r"/static/((?:favicon|icon-\d+)\.png)")
_ID = r"([A-Za-z0-9_-]{11})"
_PATH = re.compile(rf"/(?:(?:shorts|live|embed|v)/)?{_ID}/?")  # bare: a youtu.be address
_HEADERS = {
    "Cache-Control": "no-cache",
    "Referrer-Policy": "strict-origin-when-cross-origin",  # YouTube's player refuses a page that sends none
    "Content-Security-Policy": "default-src 'none'; img-src 'self' https://i.ytimg.com; style-src 'unsafe-inline'; "
                               "frame-src https://www.youtube.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
_NEED = {"unnecessary": "No need to watch", "adds": "Worth watching too", "essential": "The summary isn’t enough: watch it"}
# Sections a visitor gets. Any other (RATINGS, and in older summaries a take written for the owner) stays home.
_SECTIONS = re.compile(r"gist|takeaways|worth watching yourself|one more thing(?::.*)?", re.I)


def video_in(path: str, v: str = "") -> str | None:
    """The video a YouTube-shaped address names: /watch?v=, /shorts/, /live/, /embed/, /v/ or a bare id."""
    if path.rstrip("/") == "/watch":
        return v if re.fullmatch(_ID, v) else None
    m = _PATH.fullmatch(path)
    return m[1] if m else None


def reply(method: str, path: str, v: str, host: str, find) -> Response:
    """The whole public site. `find(id)` gives {"video", "gist"}, or None when there is no summary."""
    if method not in ("GET", "HEAD"):
        return JSONResponse({"ok": False, "error": "read_only", "message": "This address is read-only."}, status_code=405,
                            headers={"Allow": "GET, HEAD"})
    if path == "/api/health":
        return JSONResponse({"ok": True})
    icon = _ICON.fullmatch(path)
    if icon and (_STATIC / icon[1]).is_file():
        return FileResponse(_STATIC / icon[1])
    vid = video_in(path, v)
    if vid:
        found = find(vid)
        return HTMLResponse(_page(vid, found, host), status_code=200 if found else 404, headers=_HEADERS)
    if path == "/":
        return HTMLResponse(_shell("Rundown", _HOW.format(host=escape(host))), headers=_HEADERS)
    return HTMLResponse(_shell("Not found · Rundown", "<h1>Nothing here</h1>" + _HOW.format(host=escape(host))),
                        status_code=404, headers=_HEADERS)


_HOW = ("<p>Summaries of YouTube videos. Take a video’s address and put <b>{host}</b> where it says "
        "<b>www.youtube.com</b> to read the summary, if there is one.</p>")


def _clock(s: int) -> str:
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def _embed(vid: str, start: int | None = None, end: int | None = None) -> str:
    at = f"&start={start}&end={end}&autoplay=1" if start is not None else ""
    return f"https://www.youtube.com/embed/{vid}?playsinline=1&rel=0{at}"


_INLINE = re.compile(r"`?\[(\d+:[\d:]+)\s*[-–]\s*\d+:[\d:]+\]`?(?!\()|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)|\*\*([^*]+)\*\*|\*([^*]+)\*")


def _inline(text: str, vid: str, parts: list[dict]) -> str:
    out, at = [], 0
    for m in _INLINE.finditer(text):
        out.append(escape(text[at:m.start()]))
        at = m.end()
        if m[1]:
            part = next((p for p in parts if p["start"] == seconds(m[1])), None)  # one the server didn't trust is left out
            if part:
                out.append(f'<a class="time" target="player" href="{escape(_embed(vid, part["start"], part["end"]))}">{_clock(part["start"])}</a>')
        elif m[2]:
            out.append(f"<code>{escape(m[2])}</code>")
        elif m[3]:
            words = _inline(m[3], vid, parts)
            ok = re.match(r"https?://", m[4], re.I)
            out.append(f'<a href="{escape(m[4])}" target="_blank" rel="noopener nofollow">{words}</a>' if ok else words)
        else:
            tag = "strong" if m[5] else "em"
            out.append(f"<{tag}>{_inline(m[5] or m[6], vid, parts)}</{tag}>")
    return "".join(out) + escape(text[at:])


def _story(gist: str, vid: str, post: dict) -> str:
    """The summary file as HTML. The title line on top goes: the page has its own."""
    parts = post.get("watch_parts") or []
    lines = re.sub(r"\A\*\*[^*]+\*\*[^\n]*\n+", "", gist.replace("\r\n", "\n")).split("\n")
    out: list[str] = []
    block: list[str] = []
    kind, show, fenced = "", True, False

    def flush():
        if block:
            tag = "li" if kind == "ul" else "p"
            body = "".join(f"<{tag}>{_inline(b, vid, parts)}</{tag}>" for b in block)
            out.append(f"<ul>{body}</ul>" if kind == "ul" else body)
            block.clear()

    for line in map(str.strip, lines):
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        head = re.fullmatch(r"#{1,6}\s+(.*)|\*\*([^*]+)\*\*", line)
        item = re.fullmatch(r"[-*]\s+(.*)", line)
        if head:
            flush()
            name = (head[1] or head[2]).strip()
            show = bool(_SECTIONS.fullmatch(name)) and not (name.lower() == "worth watching yourself" and not parts)
            if show and name.lower() != "gist":
                name = re.sub(r"one more thing(?::\s*)?", "", name, count=1, flags=re.I) or "Beyond the video"  # as on the board
                out.append(f"<h2>{_inline(name, vid, parts)}</h2>")
        elif not show:
            continue
        elif not line:
            flush()
        elif item:
            if kind != "ul":
                flush()
            kind = "ul"
            block.append(item[1])
        elif block:
            block[-1] += " " + line
        else:
            kind = "p"
            block.append(line)
    flush()
    return "\n".join(out)


def _page(vid: str, found: dict | None, host: str) -> str:
    player = f'<iframe name="player" src="{escape(_embed(vid))}" title="The video" allow="autoplay; fullscreen; encrypted-media; picture-in-picture" allowfullscreen></iframe>'
    youtube = f'<a href="{canonical_url(vid)}">Open it on YouTube</a>'
    if not found:
        return _shell("No summary yet · Rundown", f"{player}<h1>No summary for this one yet</h1><p>{youtube}</p>")
    video, post = found["video"], found["video"].get("post") or {}
    title, expect = video["title"] or "Untitled video", str(post.get("expect") or "")
    meta = [video["channel"], f"{max(1, round(video['duration_s'] / 60))} min" if video["duration_s"] else ""]
    why = str(post.get("watch_why") or "").strip().rstrip(".")
    need = _NEED.get(post.get("watch_need"), "")
    if need and why:
        need += f". On screen: {why}"
    head = "".join(f'<meta property="og:{k}" content="{escape(c)}">' for k, c in {
        "type": "article", "site_name": "Rundown", "title": title, "description": expect,
        "url": f"https://{host}/watch?v={vid}", "image": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}.items() if c)
    head += f'<meta name="description" content="{escape(expect)}"><meta name="twitter:card" content="summary_large_image">'
    return _shell(f"{title} · Rundown", "\n".join(filter(None, [
        player, f"<h1>{escape(title)}</h1>",
        f'<p class="lede">{escape(expect)}</p>' if expect else "",
        f'<p class="meta">{escape(" · ".join(filter(None, meta)))}<br>{escape(need + ". ") if need else ""}{youtube}</p>',
        f'<article>{_story(found["gist"], vid, post)}</article>',
        '<p class="meta">Written by Claude from the video’s transcript. It can be wrong.</p>'])), head)


def _shell(title: str, body: str, head: str = "") -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
{head}
<meta name="theme-color" content="#161412">
<link rel="icon" type="image/png" href="/static/favicon.png">
<link rel="apple-touch-icon" href="/static/icon-180.png">
<style>
  :root {{ color-scheme: dark; --ground: #161412; --raised: #2B2723; --ink: #E9E1D6; --grey: #A89E91; --line: #2E2925; --fill: #D8CBB6; --onfill: #1B1815; --red-text: #EC8B78; }}
  * {{ box-sizing: border-box; }}
  html {{ -webkit-text-size-adjust: 100%; }}
  body {{ margin: 0; background: var(--ground); color: var(--ink); font: 16px/1.5 Roboto, "Helvetica Neue", Arial, sans-serif; overflow-wrap: break-word; }}
  header, main {{ max-width: 860px; margin: 0 auto; padding: 0 20px; }}
  header a {{ display: inline-flex; align-items: center; gap: 10px; padding: 14px 0; color: var(--ink); font-size: 20px; font-weight: 700; text-decoration: none; }}
  header img {{ width: 30px; height: 30px; }}
  main {{ padding-bottom: 48px; }}
  iframe {{ display: block; width: 100%; aspect-ratio: 16/9; border: 0; border-radius: 12px; background: #000; }}
  h1 {{ margin: 22px 0 10px; font-size: 32px; line-height: 1.18; text-wrap: balance; }}
  a {{ color: var(--red-text); }} a:hover {{ color: var(--ink); }}
  :focus-visible {{ outline: 3px solid var(--red-text); outline-offset: 2px; }}
  .lede {{ margin: 0 0 12px; font: italic 23px/1.4 Georgia, serif; color: var(--fill); }}
  .meta {{ margin: 0; font-size: 15px; color: var(--grey); }}
  article {{ margin: 22px 0 28px; padding-top: 4px; border-top: 1px solid var(--line); font: 19px/1.66 Georgia, serif; }}
  h2 {{ margin: 34px 0 8px; font: 700 19px/1.3 Roboto, "Helvetica Neue", Arial, sans-serif; }}
  ul {{ padding-left: 22px; }} li + li {{ margin-top: 10px; }}
  .time {{ display: inline-block; padding: 0 9px; border-radius: 6px; background: var(--fill); color: var(--onfill); font: 700 14px/26px Roboto, Arial, sans-serif; text-decoration: none; }}
  .time:hover {{ color: var(--onfill); filter: brightness(1.12); }}
  @media (max-width: 619px) {{ iframe {{ width: calc(100% + 40px); margin: 0 -20px; border-radius: 0; }} h1 {{ font-size: 27px; }} .lede {{ font-size: 20px; }} article {{ font-size: 18px; }} }}
</style>
</head>
<body>
<header><a href="/"><img src="/static/icon-180.png" alt="">Rundown</a></header>
<main>
{body}
</main>
</body>
</html>"""
