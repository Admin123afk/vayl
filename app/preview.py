"""Firma las miniaturas para no reenviar cualquier dirección al navegador."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from app.errors import AppError
from app.extract import Item, media_host_ok
from app.settings import secret


def signing_key() -> bytes:
    value = secret() or os.environ.get("NITIDO_SECRET", "")
    if not value:
        value = secrets.token_hex(32)
        os.environ["VAYL_SECRET"] = value
    return value.encode()


def sign(url: str) -> str:
    payload = json.dumps({"u": url, "e": int(time.time()) + 1200}, separators=(",", ":")).encode()
    signature = hmac.new(signing_key(), payload, hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload + b"." + signature).decode()


def unsign(token: str) -> str:
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.urlsafe_b64decode(padded.encode())
        payload, signature = raw.rsplit(b".", 1)
        expected = hmac.new(signing_key(), payload, hashlib.sha256).hexdigest().encode()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("firma")
        data = json.loads(payload)
        if int(data["e"]) < time.time():
            raise ValueError("caducó")
        url = data["u"]
        if not isinstance(url, str) or not media_host_ok(url):
            raise ValueError("host")
        return url
    except AppError:
        raise
    except Exception as exc:
        raise AppError("La vista previa no es válida o caducó. Vuelve a preparar el enlace.", 400, "preview") from exc


def present(item: Item) -> dict:
    data = dict(item.public)
    author = dict(data.get("author") or {})
    if item.avatar_url and media_host_ok(item.avatar_url):
        author["avatar"] = "/api/media?token=" + sign(item.avatar_url)
    data["author"] = author
    if item.thumb_url and media_host_ok(item.thumb_url):
        data["thumbnail"] = "/api/media?token=" + sign(item.thumb_url)
    else:
        data["thumbnail"] = None
    data["images"] = [
        {
            "index": index,
            "width": image.get("width"),
            "height": image.get("height"),
            "src": "/api/media?token=" + sign(image.get("preview") or image["url"]),
        }
        for index, image in enumerate(item.images)
        if image.get("url") and media_host_ok(image["url"])
    ]
    return data
