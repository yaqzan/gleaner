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
    """RUNDOWN_* settings also answer to their older GLEANER_* and SCRIBE_*
    spellings: an ignored key would silently leave the API open."""
    value = _lookup(name)
    if name.startswith("RUNDOWN_"):
        for old in ("GLEANER_", "SCRIBE_"):
            value = value or _lookup(old + name[len("RUNDOWN_"):])
    return value or default


def api_key() -> str | None:
    """If set, everything that needs auth requires it (X-API-Key or Bearer); if not, only your own devices get in."""
    return get("RUNDOWN_API_KEY")


def cookies_path() -> Path | None:
    """Netscape cookies.txt for YouTube auth: the Watch Later list, nothing else."""
    raw = get("RUNDOWN_COOKIES")
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p  # relative paths are relative to the repo, not the CWD
    return p if p.exists() else None
