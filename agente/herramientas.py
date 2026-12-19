"""Herramientas del agente: lo que el motor y el canal pueden hacer con la base.

Tabla por tabla, quién escribe qué (plan del equipo, 8.2): restricciones y eventos_tarea los escribe
el motor; mensajes salen con notificar y entran con registrar_entrante; reportes con registrar_reporte;
verificaciones con verificar_con_imagen y registrar_replica. itemizado no lo toca nadie en la demo.
"""
import json
import re

import config
from . import textos
from .db import abrir, ahora, fecha_hoy, siguiente_id
from .estados import cambiar_estado

ABIERTAS = ("abierta", "en_seguimiento", "escalada")


def _persona(con, persona_id):
    fila = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not fila:
        raise ValueError(f"No existe la persona {persona_id}.")
    return dict(fila)


def nombre_corto(con, persona_id):
    return _persona(con, persona_id)["nombre"].split()[0]


# ---------------------------------------------------------------- mensajes
def pregunta_abierta(con, persona_id):
    """Una pregunta con botones que la persona todavía no contestó."""
    return con.execute(
        """SELECT m.id FROM mensajes m WHERE m.persona_id=? AND m.direccion='saliente' AND m.botones IS NOT NULL
              AND m.canal!='cola' AND COALESCE(m.clave,'') NOT LIKE 'corregir:%'
              AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
            ORDER BY m.id LIMIT 1""", (persona_id,)).fetchone()


def notificar(persona_id, texto, tarea_id=None, restriccion_id=None, botones=None, clave=None, con=None):
    """Escribe un mensaje saliente. Con la misma clave para la misma persona no se repite.

    Una persona recibe una sola pregunta con botones a la vez: las demás esperan en la cola
    hasta que conteste (WhatsApp no garantiza el orden de entrega y la gente no lee tres a la vez).
    """
    with abrir(con) as c:
        _persona(c, persona_id)
        if clave:
            previo = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND clave=? AND direccion='saliente'",
                               (persona_id, clave)).fetchone()
            if previo:
                return previo[0]
        mid = siguiente_id(c, "mensajes", "MSG-")
        espera = bool(botones) and bool(pregunta_abierta(c, persona_id) or
                                        c.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND canal='cola'",
                                                  (persona_id,)).fetchone())
        c.execute("""INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, tarea_id, restriccion_id,
                                          texto, botones, boton, clave, canal)
                     VALUES(?,?,?,?,?,?,?,?,NULL,?,?)""",
                  (mid, ahora(c), "saliente", persona_id, tarea_id, restriccion_id, texto,
                   json.dumps(botones, ensure_ascii=False) if botones else None, clave,
                   "cola" if espera else "pendiente"))
    if con is None:
        from canal import despachar
        despachar()
    return mid


def liberar_cola(persona_id, con=None):
    """Cuando la persona contesta, sale la siguiente pregunta que estaba esperando."""
    with abrir(con) as c:
        sig = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND canal='cola' ORDER BY id LIMIT 1",
                        (persona_id,)).fetchone()
        if sig:
            c.execute("UPDATE mensajes SET canal='pendiente', fecha_hora=? WHERE id=?", (ahora(c), sig[0]))
    if con is None and sig:
        from canal import despachar
        despachar()
    return sig[0] if sig else None


# ---------------------------------------------------------------- consultas
def consultar_tarea(tarea_id, con=None):
    with abrir(con) as c:
        t = c.execute(
            """SELECT t.*, r.nombre AS recinto, p.nombre AS partida, p.eett, p.verificable_imagen,
                      cu.nombre AS cuadrilla, cu.capataz_id
                 FROM tareas t JOIN recintos r ON r.id=t.recinto_id JOIN partidas p ON p.id=t.partida_id
                 JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?""", (tarea_id,)).fetchone()
        if not t:
            raise ValueError(f"No existe la tarea {tarea_id}.")
        out = dict(t)
        out["restricciones"] = [dict(r) for r in c.execute(
            "SELECT * FROM restricciones WHERE tarea_id=? ORDER BY id", (tarea_id,))]
        out["depende_de"] = [r[0] for r in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tarea_id,))]
        out["reserva"] = (c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone() or [None])[0]
        return out


def sugerir_tarea_reserva(tarea_id, con=None):
    """La reserva que ya se propuso para la tarea, o None si no hay ninguna que pase la receta."""
    with abrir(con) as c:
        fila = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone()
        return fila[0] if fila else None


