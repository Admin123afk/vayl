"""Servidor de Nítido: vista previa y descarga con nombre de archivo."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import logging
import os
import secrets
import shutil
import subprocess
import tempfile
import time
import zipfile
from importlib.metadata import version
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from app.errors import AppError
from app.extract import (
    Item,
    clean_url,
    describe,
    fetch_bytes,
    image_meta,
    media_host_ok,
    parse_batch,
    platform_of,
    save_video,
)
from app.social import download_item_video
from app.names import content_disposition

log = logging.getLogger("nitido")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

STATIC = Path(__file__).resolve().parent / "static"
SECRET = (os.environ.get("NITIDO_SECRET") or secrets.token_hex(32)).encode()
MAX_BATCH = min(20, max(1, int(os.environ.get("NITIDO_MAX_BATCH", "8") or "8")))
_HITS: dict[str, list[float]] = {}

app = FastAPI(title="Nítido", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _borrar(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or "local"
    if request.client:
        return request.client.host
    return "local"


def _rate_limit(ip: str) -> None:
    now = time.time()
    hits = _HITS.setdefault(ip, [])
    cutoff = now - 60
    while hits and hits[0] < cutoff:
        hits.pop(0)
    if len(hits) >= 24:
        raise AppError(
            "Demasiadas peticiones desde aquí. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    hits.append(now)


def _sign(url: str) -> str:
    payload = json.dumps({"u": url, "e": int(time.time()) + 1200}, separators=(",", ":")).encode()
    # La firma va en hex: si fuera binaria, un byte 0x2e rompería el separador
    # y alguna miniatura del carrusel fallaría al azar.
    signature = hmac.new(SECRET, payload, hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload + b"." + signature).decode()


def _unsign(token: str) -> str:
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.urlsafe_b64decode(padded.encode())
        payload, signature = raw.rsplit(b".", 1)
        expected = hmac.new(SECRET, payload, hashlib.sha256).hexdigest().encode()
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
        author["avatar"] = "/api/media?token=" + _sign(item.avatar_url)
    data["author"] = author
    if item.thumb_url and media_host_ok(item.thumb_url):
        data["thumbnail"] = "/api/media?token=" + _sign(item.thumb_url)
    else:
        data["thumbnail"] = None
    data["images"] = [
        {
            "index": index,
            "width": image.get("width"),
            "height": image.get("height"),
            "src": "/api/media?token=" + _sign(image.get("preview") or image["url"]),
        }
        for index, image in enumerate(item.images)
        if image.get("url") and media_host_ok(image["url"])
    ]
    return data


def _to_mp3(source: Path, dest: Path) -> None:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-vn",
            "-acodec",
            "libmp3lame",
            "-q:a",
            "2",
            str(dest),
        ],
        capture_output=True,
        timeout=600,
        check=False,
    )
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
        log.info("ffmpeg no pudo crear el mp3")
        raise AppError("No se pudo convertir el audio a MP3.", 502, "audio")


def _video_file(url: str, dest: Path, index: int, variant: str) -> Item:
    if platform_of(clean_url(url)) == "tiktok":
        return save_video(url, dest, variant=variant)
    item = describe(url)
    download_item_video(item, index, dest)
    return item


def _download_sync(url: str, kind: str, index: int, variant: str) -> Response:
    if kind == "video":
        tmp = tempfile.mkdtemp(prefix="nitido-")
        try:
            dest = Path(tmp) / "video.mp4"
            item = _video_file(url, dest, index, variant)
            filename = f"{item.public['filename']}.mp4"
            return FileResponse(
                dest,
                media_type="video/mp4",
                filename=filename,
                background=BackgroundTask(_borrar, tmp),
            )
        except Exception:
            _borrar(tmp)
            raise

    item = describe(url)
    stem = item.public.get("filename") or "nitido"

    if kind == "image":
        if not item.images:
            raise AppError("Esta publicación no tiene fotos.", 400, "kind")
        if index < 0 or index >= len(item.images):
            raise AppError("Esa foto no está en la publicación.", 404, "index")
        data, header = fetch_bytes(item.images[index]["url"], 40_000_000)
        ctype, ext = image_meta(data, header)
        name = f"{stem}_{index + 1:02d}.{ext}"
        return Response(data, media_type=ctype, headers={"Content-Disposition": content_disposition(name)})

    if kind == "zip":
        if not item.images:
            raise AppError("No hay fotos que comprimir en esta publicación.", 400, "kind")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            for position, image in enumerate(item.images, start=1):
                data, header = fetch_bytes(image["url"], 40_000_000)
                _ctype, ext = image_meta(data, header)
                archive.writestr(f"{stem}_{position:02d}.{ext}", data)
        name = f"{stem}_fotos.zip"
        return Response(
            buffer.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": content_disposition(name)},
        )

    if kind == "audio":
        tmp = tempfile.mkdtemp(prefix="nitido-")
        try:
            mp3 = Path(tmp) / "audio.mp3"
            if item.audio_url and not item.videos:
                data, _header = fetch_bytes(item.audio_url, 30_000_000)
                source = Path(tmp) / "origen.bin"
                source.write_bytes(data)
                _to_mp3(source, mp3)
            elif item.public.get("hasAudio"):
                source = Path(tmp) / "video.mp4"
                _video_file(url, source, 0, variant if variant == "compat" else "best")
                _to_mp3(source, mp3)
            else:
                raise AppError("Esta publicación no trae audio.", 404, "noaudio")
            return FileResponse(
                mp3,
                media_type="audio/mpeg",
                filename=f"{stem}.mp3",
                background=BackgroundTask(_borrar, tmp),
            )
        except Exception:
            _borrar(tmp)
            raise

    raise AppError("Tipo de descarga no reconocido.", 400, "kind")


@app.exception_handler(AppError)
async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse({"ok": False, "error": exc.message, "code": exc.code}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def _bad_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        {"ok": False, "error": "La petición no tiene el formato esperado.", "code": "bad"},
        status_code=422,
    )


@app.exception_handler(Exception)
async def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
    log.exception("error interno")
    return JSONResponse(
        {"ok": False, "error": "Error interno. Inténtalo de nuevo.", "code": "internal"},
        status_code=500,
    )


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "yt_dlp": version("yt-dlp"),
        "gallery_dl": version("gallery-dl"),
    }


@app.post("/api/resolve")
async def resolve(request: Request) -> dict:
    _rate_limit(_client_ip(request))
    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("La petición no tiene el formato esperado.", 400, "bad") from exc
    if not isinstance(body, dict):
        raise AppError("La petición no tiene el formato esperado.", 400, "bad")
    urls = body.get("urls")
    single = body.get("url")
    lines = parse_batch(urls if isinstance(urls, list) else None, single if isinstance(single, str) else None, MAX_BATCH)
    if len(lines) == 1:
        item = await asyncio.to_thread(describe, lines[0])
        return {"ok": True, "results": [{"ok": True, "item": present(item)}]}
    results = []
    for line in lines:
        try:
            item = await asyncio.to_thread(describe, line)
            results.append({"ok": True, "item": present(item)})
        except AppError as exc:
            results.append({"ok": False, "url": line, "error": exc.message, "code": exc.code})
    return {"ok": True, "results": results}


@app.get("/api/download")
async def download(
    url: str = Query(..., min_length=8, max_length=2000),
    kind: str = Query("video"),
    index: int = Query(0, ge=0, le=40),
    variant: str = Query("best"),
) -> Response:
    if kind not in {"video", "audio", "image", "zip"}:
        raise AppError("Tipo de descarga no reconocido.", 400, "kind")
    if variant not in {"best", "compat"}:
        variant = "best"
    return await asyncio.to_thread(_download_sync, url, kind, index, variant)


@app.get("/api/media")
async def media(token: str = Query(..., min_length=8)) -> Response:
    url = _unsign(token)
    data, header = await asyncio.to_thread(fetch_bytes, url, 20_000_000)
    ctype, _ext = image_meta(data, header)
    if not ctype.startswith("image/") and "audio" not in header and "video" not in header:
        ctype = header or "application/octet-stream"
    if data.startswith(b"\xff\xd8") or data.startswith(b"\x89PNG") or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        ctype, _ext = image_meta(data, header)
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=600"})


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})
