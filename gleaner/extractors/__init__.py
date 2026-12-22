"""Strategy chain: api -> ytdlp -> browser. First success wins."""
from __future__ import annotations

import importlib
import time

from ..metadata import fetch_oembed
from ..models import TranscriptResult
from ..videoid import canonical_url
from .base import StrategyError, StrategyOutput

ORDER = ["api", "ytdlp", "browser"]


class ExtractionError(Exception):
    def __init__(self, notes: list[str]):
        super().__init__("all extraction strategies failed")
        self.notes = notes

    def __str__(self) -> str:
        return "all extraction strategies failed:\n  " + "\n  ".join(self.notes)


def extract(
    video_id: str,
    strategy: str = "auto",
    langs: tuple[str, ...] = ("en",),
    headless: bool = True,
    debug_dir: str | None = None,
) -> TranscriptResult:
    if strategy in (None, "", "auto"):
        names = ORDER
    else:
        # comma-separated ordered list, e.g. "ytdlp,api"
        names = [s.strip() for s in strategy.split(",") if s.strip()]
    notes: list[str] = []
    out: StrategyOutput | None = None
    used = ""

    # Failures that are about the video itself, not the access method - no
    # point spending ~40s launching a browser to re-confirm them.
    terminal = {"unavailable", "no_captions", "age_restricted"}
    seen_codes: set[str] = set()

    for name in names:
        if name == "browser" and len(names) > 1 and seen_codes & terminal:
            notes.append("browser: skipped (video-level failure already confirmed)")
            continue
        t0 = time.monotonic()
        try:
            mod = importlib.import_module(f".{name}", __package__)
            kwargs = {"langs": langs}
            if name == "browser":
                kwargs.update(headless=headless, debug_dir=debug_dir)
            out = mod.fetch(video_id, **kwargs)
            used = name
            notes.append(
                f"{name}: ok - {len(out.segments)} segments in {time.monotonic() - t0:.1f}s"
            )
            break
        except StrategyError as e:
            seen_codes.add(e.code)
            notes.append(f"{name}: {e.code} - {e.message} ({time.monotonic() - t0:.1f}s)")
        except Exception as e:  # noqa: BLE001 - keep the chain moving
            notes.append(
                f"{name}: unexpected {type(e).__name__}: {str(e)[:200]} "
                f"({time.monotonic() - t0:.1f}s)"
            )

    if out is None:
        raise ExtractionError(notes)

    meta = dict(out.meta)
    if not meta.get("title"):
        meta.update(fetch_oembed(video_id))

    return TranscriptResult(
        video_id=video_id,
        url=canonical_url(video_id),
        strategy=used,
        language=out.language,
        is_generated=out.is_generated,
        title=meta.get("title", ""),
        channel=meta.get("channel", ""),
        upload_date=meta.get("upload_date") or "",
        duration=meta.get("duration"),
        segments=out.segments,
        notes=notes,
        details=meta.get("details") or {},
    )
