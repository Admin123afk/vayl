"""Comprueba un enlace público de cada plataforma. No baja el archivo entero."""

from __future__ import annotations

import json
import logging
import os
import sys

from app.log import setup

log = logging.getLogger("vayl.smoke")

DEFAULTS = {
    "tiktok": "https://www.tiktok.com/@natgeo/video/7482158361014799659",
    "x": "https://x.com/NASA/status/2119846862286930036",
    "instagram": "https://www.instagram.com/p/DbENmPQD5kr/",
}


def links() -> dict[str, str]:
    found = {}
    for name, fallback in DEFAULTS.items():
        found[name] = os.environ.get(f"VAYL_SMOKE_{name.upper()}", fallback).strip() or fallback
    return found


def run() -> bool:
    from app.extract import describe

    ok = True
    for name, url in links().items():
        try:
            item = describe(url)
            log.info(
                json.dumps(
                    {
                        "event": "smoke",
                        "platform": name,
                        "ok": True,
                        "id": item.public.get("id"),
                        "kind": item.public.get("kind"),
                    },
                    ensure_ascii=False,
                )
            )
        except Exception as exc:
            ok = False
            log.error(
                json.dumps(
                    {
                        "event": "smoke",
                        "platform": name,
                        "ok": False,
                        "error": str(getattr(exc, "message", exc))[:300],
                    },
                    ensure_ascii=False,
                )
            )
    return ok


def main() -> None:
    setup()
    raise SystemExit(0 if run() else 1)


if __name__ == "__main__":
    main()
