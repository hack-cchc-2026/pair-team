"""Plantillas de los mensajes del agente. El modelo no decide qué se dice: lo escribe el código."""
import re

from . import textos


FEMENINOS = ("oficina técnica",)


def etiqueta(con, persona_id):
    """La etiqueta del rol, tal cual está en la base: «Capataz de tabiquería». Nunca un nombre propio."""
    fila = con.execute("SELECT nombre FROM personas WHERE id=?", (persona_id,)).fetchone()
    return fila[0] if fila else "persona sin registrar"


def _nombre(con, persona_id):
    """Cómo se le habla a la persona (vocativo): «capataz de tabiquería», «bodeguero», «oficina técnica»."""
    texto = re.sub(r"\s*\(.*?\)", "", etiqueta(con, persona_id)).strip()
    return texto[0].lower() + texto[1:]


def quien(con, persona_id, prep=None):
    """Tercera persona con artículo: «el capataz de cielos», «la oficina técnica»; prep «a»/«de» contrae: «al jefe de obra»."""
    voc = _nombre(con, persona_id)
    articulo = "la" if voc in FEMENINOS else "el"
    if prep in ("a", "de") and articulo == "el":
        return f"{prep}l {voc}"
    return f"{prep + ' ' if prep else ''}{articulo} {voc}"


def Quien(con, persona_id):
    t = quien(con, persona_id)
    return t[0].upper() + t[1:]


def saludar(con, persona_id, texto):
    """Quita el vocativo del comienzo («capataz de tabiquería: …») y, si es el primer mensaje del día a esa persona,
    saluda por el rol: «Hola, capataz de tabiquería. …». Los textos siempre parten con mayúscula."""
    voc = _nombre(con, persona_id)
    t = texto.lstrip()
    for sep in (": ", ", "):
        if t.lower().startswith(voc.lower() + sep):
            t = t[len(voc) + len(sep):]
            break
    if t:
        t = t[0].upper() + t[1:]
    hoy = con.execute("SELECT substr(ahora_simulado,1,10) FROM obra").fetchone()[0]
    ya = con.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND direccion='saliente' AND substr(fecha_hora,1,10)=? "
                     "LIMIT 1", (persona_id, hoy)).fetchone()
    if not ya and not t.lower().startswith(("hola", "gracias", "buenos", "buenas")):
        t = f"Hola, {voc}. {t}"
    return t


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
    """«de el cielo» → «del cielo»; «De el tabique» → «Del tabique»; «a el» → «al»."""
    texto = re.sub(r"\bDe el\b", "Del", texto)
    texto = re.sub(r"\bde el\b", "del", texto)
    return re.sub(r"\ba el\b", "al", texto)


def listo(desc):
    """Concordancia: «el tabique … listo», «la primera mano … lista», «los artefactos … listos»."""
    primera = (desc or "").split(" ", 1)[0].lower()
    return {"el": "listo", "los": "listos", "las": "listas"}.get(primera, "lista")


def es_plural(desc):
    """«las puertas del baño 201», «los artefactos…»: la descripción va en plural."""
    return (desc or "").strip().split(" ", 1)[0].lower() in ("los", "las")


def segun(desc, singular, plural):
    """El verbo según la tarea: segun(desc, "parte", "parten"), segun(desc, "no se hizo", "no se hicieron")."""
    return plural if es_plural(desc) else singular


def terminado(desc):
    """«el tabique … terminado», «la primera mano … terminada», «las puertas … terminadas»."""
    return {"listo": "terminado", "lista": "terminada", "listos": "terminados", "listas": "terminadas"}[listo(desc)]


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
    sing = (resumen["unidad"] or "").lower()
    de_que = (nombre[len(sing) + 1:] if sing and nombre.lower().startswith(sing + " de ") else f"de {nombre}")
    return (f"{_nombre(con, destino)}: con el plan como está, esta semana se necesitan "
            f"{textos.numero(resumen['semana'])} {unidad} {de_que} y hay {textos.numero(resumen['stock'])}. "
            f"Faltan {textos.numero(resumen['faltan'])} {rango} y {pedido_texto}. ¿Sale algo para la obra? "
            "Si sale, dime cuántos y qué día llegan.")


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


