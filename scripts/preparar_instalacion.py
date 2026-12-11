"""Prepara los recursos locales de PIA-3 antes de arrancar los servicios de planta."""

import argparse
import json
import os
import re
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
# Solo se importa la excepcion; aqui no se ejecutan procesos.
from subprocess import CalledProcessError  # nosec B404
from tempfile import TemporaryDirectory

from dotenv import dotenv_values
from pydantic import TypeAdapter, ValidationError

from scripts.preparar_corpus_rag import exportar
from scripts.preparar_modelos_stt import descargar_verificado, preparar as preparar_stt, verificar
from sistema.ollama_contratos import DIGEST
from sistema.ordenes.central import ROLES_INICIALES, Credencial, credenciales_iniciales
from sistema.ordenes.operativo import _fuentes
from sistema.rag_corpus import CORPUS_PIA3, MAX_ARCHIVO, SHA_SIMULADOR, leer_corpus, preparar_corpus


_REGISTRO = "https://registry.ollama.ai/v2/library/qwen3.5"
_ETIQUETA = Path("manifests/registry.ollama.ai/library/qwen3.5/2b")
_MANIFIESTO = Path(__file__).with_name("recursos") / "qwen3.5-2b-q8_0.manifest.json"
_CREDENCIALES = TypeAdapter(tuple[Credencial, ...])


def _guardar_nuevo(ruta: Path, datos: bytes) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as archivo:
        archivo.write(datos)


def preparar_entorno(repositorio: Path, *, crear: bool) -> dict:
    entorno = repositorio / ".env"
    if not entorno.exists() and not entorno.is_symlink() and crear:
        plantilla = (repositorio / ".env.example").read_text(encoding="utf-8")
        for variable in ("POSTGRES_ADMIN_PASSWORD", "POSTGRES_PASSWORD"):
            plantilla, cambios = re.subn(rf"(?m)^{variable}=$", f"{variable}={token_hex(32)}", plantilla)
            if cambios != 1:
                raise ValueError(".env.example requiere un campo vacío para cada contraseña de PostgreSQL")
        _guardar_nuevo(entorno, plantilla.encode())

    if not entorno.is_file():
        raise FileNotFoundError("Falta .env")
    valores = dotenv_values(entorno)
    claves = valores.get("POSTGRES_ADMIN_PASSWORD"), valores.get("POSTGRES_PASSWORD")
    if not all(claves) or claves[0] == claves[1]:
        raise ValueError("Complete .env con dos contraseñas distintas de PostgreSQL")
    if (valores.get("POSTGRES_ADMIN_USER") or "pia3_admin") == (valores.get("POSTGRES_USER") or "pia3_app"):
        raise ValueError("Se requieren roles de administrador y aplicación distintos en .env")
    if valores.get("PIA3_RAG_CORPUS_ID") != CORPUS_PIA3:
        raise ValueError("PIA3_RAG_CORPUS_ID debe identificar el corpus oficial fijado")
    if valores.get("PIA3_STT_MODELO", "small") != "small":
        raise ValueError("La instalación estándar requiere Whisper small")
    if valores.get("PIA3_LLM_MOUNT_TYPE", "bind") != "bind":
        raise ValueError("Prepare primero el almacén bind para el perfil de volumen de Ollama")
    return valores


def _recurso(repositorio: Path, valores: dict, clave: str, defecto: str) -> Path:
    ruta = Path(valores.get(clave) or defecto)
    destino = (repositorio / ruta).resolve()
    runtime = repositorio / "data_runtime"
    if ruta.is_absolute() or not destino.is_relative_to(runtime):
        raise ValueError(f"{clave} debe ser una ruta relativa dentro de data_runtime del clon")
    return destino


def preparar_qwen(raiz: Path, *, descargar: bool) -> None:
    manifiesto = json.loads(_MANIFIESTO.read_bytes())
    # El registro publicó la forma compacta. Reconstruirla evita depender de saltos de línea del checkout.
    contenido = json.dumps(manifiesto, ensure_ascii=False, separators=(",", ":")).encode()
    if sha256(contenido).hexdigest() != DIGEST:
        raise ValueError("El manifiesto incluido de Qwen no coincide con el digest fijado")

    etiqueta = raiz / _ETIQUETA
    existe = etiqueta.exists() or etiqueta.is_symlink()
    fijado = raiz / "blobs" / f"sha256-{DIGEST}"
    for ruta in (etiqueta, fijado):
        if ruta.exists() or ruta.is_symlink():
            verificar(ruta, DIGEST)
    if not existe and not descargar:
        raise FileNotFoundError("Falta el manifiesto local de Qwen para el runtime")

    for descriptor in (manifiesto["config"], *manifiesto["layers"]):
        digest, tamano = descriptor["digest"], descriptor["size"]
        # El digest del manifiesto se comprobó antes de usar sus rutas y tamaños.
        sha = digest.removeprefix("sha256:")
        archivo = raiz / "blobs" / f"sha256-{sha}"
        if archivo.exists() or archivo.is_symlink() or not descargar:
            if archivo.stat().st_size != tamano:
                raise ValueError(f"Tamaño incorrecto: {archivo}")
            verificar(archivo, sha)
        else:
            descargar_verificado(f"{_REGISTRO}/blobs/{digest}", archivo, sha, tamano=tamano)
    if not existe:
        _guardar_nuevo(etiqueta, contenido)


