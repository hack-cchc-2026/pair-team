"""Todo lo que entra (WhatsApp, Telegram, bandeja) pasa por aquí y se reparte según la pregunta que contesta.

Una respuesta puede no traer el id de la pregunta (WhatsApp solo lo trae en los botones): en ese caso se asume
que contesta la última pregunta abierta de esa persona.
"""
import json
import re

from agente.db import abrir, ahora, fecha_hoy, siguiente_id
from agente.herramientas import (liberar_cola, notificar, pregunta_abierta, registrar_reporte, registrar_replica,
                                 resolver_restriccion)
from . import conversacion


def _insertar(c, persona_id, texto, boton, respondida):
    mid = siguiente_id(c, "mensajes", "MSG-")
    c.execute("""INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, tarea_id, restriccion_id, texto, botones,
                                      boton, clave, canal) VALUES(?,?,'entrante',?,?,?,?,NULL,?,?, 'entrante')""",
              (mid, ahora(c), persona_id, respondida["tarea_id"] if respondida else None,
               respondida["restriccion_id"] if respondida else None, texto or boton or "", boton,
               f"resp:{respondida['id']}" if respondida else None))
    return mid


PREGUNTAS = ("previa:%", "revision:%", "reintento:%", "aclarar:%", "%:responsable", "repregunta:%", "cantidad:%")


def _ultima_pregunta(c, persona_id):
    """La pregunta que la persona está contestando: la de botones sin contestar y, si no hay, la última que se le hizo."""
    abierta = pregunta_abierta(c, persona_id)
    if abierta:
        return c.execute("SELECT * FROM mensajes WHERE id=?", (abierta[0],)).fetchone()
    filtro = " OR ".join("m.clave LIKE ?" for _ in PREGUNTAS)
    return c.execute(f"""SELECT m.* FROM mensajes m WHERE m.persona_id=? AND m.direccion='saliente' AND ({filtro})
                           AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
                         ORDER BY m.id DESC LIMIT 1""", (persona_id, *PREGUNTAS)).fetchone()


def registrar_entrante(persona_id, texto=None, boton=None, mensaje_id=None, intencion=None, con=None):
    """Registra el mensaje y lo reparte. Devuelve {"mensaje_id", "ruta", ...}."""
    with abrir(con) as c:
        if not c.execute("SELECT 1 FROM personas WHERE id=?", (persona_id,)).fetchone():
            return {"ruta": "desconocido", "respuesta": "Este número no está registrado en la obra. Pide que te agreguen."}
        pregunta = None
        if mensaje_id:
            pregunta = c.execute("SELECT * FROM mensajes WHERE id=? AND persona_id=?", (mensaje_id, persona_id)).fetchone()
        elif boton or texto:
            pregunta = _ultima_pregunta(c, persona_id)
        if not pregunta and boton == "Corregir":
            pregunta = c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' AND clave LIKE 'corregir:%' "
                                 "ORDER BY id DESC LIMIT 1", (persona_id,)).fetchone()
        if pregunta and boton and not mensaje_id and pregunta["botones"] and boton not in json.loads(pregunta["botones"]) \
                and boton != "Corregir":
            notificar(persona_id, "Esa pregunta ya la contestaste. Si algo cambió, escríbemelo.", clave=f"vieja:{boton}:{ahora(c)}", con=c)
            return {"ruta": "pregunta_vieja"}          # un botón de una pregunta anterior no contesta la que está abierta
        if pregunta and texto and not boton:
            from agente import consultas
            from voz.extraer import plano
            responde_la_imagen = (pregunta["clave"] or "").startswith("replica:") and re.search(r"cerrad|estructura", plano(texto))
            if consultas.es_consulta(texto) and not responde_la_imagen:
                pregunta = None          # una pregunta o una orden no contesta la pregunta pendiente
        if pregunta and c.execute("SELECT 1 FROM mensajes WHERE clave=? AND persona_id=?",
                                  (f"resp:{pregunta['id']}", persona_id)).fetchone():
            notificar(persona_id, "Esa pregunta ya la contestaste. Si algo cambió, escríbemelo.", clave=f"vieja:{pregunta['id']}:{ahora(c)}",
                      con=c)
            return {"ruta": "pregunta_vieja"}
        mid = _insertar(c, persona_id, texto, boton, pregunta)
        ruta = _repartir(c, persona_id, texto, boton, pregunta, intencion)
        ruta["mensaje_id"] = mid
        if pregunta:
            liberar_cola(persona_id, con=c)
    if con is None:
        from canal import despachar
        despachar()
    return ruta


