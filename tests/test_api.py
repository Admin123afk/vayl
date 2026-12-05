"""La API responde en español antes de hablar con TikTok."""

from fastapi.testclient import TestClient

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
    assert "Nítido" in response.text
    assert "sin la marca" in response.text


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
