"""Build a bulk tiering batch: next-N untiered videos in rank order (newest
first), bundled excerpts + labeled thumbnail contact sheets, chunked.

    python scripts/batch_prep.py wl/batch2 90 15
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _load_latest(index: Path) -> list[dict]:
    with index.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    latest: dict[str, dict] = {}
    for r in rows:
        latest[r["video_id"]] = r
    return sorted(latest.values(), key=lambda r: int(r["wl_rank"] or 0))


def _excerpt_body(root: Path, r: dict) -> str:
    p = r.get("excerpt_file") or ""
    if not p:
        return "NO TRANSCRIPT (no captions) - judge from metadata + contact sheet."
    text = (root / p).read_text(encoding="utf-8")
    parts = text.split("\n\n", 1)
    return parts[1].strip() if len(parts) > 1 else text.strip()


def main(out: str = "wl/batch2", count: int = 90, chunk: int = 15) -> int:
    count, chunk = int(count), int(chunk)
    root = Path("wl")
    out_dir = Path(out)
    thumbs = out_dir / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)

    tiered: set[str] = set()
    tiers = root / "tiers.csv"
    if tiers.exists():
        with tiers.open(newline="", encoding="utf-8-sig") as f:
            tiered = {r["video_id"] for r in csv.DictReader(f)}

    rows = _load_latest(root / "index_enriched.csv")
    eligible = [
        r for r in rows
        if r["video_id"] not in tiered
        and (
            r["status"] == "ok"
            or (r["status"] == "no_captions" and (r.get("title") or "").strip())
        )
    ]
    picked = eligible[:count]
    n_chunks = (len(picked) + chunk - 1) // chunk

    with (out_dir / "selection.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(
            f, fieldnames=["chunk", "pos", "video_id", "wl_rank", "title", "channel",
                           "upload_date", "inferred_added", "sought_out", "duration_s",
                           "words", "status"],
            extrasaction="ignore",
        )
        w.writeheader()
        for i, r in enumerate(picked):
            w.writerow({"chunk": i // chunk + 1, "pos": i % chunk + 1, **r})

    for c in range(n_chunks):
        part = picked[c * chunk: (c + 1) * chunk]
        blocks = []
        for i, r in enumerate(part, 1):
            head = (
                f"=== VIDEO {i}: {r['video_id']} ===\n"
                f"rank {r['wl_rank']} | {r.get('title') or '(unknown)'} | "
                f"{r.get('channel') or '(unknown)'} | {r.get('duration_s') or '?'}s | "
                f"uploaded {r.get('upload_date') or '?'} | "
                f"added~{r.get('inferred_added') or '?'} | "
                f"sought_out={r.get('sought_out') or '?'} | status={r['status']}"
            )
            hints = (r.get("hints") or "").strip()
            if hints:
                head += f"\nhints: {hints}"
            blocks.append(head + "\n\n" + _excerpt_body(root, r))
        (out_dir / f"bundle-{c + 1}.txt").write_text(
            "\n\n".join(blocks) + "\n", encoding="utf-8"
        )

    import requests

    for r in picked:
        t = thumbs / f"{r['video_id']}.jpg"
        if t.exists():
            continue
        try:
            resp = requests.get(
                f"https://i.ytimg.com/vi/{r['video_id']}/mqdefault.jpg", timeout=10
            )
            if resp.ok:
                t.write_bytes(resp.content)
        except Exception:  # noqa: BLE001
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
        page = browser.new_page(viewport={"width": 980, "height": 1200})
        for c in range(n_chunks):
            part = picked[c * chunk: (c + 1) * chunk]
            cells = []
            for i, r in enumerate(part, 1):
                t = thumbs / f"{r['video_id']}.jpg"
                src = t.resolve().as_uri() if t.exists() else ""
                cells.append(cell.format(src=src, i=i, vid=r["video_id"]))
            page.set_content(
                '<body style="background:#111;margin:0;width:960px">'
                + "".join(cells) + "</body>"
            )
            page.locator("body").screenshot(path=str(out_dir / f"sheet-{c + 1}.png"))
        browser.close()

    print(f"batch ready: {len(picked)} videos in {n_chunks} chunks -> {out_dir}")
    print(f"rank range: {picked[0]['wl_rank']}..{picked[-1]['wl_rank']}" if picked else "empty")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
