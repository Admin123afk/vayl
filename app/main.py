"""Servidor de Vayl: la página, las tareas y el envío del archivo."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
import threading
import time
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from app import jobs, runtime, settings
from app.errors import AppError
from app.extract import describe, fetch_bytes, image_meta, parse_batch
from app.files import drop, materialize
from app.log import setup
from app.preview import present, sign as _sign, unsign as _unsign
from app.turnstile import verify as verify_turnstile

setup()
log = logging.getLogger("vayl")

STATIC = Path(__file__).resolve().parent / "static"
_HITS: dict[str, list[float]] = {}
_STARTED = time.time()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or "local"
    if request.client:
        return request.client.host
    return "local"


def _rate_limit(ip: str) -> None:
    if runtime.client() is not None:
        if runtime.hit(ip, settings.RATE_PER_MIN):
            raise AppError(
                "Demasiadas peticiones desde aquí. Espera un minuto y vuelve a intentarlo.",
                429,
                "ratelimit",
            )
        return
    now = time.time()
    hits = _HITS.setdefault(ip, [])
    cutoff = now - 60
    while hits and hits[0] < cutoff:
        hits.pop(0)
    if len(hits) >= settings.RATE_PER_MIN:
        raise AppError(
            "Demasiadas peticiones desde aquí. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    hits.append(now)


def _sweep(stop: threading.Event) -> None:
    root = settings.tmp_dir()
    while not stop.wait(60):
        now = time.time()
        for child in root.iterdir():
            try:
                if child.is_dir() and now - child.stat().st_mtime > settings.FILE_TTL:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                continue


def _watch_libraries(stop: threading.Event) -> None:
    stamp = settings.pyupdates_dir() / ".stamp"
    if not stamp.parent.is_dir():
        return
    while not stop.wait(60):
        try:
            if stamp.is_file() and stamp.stat().st_mtime > _STARTED:
                log.info("hay librerías nuevas; este proceso se cierra para cargarlas")
                os.kill(os.getpid(), signal.SIGTERM)
                return
        except OSError:
            continue


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    stop = threading.Event()
    threading.Thread(target=_sweep, args=(stop,), name="vayl-sweep", daemon=True).start()
    threading.Thread(target=_watch_libraries, args=(stop,), name="vayl-libs", daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Vayl", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def _body_limit(request: Request, call_next):
    if request.method in {"POST", "PUT"} and request.url.path.startswith("/api/"):
        raw = request.headers.get("content-length") or "0"
        try:
            size = int(raw)
        except ValueError:
            size = 0
        if size > settings.MAX_BODY:
            return JSONResponse(
                {"ok": False, "error": "La petición es demasiado grande.", "code": "size"},
                status_code=413,
            )
    return await call_next(request)


def _download_sync(url: str, kind: str, index: int, variant: str) -> Response:
    directory = settings.tmp_dir() / f"sync-{time.time_ns()}"
    try:
        path, filename, media_type = materialize(url, kind, index, variant, directory)
    except Exception:
        drop(str(directory))
        raise
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        background=BackgroundTask(drop, str(directory)),
    )


def _resolve_now(lines: list[str]) -> dict:
    if len(lines) == 1:
        item = describe(lines[0])
        return {"ok": True, "results": [{"ok": True, "item": present(item)}]}
    results = []
    for line in lines:
        try:
            item = describe(line)
            results.append({"ok": True, "item": present(item)})
        except AppError as exc:
            results.append({"ok": False, "url": line, "error": exc.message, "code": exc.code})
    return {"ok": True, "results": results}


def _contacto() -> str:
    email = settings.contact_email()
    safe = "".join(char for char in email if char.isalnum() or char in "@.+-_")
    if not safe or "@" not in safe:
        return "Todavía no hay un correo de contacto publicado."
    return f'<a href="mailto:{safe}">{safe}</a>'


def _legal(name: str) -> HTMLResponse:
    page = STATIC / "legal" / f"{name}.html"
    html = page.read_text(encoding="utf-8").replace("{{CONTACTO}}", _contacto())
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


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


def _health() -> dict:
    return {
        "ok": True,
        "redis": runtime.ping() if settings.redis_url() else None,
        "queue": settings.queue_mode() if runtime.client() is not None else "inline",
        "yt_dlp": version("yt-dlp"),
        "gallery_dl": version("gallery-dl"),
    }


@app.get("/healthz")
@app.get("/api/health")
def health() -> dict:
    return _health()


@app.get("/api/config")
def config() -> dict:
    return {
        "ok": True,
        "turnstileSiteKey": settings.turnstile_site_key() if settings.turnstile_enabled() else "",
        "queue": settings.queue_mode() if runtime.client() is not None else "inline",
    }


@app.post("/api/jobs")
async def create_job(request: Request) -> dict:
    _rate_limit(_client_ip(request))
    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("La petición no tiene el formato esperado.", 400, "bad") from exc
    if not isinstance(body, dict):
        raise AppError("La petición no tiene el formato esperado.", 400, "bad")
    verify_turnstile(str(body.get("turnstile") or ""), _client_ip(request))
    op = body.get("op") or "resolve"
    if op == "resolve":
        lines = jobs.checked_lines(body)
        payload = {"lines": lines}
    elif op == "download":
        url = body.get("url")
        if not isinstance(url, str):
            raise AppError("Pega un enlace para empezar.", 400, "empty")
        kind = body.get("kind") or "video"
        if kind not in {"video", "audio", "image", "zip"}:
            raise AppError("Tipo de descarga no reconocido.", 400, "kind")
        variant = body.get("variant") if body.get("variant") in {"best", "compat"} else "best"
        try:
            index = int(body.get("index") or 0)
        except (TypeError, ValueError):
            index = 0
        if index < 0 or index > 40:
            raise AppError("Esa pieza no está en la publicación.", 400, "index")
        from app.extract import clean_url

        clean_url(url)
        payload = {"url": url, "kind": kind, "index": index, "variant": variant}
    else:
        raise AppError("Tipo de tarea no reconocido.", 400, "kind")
    job_id = jobs.submit(op, payload)
    return {"ok": True, "id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    view = jobs.status(job_id)
    if not view:
        raise AppError("Esa tarea no existe o ya caducó.", 404, "job")
    return view


@app.get("/api/jobs/{job_id}/file")
def job_file(job_id: str) -> Response:
    doc = jobs.file_info(job_id)
    if not doc or doc.get("status") != "done" or doc.get("op") != "download":
        raise AppError("El archivo todavía no está listo.", 404, "job")
    path = doc.get("path")
    folder = doc.get("dir")
    if not path or not Path(path).is_file():
        raise AppError("El archivo ya no está. Vuelve a pedirlo.", 404, "job")
    return FileResponse(
        path,
        media_type=doc.get("media_type") or "application/octet-stream",
        filename=doc.get("filename") or "vayl.bin",
        background=BackgroundTask(drop, folder or str(Path(path).parent)),
    )


@app.post("/api/resolve")
async def resolve(request: Request) -> dict:
    _rate_limit(_client_ip(request))
    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("La petición no tiene el formato esperado.", 400, "bad") from exc
    if not isinstance(body, dict):
        raise AppError("La petición no tiene el formato esperado.", 400, "bad")
    verify_turnstile(str(body.get("turnstile") or ""), _client_ip(request))
    urls = body.get("urls")
    single = body.get("url")
    lines = parse_batch(
        urls if isinstance(urls, list) else None,
        single if isinstance(single, str) else None,
        settings.MAX_BATCH,
    )
    try:
        return await asyncio.wait_for(asyncio.to_thread(_resolve_now, lines), timeout=settings.JOB_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise AppError("La lectura tardó demasiado. Inténtalo de nuevo.", 504, "timeout") from exc


@app.get("/api/download")
async def download(
    request: Request,
    url: str = Query(..., min_length=8, max_length=2000),
    kind: str = Query("video"),
    index: int = Query(0, ge=0, le=40),
    variant: str = Query("best"),
) -> Response:
    _rate_limit(_client_ip(request))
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
    if data.startswith(b"\xff\xd8") or data.startswith(b"\x89PNG") or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        ctype, _ext = image_meta(data, header)
    elif not ctype.startswith("image/"):
        ctype = "application/octet-stream"
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=600"})


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/terminos")
def terminos() -> HTMLResponse:
    return _legal("terminos")


@app.get("/privacidad")
def privacidad() -> HTMLResponse:
    return _legal("privacidad")


@app.get("/retiro")
def retiro() -> HTMLResponse:
    return _legal("retiro")