def plural(desc):
    return desc.lower().startswith(("las ", "los "))


def tarea_previa(con, destino, tarea, previa_id, hoy):
    desc = descripcion(con, tarea["id"])
    decl = con.execute("""SELECT rt.avance_declarado_pct FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                           WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? ORDER BY r.fecha_hora DESC LIMIT 1""",
                       (previa_id, hoy)).fetchone()
    previa_desc = descripcion(con, previa_id).lower()
    pron = ("las" if previa_desc.startswith("las ") else "los" if previa_desc.startswith("los ")
            else "la" if previa_desc.startswith("la ") else "lo")
    if decl and decl[0] is not None and decl[0] < 100:
        estado = f"que hoy quedó al {decl[0]} %. ¿{pron.capitalize()} terminan antes de que entre la cuadrilla, o la cambio por otra?"
    else:
        estado = "que todavía tiene un problema sin resolver. ¿Hay forma de destrabar eso a tiempo?"
    return de(f"{_nombre(con, destino)}: {desc} {textos.cuando(tarea['fecha_inicio'], hoy)} "
              f"{'dependen' if plural(desc) else 'depende'} de {descripcion(con, previa_id)} ({previa_id}), {estado}")


def reserva(con, destino, tarea, reserva_id, motivo, hoy, extra=""):
    return (f"{_nombre(con, destino)}: {motivo}. Para que la cuadrilla no pierda el día, {de_reserva(con, reserva_id)}"
            f"{extra}. A las 19:30 te confirmo si parte y ahí decides con un botón.")


def de_reserva(con, reserva_id):
    """«de reserva tienes el cielo del pasillo del piso 4 (TR-05)» o «de reserva puedes adelantar la segunda mano…»."""
    desc = reserva_descripcion(con, reserva_id)
    return f"de reserva puedes {desc}" if desc.startswith("adelantar ") else f"de reserva tienes {desc}"


def reserva_descripcion(con, reserva_id):
    """«el cielo del pasillo del piso 4 (TR-05)» o, si es del propio plan, «la segunda mano del pasillo del piso 2 (T-035)»."""
    r = (con.execute("SELECT tr.partida_id, re.tipo, re.piso, re.depto FROM tareas_reserva tr JOIN recintos re "
                     "ON re.id=tr.recinto_id WHERE tr.id=?", (reserva_id,)).fetchone()
         or con.execute("SELECT t.partida_id, re.tipo, re.piso, re.depto FROM tareas t JOIN recintos re "
                        "ON re.id=t.recinto_id WHERE t.id=?", (reserva_id,)).fetchone())
    if not r:
        return f"la reserva {reserva_id}"
    adelantar = "adelantar " if reserva_id.startswith("T-") else ""
    return f"{adelantar}{textos.PARTIDA[r['partida_id']][0]} del {textos.lugar(r)} ({reserva_id})"


def pregunta_previa(con, destino, previa_id, tarea, hoy):
    p = _tarea(con, previa_id)
    return de(f"{_nombre(con, destino)}: no tengo reporte de {descripcion(con, previa_id)} de hoy. "
              f"{textos.cuando(tarea['fecha_inicio'], hoy).capitalize()} "
              f"{segun(partida(con, tarea['partida_id']), 'entra', 'entran')} {partida(con, tarea['partida_id'])}. "
              f"¿{'Quedaron' if p['partida_id'] in textos.PLURALES else 'Quedó'} {textos.listo(p['partida_id'])}?")


# ---------------------------------------------------------------- verificación con imagen
def pregunta_imagen(con, destino, previa_id, hora, observado):
    if observado == "indeterminado":
        return (f"{_nombre(con, destino)}: la imagen de las {hora} no me deja confirmar el "
                f"{lugar(con, _tarea(con, previa_id)['recinto_id'])}. ¿Quedó terminado, o todavía falta?")
    return (f"{_nombre(con, destino)}: en la imagen de las {hora} veo {observado} en el "
            f"{lugar(con, _tarea(con, previa_id)['recinto_id'])}. ¿Quedó así, o ya lo cerraron?")


