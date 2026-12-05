"""Deja el archivo en una carpeta temporal. Quien lo envía lo borra después."""

from __future__ import annotations

import io
import logging
import shutil
import subprocess
import zipfile
from pathlib import Path

from app.errors import AppError
from app.extract import Item, clean_url, describe, fetch_bytes, image_meta, platform_of, save_video
from app.social import download_item_video

log = logging.getLogger("vayl.files")


def drop(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)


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


def _is_mp4(path: Path) -> bool:
    try:
        head = path.read_bytes()[:32]
    except OSError:
        return False
    return len(head) >= 12 and b"ftyp" in head


def _ffmpeg_mp4(source: Path, dest: Path, transcode: bool) -> bool:
    if dest.exists():
        dest.unlink()
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source)]
    if transcode:
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"]
    else:
        cmd += ["-c", "copy"]
    cmd += ["-movflags", "+faststart", str(dest)]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and dest.exists() and dest.stat().st_size > 0 and _is_mp4(dest)


def _ensure_mp4(path: Path) -> None:
    """Deja el contenedor en MP4. Un H.265 que ya es MP4 no se recodifica."""
    if not path.exists() or _is_mp4(path):
        return
    if not shutil.which("ffmpeg"):
        log.info("el video no es mp4 y no hay ffmpeg")
        return
    dest = path.with_name(f"{path.stem}-ios.mp4")
    try:
        if not _ffmpeg_mp4(path, dest, transcode=False) and not _ffmpeg_mp4(path, dest, transcode=True):
            log.info("ffmpeg no pudo pasar el video a mp4")
            return
        dest.replace(path)
    finally:
        if dest.exists():
            dest.unlink(missing_ok=True)


def materialize(url: str, kind: str, index: int, variant: str, directory: Path) -> tuple[Path, str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    if kind == "video":
        dest = directory / "video.mp4"
        item = _video_file(url, dest, index, variant)
        _ensure_mp4(dest)
        return dest, f"{item.public['filename']}.mp4", "video/mp4"

    item = describe(url)
    stem = item.public.get("filename") or "vayl"

    if kind == "image":
        if not item.images:
            raise AppError("Esta publicación no tiene fotos.", 400, "kind")
        if index < 0 or index >= len(item.images):
            raise AppError("Esa foto no está en la publicación.", 404, "index")
        data, header = fetch_bytes(item.images[index]["url"], 40_000_000)
        ctype, ext = image_meta(data, header)
        dest = directory / f"foto.{ext}"
        dest.write_bytes(data)
        return dest, f"{stem}_{index + 1:02d}.{ext}", ctype

    if kind == "zip":
        if not item.images:
            raise AppError("No hay fotos que comprimir en esta publicación.", 400, "kind")
        dest = directory / "fotos.zip"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            for position, image in enumerate(item.images, start=1):
                data, header = fetch_bytes(image["url"], 40_000_000)
                _ctype, ext = image_meta(data, header)
                archive.writestr(f"{stem}_{position:02d}.{ext}", data)
        dest.write_bytes(buffer.getvalue())
        return dest, f"{stem}_fotos.zip", "application/zip"

    if kind == "audio":
        dest = directory / "audio.mp3"
        if item.audio_url and not item.videos:
            data, _header = fetch_bytes(item.audio_url, 30_000_000)
            source = directory / "origen.bin"
            source.write_bytes(data)
            _to_mp3(source, dest)
            source.unlink(missing_ok=True)
        elif item.public.get("hasAudio"):
            source = directory / "video.mp4"
            _video_file(url, source, 0, variant if variant == "compat" else "best")
            _to_mp3(source, dest)
            source.unlink(missing_ok=True)
        else:
            raise AppError("Esta publicación no trae audio.", 404, "noaudio")
        return dest, f"{stem}.mp3", "audio/mpeg"

    raise AppError("Tipo de descarga no reconocido.", 400, "kind")
