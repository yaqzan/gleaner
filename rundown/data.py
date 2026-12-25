"""Where the watch-later data lives, and the `init` command.

`wl/` is YOUR corpus (index CSVs, transcripts, gists, ratings, taste.md,
channels.md) and is gitignored. A fresh clone only has the small sample in
`examples/wl/`: reads fall back to it so the board works straight away, but
every write needs a real `wl/` (`python -m rundown init` creates one).
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from .config import ROOT

DATA_DIR = ROOT / "wl"
EXAMPLE_DIR = ROOT / "examples" / "wl"

# The two guidance files every tiering/gist agent reads. They ship as generic
# templates and are meant to be rewritten in your own words.
GUIDE_FILES = ("taste.md", "channels.md")


def wl_root() -> Path:
    """The directory reads come from: your wl/ if it exists, else the sample."""
    return DATA_DIR if DATA_DIR.is_dir() else EXAMPLE_DIR


def using_examples(root: Path | None = None) -> bool:
    return (root or wl_root()).resolve() != DATA_DIR.resolve()


def init(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="rundown init",
        description="Create your own wl/ data folder (gitignored): taste.md and channels.md "
                    "templates plus empty rating stores, ready for your Watch Later list.",
    )
    p.add_argument("--sample", action="store_true",
                   help="copy the whole sample corpus instead, to play with a board you can write to")
    a = p.parse_args(argv)

    if DATA_DIR.exists():
        print(f"{DATA_DIR} already exists - leaving it alone")
        return 1
    if not a.sample:
        DATA_DIR.mkdir(parents=True)
        for name in GUIDE_FILES:
            shutil.copy2(EXAMPLE_DIR / name, DATA_DIR / name)
        for name in ("ratings.json", "evals.json"):
            (DATA_DIR / name).write_text("{}\n", encoding="utf-8")
        (DATA_DIR / "tiers.csv").write_text(
            "video_id,grade,mode,score,reason,pitch,confidence\n", encoding="utf-8")
        (DATA_DIR / "gist-queue.json").write_text(
            json.dumps({"queue": [], "done": [], "skipped": []}, indent=1) + "\n", encoding="utf-8")
        print(f"created {DATA_DIR} with template taste.md and channels.md")
        print("next: rewrite those two files in your own words, then pull in your "
              "Watch Later list (see INSTALL.md).")
    else:
        shutil.copytree(EXAMPLE_DIR, DATA_DIR)
        print(f"copied the sample corpus to {DATA_DIR}")
        print("delete wl/ and run `rundown init` again when you want to start on your own list.")
    return 0
