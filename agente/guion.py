"""Reportes del guion de la demo (ESPEC §20, §21.1 y §23.7; VERIFICACION_R7 last_planner #3 y datos_simulados #2).

La semilla trae tres reportes del martes que en la demo llegan con el reloj: REP-003 (13:05, capataz de cielos, «No
partimos el cielo falso del 302: faltó yeso cartón.»), REP-004 (16:30, pintura) y REP-005 (16:45, sanitario). Ya no
entran registrados: en modo demo `separar` los saca de la base al reiniciar y `inyectar` los hace llegar, a su hora,
por el mismo camino que cualquier texto de un capataz:

    mensaje entrante visible en su chat → lectura (voz.extraer.leer) → «Entendí: … ¿Correcto?» → la persona simulada
    contesta «Sí, correcto» (como la batería y el simulador) → recién ahí se registra, entra al PPC y se avisa a bodega.

Un teléfono real nunca recibe un reporte inventado: si esa persona tiene teléfono, o si ya contó esas tareas por otro
camino (un audio real, la batería), el reporte del guion no se inyecta.
"""
import json
from datetime import datetime

from .db import FORMATO, abrir, ahora, guardar_ajuste, siguiente_id

PREFIJO = "guion_reporte:"


def separar(con, desde):
    """db.reiniciar (modo demo): los reportes de la semilla posteriores a `desde` salen de la base y quedan como guion
    en ajustes (texto, persona, hora y lo que la semilla dice que se declaró, como respaldo de la lectura).
    `con` es la conexión cruda de reiniciar (sin row_factory)."""
    filas = con.execute("SELECT id, fecha_hora, persona_id, transcripcion FROM reportes WHERE fecha_hora>? "
                        "ORDER BY fecha_hora, id", (desde,)).fetchall()
    for rid, fecha_hora, persona, texto in filas:
        items = [{"tarea_id": t, "avance_pct": int(p or 0), "causa": causa} for t, p, causa in con.execute(
            "SELECT tarea_id, avance_declarado_pct, causa FROM reporte_tarea WHERE reporte_id=? ORDER BY tarea_id", (rid,))]
        con.execute("INSERT OR REPLACE INTO ajustes VALUES(?, ?)", (PREFIJO + rid, json.dumps(
            {"fecha_hora": fecha_hora, "persona_id": persona, "texto": texto, "items": items}, ensure_ascii=False)))
        con.execute("DELETE FROM reporte_tarea WHERE reporte_id=?", (rid,))
        con.execute("DELETE FROM reportes WHERE id=?", (rid,))
    return [f[0] for f in filas]


def _pendientes(c):
    salida = []
    for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE ?", (PREFIJO + "%",)).fetchall():
        try:
            g = json.loads(valor)
        except ValueError:
            continue
        if not g.get("hecho"):
            salida.append((g["fecha_hora"], clave[len(PREFIJO):], g))
    return sorted(salida)


def proxima(con=None):
    """La hora del próximo reporte del guion que todavía no llega (datetime) o None. demo.saltar se detiene ahí."""
    with abrir(con) as c:
        ahora_ = ahora(c)
        horas = [h for h, _, _ in _pendientes(c) if h > ahora_]
    return datetime.strptime(horas[0], FORMATO) if horas else None


def _ya_lo_conto(c, persona, tareas, dia):
    """¿La persona ya contó alguna de esas tareas hoy (registrado o esperando su «Sí, correcto»)?"""
    marcas = ",".join("?" * len(tareas))
    if c.execute(f"""SELECT 1 FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                      WHERE r.persona_id=? AND substr(r.fecha_hora,1,10)=? AND rt.tarea_id IN ({marcas})""",
                 (persona, dia, *tareas)).fetchone():
        return True
    for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'borrador:%' AND valor!=''"):
        r = c.execute("SELECT persona_id, fecha_hora FROM reportes WHERE id=?", (clave.split(":", 1)[1],)).fetchone()
        try:
            leidas = {i.get("tarea_id") for i in json.loads(valor) or []}
        except (ValueError, AttributeError):
            continue
        if r and r["persona_id"] == persona and r["fecha_hora"][:10] == dia and leidas & set(tareas):
            return True
    return False


