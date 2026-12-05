"""La API responde en español antes de hablar con TikTok."""

import time

from fastapi.testclient import TestClient

from app.extract import Item
from app.main import app

client = TestClient(app)


def test_salud():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["yt_dlp"]
    assert body["gallery_dl"]


def test_portada():
    response = client.get("/")
    assert response.status_code == 200
    assert "Vayl" in response.text
    assert "sin la marca" in response.text


def test_salud_corta():
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["queue"] == "inline"


def test_config_no_filtra_el_secreto():
    response = client.get("/api/config")
    assert response.status_code == 200
    body = response.json()
    assert "secret" not in body
    assert body["turnstileSiteKey"] == ""


def test_paginas_legales():
    for path in ("/terminos", "/privacidad", "/retiro"):
        response = client.get(path)
        assert response.status_code == 200
        assert "Vayl" in response.text
    assert "uso personal" in client.get("/terminos").text


def test_trabajo_rechaza_un_enlace_ajeno():
    response = client.post("/api/jobs", json={"op": "resolve", "url": "https://example.com/watch?v=1"})
    assert response.status_code == 400
    assert "TikTok" in response.json()["error"]


def test_trabajo_inline_sin_redis(monkeypatch):
    item = Item(
        public={
            "id": "1",
            "platform": "tiktok",
            "kind": "video",
            "filename": "vayl_a_1",
            "author": {},
            "caption": "",
        },
        canonical_url="https://www.tiktok.com/@a/video/1",
    )
    monkeypatch.setattr("app.jobs.describe", lambda url: item)
    response = client.post(
        "/api/jobs",
        json={"op": "resolve", "url": "https://www.tiktok.com/@a/video/1"},
    )
    assert response.status_code == 200
    job_id = response.json()["id"]
    view = {}
    for _ in range(50):
        view = client.get(f"/api/jobs/{job_id}").json()
        if view["status"] in {"done", "error"}:
            break
        time.sleep(0.05)
    assert view["status"] == "done"
    assert view["result"]["results"][0]["item"]["id"] == "1"


def test_enlace_ajeno():
    response = client.post("/api/resolve", json={"url": "https://example.com/watch?v=1"})
    assert response.status_code == 400
    body = response.json()
    assert body["ok"] is False
    assert "TikTok" in body["error"]


def test_perfil_de_x_no_es_publicacion():
    response = client.post("/api/resolve", json={"url": "https://x.com/NASA"})
    assert response.status_code == 400
    assert "publicación de X" in response.json()["error"]


def test_perfil_no_es_publicacion():
    response = client.post("/api/resolve", json={"url": "https://www.tiktok.com/@natgeo"})
    assert response.status_code == 400
    assert "carrusel" in response.json()["error"]


def test_la_firma_de_la_miniatura_no_se_rompe_con_puntos():
    from app.main import _sign, _unsign

    url = (
        "https://p16-common-sign.tiktokcdn-us.com/tos-useast5-i-photomode-tx/"
        "f2c9c17cbd4f4edcb9c5a9c912e727fb~tplv-photomode-image.jpeg?dr=9616&x=1"
    )
    for _ in range(30):
        token = _sign(url)
        assert _unsign(token) == url
        assert _unsign(token.rstrip("=")) == url


def test_lote_vacio():
    response = client.post("/api/resolve", json={"urls": ["  ", ""]})
    assert response.status_code == 400
    assert "Pega un enlace" in response.json()["error"]
