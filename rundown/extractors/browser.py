"""Strategy 3: real browser automation (Playwright driving system Edge/Chrome).

This is the productionized version of the DevTools snippet this project
started from: open the watch page, open the transcript panel, scrape
segments. Slowest, but sees exactly what a human sees, so it survives API
blocks. Selectors cover both the 2025 lit markup (transcript-segment-view-model
+ span.ytAttributedStringHost) and the older polymer markup
(ytd-transcript-segment-renderer .segment-text).
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..models import Segment
from ..videoid import canonical_url
from .base import StrategyError, StrategyOutput

_SEGMENT_SELECTOR = "transcript-segment-view-model, ytd-transcript-segment-renderer"

_JS_PANEL_STATE = """
() => {
  if (document.querySelector('transcript-segment-view-model, ytd-transcript-segment-renderer')) return 'open';
  const direct = document.querySelector('ytd-video-description-transcript-section-renderer button');
  if (direct) { direct.click(); return 'clicked'; }
  const byLabel = [...document.querySelectorAll('button')].find(b =>
    /show transcript/i.test(b.getAttribute('aria-label') || '') ||
    /show transcript/i.test(b.textContent || ''));
  if (byLabel) { byLabel.click(); return 'clicked'; }
  const expand = document.querySelector(
    'tp-yt-paper-button#expand, #description-inline-expander #expand, #expand');
  if (expand) { expand.click(); return 'expanded'; }
  return 'not-found';
}
"""

_JS_SCRAPE = r"""
() => {
  const els = [...document.querySelectorAll('transcript-segment-view-model, ytd-transcript-segment-renderer')];
  return els.map(el => {
    const tsEl = el.querySelector('.segment-timestamp, [class*="timestamp" i]');
    const txEl = el.querySelector('span.ytAttributedStringHost, .segment-text, yt-formatted-string.segment-text');
    const ts = tsEl ? tsEl.textContent.trim() : '';
    let text = txEl ? txEl.textContent.trim() : '';
    if (!text) text = el.innerText.replace(/^\s*\d+(?::\d+)+\s*/, '').trim();
    return { ts, text };
  }).filter(s => s.text);
}
"""

_JS_META = """
() => {
  const t = document.querySelector('h1.ytd-watch-metadata yt-formatted-string, h1 yt-formatted-string');
  const c = document.querySelector('ytd-channel-name#channel-name a, #owner #channel-name a');
  return {
    title: t ? t.textContent.trim() : (document.title || '').replace(/ - YouTube$/, ''),
    channel: c ? c.textContent.trim() : ''
  };
}
"""


def _ts_to_seconds(ts: str) -> float:
    try:
        parts = [int(p) for p in ts.strip().split(":") if p != ""]
    except ValueError:
        return 0.0
    secs = 0
    for p in parts:
        secs = secs * 60 + p
    return float(secs)


def _dump_debug(page, debug_dir: str | None, tag: str) -> str:
    if not debug_dir:
        return ""
    try:
        d = Path(debug_dir)
        d.mkdir(parents=True, exist_ok=True)
        png = d / f"{tag}.png"
        page.screenshot(path=str(png), full_page=False)
        (d / f"{tag}.html").write_text(page.content(), encoding="utf-8")
        return f" (debug dump: {png})"
    except Exception:  # noqa: BLE001 - debug dump is best-effort
        return ""


def fetch(
    video_id: str,
    langs: tuple[str, ...] = ("en",),  # noqa: ARG001 - panel shows the default track
    headless: bool = True,
    debug_dir: str | None = None,
) -> StrategyOutput:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise StrategyError("missing_dep", "playwright is not installed")

    url = canonical_url(video_id)
    with sync_playwright() as p:
        browser, last_err = None, None
        for channel in ("msedge", "chrome", None):
            try:
                kwargs = {"headless": headless}
                if channel:
                    kwargs["channel"] = channel
                browser = p.chromium.launch(**kwargs)
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
        if browser is None:
            raise StrategyError(
                "no_browser",
                f"Could not launch Edge/Chrome via Playwright: {last_err}",
            )

        try:
            ctx = browser.new_context(
                locale="en-US", viewport={"width": 1280, "height": 900}
            )
            page = ctx.new_page()
            # Skip heavy assets; the transcript panel is plain DOM.
            page.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in ("image", "media", "font")
                else route.continue_(),
            )
            page.goto(url, wait_until="domcontentloaded", timeout=45000)

            # Best-effort consent dismissal (EU cookie wall etc.)
            for sel in (
                'button[aria-label*="Reject all" i]',
                'button[aria-label*="Accept all" i]',
            ):
                try:
                    page.locator(sel).first.click(timeout=1500)
                    page.wait_for_timeout(800)
                    break
                except Exception:  # noqa: BLE001
                    pass

            state = ""
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                state = page.evaluate(_JS_PANEL_STATE)
                if state == "open":
                    break
                page.wait_for_timeout(600)

            # The words saved.py and wlrun take for a block: wait for hours, don't try again.
            wall = page.evaluate("() => /not a bot/i.test(document.body.innerText)"
                                 " || !!document.querySelector('iframe[src*=\"recaptcha\"]')")
            if state != "open" and wall:
                raise StrategyError("blocked", "YouTube asks to confirm you're not a bot")

            if state != "open":
                try:
                    page.wait_for_selector(
                        _SEGMENT_SELECTOR, timeout=10000, state="attached"
                    )
                except Exception:  # noqa: BLE001
                    hint = _dump_debug(page, debug_dir, f"{video_id}-no-panel")
                    raise StrategyError(
                        "browser_no_panel",
                        "Could not open the transcript panel "
                        f"(last state: {state}). The video may have no captions "
                        "or the page layout changed." + hint,
                    )

            # Wait for the segment count to stop growing.
            prev, stable = -1, 0
            for _ in range(40):
                cnt = page.evaluate(
                    f"() => document.querySelectorAll('{_SEGMENT_SELECTOR}').length"
                )
                if cnt == prev and cnt > 0:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                prev = cnt
                page.wait_for_timeout(400)

            raw = page.evaluate(_JS_SCRAPE)
            meta = page.evaluate(_JS_META)

            if not raw:
                hint = _dump_debug(page, debug_dir, f"{video_id}-empty")
                raise StrategyError(
                    "browser_empty",
                    "Transcript panel opened but no segments were scraped "
                    "(selectors may need updating)." + hint,
                )

            segments = [
                Segment(
                    start=_ts_to_seconds(r["ts"]),
                    text=re.sub(r"\s+", " ", r["text"]).strip(),
                )
                for r in raw
                if r["text"].strip()
            ]
            return StrategyOutput(
                segments=segments,
                language="",
                is_generated=None,
                meta={
                    "title": meta.get("title", ""),
                    "channel": meta.get("channel", ""),
                },
            )
        finally:
            browser.close()