def preparar_documentos(simulador: Path, destino: Path, *, crear: bool) -> None:
    if destino.exists() or destino.is_symlink() or not crear:
        _verificar_documentos(destino)
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destino.parent) as carpeta:
        temporal = Path(carpeta) / "corpus.zip"
        exportar(simulador, SHA_SIMULADOR, temporal)
        _verificar_documentos(temporal)
        temporal.replace(destino)


def _verificar_documentos(ruta: Path) -> None:
    with ruta.open("rb") as archivo:
        corpus = preparar_corpus(leer_corpus(archivo.read(MAX_ARCHIVO + 1)))
    if corpus.manifiesto.sha_simulador != SHA_SIMULADOR or corpus.identidad != CORPUS_PIA3:
        raise ValueError("El ZIP documental no corresponde al corpus oficial fijado")


def preparar_central(config: Path, bearers: Path, *, crear: bool) -> None:
    credenciales = config / "credenciales.json"
    try:
        if credenciales.exists() or credenciales.is_symlink() or not crear:
            existentes = _CREDENCIALES.validate_json(credenciales.read_bytes())
            if (set(c.autoridad.rol for c in existentes) != set(ROLES_INICIALES)
                    or len({c.huella for c in existentes}) != len(existentes)):
                raise ValueError("Central requiere los tres roles iniciales y huellas distintas")
            return
        if not bearers.exists() and not bearers.is_symlink():
            tokens = {rol: token_hex(32) for rol in ROLES_INICIALES}
            _guardar_nuevo(bearers, json.dumps(tokens, indent=2).encode())
        else:
            tokens = json.loads(bearers.read_bytes())
        if not isinstance(tokens, dict) or set(tokens) != set(ROLES_INICIALES):
            raise ValueError("El archivo privado de Bearers debe contener los tres roles")
        identidades = {rol: (f"local-{rol}", tokens[rol]) for rol in ROLES_INICIALES}
        _guardar_nuevo(credenciales, _CREDENCIALES.dump_json(credenciales_iniciales(identidades)))
    except ValidationError:
        raise ValueError("Formato inválido de credenciales de Central") from None


def preparar(repositorio: Path, simulador: Path, *, crear: bool) -> None:
    repositorio = repositorio.resolve()
    valores = preparar_entorno(repositorio, crear=crear)
    stt = _recurso(repositorio, valores, "PIA3_STT_MODELOS_DIR", "data_runtime/modelos_stt")
    qwen = _recurso(repositorio, valores, "PIA3_LLM_MODELOS", "data_runtime/modelos_llm")
    documentos = _recurso(repositorio, valores, "PIA3_ORDENES_CORPUS", "data_runtime/corpus-oficial.zip")
    config = _recurso(repositorio, valores, "PIA3_ORDENES_CONFIG_DIR", "data_runtime/ordenes-config")
    bearers = repositorio / "data_runtime" / "central-bearers.json"
    if bearers.is_relative_to(config):
        raise ValueError("El directorio montado en Central debe excluir el archivo privado de Bearers")
    try:
        _fuentes(config / "fuentes.json")
    except ValidationError:
        raise ValueError("Formato inválido en fuentes.json") from None

    preparar_documentos(simulador, documentos, crear=crear)
    preparar_stt("small", stt, descargar=crear)
    preparar_qwen(qwen, descargar=crear)
    preparar_central(config, bearers, crear=crear)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulador", type=Path, default=Path("/simulador"))
    parser.add_argument("--solo-verificar", action="store_true")
    args = parser.parse_args()
    try:
        preparar(Path.cwd(), args.simulador, crear=not args.solo_verificar)
    except (OSError, ValueError, CalledProcessError) as error:
        parser.exit(1, f"Preparación incompleta: {error}\n")
    print("Whisper small, Qwen fijado, corpus y credenciales locales verificados")


if __name__ == "__main__":
    main()
