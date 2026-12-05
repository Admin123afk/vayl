"""Lee publicaciones públicas de TikTok, X e Instagram.

En TikTok, los videos se piden a yt-dlp y se queda el formato de
reproducción (el que no lleva la marca de agua de download_addr).
Los carruseles de fotos los lee gallery-dl. X e Instagram viven en
app.social: fotos, video y GIF, sin pedir una sesión.
"""

from __future__ import annotations

import io
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from curl_cffi import requests as creq
from yt_dlp import YoutubeDL
from yt_dlp.downloader import get_suitable_downloader
from yt_dlp.networking.impersonate import ImpersonateTarget
from yt_dlp.utils import DownloadError, ExtractorError

from app.errors import AppError
from app.names import file_stem

log = logging.getLogger("vayl.extract")

IMPERSONATE = ImpersonateTarget.from_str("chrome")
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, "Item"]] = {}
CACHE_TTL = 120

SHORT_UA = (
    "facebookexternalhit/1.1 "
    "(+http://www.facebook.com/externalhit_uatext.php)"
)

_MEDIA_SUFFIXES = (
    ".tiktokcdn.com",
    ".tiktokcdn-us.com",
    ".tiktokcdn-eu.com",
    ".tiktok.com",
    ".tiktokv.com",
    ".tiktokw.us",
    ".byteoversea.com",
    ".muscdn.com",
    ".ibyteimg.com",
    ".ibytedtos.com",
    ".tiktokrow-cdn.com",
    ".twimg.com",
    ".cdninstagram.com",
    ".fbcdn.net",
)

_COOKIE_ENV = {
    "tiktok": "TIKTOK_COOKIEFILE",
    "x": "X_COOKIEFILE",
    "instagram": "INSTAGRAM_COOKIEFILE",
}


def cookiefile(platform: str) -> str | None:
    """Ruta opcional a un cookies.txt. Nunca es obligatoria."""
    names = [name for name in (_COOKIE_ENV.get(platform), "VAYL_COOKIEFILE", "NITIDO_COOKIEFILE") if name]
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        path = os.environ.get(name, "").strip()
        if not path:
            continue
        if Path(path).is_file():
            return path
        log.warning("%s no existe", name)
    return None


def refresh_gallery(platform: str) -> None:
    import gallery_dl.config

    gallery_dl.config.set(("extractor", "tiktok"), "videos", False)
    gallery_dl.config.set(("extractor", "tiktok"), "audio", True)
    gallery_dl.config.set(("extractor", "twitter"), "size", ["orig"])
    gallery_dl.config.set(("extractor", "twitter"), "quoted", False)
    gallery_dl.config.set(("extractor", "twitter"), "retweets", False)
    category = {"x": "twitter", "instagram": "instagram"}.get(platform, platform)
    path = cookiefile(platform)
    if path:
        gallery_dl.config.set(("extractor", category), "cookies", path)
    proxy = os.environ.get("PROXY_URL", "").strip()
    if proxy:
        gallery_dl.config.set(("extractor",), "proxy", proxy)


refresh_gallery("tiktok")


@dataclass
class Item:
    public: dict
    canonical_url: str
    thumb_url: str | None = None
    avatar_url: str | None = None
    images: list[dict] = field(default_factory=list)
    videos: list[dict] = field(default_factory=list)
    audio_url: str | None = None


def host_is_tiktok(host: str | None) -> bool:
    host = (host or "").lower().strip(".")
    return (
        host == "tiktok.com"
        or host.endswith(".tiktok.com")
        or host == "tiktokv.com"
        or host.endswith(".tiktokv.com")
        or host in {"vm.tiktok.com", "vt.tiktok.com"}
    )


def platform_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().strip(".")
    if host_is_tiktok(host):
        return "tiktok"
    if host in {"x.com", "twitter.com"} or host.endswith(".x.com") or host.endswith(".twitter.com"):
        return "x"
    if host == "instagram.com" or host.endswith(".instagram.com"):
        return "instagram"
    return ""


