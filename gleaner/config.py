"""Tiny .env loader (no dependency). Env vars win over .env file values."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_ENV_FILE = ROOT / ".env"
_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = {}
        if _ENV_FILE.exists():
            for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                _cache[k.strip()] = v.strip().strip('"').strip("'")
    return _cache


def _lookup(name: str) -> str | None:
    return os.environ.get(name) or _load().get(name)


def get(name: str, default: str | None = None) -> str | None:
    """GLEANER_* settings also answer to their pre-rename SCRIBE_* spelling,
    so an existing .env keeps working unchanged."""
    value = _lookup(name)
    if not value and name.startswith("GLEANER_"):
        value = _lookup("SCRIBE_" + name[len("GLEANER_"):])
    return value or default


def api_key() -> str | None:
    """If set, /api/transcript and /go require it (X-API-Key or Bearer)."""
    return get("GLEANER_API_KEY")


def cookies_path() -> Path | None:
    """Netscape cookies.txt for YouTube auth (Watch Later, age-restricted)."""
    raw = get("GLEANER_COOKIES")
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p  # relative paths are relative to the repo, not the CWD
    return p if p.exists() else None