def aviso_diferencia(con, destino, previa_id, sucesora_id, declaro_hora, capturada_hora, observado, capataz, replica_txt,
                     hoy, arrastradas):
    """Va al jefe de terreno (ESPEC §15.1). Texto neutro: lo que muestra la imagen y lo que confirmó el capataz, sin
    contrastarlo con lo que declaró antes (nunca acusa)."""
    t = _tarea(con, previa_id)
    s = _tarea(con, sucesora_id)
    cola = ""
    if arrastradas:
        frase = "; ".join(f"{descripcion(con, a['id'])} del {textos.nombre_dia(a['fecha_inicio'])} queda en riesgo"
                          for a in arrastradas)
        cola = " " + frase[0].upper() + frase[1:] + "."
    rid = con.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (sucesora_id,)).fetchone()
    reserva_txt = (f" y le propongo a su cuadrilla la reserva: {reserva_descripcion(con, rid[0])}" if rid
                   else "; no hay reserva para esa cuadrilla")
    estado = (f"el {lugar(con, t['recinto_id'])} quedó en {observado} ({replica_txt}; imagen de las {capturada_hora})"
              if replica_txt.startswith("lo confirmó") else
              f"en la imagen de las {capturada_hora} el {lugar(con, t['recinto_id'])} se ve en {observado} ({replica_txt})")
    return (f"{_nombre(con, destino)}: {estado}. Bloqueo {descripcion(con, sucesora_id)} de "
            f"{textos.cuando(s['fecha_inicio'], hoy)} ({sucesora_id}){reserva_txt}.{cola}")


def liberacion(con, destino, partes, hoy):
    """partes: [(tarea_id, tipo, extra)]. Aviso al capataz de que su tarea quedó liberada y por qué:
    «Quedó liberada: mañana miércoles parte la cerámica del estar 201 (la cuadrilla quedó completa)»."""
    frases = []
    grupos = {}
    for tarea_id, tipo, extra in partes:          # una frase por tipo y día: «el subcontrato confirmó: A, B y C»
        t = _tarea(con, tarea_id)
        grupos.setdefault((tipo, t["fecha_inicio"], extra), []).append(tarea_id)
    for (tipo, fecha, extra), ids in grupos.items():
        t = _tarea(con, ids[0])
        cuando = textos.cuando(fecha, hoy)
        desc = (trabajos(con, [_tarea(con, i) for i in ids]) if tipo == "subcontrato"
                else textos.unir([descripcion(con, i) for i in ids])) if len(ids) > 1 else descripcion(con, ids[0])
        razon = {"material": f"hay {extra}", "protocolo": f"el protocolo del {lugar(con, t['recinto_id'])} quedó aprobado",
                 "subcontrato": "el subcontrato confirmó", "mano_obra": "la cuadrilla quedó completa",
                 "equipo": "hay equipo"}.get(tipo, "se destrabó lo que la frenaba")
        varias = len(ids) > 1
        frases.append(f"{'Quedaron liberadas' if varias else 'Quedó liberada'}: {cuando} "
                      f"{'parten' if varias else 'parte'} {desc} ({razon}).")
    return f"{_nombre(con, destino)}: " + " ".join(frases)


def espera(con, tarea_id):
    """Por qué una tarea que perdió una restricción igual espera."""
    r = con.execute("SELECT tipo FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id LIMIT 1",
                    (tarea_id,)).fetchone()
    motivos = {"protocolo": "tiene el protocolo pendiente", "material": "falta material", "equipo": "falta equipo",
               "mano_obra": "no tiene la cuadrilla completa", "subcontrato": "espera la confirmación del subcontrato",
               "tarea_previa": "espera su tarea previa"}
    if r:
        return f"{descripcion(con, tarea_id).capitalize()} igual espera: {motivos[r['tipo']]}."
    previa = con.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tarea_id,)).fetchone()
    if previa:
        p = con.execute("SELECT tipo FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id LIMIT 1",
                        (previa[0],)).fetchone()
        if p:
            return (f"{descripcion(con, tarea_id).capitalize()} igual espera que se cierre {descripcion(con, previa[0])}, "
                    f"que {motivos[p['tipo']]}.")
    return ""
