"""X e Instagram, sin cuenta.

X: gallery-dl deja las fotos en name=orig y el video o el GIF en el MP4
de más bitrate. Instagram: la API pública de la web da las fotos; el
reel se baja con yt-dlp, que junta video y audio. Si la red del
servidor no puede ver el post, el mensaje lo dice en español.
"""

from __future__ import annotations

import io
import logging
import re
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

from curl_cffi import requests as creq
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError, ExtractorError, decode_base_n

from app.errors import AppError
from app.extract import (
    Item,
    _LOCK,
    codec_label,
    cookiefile,
    quality_p,
    referer_for,
    refresh_gallery,
    translate_yt,
    ydl_options,
)
from app.names import file_stem

log = logging.getLogger("vayl.social")

_IG_DOC = "27130156389949648"
_IG_APP = "936619743392459"
_IG_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_VIDEO_LIMIT = 800_000_000


def _kind(images: list, videos: list) -> str:
    if images and videos:
        return "mixed"
    if videos:
        return "video"
    return "photo"


def _clips(videos: list[dict]) -> list[dict]:
    clips = []
    for index, video in enumerate(videos):
        clips.append(
            {
                "index": index,
                "width": video.get("width"),
                "height": video.get("height"),
                "vcodec": video.get("vcodec") or "",
                "quality": video.get("quality"),
                "gif": bool(video.get("gif")),
                "duration": video.get("duration"),
            }
        )
    return clips


def _preview(url: str) -> str:
    if "pbs.twimg.com" in url and "name=orig" in url:
        return url.replace("name=orig", "name=large")
    return url


def _load_cookies(session, platform: str) -> None:
    path = cookiefile(platform)
    if not path:
        return
    try:
        for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_") :]
            elif not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 7:
                continue
            domain, _flag, cookie_path, _secure, _expiry, name, value = parts[:7]
            session.cookies.set(name, value, domain=domain.lstrip("."), path=cookie_path or "/")
    except Exception as exc:
        log.warning("no se leyeron las cookies de %s: %s", platform, type(exc).__name__)


def _gallery(url: str) -> list:
    from gallery_dl.job import DataJob

    buffer = io.StringIO()
    try:
        with _LOCK:
            job = DataJob(url, file=buffer)
            job.run()
    except Exception as exc:
        raise _gallery_error(exc, "x") from exc
    if job.exception:
        raise _gallery_error(job.exception, "x")
    return list(job.data or [])


def _gallery_error(exc: BaseException, platform: str) -> AppError:
    low = str(exc).lower()
    if any(token in low for token in ("protected", "private", "authorization", "login", "forbidden")):
        env = "X_COOKIEFILE" if platform == "x" else "INSTAGRAM_COOKIEFILE"
        return AppError(
            f"Esta publicación es privada o pide iniciar sesión. "
            f"{env} es opcional y no hace falta para el contenido público.",
            403,
            "private",
        )
    if any(token in low for token in ("not found", "unavailable", "deleted", "suspended")):
        return AppError(
            "Esta publicación no está disponible. Puede que se haya eliminado.",
            404,
            "unavailable",
        )
    return AppError(
        "No se pudo leer esa publicación. Inténtalo de nuevo en unos segundos.",
        502,
        "extract",
    )


def _codec_from_url(url: str) -> str:
    low = url.lower()
    if "avc1" in low or "h264" in low:
        return "H.264"
    if "hev1" in low or "hvc1" in low or "hevc" in low:
        return "H.265"
    if "vp09" in low or "vp9" in low:
        return "VP9"
    if "av01" in low:
        return "AV1"
    return ""


