"""Builds clipboard payloads: raw transcript (+header) or full triage prompt.

build_prompt() is the one seam for automation: anything that runs the triage
step for you (a Claude Code subagent, a script of your own) takes its output
instead of the clipboard. Nothing else needs to change.
"""
from __future__ import annotations

from pathlib import Path

from .models import TranscriptResult, fmt_duration

_PROMPTS = Path(__file__).parent / "prompts"
_TRIAGE_PATH = _PROMPTS / "triage.md"            # your own copy, gitignored
_TRIAGE_EXAMPLE = _PROMPTS / "triage.example.md"  # shipped default


def triage_instructions() -> str:
    path = _TRIAGE_PATH if _TRIAGE_PATH.exists() else _TRIAGE_EXAMPLE
    return path.read_text(encoding="utf-8")


def build_header(r: TranscriptResult) -> str:
    lines = [
        f"Video: {r.title or r.video_id}",
        f"Channel: {r.channel or 'unknown'}",
        f"URL: {r.url}",
    ]
    cap = r.language or "unknown"
    if r.is_generated is True:
        cap += " (auto-generated)"
    elif r.is_generated is False:
        cap += " (manual)"
    lines.append(f"Captions: {cap}")
    lines.append(
        f"Size: ~{fmt_duration(r.duration_est)} of video, "
        f"{r.words:,} words (~{r.est_tokens:,} tokens)"
    )
    for h in r.quality_hints():
        lines.append(f"Note: {h}")
    return "\n".join(lines)


def build_output(r: TranscriptResult, timestamps: bool = False, header: bool = True) -> str:
    body = r.text_with_timestamps if timestamps else r.text
    if header:
        return build_header(r) + "\n\n" + body
    return body


def build_prompt(r: TranscriptResult, timestamps: bool = False) -> str:
    body = r.text_with_timestamps if timestamps else r.text
    return (
        triage_instructions().strip()
        + "\n\n---\n\n"
        + build_header(r)
        + "\n\nTranscript:\n"
        + body
        + "\n"
    )
