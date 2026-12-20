"""Señales breves entre el webhook y el proyector. Nunca guarda audio, texto ni teléfonos."""
import os
import sqlite3
import time
from contextlib import closing

from agente.db import ruta_db


def _archivo():
    return ruta_db().with_suffix(".mapa.sqlite3")


def avisar(persona, fase):
    if os.environ.get("CANCHA_EN_VIVO") != "1":
        return
    try:
        with closing(sqlite3.connect(_archivo(), timeout=0.04)) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS actividad (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                      "fecha REAL, persona TEXT, fase TEXT)")
            ahora = time.time()
            c.execute("DELETE FROM actividad WHERE fecha < ?", (ahora - 90,))
            c.execute("INSERT INTO actividad(fecha, persona, fase) VALUES (?, ?, ?)", (ahora, persona, fase))
    except (OSError, sqlite3.Error):
        pass  # Una pantalla desconectada o sin permisos nunca debe frenar el canal.


def recientes():
    try:
        if os.environ.get("CANCHA_EN_VIVO") != "1" or not _archivo().is_file():
            return []
        with closing(sqlite3.connect(_archivo(), timeout=0.04)) as c:
            return [dict(id=i, persona=p, fase=f) for i, p, f in c.execute(
                "SELECT id, persona, fase FROM actividad WHERE fecha >= ? ORDER BY id", (time.time() - 90,))]
    except (OSError, sqlite3.Error):
        return []
