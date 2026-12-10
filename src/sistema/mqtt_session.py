"""Identidad MQTT asociada a la persistencia local, no al nombre del alumno."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4


def sesion_durable(ruta: Path) -> str | None:
    """Una base nueva recibe una identidad nueva; una base antigua conserva la sesión heredada."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    existente = ruta.exists()
    with closing(sqlite3.connect(ruta, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS mqtt_sesion (id INTEGER PRIMARY KEY CHECK(id=1), valor TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO mqtt_sesion VALUES (1, ?)",
                   ("heredada" if existente else uuid4().hex,))
        valor = db.execute("SELECT valor FROM mqtt_sesion WHERE id=1").fetchone()[0]
    return None if valor == "heredada" else valor
