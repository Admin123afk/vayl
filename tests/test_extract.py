"""Pruebas sin red: enlaces, formatos y nombres."""

import pytest

from app.errors import AppError
from app.extract import (
    assert_post_url,
    clean_url,
    is_short,
    media_host_ok,
    parse_batch,
    platform_of,
    proxies,
    split_formats,
    translate_yt,
    ydl_options,
)
from app.names import content_disposition, file_stem


def test_clean_url_extrae_el_enlace_de_una_frase():
    url = clean_url("Mira esto https://www.tiktok.com/@natgeo/video/7482158361014799659 ahora.")
    assert url.startswith("https://www.tiktok.com/@natgeo/video/")
    assert url.endswith("9659")


def test_clean_url_acepta_vm_sin_esquema():
    url = clean_url("vm.tiktok.com/Zabc123/")
    assert url == "https://vm.tiktok.com/Zabc123/"
    assert is_short(url)


def test_clean_url_acepta_x_e_instagram():
    foto = clean_url("mira https://x.com/NASA/status/2119846862286930036?s=20")
    assert foto.startswith("https://x.com/NASA/status/2119846862286930036")
    assert platform_of(foto) == "x"
    twitter = clean_url("twitter.com/NASA/status/20")
    assert twitter == "https://twitter.com/NASA/status/20"
    assert platform_of(twitter) == "x"
    reel = clean_url("https://www.instagram.com/reel/DIwMYbtOuxM/?hl=en")
    assert "/reel/DIwMYbtOuxM" in reel
    assert platform_of(reel) == "instagram"
    assert_post_url(foto)
    assert_post_url(reel)
    with pytest.raises(AppError) as perfil:
        assert_post_url("https://x.com/NASA")
    assert perfil.value.code == "invalid"


def test_clean_url_rechaza_otro_sitio():
    with pytest.raises(AppError) as exc:
        clean_url("https://example.com/video/1")
    assert exc.value.code == "invalid"
    assert "TikTok" in exc.value.message


def test_enlace_vacio():
    with pytest.raises(AppError) as exc:
        clean_url("   ")
    assert exc.value.code == "empty"


def test_perfil_y_directo_no_son_una_publicacion():
    with pytest.raises(AppError) as exc:
        assert_post_url("https://www.tiktok.com/@natgeo")
    assert "carrusel" in exc.value.message
    with pytest.raises(AppError) as live:
        assert_post_url("https://www.tiktok.com/@natgeo/live")
    assert live.value.code == "live"
    assert_post_url("https://www.tiktok.com/@liver/video/123456")


def test_lote_deduplica_y_limita():
    lineas = parse_batch(["https://a\nhttps://a\n\nhttps://b"], None, limit=8)
    assert lineas == ["https://a", "https://b"]
    with pytest.raises(AppError) as exc:
        parse_batch(["1\n2\n3"], None, limit=2)
    assert exc.value.code == "batch"


def test_formato_ignora_la_marca_aunque_sea_mas_grande():
    formats = [
        {
            "format_id": "download",
            "url": "https://v16.tiktokcdn.com/wm.mp4",
            "vcodec": "h264",
            "acodec": "aac",
            "width": 1080,
            "height": 1920,
            "tbr": 2500,
            "format_note": "watermarked",
        },
        {
            "format_id": "bytevc1_720p",
            "url": "https://v16.tiktokcdn.com/clean.mp4",
            "vcodec": "h265",
            "acodec": "aac",
            "width": 720,
            "height": 1280,
            "tbr": 800,
            "format_note": "Playback video",
        },
        {
            "format_id": "h264_540p",
            "url": "https://v16.tiktokcdn.com/h264.mp4",
            "vcodec": "h264",
            "acodec": "aac",
            "width": 576,
            "height": 1024,
            "tbr": 700,
        },
        {
            "format_id": "bytevc2_1080p",
            "url": "https://v16.tiktokcdn.com/bad.mp4",
            "vcodec": "bytevc2",
            "acodec": "aac",
            "width": 1080,
            "height": 1920,
            "tbr": 4000,
            "format_note": "UNPLAYABLE",
        },
    ]
    best, compat = split_formats(formats)
    assert best["format_id"] == "bytevc1_720p"
    assert compat["format_id"] == "h264_540p"


def test_errores_en_espanol():
    blocked = translate_yt(Exception("Your IP address is blocked from accessing this post"))
    assert blocked.code == "blocked"
    assert "TikTok no entrega" in blocked.message
    private = translate_yt(Exception("You do not have permission to view this post"))
    assert private.code == "private"
    assert "privado" in private.message
    rate = translate_yt(Exception("HTTP Error 429: Too Many Requests"))
    assert rate.code == "ratelimit"
    assert "minuto" in rate.message


def test_nombre_de_archivo():
    assert file_stem("nat geo!", "7482") == "vayl_natgeo_7482"
    header = content_disposition("vayl_natgeo_1.mp4")
    assert 'filename="vayl_natgeo_1.mp4"' in header
    assert "filename*=UTF-8''" in header


def test_el_proxy_llega_a_yt_dlp(monkeypatch):
    monkeypatch.setenv("PROXY_URL", "http://127.0.0.1:9")
    assert proxies()["https"] == "http://127.0.0.1:9"
    assert ydl_options()["proxy"] == "http://127.0.0.1:9"


def test_host_de_medios():
    assert media_host_ok("https://p16-common-sign.tiktokcdn-us.com/foto.jpeg")
    assert media_host_ok("https://v16-webapp-prime.us.tiktok.com/video/tos/x")
    assert media_host_ok("https://pbs.twimg.com/media/abc?format=jpg&name=orig")
    assert media_host_ok("https://video.twimg.com/amplify_video/1/vid/avc1/1080.mp4")
    assert media_host_ok("https://scontent-ord5-1.cdninstagram.com/v/t51/foto.jpg")
    assert not media_host_ok("https://example.com/video.mp4")
    assert not media_host_ok("https://tiktok.com.evil.example/a")
    assert not media_host_ok("https://evil.twimg.com.example/a.jpg")
    assert not media_host_ok("https://www.instagram.com/p/abc/")
