"""Máquina de estados de la tarea. Cada cambio deja una fila en eventos_tarea.

Estados de la revisión (ESPEC_FINAL §3):
    liberada     los seis chequeos pasan
    en_riesgo    algún chequeo espera respuesta y su plazo no venció, o depende de una tarea con problema (arrastre)
    bloqueada    un chequeo falló de forma definitiva o venció su plazo sin solución
    verificando  falta confirmar la tarea previa («por confirmar» en la vista)
"""
import json

from .db import abrir, ahora, siguiente_id

ESTADOS = ("pendiente", "verificando", "liberada", "en_riesgo", "bloqueada", "en_ejecucion", "cumplida", "desviada")
VISTA = {"liberada": "liberada", "en_riesgo": "en_riesgo", "bloqueada": "bloqueada", "verificando": "por_confirmar"}


def cambiar_estado(con, tarea_id, nuevo, motivo, actor="agente", por_dato=False):
    """Devuelve True si el estado cambió. Quien levanta un bloqueo tiene que ser una persona, salvo que el dato que lo
    causaba ya cuadre (ESPEC §17.2: liberada «por dato», con su aviso al capataz)."""
    if nuevo not in ESTADOS:
        raise ValueError(f"Estado desconocido: {nuevo}")
    fila = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if not fila:
        raise ValueError(f"No existe la tarea {tarea_id}.")
    anterior = fila[0]
    if anterior == nuevo:
        return False
    if anterior == "bloqueada" and nuevo in ("liberada", "pendiente", "verificando", "en_riesgo") \
            and not actor.startswith("PER-") and not por_dato:
        raise ValueError("Levantar un bloqueo lo decide una persona, no el agente.")
    con.execute("UPDATE tareas SET estado=? WHERE id=?", (nuevo, tarea_id))
    con.execute("""INSERT INTO eventos_tarea(id, tarea_id, fecha_hora, estado_anterior, estado_nuevo, motivo, actor, tipo)
                   VALUES(?,?,?,?,?,?,?,'estado')""",
                (siguiente_id(con, "eventos_tarea", "EVT-"), tarea_id, ahora(con), anterior, nuevo, motivo, actor))
    return True


def anotar_evento(con, tarea_id, tipo, motivo, actor="agente", detalle=None):
    """Un evento de la bitácora que no cambia el estado: reserva aceptada, cambio aprobado, cierre confirmado."""
    estado = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if not estado:
        raise ValueError(f"No existe la tarea {tarea_id}.")
    eid = siguiente_id(con, "eventos_tarea", "EVT-")
    con.execute("""INSERT INTO eventos_tarea(id, tarea_id, fecha_hora, estado_anterior, estado_nuevo, motivo, actor, tipo, detalle)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (eid, tarea_id, ahora(con), estado[0], estado[0], motivo, actor, tipo,
                 json.dumps(detalle, ensure_ascii=False) if detalle is not None and not isinstance(detalle, str) else detalle))
    return eid


def marcar_bloqueada(tarea_id, motivo, actor="agente", con=None):
    with abrir(con) as c:
        return cambiar_estado(c, tarea_id, "bloqueada", motivo, actor)


def marcar_liberada(tarea_id, motivo, actor="agente", con=None):
    with abrir(con) as c:
        return cambiar_estado(c, tarea_id, "liberada", motivo, actor)