def describe_x(final: str, cleaned: str) -> Item:
    refresh_gallery("x")
    messages = _gallery(final)
    meta: dict = {}
    images: list[dict] = []
    videos: list[dict] = []
    for message in messages:
        if not message:
            continue
        kind = message[0]
        if kind == 2:
            found = next((part for part in message[1:] if isinstance(part, dict) and part.get("tweet_id")), None)
            if found:
                meta = found
            continue
        if kind != 3 or len(message) < 2 or not isinstance(message[1], str):
            continue
        media_url = message[1]
        if media_url.startswith("ytdl:"):
            continue
        info = message[2] if len(message) > 2 and isinstance(message[2], dict) else {}
        media_type = (info.get("type") or "").lower()
        extension = (info.get("extension") or "").lower()
        if media_type in {"video", "animated_gif", "gif"} or (
            extension == "mp4" and media_type not in {"photo", "image"}
        ):
            width = info.get("width") or None
            height = info.get("height") or None
            gif = media_type in {"animated_gif", "gif"}
            videos.append(
                {
                    "mode": "direct",
                    "url": media_url,
                    "referer": "https://x.com/",
                    "width": width,
                    "height": height,
                    "vcodec": _codec_from_url(media_url),
                    "quality": min(side for side in (width or 0, height or 0) if side) if width and height else None,
                    "duration": info.get("duration") or None,
                    "gif": gif,
                }
            )
            continue
        if media_type in {"preview"}:
            continue
        if media_type in {"photo", "image"} or extension in {"jpg", "jpeg", "png", "webp"}:
            images.append(
                {
                    "url": media_url,
                    "preview": _preview(media_url),
                    "width": info.get("width"),
                    "height": info.get("height"),
                }
            )

    if not images and not videos:
        raise AppError(
            "Esta publicación de X no tiene fotos ni video, o no se puede leer desde aquí. "
            "Si es privada, X no la entrega. X_COOKIEFILE es opcional.",
            404,
            "nomedia",
        )

    user = meta.get("user") if isinstance(meta.get("user"), dict) else {}
    author = meta.get("author") if isinstance(meta.get("author"), dict) else {}
    username = str(user.get("nick") or author.get("nick") or "")
    nickname = str(user.get("name") or author.get("name") or username)
    post_id = str(meta.get("tweet_id") or "")
    if not post_id:
        match = re.search(r"/status/(\d+)", urlparse(final).path)
        post_id = match.group(1) if match else ""
    avatar = user.get("profile_image") or author.get("profile_image")
    if isinstance(avatar, str) and "_normal." in avatar:
        avatar = avatar.replace("_normal.", "_400x400.")
    canonical = f"https://x.com/{username}/status/{post_id}" if username and post_id else final
    clips = _clips(videos)
    caption = meta.get("content") or ""
    thumb = _preview(images[0]["url"]) if images else None
    if not caption or (videos and not thumb):
        extra_caption, extra_thumb = _x_fallback(canonical if canonical.startswith("http") else final)
        if not caption:
            caption = extra_caption
        if not thumb:
            thumb = extra_thumb
    duration = next((video.get("duration") for video in videos if video.get("duration")), None)
    public = {
        "id": post_id,
        "url": canonical,
        "inputUrl": cleaned,
        "platform": "x",
        "kind": _kind(images, videos),
        "caption": caption,
        "author": {"username": username, "nickname": nickname},
        "duration": duration,
        "stats": {
            "views": _num(meta.get("view_count")),
            "likes": _num(meta.get("favorite_count")),
            "comments": _num(meta.get("reply_count")),
            "shares": _num(meta.get("retweet_count")),
            "saves": _num(meta.get("bookmark_count")),
        },
        "music": {"title": "", "author": ""},
        "video": clips[0] if clips else None,
        "clips": clips,
        "compat": None,
        "imageCount": len(images),
        "gif": bool(clips) and all(clip.get("gif") for clip in clips),
        "hasAudio": any(not video.get("gif") for video in videos),
        "filename": file_stem(username, post_id),
    }
    return Item(
        public=public,
        canonical_url=canonical,
        thumb_url=thumb if isinstance(thumb, str) else None,
        avatar_url=avatar if isinstance(avatar, str) else None,
        images=images,
        videos=videos,
    )