def media_host_ok(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in {"tiktok.com", "tiktokcdn.com", "tiktokv.com", "twimg.com"}:
        return True
    return any(host.endswith(suffix) for suffix in _MEDIA_SUFFIXES)


def referer_for(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.endswith(".twimg.com") or host in {"x.com", "twitter.com"} or host.endswith(".x.com"):
        return "https://x.com/"
    if "instagram" in host or host.endswith(".fbcdn.net"):
        return "https://www.instagram.com/"
    return "https://www.tiktok.com/"


def is_short(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in {"vm.tiktok.com", "vt.tiktok.com"}:
        return True
    return host in {"www.tiktok.com", "tiktok.com", "m.tiktok.com"} and parsed.path.startswith("/t/")


def clean_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise AppError("Pega un enlace para empezar.", 400, "empty")
    found = re.search(r"https?://[^\s<>\"']+", text, re.I)
    if found:
        text = found.group(0)
    else:
        bare = re.search(
            r"(?:(?:vm|vt|www|m|mobile)\.)?"
            r"(?:tiktok(?:v)?\.com|x\.com|twitter\.com|instagram\.com)"
            r"/[^\s<>\"']+",
            text,
            re.I,
        )
        if not bare:
            raise AppError(
                "Ese texto no lleva un enlace. Pega una dirección de TikTok, X o Instagram.",
                400,
                "invalid",
            )
        text = bare.group(0)
    text = text.strip("<>\"'“”")
    text = re.sub(r"[),.;]+$", "", text)
    if text.startswith("//"):
        text = "https:" + text
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise AppError("Ese enlace no se puede leer. Copia la dirección completa.", 400, "invalid")
    if not platform_of(text):
        raise AppError(
            "Ese enlace no es de TikTok, X ni Instagram.",
            400,
            "invalid",
        )
    return text


def parse_batch(chunks: list[str] | None, single: str | None, limit: int = 8) -> list[str]:
    raws: list[str] = []
    if chunks:
        raws.extend(str(part) for part in chunks)
    elif single:
        raws.append(single)
    lines: list[str] = []
    seen: set[str] = set()
    for raw in raws:
        for line in str(raw).splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line in seen:
                continue
            seen.add(line)
            lines.append(line)
    if not lines:
        raise AppError("Pega un enlace para empezar.", 400, "empty")
    if len(lines) > limit:
        raise AppError(f"Puedes analizar hasta {limit} enlaces a la vez.", 400, "batch")
    return lines


def assert_post_url(url: str) -> None:
    path = urlparse(url).path or ""
    platform = platform_of(url)
    if platform == "x":
        if not re.search(r"/status/\d+", path):
            raise AppError(
                "Ese enlace no es una publicación de X. Abre el post y copia su enlace.",
                400,
                "invalid",
            )
        return
    if platform == "instagram":
        if not re.search(r"/(?:p|reel|reels|tv)/[^/?#]+", path):
            raise AppError(
                "Ese enlace no es una publicación de Instagram. Abre la foto, el carrusel o el reel y copia su enlace.",
                400,
                "invalid",
            )
        return
    if re.search(r"/live/?$", path):
        raise AppError("Las transmisiones en vivo no se pueden descargar.", 400, "live")
    if not re.search(r"/(?:video|photo)/\d+", path):
        raise AppError(
            "Ese enlace no es un video ni un carrusel de fotos. Abre la publicación y copia su enlace.",
            400,
            "invalid",
        )


def expand_url(url: str) -> str:
    if not is_short(url):
        return url
    try:
        response = creq.get(
            url,
            allow_redirects=True,
            timeout=25,
            headers={"User-Agent": SHORT_UA, "Accept": "text/html,application/xhtml+xml"},
            **({"proxies": proxies()} if proxies() else {}),
        )
    except Exception as exc:
        log.info("enlace corto falló: %s", type(exc).__name__)
        raise AppError(
            "No se pudo abrir el enlace corto. Revisa que esté completo e inténtalo otra vez.",
            502,
            "short",
        ) from exc
    final = str(response.url)
    parsed = urlparse(final)
    if not host_is_tiktok(parsed.hostname or "") or parsed.path in {"", "/"}:
        raise AppError(
            "El enlace corto no lleva a una publicación. Puede que haya caducado o que sea privado.",
            404,
            "short",
        )
    return final


def translate_yt(exc: BaseException, platform: str = "tiktok") -> AppError:
    low = str(exc).lower()
    name = {"x": "X", "instagram": "Instagram"}.get(platform, "TikTok")
    if any(token in low for token in ("10216", "10222", "permission", "private", "friends only", "followers only")):
        return AppError(
            "Este contenido es privado o solo lo pueden ver algunas cuentas.",
            403,
            "private",
        )
    if "log in" in low or "login" in low or "logged-in" in low or "age-restricted" in low or "age restricted" in low:
        if platform == "tiktok":
            return AppError(
                "TikTok pide una sesión o confirmación de edad para este video y no lo entrega.",
                403,
                "age",
            )
        env = "INSTAGRAM_COOKIEFILE" if platform == "instagram" else "X_COOKIEFILE"
        return AppError(
            f"{name} pide iniciar sesión para esta publicación. "
            f"Puedes apuntar {env} a un cookies.txt, pero no es obligatorio para el contenido público.",
            403,
            "login",
        )
    if "not available in your country" in low or "geo-restricted" in low or "geo restricted" in low:
        return AppError(
            "Este video no está disponible en la región desde la que corre el servidor.",
            403,
            "region",
        )
    if "ip address is blocked" in low or "10204" in low:
        if platform != "tiktok":
            return AppError(
                f"{name} no entrega esta publicación desde esta red. "
                "Puede que la IP del servidor esté bloqueada. Prueba más tarde o desde casa.",
                403,
                "blocked",
            )
        return AppError(
            "TikTok no entrega esta publicación desde aquí. Puede que se haya eliminado, que sea privada o que la IP esté bloqueada. Prueba con otro enlace o más tarde.",
            403,
            "blocked",
        )
    if "429" in low or "too many requests" in low or "rate limit" in low or "rate-limit" in low:
        return AppError(
            f"{name} está limitando las peticiones. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    if "timed out" in low or "timeout" in low or "unable to connect" in low:
        return AppError(
            f"{name} no respondió a tiempo. Inténtalo de nuevo en unos segundos.",
            504,
            "timeout",
        )
    if "unsupported url" in low or "no video could be found" in low or "there is no video" in low:
        return AppError(
            "Ese enlace no tiene un video que se pueda bajar.",
            400,
            "invalid",
        )
    if "not available" in low or "unavailable" in low or "status code" in low:
        return AppError(
            "Esta publicación no está disponible. Puede que se haya eliminado.",
            404,
            "unavailable",
        )
    return AppError(
        f"No se pudo leer esa publicación de {name}. Inténtalo de nuevo en unos segundos.",
        502,
        "extract",
    )


def _watermarked(fmt: dict) -> bool:
    note = (fmt.get("format_note") or "").lower()
    fid = (fmt.get("format_id") or "").lower()
    if "watermark" in note or "watermark" in fid:
        return True
    if fid in {"download", "download_addr"} or fid.startswith("download"):
        return True
    return False


def _playable_video(fmt: dict) -> bool:
    if not fmt.get("url"):
        return False
    vcodec = (fmt.get("vcodec") or "").lower()
    if vcodec in {"", "none", "bytevc2"}:
        return False
    if "unplayable" in (fmt.get("format_note") or "").lower():
        return False
    return not _watermarked(fmt)


def _score(fmt: dict) -> tuple:
    width = fmt.get("width") or 0
    height = fmt.get("height") or 0
    tbr = fmt.get("tbr") or 0
    audio = 0 if fmt.get("acodec") in (None, "none", "") else 1
    return (width * height, height, tbr, audio)


def split_formats(formats: list[dict]) -> tuple[dict | None, dict | None]:
    """Elige el mejor video sin marca y, si hace falta, una copia H.264."""
    clean = [fmt for fmt in formats if _playable_video(fmt)]
    if not clean:
        return None, None
    best = max(clean, key=_score)
    h264 = [fmt for fmt in clean if (fmt.get("vcodec") or "").lower() in {"h264", "avc1"}]
    compat = max(h264, key=_score) if h264 else None
    if compat and compat.get("format_id") == best.get("format_id"):
        compat = None
    if (best.get("vcodec") or "").lower() in {"h264", "avc1"}:
        compat = None
    return best, compat


def codec_label(vcodec: str | None) -> str:
    value = (vcodec or "").lower()
    if value in {"h265", "hevc", "bytevc1"} or value.startswith("hvc") or value.startswith("hev"):
        return "H.265"
    if value in {"h264", "avc1"} or value.startswith("avc"):
        return "H.264"
    if value.startswith("vp09") or value.startswith("vp9"):
        return "VP9"
    if value.startswith("av01") or value == "av1":
        return "AV1"
    return vcodec or ""


def quality_p(fmt: dict) -> int | None:
    sides = [side for side in (fmt.get("width") or 0, fmt.get("height") or 0) if side]
    if not sides:
        return None
    return min(sides)


def proxies() -> dict | None:
    proxy = os.environ.get("PROXY_URL", "").strip()
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}


def ydl_options(platform: str = "tiktok") -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "impersonate": IMPERSONATE,
        "skip_download": True,
    }
    path = cookiefile(platform)
    if path:
        options["cookiefile"] = path
    proxy = os.environ.get("PROXY_URL", "").strip()
    if proxy:
        options["proxy"] = proxy
    return options


def _canonical_key(url: str) -> str:
    parsed = urlparse(url)
    return f"{(parsed.hostname or '').lower()}{parsed.path}".rstrip("/")


def _stats_from_info(info: dict) -> dict:
    return {
        "views": info.get("view_count"),
        "likes": info.get("like_count"),
        "comments": info.get("comment_count"),
        "shares": info.get("repost_count"),
        "saves": info.get("save_count"),
    }


def _format_public(fmt: dict) -> dict:
    return {
        "width": fmt.get("width"),
        "height": fmt.get("height"),
        "vcodec": codec_label(fmt.get("vcodec")),
        "quality": quality_p(fmt),
        "filesize": fmt.get("filesize") or fmt.get("filesize_approx"),
    }


def _video_item(info: dict, best: dict, compat: dict | None, cleaned: str, final: str) -> Item:
    username = info.get("uploader") or ""
    nickname = info.get("channel") or info.get("creator") or username
    artists = info.get("artists") or []
    if isinstance(artists, list):
        artist = ", ".join(str(name) for name in artists if name)
    else:
        artist = str(artists or "")
    post_id = str(info.get("id") or "")
    public = {
        "id": post_id,
        "url": final,
        "inputUrl": cleaned,
        "platform": "tiktok",
        "kind": "video",
        "caption": info.get("description") or info.get("title") or "",
        "author": {"username": username, "nickname": nickname},
        "duration": info.get("duration"),
        "stats": _stats_from_info(info),
        "music": {"title": info.get("track") or "", "author": artist},
        "video": _format_public(best),
        "compat": _format_public(compat) if compat else None,
        "imageCount": 0,
        "hasAudio": True,
        "filename": file_stem(username, post_id),
    }
    thumbs = info.get("thumbnails") or []
    thumb = info.get("thumbnail")
    if not thumb and thumbs:
        thumb = thumbs[0].get("url")
    return Item(public=public, canonical_url=final, thumb_url=thumb if isinstance(thumb, str) else None)


def describe_video(final: str, cleaned: str) -> Item:
    try:
        with _LOCK:
            with YoutubeDL(ydl_options()) as ydl:
                info = ydl.extract_info(final, download=False)
    except (DownloadError, ExtractorError) as exc:
        raise translate_yt(exc) from exc
    except AppError:
        raise
    except Exception as exc:
        raise translate_yt(exc) from exc
    best, compat = split_formats(info.get("formats") or [])
    if not best:
        raise AppError(
            "No hay un video sin marca de agua para esta publicación.",
            404,
            "try-photo",
        )
    return _video_item(info, best, compat, cleaned, final)


def save_video(raw: str, dest: Path, variant: str = "best") -> Item:
    """Baja el video en la misma sesión de yt-dlp que descubre la URL.

    El CDN rechaza la dirección si se pide después, fuera de esa sesión.
    """
    cleaned = clean_url(raw)
    final = expand_url(cleaned)
    assert_post_url(final)
    if "/photo/" in (urlparse(final).path or ""):
        raise AppError("Esta publicación es un carrusel de fotos, no un video.", 400, "kind")
    try:
        with _LOCK:
            with YoutubeDL(ydl_options()) as ydl:
                info = ydl.extract_info(final, download=False)
                best, compat = split_formats(info.get("formats") or [])
                chosen = compat if variant == "compat" and compat else best
                if not chosen:
                    raise AppError(
                        "TikTok solo ofrece este video con marca de agua, o no hay un archivo reproducible. No lo descargamos.",
                        404,
                        "watermark-only",
                    )
                fmt = dict(chosen)
                if not fmt.get("http_headers"):
                    fmt["http_headers"] = info.get("http_headers") or {}
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest.unlink()
                downloader = get_suitable_downloader(fmt, params=ydl.params)(ydl, ydl.params)
                downloader.download(str(dest), fmt)
                if not dest.exists():
                    siblings = [path for path in dest.parent.glob("video*") if path.is_file()]
                    if len(siblings) == 1:
                        siblings[0].replace(dest)
    except AppError:
        raise
    except (DownloadError, ExtractorError) as exc:
        raise translate_yt(exc) from exc
    except Exception as exc:
        raise translate_yt(exc) from exc
    if not dest.exists() or dest.stat().st_size < 10_000:
        raise AppError(
            "La descarga del video llegó vacía o incompleta. Inténtalo otra vez.",
            502,
            "empty",
        )
    return _video_item(info, best or chosen, compat, cleaned, final)


def _first_http(node, depth: int = 0) -> str | None:
    if depth > 6 or node is None:
        return None
    if isinstance(node, str) and node.startswith("http"):
        return node
    if isinstance(node, dict):
        for key in ("urlList", "url_list"):
            values = node.get(key)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, str) and value.startswith("http"):
                        return value
        for value in node.values():
            found = _first_http(value, depth + 1)
            if found:
                return found
    if isinstance(node, list):
        for value in node:
            found = _first_http(value, depth + 1)
            if found:
                return found
    return None


def _stat_num(stats: dict, *keys: str) -> int | None:
    for key in keys:
        value = stats.get(key)
        if value is None or value == "":
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def describe_photo(final: str, cleaned: str) -> Item:
    from gallery_dl.job import DataJob

    refresh_gallery("tiktok")
    buffer = io.StringIO()
    try:
        with _LOCK:
            job = DataJob(final, file=buffer)
            job.run()
    except Exception as exc:
        log.info("gallery-dl no pudo leer el carrusel: %s", type(exc).__name__)
        raise AppError(
            "No se pudieron leer las fotos de esta publicación.",
            502,
            "photo",
        ) from exc
    if job.exception:
        low = str(job.exception).lower()
        if any(token in low for token in ("cookie", "login", "private", "authorization")):
            raise AppError(
                "Este carrusel es privado o TikTok pide una sesión para verlo.",
                403,
                "private",
            )
        raise AppError("No se pudieron leer las fotos de esta publicación.", 502, "photo")

    meta = None
    images: list[dict] = []
    audio_url = None
    for message in job.data:
        if not message:
            continue
        kind = message[0]
        if kind == 2:
            meta = next((part for part in message[1:] if isinstance(part, dict)), meta)
            continue
        if kind != 3 or len(message) < 2 or not isinstance(message[1], str):
            continue
        media_url = message[1]
        info = message[2] if len(message) > 2 and isinstance(message[2], dict) else {}
        if not media_host_ok(media_url):
            continue
        media_type = (info.get("type") or "").lower()
        extension = (info.get("extension") or "").lower()
        if media_type == "image" or extension in {"jpg", "jpeg", "png", "webp"}:
            images.append(
                {
                    "url": media_url,
                    "width": info.get("width"),
                    "height": info.get("height"),
                }
            )
        elif media_type == "audio" or extension in {"mp3", "m4a", "aac"}:
            audio_url = media_url

    if not images:
        raise AppError(
            "No encontramos fotos en ese enlace. Si la publicación es privada, se eliminó o no es un carrusel, TikTok no la entrega.",
            404,
            "noimages",
        )

    meta = meta or {}
    author = meta.get("author") or {}
    username = author.get("uniqueId") or meta.get("user") or ""
    nickname = author.get("nickname") or username
    music = meta.get("music") or {}
    if not audio_url:
        play = music.get("playUrl")
        if isinstance(play, str) and play.startswith("http") and media_host_ok(play):
            audio_url = play
    stats = meta.get("stats") or {}
    post_id = str(meta.get("id") or "")
    if not post_id:
        match = re.search(r"/(?:photo|video)/(\d+)", urlparse(final).path)
        post_id = match.group(1) if match else ""
    cover = (meta.get("imagePost") or {}).get("cover")
    thumb = _first_http(cover) or images[0]["url"]
    avatar = _first_http(author.get("avatarThumb") or author.get("avatarMedium"))
    duration = music.get("duration")
    try:
        duration = int(duration) if duration is not None else None
    except (TypeError, ValueError):
        duration = None
    public = {
        "id": post_id,
        "url": final,
        "inputUrl": cleaned,
        "platform": "tiktok",
        "kind": "photo",
        "caption": meta.get("desc") or "",
        "author": {"username": username, "nickname": nickname},
        "duration": duration,
        "stats": {
            "views": _stat_num(stats, "playCount", "play_count"),
            "likes": _stat_num(stats, "diggCount", "digg_count"),
            "comments": _stat_num(stats, "commentCount", "comment_count"),
            "shares": _stat_num(stats, "shareCount", "share_count"),
            "saves": _stat_num(stats, "collectCount", "collect_count"),
        },
        "music": {
            "title": music.get("title") or "",
            "author": music.get("authorName") or "",
        },
        "video": None,
        "compat": None,
        "imageCount": len(images),
        "hasAudio": bool(audio_url),
        "filename": file_stem(username, post_id),
    }
    return Item(
        public=public,
        canonical_url=final,
        thumb_url=thumb,
        avatar_url=avatar if isinstance(avatar, str) else None,
        images=images,
        audio_url=audio_url,
    )


def describe(raw: str) -> Item:
    import time

    cleaned = clean_url(raw)
    final = expand_url(cleaned)
    assert_post_url(final)
    key = _canonical_key(final)
    cached = _CACHE.get(key)
    if cached and time.time() - cached[0] < CACHE_TTL:
        item = cached[1]
        item.public = {**item.public, "inputUrl": cleaned}
        return item
    try:
        from app.runtime import cache_get

        remembered = cache_get(key)
    except Exception:
        remembered = None
    if remembered is not None:
        remembered.public = {**remembered.public, "inputUrl": cleaned}
        _CACHE[key] = (time.time(), remembered)
        return remembered

    path = urlparse(final).path or ""
    platform = platform_of(final)
    if platform == "x":
        from app.social import describe_x

        item = describe_x(final, cleaned)
    elif platform == "instagram":
        from app.social import describe_instagram

        item = describe_instagram(final, cleaned)
    elif "/photo/" in path:
        item = describe_photo(final, cleaned)
    else:
        try:
            item = describe_video(final, cleaned)
        except AppError as exc:
            if exc.code not in {"try-photo", "invalid"}:
                raise
            item = describe_photo(final, cleaned)
    _CACHE[key] = (time.time(), item)
    try:
        from app.runtime import cache_put

        cache_put(key, item)
    except Exception:
        log.info("la caché compartida no guardó %s", key)
    log.info("listo %s %s", item.public.get("kind"), item.public.get("id"))
    return item


def fetch_bytes(url: str, limit: int) -> tuple[bytes, str]:
    if not media_host_ok(url):
        raise AppError("La dirección del archivo no está permitida.", 400, "media")
    try:
        response = creq.get(
            url,
            impersonate="chrome",
            timeout=60,
            headers={"Referer": referer_for(url), "Accept": "*/*"},
            **({"proxies": proxies()} if proxies() else {}),
        )
    except Exception as exc:
        log.info("descarga de medio falló: %s", type(exc).__name__)
        raise AppError("No se pudo bajar el archivo.", 502, "media") from exc
    if response.status_code == 429:
        raise AppError(
            "Hay demasiadas peticiones. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    if response.status_code != 200 or not response.content:
        raise AppError("El archivo no llegó. Inténtalo de nuevo.", 502, "media")
    if len(response.content) > limit:
        raise AppError("El archivo supera el tamaño máximo.", 413, "size")
    ctype = (response.headers.get("content-type") or "application/octet-stream").split(";")[0].strip()
    return response.content, ctype


def image_meta(data: bytes, header: str) -> tuple[str, str]:
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg", "jpg"
    if data.startswith(b"\x89PNG"):
        return "image/png", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if "png" in header:
        return "image/png", "png"
    if "webp" in header:
        return "image/webp", "webp"
    return "image/jpeg", "jpg"
