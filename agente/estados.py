"""Máquina de estados de la tarea. Cada cambio deja una fila en eventos_tarea."""
from .db import abrir, ahora, siguiente_id

ESTADOS = ("pendiente", "verificando", "liberada", "bloqueada", "en_ejecucion", "cumplida", "desviada")


def cambiar_estado(con, tarea_id, nuevo, motivo, actor="agente"):
    """Devuelve True si el estado cambió. Quien levanta un bloqueo tiene que ser una persona."""
    if nuevo not in ESTADOS:
        raise ValueError(f"Estado desconocido: {nuevo}")
    fila = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if not fila:
        raise ValueError(f"No existe la tarea {tarea_id}.")
    anterior = fila[0]
    if anterior == nuevo:
        return False
    if anterior == "bloqueada" and nuevo in ("liberada", "pendiente", "verificando") and not actor.startswith("PER-"):
        raise ValueError("Levantar un bloqueo lo decide una persona, no el agente.")
    con.execute("UPDATE tareas SET estado=? WHERE id=?", (nuevo, tarea_id))
    con.execute("""INSERT INTO eventos_tarea(id, tarea_id, fecha_hora, estado_anterior, estado_nuevo, motivo, actor)
                   VALUES(?,?,?,?,?,?,?)""",
                (siguiente_id(con, "eventos_tarea", "EVT-"), tarea_id, ahora(con), anterior, nuevo, motivo, actor))
    return True


def marcar_bloqueada(tarea_id, motivo, actor="agente", con=None):
    with abrir(con) as c:
        return cambiar_estado(c, tarea_id, "bloqueada", motivo, actor)


def marcar_liberada(tarea_id, motivo, actor="agente", con=None):
    with abrir(con) as c:
        return cambiar_estado(c, tarea_id, "liberada", motivo, actor)
