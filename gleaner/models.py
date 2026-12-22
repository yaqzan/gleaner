"""Data model for an extracted transcript."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SOUND_TAG_RE = re.compile(r"^\[[^\]]{1,40}\]$")  # [Music], [Applause], ...


def fmt_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return "unknown length"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


@dataclass
class Segment:
    start: float  # seconds
    text: str


@dataclass
class TranscriptResult:
    video_id: str
    url: str
    strategy: str
    language: str = ""
    is_generated: bool | None = None
    title: str = ""
    channel: str = ""
    upload_date: str = ""  # YYYYMMDD from yt-dlp, if known
    duration: float | None = None  # seconds, if a strategy reported it
    segments: list[Segment] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)  # description, chapters...: see details.py

    # ---- derived ----
    @property
    def text(self) -> str:
        return "\n".join(s.text for s in self.segments)

    @property
    def text_with_timestamps(self) -> str:
        return "\n".join(f"[{_fmt_ts(s.start)}] {s.text}" for s in self.segments)

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def est_tokens(self) -> int:
        return max(1, self.chars // 4)

    @property
    def duration_est(self) -> float | None:
        if self.duration:
            return self.duration
        if self.segments:
            return self.segments[-1].start
        return None

    def quality_hints(self) -> list[str]:
        """Heuristics for 'this probably is not summarizable from text alone'."""
        hints: list[str] = []
        if not self.segments:
            return ["no transcript segments"]
        if self.words < 150:
            hints.append(
                "very short transcript (<150 words) - likely not summarizable from text alone"
            )
        tag_segs = sum(1 for s in self.segments if _SOUND_TAG_RE.match(s.text.strip()))
        if tag_segs / len(self.segments) > 0.4:
            hints.append(
                f"{tag_segs}/{len(self.segments)} segments are sound tags like [Music] - "
                "mostly non-speech content (music video / highlights / gameplay?)"
            )
        return hints

    def to_dict(self) -> dict:
        return {
            "video_id": self.video_id,
            "url": self.url,
            "strategy": self.strategy,
            "language": self.language,
            "is_generated": self.is_generated,
            "title": self.title,
            "channel": self.channel,
            "upload_date": self.upload_date,
            "duration_est": self.duration_est,
            "duration_display": fmt_duration(self.duration_est),
            "segments": len(self.segments),
            "chars": self.chars,
            "words": self.words,
            "est_tokens": self.est_tokens,
            "quality_hints": self.quality_hints(),
            "notes": self.notes,
        }
