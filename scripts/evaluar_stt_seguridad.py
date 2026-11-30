"""Compara configuraciones de faster-whisper con WAV y referencias externos al agente."""

import argparse
import hashlib
import io
import json
import math
import resource
import wave
from array import array
from pathlib import Path
from sys import byteorder
from time import monotonic, process_time

from faster_whisper import WhisperModel

from sistema.part_extraction import extraer_parte
from sistema.security_detector import detectar_condiciones_inseguras
from sistema.transcription_service import validar_audio
from sistema.whisper_adapter import VOCABULARIO_RECORRIDA


_VARIANTES = {
    "A": {"beam_size": 1},
    "B": {"beam_size": 3},
    "C": {"beam_size": 5},
    "D": {"beam_size": 1, "hotwords": VOCABULARIO_RECORRIDA},
    "E": {"beam_size": 1},
    "F": {"beam_size": 1, "hotwords": VOCABULARIO_RECORRIDA + (
        " Proyección de agua, presión de descarga, olor a gas, humo o fuego, persona lesionada."
    )},
}


def _paso_alto(audio: bytes) -> bytes:
    with wave.open(io.BytesIO(audio), "rb") as origen:
        parametros = origen.getparams()
        muestras = array("h", origen.readframes(origen.getnframes()))
    if byteorder == "big":
        muestras.byteswap()
    alfa = math.exp(-2 * math.pi * 150 / parametros.framerate)
    entrada_previa = salida_previa = 0.0
    for indice, muestra in enumerate(muestras):
        salida = alfa * (salida_previa + muestra - entrada_previa)
        muestras[indice] = max(-32768, min(32767, round(salida)))
        entrada_previa, salida_previa = muestra, salida
    if byteorder == "big":
        muestras.byteswap()
    resultado = io.BytesIO()
    with wave.open(resultado, "wb") as wav:
        wav.setparams(parametros)
        wav.writeframes(muestras.tobytes())
    return resultado.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="JSON con id, codigo, grupo e items por WAV")
    parser.add_argument("--catalogo", required=True, type=Path)
    parser.add_argument("--modelo", default="base")
    parser.add_argument("--grupo", required=True)
    parser.add_argument("--variantes", nargs="+", choices=_VARIANTES, default=list(_VARIANTES))
    args = parser.parse_args()
    fichas = json.loads(args.corpus.read_text(encoding="utf-8"))
    catalogo = json.loads(args.catalogo.read_text(encoding="utf-8"))
    muestras = [(f, args.corpus.with_name(f["id"] + ".wav").read_bytes())
                for f in fichas if f["grupo"] == args.grupo]
    if not muestras:
        parser.error("El grupo no contiene muestras")

    inicio = monotonic()
    motor = WhisperModel(args.modelo, device="cpu", compute_type="int8", cpu_threads=4, num_workers=1,
                         local_files_only=True)
    print(json.dumps({"modelo": args.modelo, "carga_s": monotonic() - inicio}), flush=True)
    for variante in args.variantes:
        for ficha, audio in muestras:
            duracion = validar_audio(audio)
            inicio, cpu = monotonic(), process_time()
            entrada = _paso_alto(audio) if variante == "E" else audio
            segmentos, _ = motor.transcribe(io.BytesIO(entrada), language="es", vad_filter=False,
                                            **_VARIANTES[variante])
            texto = " ".join(s.text.strip() for s in segmentos).strip()
            tiempo, cpu = monotonic() - inicio, process_time() - cpu
            alertas = [c.codigo for c in detectar_condiciones_inseguras(texto)]
            filas = extraer_parte(texto, catalogo).filas
            print(json.dumps({
                "variante": variante, "id": ficha["id"], "esperado": ficha["codigo"], "alertas": alertas,
                "texto": texto, "sha256_wav": hashlib.sha256(audio).hexdigest(), "audio_s": duracion,
                "stt_s": tiempo, "cpu_s": cpu, "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "filas_numericas": [[f.tag, f.variable, f.valor, f.unidad] for f in filas if f.valor is not None],
            }, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
