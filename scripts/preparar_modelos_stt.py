"""Verifica o prepara los pesos STT locales antes de iniciar el agente."""

import argparse
import os
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

# Ambos modelos comparten los archivos de segmentación y vocabulario.
SHA_SEGMENTACION = "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"
SHA_VOCABULARIO = "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"

MODELOS = {
    "small": ("536b0662742c02347bc0e980a01041f333bce120", {
        "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
        "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
        "tokenizer.json": SHA_SEGMENTACION,
        "vocabulary.txt": SHA_VOCABULARIO,
    }),
    "base": ("ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", {
        "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
        "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
        "tokenizer.json": SHA_SEGMENTACION,
        "vocabulary.txt": SHA_VOCABULARIO,
    }),
}


def verificar(archivo: Path, esperado: str) -> None:
    with archivo.open("rb") as datos:
        if file_digest(datos, "sha256").hexdigest() != esperado:
            raise ValueError(f"SHA-256 incorrecto: {archivo}")


def descargar_verificado(url: str, archivo: Path, sha: str, *, tamano: int | None = None) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    salida = NamedTemporaryFile(dir=archivo.parent, suffix=".part", delete=False)
    temporal = Path(salida.name)
    try:
        # Los llamadores construyen la URL desde orígenes fijos e identidades verificadas.
        with salida, urlopen(url, timeout=60) as origen:  # nosec B310
            if tamano is None:
                copyfileobj(origen, salida, length=1024 * 1024)
            else:
                restante = tamano
                while restante and (bloque := origen.read(min(restante, 1024 * 1024))):
                    salida.write(bloque)
                    restante -= len(bloque)
                if restante or origen.read(1):
                    raise ValueError(f"Tamaño incorrecto: {archivo}")
        verificar(temporal, sha)
        temporal.replace(archivo)
    finally:
        temporal.unlink(missing_ok=True)


def preparar(modelo: str, destino: Path, *, descargar: bool = False) -> Path:
    revision, archivos = MODELOS[modelo]
    carpeta = destino / f"{modelo}-{revision[:7]}"
    faltantes = []
    for nombre, sha in archivos.items():
        archivo = carpeta / nombre
        if archivo.exists() or archivo.is_symlink() or not descargar:
            verificar(archivo, sha)
        else:
            faltantes.append((archivo, sha))

    for archivo, sha in faltantes:
        url = f"https://huggingface.co/Systran/faster-whisper-{modelo}/resolve/{revision}/{archivo.name}"
        descargar_verificado(url, archivo, sha)
    return carpeta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modelo", choices=MODELOS, default="small")
    parser.add_argument("--destino", type=Path,
                        default=Path(os.getenv("PIA3_STT_MODELOS_DIR") or "data_runtime/modelos_stt"))
    parser.add_argument("--descargar", action="store_true", help="Descarga previamente los archivos que falten")
    args = parser.parse_args()
    try:
        carpeta = preparar(args.modelo, args.destino, descargar=args.descargar)
    except (OSError, ValueError) as error:
        parser.exit(1, f"No se pudo preparar STT: {error}\n")
    print(f"SHA-256 verificado para los cuatro archivos de {carpeta}")


if __name__ == "__main__":
    main()