def _x_fallback(url: str) -> tuple[str, str | None]:
    caption = ""
    thumb = None
    try:
        from app.extract import proxies

        response = creq.get(
            "https://publish.twitter.com/oembed",
            params={"url": url, "omit_script": "true"},
            impersonate="chrome",
            timeout=12,
            **({"proxies": proxies()} if proxies() else {}),
        )
        if response.status_code == 200:
            data = response.json()
            html = data.get("html") or ""
            match = re.search(r"<p\b[^>]*>(.*?)</p>", html, re.S | re.I)
            if match:
                text = re.sub(r"<br\s*/?>", "\n", match.group(1), flags=re.I)
                text = re.sub(r"<[^>]+>", "", text)
                caption = unescape(text).strip()
            found = data.get("thumbnail_url")
            if isinstance(found, str) and found.startswith("http"):
                thumb = found
    except Exception:
        caption = ""
    if thumb:
        return caption, thumb
    try:
        with _LOCK:
            with YoutubeDL(ydl_options("x")) as ydl:
                info = ydl.extract_info(url, download=False) or {}
        found = info.get("thumbnail")
        if isinstance(found, str) and found.startswith("http"):
            thumb = found
        if not caption:
            caption = (info.get("description") or "").strip()
    except Exception:
        return caption, thumb
    return caption, thumb


def _mpd_seconds(xml: str | None) -> float | None:
    if not xml:
        return None
    match = re.search(r'mediaPresentationDuration="([^"]+)"', xml)
    if not match:
        return None
    raw = match.group(1)
    hours = re.search(r"(\d+(?:\.\d+)?)H", raw)
    minutes = re.search(r"(\d+(?:\.\d+)?)M", raw)
    seconds = re.search(r"(\d+(?:\.\d+)?)S", raw)
    total = 0.0
    if hours:
        total += float(hours.group(1)) * 3600
    if minutes:
        total += float(minutes.group(1)) * 60
    if seconds:
        total += float(seconds.group(1))
    return total or None


