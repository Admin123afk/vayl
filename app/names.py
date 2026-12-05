"""Nombres de archivo seguros para el navegador."""

from __future__ import annotations

import re
from urllib.parse import quote


def file_stem(username: str | None, post_id: str | None) -> str:
    user = re.sub(r"[^A-Za-z0-9._-]+", "", username or "")[:40] or "tiktok"
    pid = re.sub(r"[^A-Za-z0-9]+", "", str(post_id or ""))[:30] or "post"
    return f"nitido_{user}_{pid}"


def content_disposition(filename: str) -> str:
    clean = (
        filename.replace('"', "")
        .replace("\\", "")
        .replace("\r", "")
        .replace("\n", "")
        .strip()
        or "nitido.bin"
    )
    ascii_name = clean.encode("ascii", "ignore").decode() or "nitido.bin"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(clean)}"
