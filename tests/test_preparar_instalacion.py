import json
import os
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from dotenv import dotenv_values

from scripts import preparar_instalacion as instalacion
from scripts import preparar_modelos_stt as stt
from sistema.ollama_contratos import DIGEST


def test_manifiesto_empaquetado_coincide_con_qwen_aprobado():
    manifiesto = json.loads(instalacion._MANIFIESTO.read_bytes())
    paquete = json.dumps(manifiesto, ensure_ascii=False, separators=(",", ":")).encode()
    assert sha256(paquete).hexdigest() == DIGEST
    assert manifiesto["runner"] == "llamacpp"
    assert any(capa["from"] == "model.gguf" for capa in manifiesto["layers"] if "from" in capa)


@pytest.fixture
def recursos(tmp_path, monkeypatch):
    manifiesto = tmp_path / "manifiesto-fixture.json"
    blobs = {sha256(contenido).hexdigest(): contenido for contenido in (b"config-fixture", b"pesos-fixture")}
    descriptores = [{"digest": f"sha256:{clave}", "size": len(contenido)} for clave, contenido in blobs.items()]
    cuerpo = json.dumps({"config": descriptores[0], "layers": descriptores[1:]}, separators=(",", ":")).encode()
    manifiesto.write_bytes(cuerpo)
    monkeypatch.setattr(instalacion, "_MANIFIESTO", manifiesto)
    monkeypatch.setattr(instalacion, "DIGEST", sha256(cuerpo).hexdigest())

    revision, archivos = stt.MODELOS["small"]
    whisper = {nombre: nombre.encode() for nombre in archivos}
    monkeypatch.setitem(stt.MODELOS, "small", (revision, {n: sha256(b).hexdigest() for n, b in whisper.items()}))

    descargas = []

    def descargar(url, *, timeout):
        descargas.append(url)
        nombre = url.rsplit("/", 1)[1]
        if url.startswith(instalacion._REGISTRO):
            assert f"/blobs/{nombre}" in url
            return BytesIO(blobs[nombre.removeprefix("sha256:")])
        assert url == f"https://huggingface.co/Systran/faster-whisper-small/resolve/{revision}/{nombre}"
        return BytesIO(whisper[nombre])

    exportaciones = []

    def exportar(simulador, commit, archivo):
        exportaciones.append((simulador, commit))
        archivo.write_bytes(b"zip-fixture")

    def verificar_corpus(datos):
        assert datos == b"zip-fixture"
        return SimpleNamespace(manifiesto=SimpleNamespace(sha_simulador=instalacion.SHA_SIMULADOR),
                               identidad=instalacion.CORPUS_PIA3)

    monkeypatch.setattr(stt, "urlopen", descargar)
    monkeypatch.setattr(instalacion, "exportar", exportar)
    monkeypatch.setattr(instalacion, "leer_corpus", verificar_corpus)
    monkeypatch.setattr(instalacion, "preparar_corpus", lambda corpus: corpus)
    return descargas, exportaciones


def test_preparacion_desde_clon_vacio_y_reuso_offline(tmp_path, recursos, capsys):
    plantilla = Path(__file__).resolve().parents[1] / ".env.example"
    (tmp_path / ".env.example").write_bytes(plantilla.read_bytes())
    simulador = tmp_path / "simulador"
    instalacion.preparar(tmp_path, simulador, crear=True)

    entorno = tmp_path / ".env"
    variables = dotenv_values(entorno)
    assert len(bytes.fromhex(variables["POSTGRES_ADMIN_PASSWORD"])) == 32
    assert len(bytes.fromhex(variables["POSTGRES_PASSWORD"])) == 32
    assert variables["POSTGRES_ADMIN_PASSWORD"] != variables["POSTGRES_PASSWORD"]
    runtime = tmp_path / "data_runtime"
    secretos = runtime / "central-bearers.json"
    credenciales = runtime / "ordenes-config" / "credenciales.json"
    valores = json.loads(secretos.read_bytes())
    datos = json.loads(credenciales.read_bytes())
    salida = capsys.readouterr()
    assert set(valores) == set(instalacion.ROLES_INICIALES)
    assert len(set(valores.values())) == 3
    for credencial in datos:
        token = valores[credencial["autoridad"]["rol"]]
        assert credencial["huella"] == sha256(token.encode()).hexdigest()
        assert token not in salida.out + salida.err and token.encode() not in credenciales.read_bytes()
    assert sorted(ruta.name for ruta in credenciales.parent.iterdir()) == ["credenciales.json"]
    if os.name == "posix":
        assert all(ruta.stat().st_mode & 0o777 == 0o600 for ruta in (entorno, secretos, credenciales))

    descargas, exportaciones = recursos
    assert len(descargas) == 6
    assert exportaciones == [(simulador, instalacion.SHA_SIMULADOR)]
    archivos = {ruta: ruta.read_bytes() for ruta in (entorno, secretos, credenciales)}
    fuentes = credenciales.parent / "fuentes.json"
    fuentes.write_bytes(b'{"saldos":[],"autorizaciones":[]}')
    archivos[fuentes] = fuentes.read_bytes()
    instalacion.preparar(tmp_path, simulador, crear=True)
    instalacion.preparar(tmp_path, tmp_path / "ausente", crear=False)
    assert len(descargas) == 6 and len(exportaciones) == 1
    assert all(ruta.read_bytes() == original for ruta, original in archivos.items())


@pytest.mark.parametrize("recurso", ["etiqueta", "blob"])
def test_qwen_rechaza_recurso_existente_incorrecto(tmp_path, recursos, recurso):
    instalacion.preparar_qwen(tmp_path, descargar=True)
    destino = tmp_path / instalacion._ETIQUETA if recurso == "etiqueta" else next((tmp_path / "blobs").iterdir())
    destino.write_bytes(b"X" * destino.stat().st_size)
    descargas, _ = recursos
    descargas.clear()
    with pytest.raises(ValueError, match="SHA-256 incorrecto"):
        instalacion.preparar_qwen(tmp_path, descargar=True)
    assert not descargas and set(destino.read_bytes()) == {ord("X")}


def test_env_existente_incompleto_se_conserva_y_el_error_no_imprime_secreto(tmp_path):
    entorno = tmp_path / ".env"
    original = b"POSTGRES_ADMIN_PASSWORD=fixture-privada\nPOSTGRES_PASSWORD=\n"
    entorno.write_bytes(original)
    with pytest.raises(ValueError, match="dos contraseñas distintas") as error:
        instalacion.preparar_entorno(tmp_path, crear=True)
    assert b"fixture-privada" not in str(error.value).encode()
    assert entorno.read_bytes() == original
