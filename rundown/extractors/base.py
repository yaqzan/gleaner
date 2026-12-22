"""Shared types for extraction strategies."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..models import Segment


class StrategyError(Exception):
    """A strategy failed in a understood way; the chain moves to the next one."""

    def __init__(self, code: str, message: str, available_languages: list | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.available_languages = available_languages or []


@dataclass
class StrategyOutput:
    segments: list[Segment]
    language: str = ""
    is_generated: bool | None = None
    meta: dict = field(default_factory=dict)  # title / channel / duration / details if known
