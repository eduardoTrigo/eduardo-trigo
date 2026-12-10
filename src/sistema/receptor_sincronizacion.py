"""Receptor privado de eventos replicados. Persiste antes de acusar recibo."""

import logging
import re
import sqlite3
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from pydantic import ValidationError

from sistema.sincronizacion import CABECERA_RECIBO, MAX_MENSAJE, PLAZO_IO, RUTA_EVENTOS, EventoExterno

logger = logging.getLogger(__name__)
PUERTO = 8097


class ReceptorEventos(HTTPServer):
    def __init__(self, direccion: tuple[str, int], ruta: Path):
        self.ruta = ruta
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(ruta)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS eventos_recibidos (
                    id TEXT NOT NULL PRIMARY KEY,
                    cuerpo BLOB NOT NULL
                )
            """)
        super().__init__(direccion, SolicitudEvento)

    def guardar(self, evento: EventoExterno, cuerpo: bytes) -> bool:
        with closing(sqlite3.connect(self.ruta, timeout=1.0)) as db, db:
            db.execute("PRAGMA synchronous = FULL")
            db.execute("INSERT OR IGNORE INTO eventos_recibidos (id, cuerpo) VALUES (?, ?)", (evento.id, cuerpo))
            guardado, = db.execute("SELECT cuerpo FROM eventos_recibidos WHERE id = ?", (evento.id,)).fetchone()
        return guardado == cuerpo


class SolicitudEvento(BaseHTTPRequestHandler):
    server: ReceptorEventos

    def setup(self) -> None:
        self.request.settimeout(PLAZO_IO)
        super().setup()

    def do_POST(self) -> None:
        if self.path != RUTA_EVENTOS:
            self._responder(404)
            return
        largos = self.headers.get_all("Content-Length", [])
        if (len(largos) != 1 or not re.fullmatch(r"[1-9][0-9]{0,3}", largos[0])
                or int(largos[0]) > MAX_MENSAJE or "Transfer-Encoding" in self.headers):
            self._responder(400)
            return
        if self.headers.get_all("Content-Type") != ["application/json"]:
            self._responder(415)
            return

        largo = int(largos[0])
        cuerpo = self.rfile.read(largo)
        try:
            evento = EventoExterno.model_validate_json(cuerpo)
        except ValidationError:
            self._responder(400)
            return
        if len(cuerpo) != largo or evento.cuerpo() != cuerpo:
            self._responder(400)
            return
        try:
            igual = self.server.guardar(evento, cuerpo)
        except sqlite3.Error as error:
            logger.warning("No se pudo guardar el evento externo (%s)", type(error).__name__)
            self._responder(503)
            return
        if not igual:
            self._responder(409)
            return
        self._responder(204, sha256(cuerpo).hexdigest())

    def _responder(self, estado: int, recibo: str | None = None) -> None:
        self.send_response(estado)
        if recibo is not None:
            self.send_header(CABECERA_RECIBO, recibo)
        self.send_header("Connection", "close")
        self.end_headers()

    def log_message(self, formato: str, *args) -> None:
        pass


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    ruta = Path("/datos/eventos.sqlite3")
    # Compose conecta el receptor solo a control y no publica el puerto al host.
    with ReceptorEventos(("0.0.0.0", PUERTO), ruta) as servidor:  # nosec B104
        logger.info("Receptor de eventos listo en el puerto %d", PUERTO)
        servidor.serve_forever()


if __name__ == "__main__":
    main()
