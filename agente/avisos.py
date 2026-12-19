"""Plantillas de los mensajes del agente. El modelo no decide qué se dice: lo escribe el código."""
import re

from . import textos


def _nombre(con, persona_id):
    return con.execute("SELECT nombre FROM personas WHERE id=?", (persona_id,)).fetchone()[0].split()[0]


def _recinto(con, recinto_id):
    return con.execute("SELECT * FROM recintos WHERE id=?", (recinto_id,)).fetchone()


def lugar(con, recinto_id):
    return textos.lugar(_recinto(con, recinto_id))


def partida(con, partida_id, plural=False):
    una, varias = textos.PARTIDA[partida_id]
    return varias if plural else una


def _tarea(con, tarea_id):
    return con.execute("SELECT t.*, cu.capataz_id, cu.empresa_id FROM tareas t JOIN cuadrillas cu "
                       "ON cu.id=t.cuadrilla_id WHERE t.id=?", (tarea_id,)).fetchone()


def de(texto):
    """«de el cielo» → «del cielo»."""
    return re.sub(r"\bde el\b", "del", texto)


def descripcion(con, tarea_id):
    """«el cielo del dormitorio 401»."""
    t = _tarea(con, tarea_id)
    return f"{partida(con, t['partida_id'])} del {lugar(con, t['recinto_id'])}"


def material_corto(nombre):
    return re.sub(r"\s*\(.*?\)", "", nombre).strip().lower()


def plural_unidad(unidad):
    return unidad if unidad in ("m2", "un") else unidad + "s"


def lugares(con, recintos):
    """«los dormitorios 201 y 202», «el estar 202»."""
    por_tipo = {}
    for rid in recintos:
        r = _recinto(con, rid)
        por_tipo.setdefault(r["tipo"], []).append(r)
    trozos = []
    for tipo, rs in por_tipo.items():
        if tipo == "PAS":
            trozos.append("el pasillo del piso " + unir_(sorted({str(r["piso"]) for r in rs})))
            continue
        nombre = {"EST": ("el estar", "los estares"), "DOR": ("el dormitorio", "los dormitorios"),
                  "BAN": ("el baño", "los baños")}[tipo]
        deptos = sorted({r["depto"] for r in rs})
        trozos.append((nombre[0] if len(deptos) == 1 else nombre[1]) + " " + unir_(deptos))
    return textos.unir(trozos)


def unir_(items):
    return textos.unir(list(items))


def sin_articulo(texto):
    return re.sub(r"^(el|la|los|las)\s+", "", texto)


def trabajos(con, tareas):
    """«puertas en los dormitorios 201 y 202 y ventanas en el estar 202»."""
    por_partida = {}
    for t in tareas:
        por_partida.setdefault(t["partida_id"], []).append(t["recinto_id"])
    return textos.unir(f"{sin_articulo(textos.PARTIDA[p][1])} en {lugares(con, rs)}" for p, rs in por_partida.items())


# ---------------------------------------------------------------- revisión de la tarde
def material(con, destino, resumen, pedido_texto):
    unidad = plural_unidad(resumen["unidad"])
    nombre = material_corto(resumen["nombre"])
    desde, hasta = textos.nombre_dia(resumen["desde"]), textos.nombre_dia(resumen["hasta"])
    rango = f"de {desde} a {hasta}" if desde != hasta else f"el {desde}"
    return (f"{_nombre(con, destino)}: con el plan como está, esta semana se necesitan "
            f"{textos.numero(resumen['semana'])} {unidad} de {nombre} y hay {textos.numero(resumen['stock'])}. "
            f"Faltan {textos.numero(resumen['faltan'])} {rango} y {pedido_texto}. ¿Hay algo en camino?")


def pedido(con, resumen):
    p = resumen.get("pedido")
    if not p:
        return "no veo pedido"
    return (f"veo el pedido {p['id']} de {textos.numero(p['cantidad'])} para el {textos.nombre_dia(p['fecha_llegada'])} "
            f"({p['estado']})")


