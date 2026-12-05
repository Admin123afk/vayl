"""Cloudflare Turnstile, solo si hay sitio y secreto."""

from __future__ import annotations

import logging

from curl_cffi import requests as creq

from app.errors import AppError
from app.settings import turnstile_enabled, turnstile_secret

log = logging.getLogger("vayl.turnstile")


def verify(token: str, ip: str) -> None:
    if not turnstile_enabled():
        return
    if not token:
        raise AppError("Confirma que no eres un robot para continuar.", 400, "turnstile")
    try:
        response = creq.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": turnstile_secret(), "response": token, "remoteip": ip},
            timeout=12,
        )
        data = response.json()
    except Exception as exc:
        log.info("turnstile no respondió: %s", type(exc).__name__)
        raise AppError("No se pudo comprobar el reto. Inténtalo de nuevo.", 502, "turnstile") from exc
    if not data.get("success"):
        raise AppError("El reto no es válido. Recarga la página e inténtalo otra vez.", 400, "turnstile")
