"""Build the calibration-30 inputs: stratified selection, bundled excerpt
files (one per 10-video chunk), and labeled thumbnail contact sheets.

This is also the Phase-3 chunk template: one bundle file + one contact sheet
per chunk means a tiering agent needs ~4 Read calls total instead of ~20.

Run AFTER the sweep + backfill + infer_added. Deterministic (seeded)."""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

CHUNKS = 3
PER_CHUNK = 10

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _load(index: Path) -> list[dict]:
    with index.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    latest: dict[str, dict] = {}
    for r in rows:
        latest[r["video_id"]] = r
    return sorted(latest.values(), key=lambda r: int(r["wl_rank"] or 0))


def _pick(rows: list[dict]) -> list[dict]:
    """10 per rank-tertile: ~9 ok + 1 no_captions, channel-diverse, seeded."""
    rng = random.Random(42)
    n = len(rows)
    tertiles = [rows[: n // 3], rows[n // 3: 2 * n // 3], rows[2 * n // 3:]]
    picked: list[dict] = []
    for t in tertiles:
        ok = [r for r in t if r["status"] == "ok"]
        nc = [r for r in t if r["status"] == "no_captions" and (r.get("title") or "").strip()]
        sought = [r for r in ok if r.get("sought_out") == "yes"]
        chosen: list[dict] = []
        seen_ch: set[str] = set()
        # one sought-out per tertile when available
        if sought:
            s = rng.choice(sought)
            chosen.append(s)
            seen_ch.add(s.get("channel") or "")
        # spread the rest across the tertile, avoiding channel repeats
        want_ok = PER_CHUNK - 1 - len(chosen) if nc else PER_CHUNK - len(chosen)
        step = max(1, len(ok) // (want_ok + 1))
        i = rng.randrange(step) if step > 1 else 0
        while len(chosen) < (PER_CHUNK - 1 if nc else PER_CHUNK) and i < len(ok):
            r = ok[i]
            ch = r.get("channel") or ""
            if r not in chosen and (ch not in seen_ch or len(ok) - i <= want_ok):
                chosen.append(r)
                seen_ch.add(ch)
            i += step
        j = 0
        while len(chosen) < (PER_CHUNK - 1 if nc else PER_CHUNK) and j < len(ok):
            if ok[j] not in chosen:
                chosen.append(ok[j])
            j += 1
        if nc:
            chosen.append(rng.choice(nc))
        picked.extend(chosen[:PER_CHUNK])
    return picked


def _excerpt_body(root: Path, r: dict) -> str:
    p = r.get("excerpt_file") or ""
    if not p:
        return "NO TRANSCRIPT (no captions) - judge from metadata + contact sheet."
    text = (root / p).read_text(encoding="utf-8")
    parts = text.split("\n\n", 1)
    return parts[1].strip() if len(parts) > 1 else text.strip()


def main(index: str = "wl/index_enriched.csv") -> int:
    root = Path("wl")
    calib = root / "calib"
    thumbs = calib / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)

    rows = _load(Path(index))
    picked = _pick(rows)

    # selection.csv for the report + later join
    with (calib / "selection.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(
            f, fieldnames=["chunk", "pos", "video_id", "wl_rank", "title", "channel",
                           "upload_date", "inferred_added", "sought_out", "duration_s",
                           "words", "status"],
            extrasaction="ignore",
        )
        w.writeheader()
        for i, r in enumerate(picked):
            w.writerow({"chunk": i // PER_CHUNK + 1, "pos": i % PER_CHUNK + 1, **r})

    # bundles
    for c in range(CHUNKS):
        chunk = picked[c * PER_CHUNK: (c + 1) * PER_CHUNK]
        blocks = []
        for i, r in enumerate(chunk, 1):
            dur = r.get("duration_s") or "?"
            head = (
                f"=== VIDEO {i}: {r['video_id']} ===\n"
                f"rank {r['wl_rank']} | {r.get('title') or '(unknown)'} | "
                f"{r.get('channel') or '(unknown)'} | {dur}s | "
                f"uploaded {r.get('upload_date') or '?'} | "
                f"added~{r.get('inferred_added') or '?'} | "
                f"sought_out={r.get('sought_out') or '?'} | status={r['status']}"
            )
            hints = (r.get("hints") or "").strip()
            if hints:
                head += f"\nhints: {hints}"
            blocks.append(head + "\n\n" + _excerpt_body(root, r))
        (calib / f"bundle-{c + 1}.txt").write_text(
            "\n\n".join(blocks) + "\n", encoding="utf-8"
        )

    # thumbnails + contact sheets (2 cols x 5 rows per chunk)
    import requests

    for r in picked:
        out = thumbs / f"{r['video_id']}.jpg"
        if out.exists():
            continue
        try:
            resp = requests.get(
                f"https://i.ytimg.com/vi/{r['video_id']}/mqdefault.jpg", timeout=10
            )
            if resp.ok:
                out.write_bytes(resp.content)
        except Exception:  # noqa: BLE001 - a missing thumb is survivable
            pass

    from playwright.sync_api import sync_playwright

    cell = (
        '<div style="width:300px;margin:4px;display:inline-block;'
        'font:12px Consolas,monospace;color:#eee">'
        '<img src="{src}" style="width:300px;display:block">'
        "<div>#{i} {vid}</div></div>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 660, "height": 1100})
        for c in range(CHUNKS):
            chunk = picked[c * PER_CHUNK: (c + 1) * PER_CHUNK]
            cells = []
            for i, r in enumerate(chunk, 1):
                t = thumbs / f"{r['video_id']}.jpg"
                src = t.resolve().as_uri() if t.exists() else ""
                cells.append(cell.format(src=src, i=i, vid=r["video_id"]))
            page.set_content(
                '<body style="background:#111;margin:0;width:640px">'
                + "".join(cells) + "</body>"
            )
            page.locator("body").screenshot(path=str(calib / f"sheet-{c + 1}.png"))
        browser.close()

    print(f"calibration set ready: {len(picked)} videos -> {calib}")
    for c in range(CHUNKS):
        print(f"  bundle-{c + 1}.txt + sheet-{c + 1}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
