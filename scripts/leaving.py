"""The videos the owner said may leave YouTube's Watch Later list (finished, or "Remove" on Done).

    python scripts/leaving.py            # how many wait, and for what
    python scripts/leaving.py ids        # the confirmed ones, for rundownRemove.run([...])
    python scripts/leaving.py done ID... # rundownRemove.removed: taken off the list just now

The browser extension removes them (extension/sync.js). Without it, scripts/wl-remove.js does it on the
signed-in page, with the owner's OK for that run. `done` takes only confirmed videos. An id may start with a dash.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rundown import leaving, saved  # noqa: E402

ROOT = Path("wl")


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ratings = json.loads((ROOT / "ratings.json").read_text(encoding="utf-8"))
    left = json.loads((ROOT / "left.json").read_text(encoding="utf-8")) if (ROOT / "left.json").exists() else {}
    now = leaving.states(ROOT, ratings, [*saved.off_list(saved.load(ROOT)), *left])
    confirmed = [v for v, s in now.items() if s == "confirmed"]
    if argv[:1] == ["ids"]:
        print(json.dumps(confirmed))
    elif argv[:1] == ["done"]:
        wrong = [v for v in argv[1:] if v not in confirmed]
        if wrong or not argv[1:]:
            print(f"REFUSED, nothing written. Not confirmed: {wrong}")
            return 1
        leaving.decide(ROOT, argv[1:], "removed")
        print(f"{len(argv) - 1} noted as removed")
    elif argv:
        print(__doc__)
        return 2
    else:
        with (ROOT / "index.csv").open(newline="", encoding="utf-8-sig") as f:
            titles = {r["video_id"]: r["title"] for r in csv.DictReader(f)}
        print(dict(Counter(now.values())))
        for v in confirmed:
            print(f"  {v}  {titles.get(v, '')[:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
