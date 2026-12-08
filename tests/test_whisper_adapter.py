
"""Pruebas unitarias del adaptador Whisper local."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from sistema.whisper_adapter import WhisperLocal, ruta_modelo_operativo


def test_transcribir_audio_con_modelo_simulado():
    with patch(
        "sistema.whisper_adapter.WhisperModel"
    ) as modelo_mock:

        modelo_mock.return_value.transcribe.return_value = (
            [
                SimpleNamespace(text=" Hay humo"),
                SimpleNamespace(text=" en la bomba "),
            ],
            None,
        )

        motor = WhisperLocal()

        texto = motor.transcribir(b"audio-de-prueba")

        assert texto == "Hay humo en la bomba"
        modelo_mock.return_value.transcribe.assert_called_once()


def test_modelo_se_carga_una_sola_vez():
    with patch(
        "sistema.whisper_adapter.WhisperModel"
    ) as modelo_mock:

        modelo_mock.return_value.transcribe.return_value = (
            [SimpleNamespace(text="Prueba")],
            None,
        )

        motor = WhisperLocal()

        motor.transcribir(b"audio-1")
        motor.transcribir(b"audio-2")

        modelo_mock.assert_called_once()
        assert modelo_mock.return_value.transcribe.call_count == 2


def test_vocabulario_y_decodificacion_separados_para_recorrida_tablet_y_cierre():
    with patch("sistema.whisper_adapter.WhisperModel") as modelo:
        modelo.return_value.transcribe.return_value = ([SimpleNamespace(text="Confirma.", tokens=[1])], None)
        motor = WhisperLocal()
        motor.transcribir(b"audio")
        assert motor.transcribir_respuesta(b"respuesta") == "Confirma."
        assert motor.transcribir_cierre(b"cierre") == "Confirma."

    nota, tablet, cierre = [llamada.kwargs for llamada in modelo.return_value.transcribe.call_args_list]
    assert nota["beam_size"] == tablet["beam_size"] == 1
    assert nota["language"] == tablet["language"] == "es"
    assert nota["vad_filter"] is tablet["vad_filter"] is False
    assert {"manómetro", "caudal", "gas", "humo"}.issubset(nota["hotwords"].lower().replace(",", "").split())
    assert "hotwords" not in tablet
    assert tablet["max_new_tokens"] == 48
    assert cierre["beam_size"] == 3
    assert cierre["max_new_tokens"] == 160
    assert "sellos de cárter" in cierre["hotwords"]


@pytest.mark.parametrize(("nombre", "carpeta"), [(None, "small-536b066"), ("base", "base-ebe41f7")])
def test_carga_el_modelo_seleccionado_sin_red(monkeypatch, tmp_path, nombre, carpeta):
    if nombre is None:
        monkeypatch.delenv("PIA3_STT_MODELO", raising=False)
    else:
        monkeypatch.setenv("PIA3_STT_MODELO", nombre)
    ruta = tmp_path / carpeta
    ruta.mkdir()
    for archivo in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (ruta / archivo).touch()

    with patch("sistema.whisper_adapter.WhisperModel") as modelo:
        WhisperLocal(modelo=str(ruta_modelo_operativo(tmp_path)), solo_local=True)

    modelo.assert_called_once_with(str(ruta), device="cpu", compute_type="int8",
                                  cpu_threads=4, num_workers=1, local_files_only=True)


def test_modelo_local_incompleto_falla_sin_intentar_descargas(monkeypatch, tmp_path):
    monkeypatch.setenv("PIA3_STT_MODELO", "small")
    base = tmp_path / "base-ebe41f7"
    base.mkdir()
    for archivo in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (base / archivo).touch()
    with patch("sistema.whisper_adapter.WhisperModel") as modelo:
        with pytest.raises(FileNotFoundError, match="small-536b066.*tokenizer.json"):
            WhisperLocal(modelo=str(ruta_modelo_operativo(tmp_path)), solo_local=True)
    modelo.assert_not_called()


@pytest.mark.parametrize("nombre", ["", "large", "../base"])
def test_rechaza_una_seleccion_invalida(monkeypatch, tmp_path, nombre):
    monkeypatch.setenv("PIA3_STT_MODELO", nombre)
    with pytest.raises(ValueError, match="PIA3_STT_MODELO.*small.*base"):
        ruta_modelo_operativo(tmp_path)


def test_tablet_descarta_generacion_alcanzada_por_plazo(monkeypatch):
    from sistema import whisper_adapter

    reloj = iter((100.0, 106.0, 106.0))
    monkeypatch.setattr(whisper_adapter, "monotonic", lambda: next(reloj))
    with patch("sistema.whisper_adapter.WhisperModel") as modelo:
        modelo.return_value.transcribe.return_value = ([SimpleNamespace(text="Confirmo.", tokens=[1])], None)
        motor = WhisperLocal()
        with pytest.raises(TimeoutError):
            motor.transcribir_respuesta(b"audio")
        assert modelo.return_value.transcribe.call_args.kwargs["max_new_tokens"] == 48
        modelo.assert_called_once()