def _repartir(c, persona_id, texto, boton, pregunta, intencion):
    if not pregunta:
        return _sin_pregunta(c, persona_id, texto, boton)
    clave = pregunta["clave"] or ""
    if clave.startswith(("repregunta:", "lectura:")):
        from voz import extraer
        return {"ruta": "voz", **extraer.al_responder(c, persona_id, pregunta, texto, boton)}
    if clave.startswith("cantidad:"):
        from voz import extraer
        return {"ruta": "voz", **extraer.al_cantidad(c, persona_id, pregunta, texto or boton or "")}
    if clave.startswith("corregir:"):
        from voz import extraer
        return {"ruta": "voz", **extraer.al_corregir(c, persona_id, clave.split(":")[1])}
    if clave.startswith("replica:"):
        verificacion = clave.split(":")[1]
        return {"ruta": "replica", **registrar_replica(verificacion, persona_id, boton or texto, con=c)}
    if clave.startswith("previa:"):
        return {"ruta": "previa", **_responder_previa(c, persona_id, pregunta, texto, boton)}
    if pregunta["restriccion_id"]:
        resp = _interpretar(c, texto, boton, intencion)
        return {"ruta": "restriccion", "intencion": resp["intencion"],
                **resolver_restriccion(pregunta["restriccion_id"], resp, persona_id, con=c)}
    return {"ruta": "ninguna"}


def _interpretar(c, texto, boton, intencion=None):
    resp = conversacion.interpretar_respuesta(texto, boton, fecha_hoy(c))
    if intencion:
        resp["intencion"] = intencion
    return resp


def _responder_previa(c, persona_id, pregunta, texto, boton):
    """Respuesta a «¿quedó lista la tarea previa?». Lo que dice la persona queda como declarado, nunca como verificado."""
    from agente import motor, seguimiento
    _, previa, sucesora = pregunta["clave"].split(":")
    resp = _interpretar(c, texto, boton)
    if resp["intencion"] == "confirma":
        registrar_reporte({"persona_id": persona_id, "transcripcion": texto or boton,
                           "items": [{"tarea_id": previa, "avance_pct": 100, "causa": None}]}, con=c)
        motor.reevaluar(persona_id, con=c)
        from agente.estados import cambiar_estado
        cambiar_estado(c, sucesora, "liberada", f"{previa} declarada lista por {persona_id}", persona_id)
        from agente import avisos
        notificar(persona_id, f"Gracias, {avisos._nombre(c, persona_id)}. Anotado como declarado: "
                              f"{avisos.descripcion(c, previa)} lista.", tarea_id=previa,
                  clave=f"gracias:{pregunta['id']}", con=c)
        return {"accion": "declarada", "tarea": previa}
    if resp["intencion"] == "niega":
        seguimiento.previa_no_lista(c, persona_id, previa, sucesora)
        return {"accion": "no_lista", "tarea": previa}
    from agente import avisos
    notificar(persona_id, f"{avisos._nombre(c, persona_id)}: necesito un sí o un no. ¿Quedó lista "
                          f"{avisos.descripcion(c, previa)}?", tarea_id=previa,
              botones=["Cerrado", "No todavía"] if pregunta["botones"] else None,
              clave=f"aclarar:{pregunta['id']}", con=c)
    return {"accion": "repregunta"}


def _sin_pregunta(c, persona_id, texto, boton):
    """Mensaje que no contesta nada: puede ser un reporte de avance o una consulta."""
    from agente import consultas
    from voz import extraer
    persona = c.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    texto = texto or ""
    if boton:
        notificar(persona_id, "Esa pregunta ya la contestaste. Si algo cambió, escríbemelo.", clave=f"vieja:{boton}:{ahora(c)}", con=c)
        return {"ruta": "pregunta_vieja"}
    if persona["rol"] == "capataz":
        leido = extraer.leer(c, persona_id, texto)
        if leido["fijas"] or leido["pendientes"] or not consultas.es_consulta(texto):
            return {"ruta": "voz", **extraer.procesar(c, persona_id, texto)}    # un reporte con una orden pegada sigue siendo un reporte
    if consultas.es_consulta(texto):
        return {"ruta": "consulta", **consultas.responder(c, persona_id, texto)}
    notificar(persona_id, f"{persona['nombre'].split()[0]}: no tengo una pregunta abierta contigo. "
                          "Si quieres saber algo del plan, pregúntame por una tarea o un recinto.",
              clave=f"sin_pregunta:{ahora(c)}", con=c)
    return {"ruta": "ninguna"}
