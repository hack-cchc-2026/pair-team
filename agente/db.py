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
EXTRAS_ESQUEMA = ("schema_extra.sql",)   # se carga después de schema.sql, si existe
EXTRAS_SEMILLA = ("seed_extra.sql",)     # se carga después de seed.sql, si existe
FORMATO = "%Y-%m-%d %H:%M"
AHORA_DEMO = "2026-12-15 12:35"

# Cambios aditivos de la semilla (plan del equipo, sección 7). Con la semilla nueva
# del equipo no hacen nada; con la anterior dejan la base lista para el agente.
ORIGEN_VIEJO = "CHECK (origen IN ('revision_plan', 'reporte'))"
ORIGEN_NUEVO = "CHECK (origen IN ('revision_plan', 'reporte', 'verificacion'))"
COLUMNAS = {
    "mensajes": [("botones", "TEXT"), ("boton", "TEXT"), ("clave", "TEXT"), ("canal", "TEXT DEFAULT 'bandeja'"),
                 # el mensaje entrante (MSG-…) o el hito del reloj («hito:18:00») que provocó este saliente (ramas)
                 ("causa_id", "TEXT")],
    "verificaciones": [("fuente", "TEXT"), ("recorte_archivo", "TEXT"), ("replica", "TEXT"),
                       ("replica_por", "TEXT"), ("replica_hora", "TEXT")],
    "partidas": [("si_indica", "TEXT")],
    # ESPEC §24: la configuración de la obra (/obra) desactiva personas (nunca las borra) y autoriza WhatsApp en vivo
    "personas": [("activo", "INTEGER NOT NULL DEFAULT 1"), ("whatsapp_autorizado", "INTEGER NOT NULL DEFAULT 0")],
    # ESPEC §24.5: cada cambio en /obra queda en la bitácora con quién, qué sección, qué había antes y qué quedó
    "acciones_agente": [("actor", "TEXT"), ("seccion", "TEXT"), ("antes", "TEXT"), ("despues", "TEXT")],
    "problemas_sembrados": [("fase", "TEXT DEFAULT 'revision_plan'")],
    "restricciones": [("liberada_por", "TEXT"), ("liberada_en", "TEXT"), ("liberada_como", "TEXT"),
                      ("vencida_en", "TEXT")],
}
TABLAS_PROPIAS = """
CREATE TABLE IF NOT EXISTS respuestas_simuladas (
  persona_id TEXT, clave TEXT, orden INTEGER, texto TEXT, boton TEXT, intencion TEXT, demora_min INTEGER);
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
-- ESPEC §21.1: el cierre de las 17:00 leído y todavía sin «Sí, correcto». Mismas columnas que cierre_tarea; no cuenta
-- para el PPC ni para el motor hasta que el capataz confirma o hasta la regla sin respuesta de las 18:00.
CREATE TABLE IF NOT EXISTS cierre_borrador (
  fecha TEXT NOT NULL, tarea_id TEXT NOT NULL, persona_id TEXT NOT NULL, resultado TEXT NOT NULL,
  avance_pct INTEGER NOT NULL, cantidad REAL, causa TEXT, causa_texto TEXT, hora TEXT NOT NULL,
  confirmado INTEGER NOT NULL DEFAULT 0, reporte_id TEXT, PRIMARY KEY (fecha, tarea_id));
CREATE TABLE IF NOT EXISTS propuestas_reserva (
  tarea_id TEXT PRIMARY KEY REFERENCES tareas (id),
  reserva_id TEXT NOT NULL UNIQUE,        -- TR-xx de la bolsa o T-xxx del propio plan (adelantar)
  propuesta TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'propuesta' CHECK (estado IN ('propuesta', 'aceptada', 'rechazada', 'cambiada')),
  segunda TEXT,                           -- la candidata que sale con «Ver otra»
  decidida_por TEXT, decidida TEXT);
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
    if str(ruta) not in _AL_DIA:          # una base creada antes de una columna o tabla aditiva la recibe una vez
        try:
            _aditivos(con)
            _AL_DIA.add(str(ruta))
        except sqlite3.OperationalError:
            pass
    return con


_AL_DIA = set()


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
        # Tablas nuevas de MOTOR-B (reserva, cambios al programa, semana, fuentes): van
        # después del esquema base y antes de la semilla, porque no dependen de ella.
        for extra in EXTRAS_ESQUEMA:
            if (RAIZ / extra).exists():
                con.executescript((RAIZ / extra).read_text(encoding="utf-8"))
        con.executescript(semilla)
        # Datos semilla de las tablas nuevas: después de seed.sql, porque la referencian.
        for extra in EXTRAS_SEMILLA:
            if (RAIZ / extra).exists():
                con.executescript((RAIZ / extra).read_text(encoding="utf-8"))
        _aditivos(con)
        if modo == "demo":
            con.execute("DELETE FROM reporte_tarea WHERE reporte_id='REP-002'")
            con.execute("DELETE FROM reportes WHERE id='REP-002'")
            # ESPEC §23.7: REP-003 a REP-005 llegan con el reloj y se confirman como cualquier texto (agente/guion.py)
            from .guion import separar
            separar(con, AHORA_DEMO)
            con.execute("UPDATE tareas SET estado='pendiente' WHERE id='T-004'")
            con.execute("UPDATE obra SET ahora_simulado=?", (AHORA_DEMO,))
        con.execute("INSERT OR REPLACE INTO ajustes VALUES('modo', ?)", (modo,))
    finally:
        con.close()
    aplicar_telefonos()
    from canal import simulador
    simulador.cargar()


def aplicar_telefonos():
    """Los números reales viven en .env.whatsapp (TELEFONOS_REALES, solo en vivo) y solo se copian a la base local.
    Antes se borran los que hubiera: una base reutilizada no conserva teléfonos que ya no están autorizados."""
    pares = [p.split(":", 1) for p in os.environ.get("TELEFONOS_REALES", "").split(",") if ":" in p]
    with abrir() as con:
        con.execute("UPDATE personas SET chat_id=NULL WHERE chat_id IS NOT NULL")
        for persona, numero in pares:
            con.execute("UPDATE personas SET chat_id=? WHERE id=?", (numero.strip(), persona.strip()))
        if os.environ.get("CANCHA_EN_VIVO") == "1":     # ESPEC §24.4: autorizados en /obra, solo en vivo
            for persona, numero in autorizados_en_obra(con):
                con.execute("UPDATE personas SET chat_id=? WHERE id=?", (numero, persona))
                pares.append((persona, numero))
    return len(pares)


def autorizados_en_obra(con):
    """Personas activas con «Autorizar WhatsApp» en /obra (ESPEC §24.4). [] si la base es anterior a esas columnas."""
    try:
        return [(f[0], f[1].strip()) for f in con.execute(
            "SELECT id, telefono FROM personas WHERE whatsapp_autorizado=1 AND activo=1 AND telefono IS NOT NULL "
            "AND trim(telefono) != ''")]
    except sqlite3.Error:
        return []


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
    if ruta is None:
        # con una base propia (OBRA_DB distinta de la de la demo), el estado va al lado de esa base: así una prueba o
        # una verificación no pisa el demo/estado.json versionado
        propia = os.environ.get("OBRA_DB")
        if propia and Path(propia).resolve() != (RAIZ / "obra_demo.db").resolve():
            ruta = Path(propia).with_suffix(".estado.json")
    ruta = Path(ruta or RAIZ / "demo" / "estado.json")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with abrir() as con:
        datos = estado_para_la_vista(con)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return datos