def describir_reserva(con, reserva_id):
    r = con.execute("SELECT tr.*, re.* FROM tareas_reserva tr JOIN recintos re ON re.id=tr.recinto_id WHERE tr.id=?",
                    (reserva_id,)).fetchone()
    una, _ = textos.PARTIDA[r["partida_id"]]
    return f"{una} del {textos.lugar(r)} ({reserva_id})"


# ---------------------------------------------------------------- restricciones
def crear_restriccion(con, tarea_id, tipo, detalle, origen, responsable_id, estado="abierta"):
    rid = siguiente_id(con, "restricciones", "RES-")
    con.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, origen, responsable_id, estado, creada, actualizada)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (rid, tarea_id, tipo, detalle, origen, responsable_id, estado, ahora(con), ahora(con)))
    return rid


def actualizar_restriccion(con, restriccion_id, estado):
    con.execute("UPDATE restricciones SET estado=?, actualizada=? WHERE id=?", (estado, ahora(con), restriccion_id))


def abiertas_de(con, tarea_id):
    return [dict(r) for r in con.execute(
        "SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id", (tarea_id,))]


def preguntar_a(persona_id, restriccion_id, clave, con=None):
    """Repite la pregunta de una restricción abierta (reintento). Un solo mensaje por persona, día y tipo."""
    from .seguimiento import texto_de_aviso
    with abrir(con) as c:
        r = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone())
        texto = texto_de_aviso(c, r, reintento=True)
        mid = notificar(persona_id, texto, tarea_id=r["tarea_id"], restriccion_id=restriccion_id, clave=clave, con=c)
    _entregar(con)
    return mid


def escalar(restriccion_id, a, con=None):
    """Marca la restricción como escalada y avisa a la persona indicada (por lo general, la jefa de terreno)."""
    from .seguimiento import texto_de_escalamiento
    with abrir(con) as c:
        r = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone())
        if r["estado"] == "liberada":
            return None
        actualizar_restriccion(c, restriccion_id, "escalada")
        texto = texto_de_escalamiento(c, r)
        mid = notificar(a, texto, tarea_id=r["tarea_id"], restriccion_id=restriccion_id,
                        clave=f"escalada:{restriccion_id}:{a}", con=c)
    _entregar(con)
    return mid


def resolver_restriccion(restriccion_id, respuesta, actor=None, con=None):
    """Aplica la respuesta de una persona. Con ambigua o fuera de tema el agente repregunta: nunca libera."""
    from .seguimiento import aplicar_respuesta
    with abrir(con) as c:
        salida = aplicar_respuesta(c, restriccion_id, respuesta, actor)
    _entregar(con)
    return salida


# ---------------------------------------------------------------- reportes
def registrar_reporte(reporte, con=None):
    """Guarda un reporte extraído de una nota de voz. El audio no toca el control de avance (itemizado)."""
    from .motor import sincronizar_reportes
    with abrir(con) as c:
        _persona(c, reporte["persona_id"])
        items = reporte.get("items") or []
        if not items:
            raise ValueError("El reporte no trae tareas.")
        rid = reporte.get("id") or siguiente_id(c, "reportes", "REP-", 3, hueco=True)
        c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,?)",
                  (rid, reporte.get("fecha_hora") or ahora(c), reporte["persona_id"], reporte["transcripcion"],
                   reporte.get("audio_archivo")))
        for item in items:
            c.execute("""INSERT OR REPLACE INTO reporte_tarea(reporte_id, tarea_id, avance_declarado_pct, causa)
                         VALUES(?,?,?,?)""", (rid, item["tarea_id"], int(item["avance_pct"]), item.get("causa")))
        sincronizar_reportes(c)
    _entregar(con)
    return rid


# ---------------------------------------------------------------- réplica del capataz
def registrar_replica(verificacion_id, persona_id, boton, con=None):
    """El capataz responde a una diferencia con la imagen. Su respuesta se guarda y decide el paso siguiente."""
    from .seguimiento import aplicar_replica
    with abrir(con) as c:
        salida = aplicar_replica(c, verificacion_id, persona_id, boton)
    _entregar(con)
    return salida


def _entregar(con):
    """Con una transacción propia, los mensajes salen al confirmarla; si no, quien llama los despacha."""
    if con is None:
        from canal import despachar
        despachar()


def tiene_telefono(con, persona_id):
    return bool(_persona(con, persona_id)["chat_id"])
