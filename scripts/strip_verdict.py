"""One-time backfill: remove the WATCH VERDICT prose section from every gist,
after materializing its data (watch_why / expect fallbacks) into the RATINGS
json so nothing is lost. Backs up wl/summaries first.

    python scripts/strip_verdict.py [--dry]
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path("wl")
FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)
# Section start: '## WATCH VERDICT', '**WATCH VERDICT**' alone, or inline
# '**WATCH VERDICT**: text...'. Ends at the next section heading.
SECTION_RE = re.compile(
    r"(?:^|\n)(?:#{1,3}\s*WATCH VERDICT[^\n]*|\*\*WATCH VERDICT\*\*:?[^\n]*)"
    r"(?:\n(?!(?:#{1,3}\s+\S|\*\*[A-Z][A-Z' ]+\*\*))[^\n]*)*",
)


def first_sentence(text: str, cap: int) -> str:
    text = " ".join(text.split())
    m = re.search(r"(?<![0-9])\.(?:\s|$)", text)
    s = text[: m.end()].strip() if m else text
    return s[:cap].strip()


def main(dry: bool = False) -> int:
    summaries = ROOT / "summaries"
    files = sorted(summaries.glob("*.md"))
    if not dry:
        backup = ROOT / f"summaries-backup-{datetime.now():%Y%m%d-%H%M}"
        shutil.copytree(summaries, backup)
        print(f"backup: {backup} ({len(files)} files)")

    stripped = injected = missing = bad = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        fences = list(FENCE_RE.finditer(text))
        if not fences:
            bad += 1
            continue
        fence = fences[-1]
        try:
            data = json.loads(fence.group(1))
        except json.JSONDecodeError:
            bad += 1
            continue

        sec = SECTION_RE.search(text)
        changed = False
        if sec:
            body = re.sub(r"^\W*WATCH VERDICT\W*:?", "", sec.group(0).strip(),
                          flags=re.IGNORECASE).strip()
            if not (data.get("watch_why") or "").strip() and body:
                data["watch_why"] = first_sentence(body, 70)
                injected += 1
                changed = True
            if "verdict_note" not in data:
                data["verdict_note"] = ""
                changed = True
            new_text = text[: sec.start()] + text[sec.end():]
            stripped += 1
        else:
            missing += 1
            new_text = text
            if "verdict_note" not in data:
                data["verdict_note"] = ""
                changed = True

        if sec or changed:
            # rewrite the fence with the (possibly) updated json
            fences2 = list(FENCE_RE.finditer(new_text))
            fence2 = fences2[-1]
            new_text = (new_text[: fence2.start()]
                        + "```json\n" + json.dumps(data, indent=1) + "\n```"
                        + new_text[fence2.end():])
            new_text = re.sub(r"\n{3,}", "\n\n", new_text)
            if not dry:
                f.write_text(new_text, encoding="utf-8")

    print(f"files: {len(files)}  stripped: {stripped}  watch_why injected: {injected}  "
          f"no-section: {missing}  bad-json: {bad}{'  [DRY RUN]' if dry else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--dry" in sys.argv))
