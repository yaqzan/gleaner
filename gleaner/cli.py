"""CLI: gleaner <url> -> transcript on your clipboard."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .extractors import ExtractionError, extract
from .models import fmt_duration
from .prompt import build_output, build_prompt
from .videoid import parse_video_id


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    argv = list(sys.argv[1:]) if argv is None else list(argv)
    if argv and argv[0] == "init":
        from .data import init

        return init(argv[1:])
    if argv and argv[0] == "batch":
        from .batch import run as batch_run

        return batch_run(argv[1:])
    if argv and argv[0] == "wl":
        from .wl import run as wl_run

        return wl_run(argv[1:])
    if argv and argv[0] == "wlrun":
        from .wlrun import run as wlrun_run

        return wlrun_run(argv[1:])

    p = argparse.ArgumentParser(
        prog="gleaner",
        description="YouTube URL -> transcript -> clipboard (or run the local web app with --serve). "
                    "Subcommands: 'gleaner init' to create your wl/ data folder, "
                    "'gleaner batch <file|--clip>', 'gleaner wl' for Watch Later, and "
                    "'gleaner wlrun' for a resumable Watch Later sweep.",
    )
    p.add_argument("url", nargs="?", help="YouTube URL or bare video id")
    p.add_argument("--prompt", action="store_true",
                   help="copy the full Claude triage prompt instead of just the transcript")
    p.add_argument("--timestamps", action="store_true", help="prefix each line with [mm:ss]")
    p.add_argument("--no-header", action="store_true", help="omit the title/channel/URL header")
    p.add_argument("--no-copy", action="store_true", help="do not touch the clipboard")
    p.add_argument("--print", dest="print_text", action="store_true",
                   help="print the full output to stdout")
    p.add_argument("--out", metavar="FILE", help="also write the output to a file")
    p.add_argument("--strategy", choices=["auto", "api", "ytdlp", "browser"], default="auto")
    p.add_argument("--lang", default="en", help="preferred caption language (default: en)")
    p.add_argument("--headful", action="store_true",
                   help="browser strategy: show the browser window")
    p.add_argument("--debug-dir", help="browser strategy: dump screenshot/html here on failure")
    p.add_argument("--serve", action="store_true", help="run the local web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7778)
    a = p.parse_args(argv)

    if a.serve:
        from .server import run

        run(a.host, a.port)
        return 0

    if not a.url:
        p.error("provide a YouTube URL (or --serve to run the web app)")

    try:
        vid = parse_video_id(a.url)
    except ValueError as e:
        print(f"error: {e}")
        return 2

    print(f"extracting {vid} (strategy: {a.strategy}) ...")
    langs = tuple(dict.fromkeys([a.lang, "en"]))
    try:
        r = extract(vid, strategy=a.strategy, langs=langs,
                    headless=not a.headful, debug_dir=a.debug_dir)
    except ExtractionError as e:
        print("FAILED - all strategies exhausted:")
        for n in e.notes:
            print(f"  - {n}")
        return 1

    text = build_prompt(r, a.timestamps) if a.prompt else build_output(
        r, a.timestamps, header=not a.no_header)

    cap = r.language or "?"
    if r.is_generated is True:
        cap += "/auto"
    elif r.is_generated is False:
        cap += "/manual"
    print(f"title:    {r.title or '(unknown)'}")
    print(f"channel:  {r.channel or '(unknown)'}")
    print(f"stats:    {r.words:,} words | ~{r.est_tokens:,} tokens | "
          f"{len(r.segments)} segments | ~{fmt_duration(r.duration_est)} | "
          f"captions {cap} | via {r.strategy}")
    for h in r.quality_hints():
        print(f"hint:     {h}")
    for n in r.notes:
        print(f"note:     {n}")

    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"wrote:    {a.out}")
    if a.print_text:
        print("-" * 60)
        print(text)

    if not a.no_copy:
        from .clipboard import copy_text

        if copy_text(text):
            kind = "triage prompt" if a.prompt else "transcript"
            print(f"copied:   {kind} -> clipboard ({len(text):,} chars)")
        else:
            print("copied:   FAILED - clipboard unavailable, use --out FILE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