def _num(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _shortcode(url: str) -> str:
    match = re.search(r"/(?:p|reel|reels|tv)/([^/?#]+)", urlparse(url).path or "")
    return match.group(1) if match else ""


def _ig_session():
    from app.extract import proxies

    session = creq.Session(impersonate="chrome")
    outgoing = proxies()
    if outgoing:
        session.proxies = outgoing
    _load_cookies(session, "instagram")
    return session


def _ig_product(short: str) -> dict:
    session = _ig_session()
    page_url = f"https://www.instagram.com/p/{short}/"
    try:
        page = session.get(page_url, timeout=30, allow_redirects=True)
    except Exception as exc:
        log.info("instagram no abrió la ficha: %s", type(exc).__name__)
        raise AppError(
            "Instagram no respondió. Inténtalo de nuevo en unos segundos.",
            504,
            "timeout",
        ) from exc
    if "/accounts/login" in str(page.url) or page.status_code in {401, 403, 429}:
        raise _ig_blocked(page.status_code)
    match = re.search(r'\["LSD",\[\],\{"token":"([^"]+)"', page.text or "")
    if not match:
        raise _ig_blocked(page.status_code)
    csrf = ""
    try:
        csrf = session.cookies.get("csrftoken") or ""
    except Exception:
        csrf = ""
    code = short[:-28] if len(short) > 28 else short
    try:
        media_id = str(decode_base_n(code, table=_IG_ALPHABET))
    except Exception as exc:
        raise AppError("Ese enlace de Instagram no se puede leer.", 400, "invalid") from exc
    headers = {
        "X-IG-App-ID": _IG_APP,
        "X-ASBD-ID": "359341",
        "X-IG-WWW-Claim": "0",
        "Origin": "https://www.instagram.com",
        "Accept": "*/*",
        "X-FB-Friendly-Name": "PolarisLoggedOutDesktopWWWPostRootContentQuery",
        "X-CSRFToken": csrf,
        "X-FB-LSD": match.group(1),
        "X-Requested-With": "XMLHttpRequest",
        "Referer": page_url,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    payload = {
        "lsd": match.group(1),
        "fb_api_caller_class": "RelayModern",
        "fb_api_req_friendly_name": "PolarisLoggedOutDesktopWWWPostRootContentQuery",
        "server_timestamps": "true",
        "variables": '{"media_id":"%s"}' % media_id,
        "doc_id": _IG_DOC,
    }
    try:
        response = session.post("https://www.instagram.com/api/graphql", data=payload, headers=headers, timeout=30)
    except Exception as exc:
        log.info("instagram graphql falló: %s", type(exc).__name__)
        raise AppError("Instagram no respondió. Inténtalo de nuevo en unos segundos.", 504, "timeout") from exc
    if response.status_code == 429:
        raise AppError(
            "Instagram está limitando las peticiones. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    try:
        body = response.json()
    except Exception as exc:
        raise _ig_blocked(response.status_code) from exc
    media = ((body.get("data") or {}).get("xig_polaris_media") or {})
    product = media.get("if_not_gated_logged_out")
    if not isinstance(product, dict) or not product:
        raise _ig_blocked(response.status_code)
    return product


def _ig_blocked(status: int) -> AppError:
    if status == 429:
        return AppError(
            "Instagram está limitando las peticiones. Espera un minuto y vuelve a intentarlo.",
            429,
            "ratelimit",
        )
    return AppError(
        "Instagram pide iniciar sesión para esta publicación o no la entrega desde esta red. "
        "Las IP de un centro de datos suelen estar bloqueadas. "
        "INSTAGRAM_COOKIEFILE es opcional y no hace falta cuando el contenido público sí se entrega.",
        403,
        "login",
    )


def _best_image(node: dict) -> str | None:
    candidates = ((node.get("image_versions2") or {}).get("candidates") or [])
    urls = [item.get("url") for item in candidates if isinstance(item, dict) and isinstance(item.get("url"), str)]
    urls = [url for url in urls if url.startswith("http")]
    if not urls:
        display = node.get("display_uri")
        return display if isinstance(display, str) and display.startswith("http") else None

    def score(url: str) -> int:
        sized = re.search(r"_p(\d+)x(\d+)", url)
        if sized:
            return int(sized.group(1)) * int(sized.group(2))
        return 10**12

    return max(urls, key=score)


def _nodes(product: dict) -> list[dict]:
    slides = product.get("carousel_media")
    if isinstance(slides, list) and slides:
        return [slide for slide in slides if isinstance(slide, dict)]
    return [product]


def _split_ig(product: dict) -> tuple[list[dict], list[dict], str | None]:
    images: list[dict] = []
    videos: list[dict] = []
    thumb = _best_image(product)
    for node in _nodes(product):
        versions = node.get("video_versions") or []
        usable = [item for item in versions if isinstance(item, dict) and isinstance(item.get("url"), str)]
        if usable:
            best = max(usable, key=lambda item: (item.get("width") or 0) * (item.get("height") or 0))
            width = best.get("width") or node.get("original_width")
            height = best.get("height") or node.get("original_height")
            videos.append(
                {
                    "mode": "direct",
                    "url": best["url"],
                    "referer": "https://www.instagram.com/",
                    "width": width,
                    "height": height,
                    "vcodec": _codec_from_url(best["url"]) or "H.264",
                    "quality": min(side for side in (width or 0, height or 0) if side) if width and height else None,
                    "duration": node.get("video_duration") or product.get("video_duration"),
                    "gif": False,
                }
            )
            continue
        url = _best_image(node)
        if not url:
            continue
        images.append(
            {
                "url": url,
                "preview": url,
                "width": node.get("original_width"),
                "height": node.get("original_height"),
            }
        )
    return images, videos, thumb


def _try_ytdlp(url: str) -> dict | None:
    try:
        with _LOCK:
            with YoutubeDL(ydl_options("instagram")) as ydl:
                info = ydl.extract_info(url, download=False)
    except (DownloadError, ExtractorError) as exc:
        low = str(exc).lower()
        if "no video" in low or "no video formats" in low:
            return None
        raise translate_yt(exc, "instagram") from exc
    except Exception as exc:
        low = str(exc).lower()
        if "no video" in low:
            return None
        raise translate_yt(exc, "instagram") from exc
    if not isinstance(info, dict):
        return None
    return info


def _plan_ytdlp(info: dict, page: str) -> dict | None:
    formats = info.get("formats") or []
    videos = []
    audios = []
    for fmt in formats:
        if not fmt.get("url"):
            continue
        vcodec = (fmt.get("vcodec") or "").lower()
        acodec = (fmt.get("acodec") or "").lower()
        if vcodec in {"none", ""} and acodec not in {"none", ""}:
            audios.append(fmt)
            continue
        if vcodec in {"bytevc2"} or "unplayable" in (fmt.get("format_note") or "").lower():
            continue
        if vcodec in {"none", ""} and not fmt.get("height") and not fmt.get("width"):
            continue
        videos.append(fmt)
    if not videos:
        return None

    def score(fmt: dict) -> tuple:
        width = fmt.get("width") or 0
        height = fmt.get("height") or 0
        return (width * height, height, fmt.get("tbr") or 0)

    best = max(videos, key=score)
    needs_audio = (best.get("acodec") in (None, "none", "")) and bool(audios)
    protocol = (best.get("protocol") or "").lower()
    direct = (not needs_audio) and protocol in {"https", "http"} and bool(best.get("url"))
    return {
        "mode": "direct" if direct else "ytdlp",
        "url": best.get("url") if direct else "",
        "page": page,
        "referer": "https://www.instagram.com/",
        "width": best.get("width"),
        "height": best.get("height"),
        "vcodec": codec_label(best.get("vcodec")) or _codec_from_url(best.get("url") or ""),
        "quality": quality_p(best),
        "duration": info.get("duration"),
        "gif": False,
    }


def describe_instagram(final: str, cleaned: str) -> Item:
    short = _shortcode(final)
    if not short:
        raise AppError(
            "Ese enlace no es una publicación de Instagram. Abre la foto, el carrusel o el reel y copia su enlace.",
            400,
            "invalid",
        )
    product = None
    blocked: AppError | None = None
    try:
        product = _ig_product(short)
    except AppError as exc:
        blocked = exc

    images: list[dict] = []
    videos: list[dict] = []
    thumb = None
    if product:
        images, videos, thumb = _split_ig(product)
        if product.get("media_type") == 2 and not product.get("carousel_media"):
            images = []
    wants_video = bool(videos) or (product or {}).get("media_type") == 2 or product is None
    info = None
    if wants_video:
        try:
            info = _try_ytdlp(final)
        except AppError:
            if not images and not videos:
                raise
            info = None
    if info:
        plan = _plan_ytdlp(info, final)
        if plan:
            # Un reel: yt-dlp junta la mejor pista de video con el audio.
            # En un carrusel mixto se conservan los MP4 directos de cada pieza.
            if len(videos) <= 1:
                if plan.get("duration") is None and videos:
                    plan["duration"] = videos[0].get("duration")
                videos = [plan]
        elif not videos and not images:
            info = None

    if not images and not videos:
        if blocked:
            raise blocked
        raise AppError(
            "Instagram no entregó fotos ni video de esta publicación. "
            "Si desde esta red pide iniciar sesión, INSTAGRAM_COOKIEFILE es opcional.",
            404,
            "nomedia",
        )

    user = (product or {}).get("user") if isinstance((product or {}).get("user"), dict) else {}
    username = str(user.get("username") or (info or {}).get("channel") or (info or {}).get("uploader_id") or "")
    nickname = str(user.get("full_name") or (info or {}).get("uploader") or username)
    caption = ""
    cap = (product or {}).get("caption")
    if isinstance(cap, dict):
        caption = cap.get("text") or ""
    if not caption and info:
        caption = info.get("description") or info.get("title") or ""
    post_id = short
    avatar = user.get("profile_pic_url")
    if not thumb and info:
        thumb = info.get("thumbnail")
    duration = next((video.get("duration") for video in videos if video.get("duration")), None)
    if duration is None and info:
        duration = info.get("duration")
    if duration is None and product:
        duration = _mpd_seconds(product.get("video_dash_manifest"))
    clips = _clips(videos)
    if duration and clips and not clips[0].get("duration"):
        clips[0]["duration"] = duration
    canonical = f"https://www.instagram.com/p/{short}/"
    if (product or {}).get("media_type") == 2 or (info and not images):
        canonical = f"https://www.instagram.com/reel/{short}/"
    public = {
        "id": post_id,
        "url": canonical,
        "inputUrl": cleaned,
        "platform": "instagram",
        "kind": _kind(images, videos),
        "caption": caption,
        "author": {"username": username, "nickname": nickname},
        "duration": duration,
        "stats": {
            "views": _num((product or {}).get("view_count") or (info or {}).get("view_count")),
            "likes": _num((product or {}).get("like_count") or (info or {}).get("like_count")),
            "comments": _num((product or {}).get("comment_count") or (info or {}).get("comment_count")),
            "shares": None,
            "saves": None,
        },
        "music": {"title": "", "author": ""},
        "video": clips[0] if clips else None,
        "clips": clips,
        "compat": None,
        "imageCount": len(images),
        "gif": False,
        "hasAudio": bool(videos),
        "filename": file_stem(username, post_id),
    }
    return Item(
        public=public,
        canonical_url=canonical,
        thumb_url=thumb if isinstance(thumb, str) else None,
        avatar_url=avatar if isinstance(avatar, str) else None,
        images=images,
        videos=videos,
    )


def _looks_like_media(path: Path) -> bool:
    head = path.read_bytes()[:16]
    if b"ftyp" in head or head.startswith(b"\x1a\x45\xdf\xa3"):
        return True
    if head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG") or (head[:4] == b"RIFF"):
        return True
    return False


def stream_url(url: str, dest: Path, referer: str | None = None, limit: int = _VIDEO_LIMIT) -> None:
    from app.extract import media_host_ok

    if not media_host_ok(url):
        raise AppError("La dirección del archivo no está permitida.", 400, "media")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    try:
        from app.extract import proxies

        response = creq.get(
            url,
            impersonate="chrome",
            timeout=300,
            stream=True,
            headers={"Referer": referer or referer_for(url), "Accept": "*/*"},
            **({"proxies": proxies()} if proxies() else {}),
        )
    except Exception as exc:
        log.info("stream falló: %s", type(exc).__name__)
        raise AppError("No se pudo bajar el archivo.", 502, "media") from exc
    if response.status_code == 429:
        raise AppError("Hay demasiadas peticiones. Espera un minuto y vuelve a intentarlo.", 429, "ratelimit")
    if response.status_code != 200:
        raise AppError("El archivo no llegó. Inténtalo de nuevo.", 502, "media")
    total = 0
    try:
        with dest.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > limit:
                    raise AppError("El archivo supera el tamaño máximo.", 413, "size")
                handle.write(chunk)
    except AppError:
        dest.unlink(missing_ok=True)
        raise
    finally:
        close = getattr(response, "close", None)
        if close:
            close()
    if not dest.exists() or dest.stat().st_size < 1000 or not _looks_like_media(dest):
        dest.unlink(missing_ok=True)
        raise AppError("La descarga llegó vacía o no es un archivo de video.", 502, "empty")


def download_ytdlp(page_url: str, dest: Path, platform: str) -> None:
    options = ydl_options(platform)
    options["skip_download"] = False
    options["format"] = "bv*+ba/b"
    options["merge_output_format"] = "mp4"
    options["outtmpl"] = str(dest.parent / "clip.%(ext)s")
    options["overwrites"] = True
    options["noprogress"] = True
    try:
        with _LOCK:
            with YoutubeDL(options) as ydl:
                ydl.download([page_url])
    except (DownloadError, ExtractorError) as exc:
        raise translate_yt(exc, platform) from exc
    except AppError:
        raise
    except Exception as exc:
        raise translate_yt(exc, platform) from exc
    produced = [path for path in dest.parent.glob("clip.*") if path.is_file() and path.stat().st_size > 1000]
    if not produced:
        raise AppError("La descarga del video llegó vacía o incompleta.", 502, "empty")
    produced.sort(key=lambda path: (path.suffix.lower() != ".mp4", -path.stat().st_size))
    chosen = produced[0]
    if dest.exists():
        dest.unlink()
    chosen.replace(dest)
    for extra in dest.parent.glob("clip.*"):
        extra.unlink(missing_ok=True)
    if dest.stat().st_size < 1000 or not _looks_like_media(dest):
        dest.unlink(missing_ok=True)
        raise AppError("La descarga del video llegó vacía o incompleta.", 502, "empty")


def download_item_video(item: Item, index: int, dest: Path) -> None:
    videos = item.videos or []
    if index < 0 or index >= len(videos):
        raise AppError("Ese video no está en la publicación.", 404, "index")
    clip = videos[index]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if clip.get("mode") == "ytdlp":
        download_ytdlp(clip.get("page") or item.canonical_url, dest, item.public.get("platform") or "instagram")
        return
    stream_url(clip["url"], dest, clip.get("referer"))
