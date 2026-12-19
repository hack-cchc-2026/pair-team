"""Línea de tiempo del agente: qué hizo, a quién le escribió y por qué. La lee la pantalla «Agente en vivo»."""
import json

from .db import ahora, siguiente_id

POR_QUE = {
    "plan_dia": "07:00 es una hora antes del inicio: cada capataz sabe qué parte y su reserva antes de llegar a la obra.",
    "partio": "08:30, media hora después del inicio: solo se pregunta a quien no contestó el plan del día.",
    "cierre": "17:00, una hora antes del término: el capataz todavía está en la obra y recuerda lo que se hizo. "
              "Sin este dato no se sabe si mañana puede partir lo que depende de hoy.",
    "frescura": "17:30, foto del día: la base semanal (programa, kárdex, órdenes de compra, protocolos) más lo que llegó "
                "hoy por WhatsApp (cierres, llegadas, conteos). Si una carga semanal tiene más de 8 días, la pido dentro "
                "del mensaje de las 18:00 de su responsable, no en uno aparte.",
    "recordatorio_cierre": "17:45: un solo recordatorio antes de la revisión de las 18:00.",
    "revision": "18:00 es el término de la jornada: ya sé qué se hizo hoy y queda margen hasta las 19:30 para reaccionar.",
    "lista": "18:15: el jefe de terreno recibe primero lo que se pierde primero (orden de impacto).",
    "recordatorio": "Un recordatorio, como máximo, antes de escalar.",
    "escalamiento": "Se acabó el plazo de respuesta: lo decide el jefe de terreno, en un solo mensaje.",
    "corte": "19:30: última hora útil. Cada capataz sabe si mañana parte y cuál es su reserva; después, silencio.",
    "respuesta": "Llegó una respuesta: recalculo solo lo afectado, en milisegundos.",
    "reevaluacion": "Cambió un dato: recalculo solo lo afectado.",
    "conteo": "El conteo físico manda sobre el ERP por 24 horas.",
    "correccion": "El capataz corrigió lo anotado: se deshace lo que eso liberó o abrió y se vuelve a confirmar.",
    "reporte": "Lo leído de un texto o audio se registra solo con «Sí, correcto» (o, sin respuesta, a las 18:00).",
}


def anotar(con, tipo, titulo, detalle=None, por_que=None, personas=None):
    aid = siguiente_id(con, "acciones_agente", "ACC-")
    from .avisos import de
    titulo, detalle = de(titulo or ""), (de(detalle) if detalle else detalle)
    con.execute("INSERT INTO acciones_agente(id, fecha_hora, tipo, titulo, detalle, por_que, personas) VALUES(?,?,?,?,?,?,?)",
                (aid, ahora(con), tipo, titulo, detalle, por_que if por_que is not None else POR_QUE.get(tipo),
                 json.dumps(sorted(set(personas or [])), ensure_ascii=False)))
    return aid


def mensajes_desde(con, desde_id):
    """Cuántos mensajes salieron y a cuántas personas, desde un id de mensaje (exclusivo)."""
    filas = con.execute("SELECT persona_id FROM mensajes WHERE direccion='saliente' AND id>? ", (desde_id or "",)).fetchall()
    return len(filas), sorted({f[0] for f in filas})


def ultimo_mensaje(con):
    return (con.execute("SELECT max(id) FROM mensajes").fetchone()[0]) or ""


def linea_de_tiempo(con):
    return [{"fecha_hora": a["fecha_hora"], "hora": a["fecha_hora"][11:16], "tipo": a["tipo"], "titulo": a["titulo"],
             "detalle": a["detalle"], "por_que": a["por_que"], "personas": json.loads(a["personas"] or "[]")}
            for a in con.execute("SELECT * FROM acciones_agente ORDER BY fecha_hora, id")]
