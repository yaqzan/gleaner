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


def get(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name) or _load().get(name) or default


def api_key() -> str | None:
    """If set, everything that needs auth requires it (X-API-Key or Bearer); if not, only your own devices get in."""
    return get("RUNDOWN_API_KEY")


def public_host() -> str:
    """The name strangers may read summaries on (public.py), or "": then there is no public side at all."""
    return (get("RUNDOWN_PUBLIC_HOST") or "").strip().lower()


def cookies_path() -> Path | None:
    """Netscape cookies.txt for YouTube auth: the Watch Later list, nothing else."""
    raw = get("RUNDOWN_COOKIES")
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p  # relative paths are relative to the repo, not the CWD
    return p if p.exists() else None
