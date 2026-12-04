"""Validación y codificación de una sola foto, sin metadatos de captura."""

from hashlib import sha256
from struct import unpack_from
import zlib

import av

from sistema.part_context import MAX_BYTES_FOTO_B1, _FIN_FOTO, _FIRMAS_FOTO


MAX_LADO = 2048
MAX_PIXELES = 4_000_000
_CANALES_PNG = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PASADAS_PNG = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def _verificar_pixeles_png(cabecera, comprimido):
    ancho, alto, bits, color, compresion, filtro, entrelazado = cabecera
    canales = _CANALES_PNG.get(color)
    if (not canales or bits not in {1, 2, 4, 8, 16} or compresion or filtro or entrelazado not in {0, 1}
            or not (0 < ancho <= MAX_LADO and 0 < alto <= MAX_LADO and ancho * alto <= MAX_PIXELES)):
        raise ValueError("Cabecera PNG inválida")
    pasadas = _PASADAS_PNG if entrelazado else ((0, 0, 1, 1),)
    filas = []
    for x, y, dx, dy in pasadas:
        columnas, cantidad = (ancho - x + dx - 1) // dx, (alto - y + dy - 1) // dy
        if columnas > 0 and cantidad > 0:
            filas.append(((columnas * canales * bits + 7) // 8 + 1, cantidad))
    esperados = sum(longitud * cantidad for longitud, cantidad in filas)
    flujo = zlib.decompressobj()
    try:
        datos = flujo.decompress(comprimido, esperados + 1)
    except zlib.error:
        raise ValueError("Píxeles PNG inválidos") from None
    if len(datos) != esperados or not flujo.eof or flujo.unused_data:
        raise ValueError("Píxeles PNG incompletos")
    inicio = 0
    for longitud, cantidad in filas:
        fin = inicio + longitud * cantidad
        if any(tipo > 4 for tipo in datos[inicio:fin:longitud]):
            raise ValueError("Filtro PNG inválido")
        inicio = fin


def _dimensiones_png(imagen):
    offset = 8
    comprimido = bytearray()
    while offset + 12 <= len(imagen):
        n, tipo = unpack_from(">I4s", imagen, offset)
        fin = offset + 8 + n
        if fin + 4 > len(imagen) or zlib.crc32(imagen[offset + 4:fin]) != unpack_from(">I", imagen, fin)[0]:
            break
        if offset == 8:
            if tipo != b"IHDR" or n != 13:
                break
            cabecera = unpack_from(">IIBBBBB", imagen, offset + 8)
        elif tipo == b"IDAT":
            comprimido.extend(imagen[offset + 8:fin])
        elif tipo == b"IEND":
            if n == 0 and fin + 4 == len(imagen):
                _verificar_pixeles_png(cabecera, comprimido)
                return cabecera[:2]
            break
        elif tipo in {b"IHDR", b"acTL", b"fcTL", b"fdAT"}:
            break
        offset = fin + 4
    raise ValueError("PNG inválido")


def _dimensiones_jpeg(imagen):
    offset = 2
    dimensiones = None
    en_escaneo = escaneo = False
    while offset < len(imagen):
        comienzo = imagen.find(b"\xff", offset) if en_escaneo else offset
        if not 0 <= comienzo < len(imagen) - 1 or imagen[comienzo] != 255:
            break
        codigo = comienzo + 1
        while codigo < len(imagen) and imagen[codigo] == 255:
            codigo += 1
        if codigo == len(imagen):
            break
        marca, offset = imagen[codigo], codigo + 1
        if en_escaneo and (marca == 0 or 0xD0 <= marca <= 0xD7):
            continue
        if marca == 0xD9 and offset == len(imagen) and escaneo and dimensiones:
            return dimensiones
        if marca in {0, 0xD8, 0xD9} or 0xD0 <= marca <= 0xD7 or offset + 2 > len(imagen):
            break
        n = unpack_from(">H", imagen, offset)[0]
        if n < 2 or offset + n > len(imagen):
            break
        en_escaneo = marca == 0xDA
        escaneo |= en_escaneo
        if marca in {0xC0, 0xC1, 0xC2} and n >= 8:
            if dimensiones is not None:
                break
            alto, ancho = unpack_from(">HH", imagen, offset + 3)
            dimensiones = ancho, alto
        offset += n
    raise ValueError("JPEG incompleto o múltiple")


def preparar_imagen(trabajo, imagen: bytes) -> bytes:
    """Comprueba el original y emite PNG RGB sin EXIF ni otros datos accesorios."""
    mime = trabajo.mime
    if (not 0 < len(imagen) <= MAX_BYTES_FOTO_B1 or sha256(imagen).hexdigest() != trabajo.sha256
            or not imagen.startswith(_FIRMAS_FOTO[mime]) or not imagen.endswith(_FIN_FOTO[mime])):
        raise ValueError("Integridad o formato de foto inválidos")
    png = mime == "image/png"
    ancho, alto = (_dimensiones_png if png else _dimensiones_jpeg)(imagen)
    if not (0 < ancho <= MAX_LADO and 0 < alto <= MAX_LADO and ancho * alto <= MAX_PIXELES):
        raise ValueError("Dimensiones fuera de presupuesto")
    try:
        decodificador = av.CodecContext.create("png" if png else "mjpeg", "r")
        decodificador.thread_count = 1
        decodificador.options = {"err_detect": "explode", "max_pixels": str(MAX_PIXELES)}
        fotogramas = decodificador.decode(av.Packet(imagen))
        if (len(fotogramas) != 1 or fotogramas[0].is_corrupt
                or (fotogramas[0].width, fotogramas[0].height) != (ancho, alto)):
            raise ValueError("Imagen incompleta o múltiple")
        codificador = av.CodecContext.create("png", "w")
        codificador.width, codificador.height = ancho, alto
        codificador.pix_fmt = "rgb24"
        codificador.thread_count = 1
        limpia = b"".join(bytes(paquete) for paquete in codificador.encode(fotogramas[0].reformat(format="rgb24")))
    except av.FFmpegError:
        raise ValueError("Imagen corrupta") from None
    if not 0 < len(limpia) <= MAX_BYTES_FOTO_B1:
        raise ValueError("Imagen saneada fuera de presupuesto")
    return limpia
