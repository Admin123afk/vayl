"""Lo que se configura con variables de entorno. Nada de esto es obligatorio para probar en local."""

from __future__ import annotations

import os
from pathlib import Path


def _text(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _int(name: str, default: int, low: int, high: int) -> int:
    raw = _text(name)
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return min(high, max(low, value))


def secret() -> str:
    return _text("VAYL_SECRET") or _text("NITIDO_SECRET")


def redis_url() -> str:
    return _text("REDIS_URL") or _text("REDIS_TLS_URL")


def queue_mode() -> str:
    """inline corre el trabajo en el proceso web. rq lo manda a un worker."""
    mode = _text("VAYL_QUEUE", "inline").lower()
    return "rq" if mode == "rq" else "inline"


def proxy_url() -> str:
    return _text("PROXY_URL")


def turnstile_site_key() -> str:
    return _text("TURNSTILE_SITE_KEY")


def turnstile_secret() -> str:
    return _text("TURNSTILE_SECRET")


def turnstile_enabled() -> bool:
    return bool(turnstile_site_key() and turnstile_secret())


def contact_email() -> str:
    return _text("CONTACT_EMAIL")


def tmp_dir() -> Path:
    path = Path(_text("VAYL_TMP", "/tmp/vayl"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def pyupdates_dir() -> Path:
    return Path(_text("VAYL_PYUPDATES", "/opt/pyupdates"))


RATE_PER_MIN = _int("VAYL_RATE_PER_MIN", 24, 1, 600)
MAX_BODY = _int("VAYL_MAX_BODY", 32_768, 1024, 1_000_000)
JOB_TIMEOUT = _int("VAYL_JOB_TIMEOUT", 900, 30, 3600)
CACHE_TTL = _int("VAYL_CACHE_TTL", 120, 15, 3600)
FILE_TTL = _int("VAYL_FILE_TTL", 900, 60, 7200)
MAX_BATCH = _int("VAYL_MAX_BATCH", _int("NITIDO_MAX_BATCH", 8, 1, 20), 1, 20)