def subcontrato(con, destino, tareas, hoy, reintento=False):
    fecha = tareas[0]["fecha_inicio"]
    previo = "Sigo sin su confirmación: " if reintento else ""
    return (f"{_nombre(con, destino)}: {previo}para {textos.cuando(fecha, hoy)} el plan tiene {trabajos(con, tareas)}. "
            f"{'' if reintento else 'No tengo su confirmación. '}¿Vienen?")


def protocolo(con, destino, tarea, hoy, protocolo_tipo):
    fecha = tarea["fecha_inicio"]
    cierre = "mañana" if textos.cuando(fecha, hoy).startswith("mañana") else textos.cuando(fecha, hoy)
    nombre = protocolo_tipo.split("_en_")[0]
    return (f"{_nombre(con, destino)}: el protocolo de {nombre} del {lugar(con, tarea['recinto_id'])} sigue pendiente "
            f"y {cierre} se cierra ese tabique. ¿Alcanza a aprobarse?")


def mano_obra(con, destino, tarea, hoy, confirmados, requeridos, dias=None):
    """dias: [(fecha, confirmados|None, requeridos)] cuando la tarea dura más de un día."""
    if dias and len(dias) > 1:
        partes = [(f"el {textos.nombre_dia(f)} tengo {c} de {r} confirmados" if c is not None
                   else f"del {textos.nombre_dia(f)} no tengo dato") for f, c, r in dias]
        nombres = textos.unir([textos.nombre_dia(f) for f, _, _ in dias])
        return (f"{_nombre(con, destino)}: {descripcion(con, tarea['id'])} va {nombres}. {textos.unir(partes).capitalize()}. "
                "¿Cuántos van cada día?")
    return (f"{_nombre(con, destino)}: para {textos.cuando(tarea['fecha_inicio'], hoy)} {descripcion(con, tarea['id'])} "
            f"tiene {confirmados} de {requeridos} trabajadores confirmados. ¿Completas la cuadrilla?")


def equipo(con, destino, tarea, hoy, nombre_equipo, nota):
    nota_txt = f" ({nota[0].lower() + nota[1:].rstrip('.')})" if nota else ""
    return (f"{_nombre(con, destino)}: {textos.cuando(tarea['fecha_inicio'], hoy)} no hay {nombre_equipo.lower()}{nota_txt} "
            f"y {descripcion(con, tarea['id'])} lo necesita. ¿Se puede liberar uno?")


def tarea_previa(con, destino, tarea, previa_id, hoy):
    return de(f"{_nombre(con, destino)}: {descripcion(con, tarea['id'])} {textos.cuando(tarea['fecha_inicio'], hoy)} "
            f"depende de {descripcion(con, previa_id)} ({previa_id}), que sigue bloqueada. ¿Hay forma de destrabarla?")


def reserva(con, destino, tarea, reserva_id, motivo, hoy, extra=""):
    return (f"{_nombre(con, destino)}: {motivo}. Para que la cuadrilla no pierda el día, de reserva tienes "
            f"{reserva_descripcion(con, reserva_id)}{extra}. Tú decides si la tomas.")


def reserva_descripcion(con, reserva_id):
    r = con.execute("SELECT tr.*, re.tipo, re.piso, re.depto FROM tareas_reserva tr JOIN recintos re ON re.id=tr.recinto_id "
                    "WHERE tr.id=?", (reserva_id,)).fetchone()
    return f"{textos.PARTIDA[r['partida_id']][0]} del {textos.lugar(r)} ({reserva_id})"


def pregunta_previa(con, destino, previa_id, tarea, hoy):
    p = _tarea(con, previa_id)
    return de(f"{_nombre(con, destino)}: no tengo reporte de {descripcion(con, previa_id)} de hoy. "
              f"{textos.cuando(tarea['fecha_inicio'], hoy).capitalize()} entra {partida(con, tarea['partida_id'])}. "
              f"¿Quedó {textos.listo(p['partida_id'])}?")


