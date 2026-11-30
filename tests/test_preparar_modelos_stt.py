from hashlib import sha256
from io import BytesIO

import pytest

from scripts import preparar_modelos_stt as stt


@pytest.fixture
def modelo(monkeypatch):
    archivos = {nombre: nombre.encode() for nombre in stt.MODELOS["small"][1]}
    revision = stt.MODELOS["small"][0]
    monkeypatch.setitem(stt.MODELOS, "small", (
        revision, {nombre: sha256(datos).hexdigest() for nombre, datos in archivos.items()},
    ))
    return revision, archivos


def test_prepara_revision_fija_y_reutiliza_archivos_en_modo_offline(tmp_path, monkeypatch, modelo):
    revision, archivos = modelo
    destino = tmp_path / f"small-{revision[:7]}"
    descargas = []

    def abrir(url, *, timeout):
        nombre = url.rsplit("/", 1)[1]
        assert url == f"https://huggingface.co/Systran/faster-whisper-small/resolve/{revision}/{nombre}"
        assert timeout > 0
        descargas.append(nombre)
        return BytesIO(archivos[nombre])

    monkeypatch.setattr(stt, "urlopen", abrir)
    with pytest.raises(FileNotFoundError):
        stt.preparar("small", tmp_path)
    assert not destino.exists() and not descargas

    destino.mkdir()
    (destino / "config.json").write_bytes(archivos["config.json"])
    assert stt.preparar("small", tmp_path, descargar=True) == destino
    assert set(descargas) == archivos.keys() - {"config.json"}
    descargas.clear()
    assert stt.preparar("small", tmp_path) == destino
    assert stt.preparar("small", tmp_path, descargar=True) == destino
    assert not descargas


def test_rechaza_integridad_incorrecta_y_conserva_archivos_del_usuario(tmp_path, monkeypatch, modelo):
    revision, _ = modelo
    destino = tmp_path / f"small-{revision[:7]}"
    monkeypatch.setattr(stt, "urlopen", lambda url, *, timeout: BytesIO(b"corrupto"))
    with pytest.raises(ValueError, match="SHA-256"):
        stt.preparar("small", tmp_path, descargar=True)
    assert not list(destino.iterdir())

    archivo = destino / "config.json"
    archivo.write_bytes(b"invalido")
    with pytest.raises(ValueError, match="SHA-256"):
        stt.preparar("small", tmp_path, descargar=True)
    assert archivo.read_bytes() == b"invalido"