def _leer(c, persona, texto, respaldo):
    """La misma lectura que cualquier texto (voz.extraer.leer). Si no da exactamente las tareas del guion (lectura
    ambigua), se usa lo que dice la semilla: el guion es fijo y la lectura de vuelta igual se confirma."""
    try:
        from voz import extraer
        leido = extraer.leer(c, persona, texto)
        fijas = leido.get("fijas") or []
        if fijas and not leido.get("pendientes") and not leido.get("parciales") and \
                {i["tarea_id"] for i in fijas} == {i["tarea_id"] for i in respaldo}:
            return [{"tarea_id": i["tarea_id"], "avance_pct": int(i["avance_pct"]), "causa": i.get("causa"),
                     **({"cantidad": i["cantidad"]} if i.get("cantidad") else {})} for i in fijas]
    except Exception:
        pass
    return respaldo


def _uno(c, rid, g):
    persona, texto, dia = g["persona_id"], g["texto"], g["fecha_hora"][:10]
    p = c.execute("SELECT chat_id FROM personas WHERE id=?", (persona,)).fetchone()
    if not p or p["chat_id"]:
        return None                       # un teléfono real cuenta lo suyo: no se le inventa un mensaje
    tareas = [i["tarea_id"] for i in g["items"]]
    if tareas and _ya_lo_conto(c, persona, tareas, dia):
        return None                       # ya llegó por otro camino (audio real, batería)
    if c.execute("SELECT 1 FROM reportes WHERE id=?", (rid,)).fetchone():
        rid = siguiente_id(c, "reportes", "REP-", 3, hueco=True)
    hora = min(g["fecha_hora"], ahora(c))
    c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,NULL)",
              (rid, hora, persona, texto))
    # el mensaje del capataz queda en su chat, como cualquier WhatsApp que entra
    from .herramientas import ligar_desde, ultimo_rowid
    entra = siguiente_id(c, "mensajes", "MSG-")
    c.execute("""INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, tarea_id, restriccion_id, texto, botones,
                                      boton, clave, canal) VALUES(?,?,'entrante',?,NULL,NULL,?,NULL,NULL,NULL,'entrante')""",
              (entra, hora, persona, texto))
    desde = ultimo_rowid(c)
    from voz import extraer
    extraer._pedir_confirmacion(c, persona, rid, _leer(c, persona, texto, g["items"]))
    ligar_desde(c, desde, entra)          # el «¿Correcto?» es rama de su mensaje (mensajes.causa_id)
    m = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND clave LIKE ? "
                  "ORDER BY rowid DESC LIMIT 1", (persona, f"confirmar:{rid}%")).fetchone()
    if m:                                 # la persona simulada confirma su propia lectura, igual que en la vida real
        from canal.entrantes import registrar_entrante
        desde = ultimo_rowid(c)
        r = registrar_entrante(persona, None, "Sí, correcto", m["id"], None, con=c)
        if isinstance(r, dict) and r.get("mensaje_id"):
            ligar_desde(c, desde, r["mensaje_id"])   # lo que sale al registrar (aviso a bodega, acuse) cuelga del «Sí»
    return rid


def inyectar(c):
    """Cada paso del reloj (seguimiento.al_pasar_el_tiempo): los reportes del guion cuya hora ya pasó entran por el
    camino D1. Una sola vez cada uno. Devuelve los ids registrados."""
    hechos = []
    ahora_ = ahora(c)
    for hora, rid, g in _pendientes(c):
        if hora > ahora_:
            break
        guardar_ajuste(c, PREFIJO + rid, json.dumps({**g, "hecho": ahora_}, ensure_ascii=False))
        c.execute("SAVEPOINT guion")
        try:
            r = _uno(c, rid, g)
            c.execute("RELEASE SAVEPOINT guion")
        except Exception:
            c.execute("ROLLBACK TO SAVEPOINT guion")
            c.execute("RELEASE SAVEPOINT guion")
            import logging
            logging.getLogger("cancha.guion").exception("No se pudo inyectar el reporte del guion %s", rid)
            r = None
        if r:
            hechos.append(r)
    return hechos