# ---------------------------------------------------------------- verificación con imagen
def pregunta_imagen(con, destino, previa_id, hora, observado):
    if observado == "indeterminado":
        return (f"{_nombre(con, destino)}: la imagen de las {hora} no me deja confirmar el "
                f"{lugar(con, _tarea(con, previa_id)['recinto_id'])}. ¿Quedó terminado, o todavía falta?")
    return (f"{_nombre(con, destino)}: en la imagen de las {hora} veo {observado} en el "
            f"{lugar(con, _tarea(con, previa_id)['recinto_id'])}. ¿Quedó así, o ya lo cerraron?")


def aviso_diferencia(con, destino, previa_id, sucesora_id, declaro_hora, capturada_hora, observado, capataz, replica_txt,
                     hoy, arrastradas):
    t = _tarea(con, previa_id)
    s = _tarea(con, sucesora_id)
    cola = ""
    if arrastradas:
        cola = " " + "; ".join(f"{descripcion(con, a['id'])} del {textos.nombre_dia(a['fecha_inicio'])} queda en riesgo"
                               for a in arrastradas) + "."
    return (f"{_nombre(con, destino)}: el {lugar(con, t['recinto_id'])} sigue en {observado}. "
            f"{capataz} lo declaró terminado a las {declaro_hora} y la imagen de las {capturada_hora} muestra estructura; "
            f"{replica_txt}. Por eso bloqueo {descripcion(con, sucesora_id)} de {textos.cuando(s['fecha_inicio'], hoy)} ({sucesora_id})."
            f"{cola}")


def liberacion(con, destino, partes, hoy):
    """partes: [(tarea_id, tipo, extra)]. Aviso al capataz de que su tarea vuelve al plan."""
    lineas = []
    for tarea_id, tipo, extra in partes:
        t = _tarea(con, tarea_id)
        cuando = textos.cuando(t["fecha_inicio"], hoy)
        desc = descripcion(con, tarea_id)
        if tipo == "material":
            lineas.append(f"hay {extra} para {desc} {cuando}")
        elif tipo == "protocolo":
            lineas.append(f"el protocolo del {lugar(con, t['recinto_id'])} quedó aprobado. {cuando.capitalize()} puedes partir "
                          f"{desc}")
        elif tipo == "subcontrato":
            lineas.append(f"el subcontrato confirmó {cuando}: {desc}")
        elif tipo == "mano_obra":
            lineas.append(f"la cuadrilla quedó completa {cuando} para {desc}")
        elif tipo == "equipo":
            lineas.append(f"hay equipo {cuando} para {desc}")
        else:
            lineas.append(f"se destrabó {desc} {cuando}")
    return f"{_nombre(con, destino)}: " + "; ".join(lineas) + ". Vuelve al plan."


def espera(con, tarea_id):
    """Por qué una tarea que perdió una restricción igual espera."""
    r = con.execute("SELECT tipo FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id LIMIT 1",
                    (tarea_id,)).fetchone()
    motivos = {"protocolo": "tiene el protocolo pendiente", "material": "falta material", "equipo": "falta equipo",
               "mano_obra": "no tiene la cuadrilla completa", "subcontrato": "espera la confirmación del subcontrato",
               "tarea_previa": "espera su tarea previa"}
    if r:
        return f"{descripcion(con, tarea_id).capitalize()} igual espera: {motivos[r['tipo']]}."
    previa = con.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tarea_id,)).fetchone()
    if previa:
        p = con.execute("SELECT tipo FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id LIMIT 1",
                        (previa[0],)).fetchone()
        if p:
            return (f"{descripcion(con, tarea_id).capitalize()} igual espera que se cierre {descripcion(con, previa[0])}, "
                    f"que {motivos[p['tipo']]}.")
    return ""
