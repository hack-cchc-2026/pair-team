"""Base de la obra simulada: una sola base, reloj simulado y reinicio.

La base se crea siempre desde schema.sql y seed.sql. Nada del futuro: toda
consulta del agente filtra por ahora(), la hora simulada, nunca la del computador.
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FORMATO = "%Y-%m-%d %H:%M"
AHORA_DEMO = "2026-12-15 12:35"

# Cambios aditivos de la semilla (plan del equipo, sección 7). Con la semilla nueva
# de Francisco no hacen nada; con la anterior dejan la base lista para el agente.
ORIGEN_VIEJO = "CHECK (origen IN ('revision_plan', 'reporte'))"
ORIGEN_NUEVO = "CHECK (origen IN ('revision_plan', 'reporte', 'verificacion'))"
COLUMNAS = {
    "mensajes": [("botones", "TEXT"), ("boton", "TEXT"), ("clave", "TEXT"), ("canal", "TEXT DEFAULT 'bandeja'")],
    "verificaciones": [("fuente", "TEXT"), ("recorte_archivo", "TEXT"), ("replica", "TEXT"),
                       ("replica_por", "TEXT"), ("replica_hora", "TEXT")],
    "partidas": [("si_indica", "TEXT")],
    "problemas_sembrados": [("fase", "TEXT DEFAULT 'revision_plan'")],
}
TABLAS_PROPIAS = """
CREATE TABLE IF NOT EXISTS respuestas_simuladas (
  persona_id TEXT, clave TEXT, orden INTEGER, texto TEXT, boton TEXT, intencion TEXT, demora_min INTEGER);
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS propuestas_reserva (
  tarea_id TEXT PRIMARY KEY REFERENCES tareas (id), reserva_id TEXT NOT NULL UNIQUE REFERENCES tareas_reserva (id), propuesta TEXT NOT NULL);
"""


def ruta_db():
    return Path(os.environ.get("OBRA_DB") or RAIZ / "obra_demo.db")


def conectar():
    ruta = ruta_db()
    if not ruta.exists():
        raise FileNotFoundError("Falta la base. Crea la obra con: python -m agente.demo reiniciar demo")
    con = sqlite3.connect(ruta, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def abrir(con=None):
    """Una transacción. Si ya llega una conexión, la usa sin cerrarla."""
    if con is not None:
        yield con
        return
    con = conectar()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _aditivos(con):
    for tabla, columnas in COLUMNAS.items():
        existentes = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in columnas:
            if nombre not in existentes:
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")
    con.executescript(TABLAS_PROPIAS)


def reiniciar(modo="demo"):
    """demo: martes 12:35, sin REP-002 y con T-004 pendiente. semilla: la base tal cual, a las 18:00."""
    if modo not in ("demo", "semilla"):
        raise ValueError("El modo es demo o semilla.")
    ruta = ruta_db()
    for sufijo in ("", "-wal", "-shm", "-journal"):
        Path(str(ruta) + sufijo).unlink(missing_ok=True)
    esquema = (RAIZ / "schema.sql").read_text(encoding="utf-8").replace(ORIGEN_VIEJO, ORIGEN_NUEVO)
    semilla = (RAIZ / "seed.sql").read_text(encoding="utf-8")
    con = sqlite3.connect(ruta, isolation_level=None)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(esquema)
        con.executescript(semilla)
        _aditivos(con)
        if modo == "demo":
            con.execute("DELETE FROM reporte_tarea WHERE reporte_id='REP-002'")
            con.execute("DELETE FROM reportes WHERE id='REP-002'")
            con.execute("UPDATE tareas SET estado='pendiente' WHERE id='T-004'")
            con.execute("UPDATE obra SET ahora_simulado=?", (AHORA_DEMO,))
        con.execute("INSERT OR REPLACE INTO ajustes VALUES('modo', ?)", (modo,))
    finally:
        con.close()
    aplicar_telefonos()
    from canal import simulador
    simulador.cargar()


def aplicar_telefonos():
    """Los números reales viven en .env (TELEFONOS_REALES) y solo se copian a la base local."""
    pares = [p.split(":", 1) for p in os.environ.get("TELEFONOS_REALES", "").split(",") if ":" in p]
    if not pares:
        return 0
    with abrir() as con:
        for persona, numero in pares:
            con.execute("UPDATE personas SET chat_id=? WHERE id=?", (numero.strip(), persona.strip()))
    return len(pares)


def ahora(con=None):
    with abrir(con) as c:
        return c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]


def ahora_dt(con=None):
    return datetime.strptime(ahora(con), FORMATO)


def fecha_hoy(con=None):
    return ahora(con)[:10]


def sumar_dias(fecha, dias):
    return (datetime.strptime(fecha, "%Y-%m-%d") + timedelta(days=dias)).strftime("%Y-%m-%d")


def avanzar_reloj(hasta, con=None):
    """Mueve el reloj simulado a HH:MM de hoy o a una fecha y hora completas. No retrocede."""
    with abrir(con) as c:
        actual = datetime.strptime(c.execute("SELECT ahora_simulado FROM obra").fetchone()[0], FORMATO)
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", hasta.strip())
        destino = (datetime.combine(actual.date(), time(int(m[1]), int(m[2]))) if m
                   else datetime.strptime(hasta.strip(), FORMATO))
        if destino < actual:
            raise ValueError("El reloj no retrocede. Para volver al inicio usa reiniciar.")
        nuevo = destino.strftime(FORMATO)
        c.execute("UPDATE obra SET ahora_simulado=?", (nuevo,))
        return nuevo


def siguiente_id(con, tabla, prefijo, ancho=4, hueco=False):
    """RES-0001, MSG-0001… hueco=True reutiliza el primer número libre (REP-002)."""
    usados = sorted(int(m[1]) for (i,) in con.execute(f"SELECT id FROM {tabla}")
                    if (m := re.fullmatch(rf"{re.escape(prefijo)}(\d+)", i)))
    if hueco:
        n = 1
        for u in usados:
            if u == n:
                n += 1
            elif u > n:
                break
    else:
        n = (usados[-1] if usados else 0) + 1
    return f"{prefijo}{n:0{ancho}d}"


def ajuste(con, clave, defecto=None):
    fila = con.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return fila[0] if fila else defecto


def guardar_ajuste(con, clave, valor):
    con.execute("INSERT OR REPLACE INTO ajustes VALUES(?, ?)", (clave, str(valor)))


def exportar_estado(ruta=None):
    """demo/estado.json: lo que lee la vista. Se reescribe en cada paso."""
    from .lista import estado_para_la_vista
    ruta = Path(ruta or RAIZ / "demo" / "estado.json")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with abrir() as con:
        datos = estado_para_la_vista(con)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return datos
