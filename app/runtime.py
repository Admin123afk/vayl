"""Redis si hay REDIS_URL. Si no responde, el resto de la app sigue en memoria."""

from __future__ import annotations

import json
import logging
import time

from app import settings

log = logging.getLogger("vayl.runtime")
_CLIENT = None
_DISABLED = False
_FAILED_AT = 0.0


def _drop() -> None:
    global _CLIENT, _FAILED_AT
    _CLIENT = None
    _FAILED_AT = time.time()


def client():
    """Cliente Redis con respuestas en bytes, o None.

    Si Redis no está configurado, no se vuelve a intentar. Si está
    configurado y no responde, se reintenta a los 15 segundos para que
    un arranque lento no deje la web en memoria para siempre.
    """
    global _CLIENT, _DISABLED
    if _DISABLED:
        return None
    if _CLIENT is not None:
        return _CLIENT
    url = settings.redis_url()
    if not url:
        _DISABLED = True
        return None
    if _FAILED_AT and time.time() - _FAILED_AT < 15:
        return None
    try:
        from redis import Redis

        conn = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        conn.ping()
        _CLIENT = conn
        log.info("redis listo")
    except Exception as exc:
        log.warning("redis no está disponible: %s", type(exc).__name__)
        _drop()
    return _CLIENT


def reset_client() -> None:
    global _CLIENT, _DISABLED, _FAILED_AT
    _CLIENT = None
    _DISABLED = False
    _FAILED_AT = 0.0


def cache_get(key: str):
    conn = client()
    if not conn:
        return None
    try:
        raw = conn.get(f"vayl:desc:{key}")
    except Exception as exc:
        log.warning("redis no pudo leer la caché: %s", type(exc).__name__)
        _drop()
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    from app.extract import Item

    return Item(
        public=data.get("public") or {},
        canonical_url=data.get("canonical_url") or "",
        thumb_url=data.get("thumb_url"),
        avatar_url=data.get("avatar_url"),
        images=data.get("images") or [],
        videos=data.get("videos") or [],
        audio_url=data.get("audio_url"),
    )


def cache_put(key: str, item) -> None:
    conn = client()
    if not conn:
        return
    payload = {
        "public": item.public,
        "canonical_url": item.canonical_url,
        "thumb_url": item.thumb_url,
        "avatar_url": item.avatar_url,
        "images": item.images,
        "videos": item.videos,
        "audio_url": item.audio_url,
    }
    try:
        conn.setex(f"vayl:desc:{key}", settings.CACHE_TTL, json.dumps(payload))
    except Exception as exc:
        log.warning("redis no pudo guardar la caché: %s", type(exc).__name__)
        _drop()


def hit(ip: str, limit: int) -> bool:
    """True si esta IP ya pasó el cupo del minuto."""
    conn = client()
    if not conn:
        return False
    key = f"vayl:rl:{ip}"
    try:
        count = int(conn.incr(key))
        if count == 1:
            conn.expire(key, 60)
        return count > limit
    except Exception as exc:
        log.warning("redis no pudo contar: %s", type(exc).__name__)
        _drop()
        return False


def job_save(doc: dict, ttl: int = 3600) -> None:
    conn = client()
    if not conn:
        return
    try:
        conn.setex(f"vayl:job:{doc['id']}", ttl, json.dumps(doc))
    except Exception as exc:
        log.warning("redis no pudo guardar el trabajo: %s", type(exc).__name__)
        _drop()


def job_load(job_id: str) -> dict | None:
    conn = client()
    if not conn:
        return None
    try:
        raw = conn.get(f"vayl:job:{job_id}")
    except Exception as exc:
        log.warning("redis no pudo leer el trabajo: %s", type(exc).__name__)
        _drop()
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def ping() -> bool:
    conn = client()
    if not conn:
        return False
    try:
        return bool(conn.ping())
    except Exception:
        _drop()
        return False
