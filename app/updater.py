"""Una vez al día instala yt-dlp y gallery-dl nuevos y hace la prueba de humo.

Las librerías quedan en VAYL_PYUPDATES. La web y el worker las leen al
reiniciarse: si ese directorio existe, el proceso se cierra al ver un
sello nuevo y Docker lo vuelve a levantar.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from pathlib import Path

from app.log import setup
from app.settings import pyupdates_dir
from app.smoke import run as smoke

log = logging.getLogger("vayl.updater")


def install() -> None:
    target = pyupdates_dir()
    target.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-U",
            "--target",
            str(target),
            "yt-dlp",
            "gallery-dl",
        ]
    )
    (target / ".stamp").write_text(str(time.time()), encoding="utf-8")
    log.info("yt-dlp y gallery-dl actualizados en %s", target)


def main() -> None:
    setup()
    once = "--once" in sys.argv
    upgrade = "--no-upgrade" not in sys.argv
    while True:
        if upgrade:
            try:
                install()
            except Exception:
                log.exception("no se pudieron actualizar las librerías")
        try:
            if not smoke():
                log.error("la prueba de humo falló")
        except Exception:
            log.exception("la prueba de humo no pudo arrancar")
        if once:
            return
        time.sleep(24 * 60 * 60)


if __name__ == "__main__":
    main()
