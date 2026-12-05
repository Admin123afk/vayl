"""El video que llega a Fotos tiene que ir en un contenedor MP4."""

from app.files import _ensure_mp4, _is_mp4


def test_un_mp4_no_se_recodifica(tmp_path):
    path = tmp_path / "video.mp4"
    original = b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isomiso2" + b"\x00" * 16
    path.write_bytes(original)
    _ensure_mp4(path)
    assert path.read_bytes() == original
    assert _is_mp4(path)


def test_si_no_es_video_se_deja_el_archivo(tmp_path):
    path = tmp_path / "video.mp4"
    original = b"esto no es un video"
    path.write_bytes(original)
    _ensure_mp4(path)
    assert path.read_bytes() == original
    assert not _is_mp4(path)
