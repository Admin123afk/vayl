"""Trabajos de lectura y descarga.

Con VAYL_QUEUE=rq y Redis, los hace el worker. Si no hay worker o Redis
no responde, el mismo proceso web los corre en un hilo.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time

from app import runtime, settings
from app.errors import AppError
from app.extract import clean_url, describe, parse_batch
from app.files import materialize
from app.preview import present

log = logging.getLogger("vayl.jobs")
_MEM: dict[str, dict] = {}
_LOCK = threading.Lock()


def _save(doc: dict) -> None:
    with _LOCK:
        _MEM[doc["id"]] = doc
    runtime.job_save(doc)


def _load(job_id: str) -> dict | None:
    remote = runtime.job_load(job_id)
    if remote:
        with _LOCK:
            _MEM[job_id] = remote
        return remote
    with _LOCK:
        return _MEM.get(job_id)


def public_view(doc: dict) -> dict:
    view = {"ok": True, "id": doc["id"], "status": doc["status"], "op": doc["op"]}
    if doc.get("error"):
        view["error"] = doc["error"]
        view["code"] = doc.get("code") or "error"
    if doc.get("result") is not None:
        view["result"] = doc["result"]
    if doc.get("filename"):
        view["filename"] = doc["filename"]
    return view


def submit(op: str, payload: dict) -> str:
    job_id = secrets.token_urlsafe(12)
    _save({"id": job_id, "op": op, "status": "queued", "payload": payload, "created": time.time()})
    if settings.queue_mode() == "rq" and runtime.client() is not None:
        try:
            from rq import Queue

            Queue("vayl", connection=runtime.client()).enqueue(
                "app.jobs.execute",
                job_id,
                job_timeout=settings.JOB_TIMEOUT,
                result_ttl=0,
                failure_ttl=3600,
            )
            log.info("trabajo %s encolado", job_id)
            return job_id
        except Exception:
            log.exception("la cola no aceptó el trabajo; se hace aquí")
    threading.Thread(target=execute, args=(job_id,), name=f"vayl-{job_id[:6]}", daemon=True).start()
    return job_id


def status(job_id: str) -> dict | None:
    doc = _load(job_id)
    if not doc:
        return None
    return public_view(doc)


def file_info(job_id: str) -> dict | None:
    return _load(job_id)


def execute(job_id: str) -> None:
    doc = _load(job_id)
    if not doc or doc.get("status") in {"done", "error"}:
        return
    doc["status"] = "running"
    doc["started"] = time.time()
    _save(doc)
    try:
        if time.time() - doc["created"] > settings.JOB_TIMEOUT:
            raise AppError("La tarea tardó demasiado y se canceló.", 504, "timeout")
        if doc["op"] == "resolve":
            doc["result"] = _resolve(doc["payload"])
        elif doc["op"] == "download":
            produced = _download(job_id, doc["payload"])
            doc.update(produced)
        else:
            raise AppError("Tipo de tarea no reconocido.", 400, "kind")
        doc["status"] = "done"
        log.info("trabajo %s listo", job_id)
    except AppError as exc:
        doc["status"] = "error"
        doc["error"] = exc.message
        doc["code"] = exc.code
        log.info("trabajo %s error %s", job_id, exc.code)
    except Exception:
        log.exception("trabajo %s falló", job_id)
        doc["status"] = "error"
        doc["error"] = "No se pudo completar. Inténtalo de nuevo."
        doc["code"] = "internal"
    _save(doc)


def _resolve(payload: dict) -> dict:
    lines = payload.get("lines") or []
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


def _download(job_id: str, payload: dict) -> dict:
    directory = settings.tmp_dir() / job_id
    path, filename, media_type = materialize(
        payload["url"],
        payload["kind"],
        int(payload.get("index") or 0),
        payload.get("variant") or "best",
        directory,
    )
    return {"path": str(path), "filename": filename, "media_type": media_type, "dir": str(directory)}


def checked_lines(body: dict) -> list[str]:
    urls = body.get("urls")
    single = body.get("url")
    lines = parse_batch(
        urls if isinstance(urls, list) else None,
        single if isinstance(single, str) else None,
        settings.MAX_BATCH,
    )
    return [clean_url(line) for line in lines]
