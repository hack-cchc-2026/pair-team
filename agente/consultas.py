"""Preguntas y texto libre de cualquier persona de la obra («¿por qué bloqueaste el cielo?», «¿cuánto yeso hay?»,
«¿qué hago mañana?», «hola», «¿eres un bot?»).

Las respuestas salen de la base y de plantillas: ni el stock ni las fechas pasan por el modelo.
Una consulta nunca cambia tareas ni restricciones. Lo único que cambia estado es una orden de una persona autorizada.
"""
import contextvars
import json
import os
import re
from collections import defaultdict
from datetime import datetime

from . import avisos, textos
from .db import ahora, fecha_hoy, sumar_dias
from .estados import cambiar_estado
from .herramientas import actualizar_restriccion, notificar
from .lista import _motivo, lista_priorizada
from voz.extraer import PARTIDAS, TIPOS, plano

AUTORIZADOS = ("jefe_obra", "jefe_terreno")
ORDEN = re.compile(r"\b(levanta|libera|desbloquea|destraba|quita el bloqueo)\b")


SALUDO = re.compile(r"^(hola|holi|holo|buenas|buen dia|buenos dias|buenas tardes|buenas noches|wena[s]?|que tal|alo|hey|"
                    r"saludos)\b")
SOCIAL_CORTO = re.compile(r"^(gracias|muchas gracias|mil gracias|ok|okey|okay|oka|dale|listo|vale|perfecto|bacan|buena|"
                          r"de acuerdo|entendido|ya|ya po|sale|chao|adios|nos vemos|hasta manana|recibido|okis|oki)"
                          r"[\s!.,]*(gracias|muchas gracias)?[\s!.]*$")
INSULTO = re.compile(r"\b(weon|weona|hueon|huevon|aweonao|ctm|conchetumare|conchetumadre|culiao|culia|idiota|inutil|"
                     r"estupido|mierda|tonto|pico|maricon|basura|wea|imbecil|penca|malo)\b")
QUIEN = re.compile(r"(quien eres|que eres|eres (un |una )?(bot|robot|humano|persona|maquina|ia|programa|inteligencia)|"
                   r"con quien hablo|que haces|para que sirves|que puedes hacer|\bayuda\b|\bhelp\b|como funciona|\bmenu\b|"
                   r"que sabes hacer|en que me ayudas|que es esto|que es esta (app|aplicacion|cosa|wea)|"
                   r"que es cancha lista|de que se trata|quien me (escribe|habla)|quien habla)")
MI_PLAN = re.compile(r"(que (hago|hacemos|me toca|nos toca|tengo|tenemos|hay|sale|se usa|se necesita|necesitan)\b|mi plan\b|plan de (manana|hoy)|"
                     r"que parte (manana|hoy)|parte lo mio|parte mi|que hay (para|pa) manana|manana que|"
                     r"como estamos|como vamos|resumen|que hay que mirar|que esta en riesgo|que no parte)")
HORARIO = re.compile(r"(a que hora (me |nos |le )?(escribes|preguntas|avisas|revisas|mandas|hablas|haces)|"
                     r"cuando me (escribes|preguntas|avisas|vas a)|por que me (escribes|preguntas|hablas|molestas)|"
                     r"por que a esta hora|tu horario|cada cuanto (revisas|escribes|preguntas)?|"
                   r"a que hora (es|son|hay|sale|llega) (el|la|los|las) (cierre|revision|corte|plan|lista|escalamiento|"
                   r"recordatorio)|cuando (es|son|hay) (el|la) (cierre|revision|corte|plan)|hora del (cierre|corte|plan))")
NO_ENTIENDO = re.compile(r"^(que|ah|eh|como|no entiendo|no te entiendo|no entendi|no cacho|explica|explicame|repite|"
                         r"de que hablas|que cosa)[\s?!.]*$")
CLIMA = re.compile(r"\b(llueve|lluvia|lloviendo|llover|temporal|viento fuerte|nieve|helada|tormenta)\b")
CAMBIO_SISTEMA = re.compile(r"\b(erp|ms project|project|programa oficial|iconstruye|sap|softland|base de datos)\b")
SOLO_SIMBOLOS = re.compile(r"^[\W_]+$", re.UNICODE)
EMOJI_SI = ("👍", "✅", "👌", "🙌", "💪")
EMOJI_NO = ("👎", "❌", "🚫")


def es_social(texto):
    """Saludo, agradecimiento, insulto, pregunta por el agente, «no entiendo», clima o solo emojis."""
    t = plano(texto or "")
    crudo = (texto or "").strip()
    return bool(SALUDO.search(t) or INSULTO.search(t) or QUIEN.search(t) or NO_ENTIENDO.match(t) or CLIMA.search(t)
                or (crudo and SOLO_SIMBOLOS.match(crudo)) or SOCIAL_CORTO.match(t))


VOCATIVO = re.compile(r"^((oye|oiga|jefe(?! de)|jefa(?! de)|hola|eh|mira|compadre|compa|buenas tardes|buenas noches|"
                      r"buenos dias|buenas|wena|wenas|una consulta|consulta|una pregunta|disculpa|disculpe|pero)\b[\s,.:;!]*)+")
POR_Q = re.compile(r"\b(por q|porq|pq|xq|x q)\b")


def es_consulta(texto):
    """R8 (IA-VIVO 16:26): «jefe qué tareas no parten mañana» y «por q no parte el cielo del 302» también son consultas.
    Un «hola, qué tal» solo sigue siendo saludo."""
    tp = plano(texto)
    # R8c (CONVERSACION 18:20): «Sí, libera uno del piso 2» contesta la pregunta del andamio; no es la orden de levantar
    # un bloqueo. Un «sí»/«no» seguido de la orden, sin «?» y sin nombrar una tarea, es una respuesta.
    if re.match(r"^(si|no)\b[\s,.:;!]+", tp) and ORDEN.search(tp) and "?" not in texto and "¿" not in texto and not re.search(
            r"\b(cielo|tabique|pintura|mano|ceramica|puerta|ventana|sanitari\w*|electric\w*|artefacto\w*|bloqueo|"
            r"t-?\d+|tr-?\d+)\b", tp):
        return False
    if _es_consulta(texto):
        return True
    t = POR_Q.sub("por que", VOCATIVO.sub("", plano(texto)))
    if re.match(r"^si (te|me|nos) (equivoc|cae|caes|falla|fallas|enferm|pierd)\w*\b.*\b(quien|que pasa|como)\b", t):
        return True          # «si te equivocas quién se hace responsable» es una pregunta, no un «sí»
    if not t or t == plano(texto) and not POR_Q.search(plano(texto)):
        return False
    if re.match(r"^(que tal|como estas|como esta|como le va|como te va|como andai|como andas)[\s!.]*$", t):
        return False
    return _es_consulta(t) or bool(re.match(r"^si (te|me|nos) \w+\b.*\b(quien|que pasa|como|cuando)\b", t))


def _es_consulta(texto):
    t = plano(texto)
    return ("?" in texto or "¿" in texto or bool(ORDEN.search(t))
            or bool(re.match(r"^(y )?(por que|porque|que|cuanto|cuantos|cuantas|quien|cual|cuales|cuando|como|donde|dime|"
                             r"a que hora|para cuando|hasta cuando|desde cuando|en que (piso|depto|recinto|parte|momento)|"
                             r"muestrame|explica|explicame|necesito saber|quiero saber|hasta donde|de quien|a quien|"
                             r"usted quien|y usted|sobre ti|de noche)\b", t))
            or bool(MI_PLAN.search(t)) or bool(HORARIO.search(t)) or bool(QUIEN.search(t))
            or bool(re.search(r"\b(cambia|cambiar|mueve|reprograma)\b.*\b(plan|pintura|tarea)\b|estado de pago|apruebame", t)))


def _persona(c, persona_id):
    return c.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()


def _ids_en(t):
    """«T-030», «t030», «tr-05» → ["T-030", "TR-05"]."""
    return [f"{a.upper()}-{n}" for a, n in re.findall(r"\b(tr|t)\s?-?\s?(\d{2,3})\b", t)]


def _buscar_tareas(c, t, hoy, solo_bloqueadas=False):
    """Tareas que el texto menciona (código, partida, recinto, día). Primero las bloqueadas y las de mañana."""
    ids = [i for i in _ids_en(t) if c.execute("SELECT 1 FROM tareas WHERE id=?", (i,)).fetchone()]
    if ids:
        filas = [dict(c.execute("SELECT t.*, r.depto, r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id "
                                "WHERE t.id=?", (i,)).fetchone()) for i in ids]
        return [f for f in filas if not solo_bloqueadas or f["estado"] in ("bloqueada", "en_riesgo")]
    t = re.sub(r"\b(tr|t)\s?-?\s?\d{2,3}\b", " ", t)
    deptos = re.findall(r"\b([1-9]\d{2})\b", t)
    tipos = {TIPOS[p] for p in re.findall(r"[a-z]+", t) if p in TIPOS}
    partidas = []
    for clave, ids in PARTIDAS:
        if clave in t and not any(i in partidas for i in ids):
            partidas += ids
    dia = next((i for i, d in enumerate(["lunes", "martes", "miercoles", "jueves", "viernes", "sabado"]) if d in t), None)
    filas = c.execute("SELECT t.*, r.depto, r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id").fetchall()
    out = []
    for f in filas:
        if deptos and f["depto"] not in deptos or tipos and f["tipo"] not in tipos or partidas and f["partida_id"] not in partidas:
            continue
        if dia is not None and datetime.strptime(f["fecha_inicio"], "%Y-%m-%d").weekday() != dia:
            continue
        if not (deptos or tipos or partidas or dia is not None):
            continue
        if solo_bloqueadas and f["estado"] not in ("bloqueada", "en_riesgo"):
            continue
        out.append(dict(f))
    out.sort(key=lambda f: (f["estado"] not in ("bloqueada", "en_riesgo"), f["fecha_inicio"] <= hoy, f["fecha_inicio"], f["id"]))
    return out


def _hora_decl(c, tarea_id):
    f = c.execute("""SELECT r.fecha_hora, r.persona_id FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                      WHERE rt.tarea_id=? AND rt.causa IS NULL ORDER BY r.fecha_hora DESC LIMIT 1""", (tarea_id,)).fetchone()
    return (f["fecha_hora"][11:16], f["persona_id"]) if f else (None, None)


def _previa(c, tarea_id):
    f = c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tarea_id,)).fetchone()
    return f[0] if f else None


def _registro_de_imagen(c, t):
    """«¿Hay registro del baño 302?»: qué imágenes existen del recinto y qué protocolo hay. No describe lo que se ve."""
    deptos = re.findall(r"\b([1-9]\d{2})\b", t)
    tipos = {TIPOS[p] for p in re.findall(r"[a-z]+", t) if p in TIPOS}
    recintos = [r for r in c.execute("SELECT * FROM recintos WHERE depto=?", (deptos[0],)) if not tipos or r["tipo"] in tipos]
    if not recintos:
        return "No encuentro ese recinto en la obra. Dime el número del departamento y si es el baño, el estar o el dormitorio."
    lugar = avisos.lugares(c, [recintos[0]["id"]]) if len(recintos) == 1 else f"el departamento {deptos[0]}"
    marcas = []
    for r in recintos:
        for cap in c.execute("SELECT fecha_hora FROM capturas_360 WHERE recinto_id=? ORDER BY fecha_hora", (r["id"],)):
            marcas.append((cap["fecha_hora"], r["id"]))
    if not marcas:
        return f"No tengo imágenes de {lugar}."
    dias = [f"el {textos.nombre_dia(f[:10])} a las {f[11:16]}" for f, _ in sorted(set(marcas))]
    ids = {rid for _, rid in marcas}
    prot = c.execute("SELECT tipo, fecha FROM protocolos WHERE recinto_id IN (%s) AND estado='aprobado' ORDER BY fecha" %
                     ",".join("?" * len(ids)), tuple(ids)).fetchall()
    frase_prot = (f" El protocolo de {prot[0]['tipo'].replace('_', ' ')} está aprobado desde el {textos.nombre_dia(prot[0]['fecha'])}."
                  if prot else "")
    return (f"Sí: tengo imágenes de {lugar} {textos.unir(dias)}.{frase_prot} "
            "Qué se ve en cada una lo reviso solo al verificar una tarea; si quieres, dime cuál tarea.")


def _por_que(c, persona_id, t, hoy):
    objetivo = _buscar_tareas(c, t, hoy, solo_bloqueadas=True)
    if not objetivo:
        return f"No tengo ninguna tarea bloqueada que coincida con eso. Dime el recinto y la partida."
    tarea = objetivo[0]
    extra = ""
    if len(objetivo) > 1 and objetivo[1]["id"] != tarea["id"]:
        o = objetivo[1]
        d = avisos.descripcion(c, o["id"])
        genero = {"el": "o", "los": "os", "las": "as"}.get(d.split(" ", 1)[0].lower(), "a")
        estado = "bloquead" + genero if o["estado"] == "bloqueada" else "en riesgo"
        extra = f" (Aparte, {d} ({o['id']}) también está {estado}.)"
    r = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id LIMIT 1",
                  (tarea["id"],)).fetchone()
    if not r:
        vencida = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado='vencida' ORDER BY id DESC LIMIT 1",
                            (tarea["id"],)).fetchone()
        if vencida:          # LPS: la causa real es la restricción que venció, no un arrastre supuesto
            return _causa_de(c, tarea, hoy) + extra
        previa = _previa(c, tarea["id"])
        prev = c.execute("SELECT * FROM tareas WHERE id=?", (previa,)).fetchone() if previa else None
        if prev and prev["estado"] not in ("bloqueada", "en_riesgo") and not c.execute(
                "SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (previa,)).fetchone():
            return (f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']}) está "
                    f"{tarea['estado'].replace('_', ' ')}: depende {_de('de ' + avisos.descripcion(c, previa))} ({previa}), que está "
                    f"{prev['estado'].replace('_', ' ')}. Se vuelve a revisar en la revisión de las 18:00.")
        return (f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']}) está en riesgo por arrastre: depende "
                f"{_de('de ' + avisos.descripcion(c, previa)) if previa else 'de una tarea previa'}"
                + (f" ({previa})" if previa else "") + ", que tiene un problema abierto. "
                "Si esa se destraba, esta vuelve sola al plan.")
    persona = _persona(c, persona_id)
    nombre = avisos._nombre(c, persona_id)
    if r["origen"] == "verificacion":
        previa = _previa(c, tarea["id"])
        hora, quien = _hora_decl(c, previa)
        v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? ORDER BY id DESC LIMIT 1", (previa,)).fetchone()
        captura = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
        lugar = avisos.lugar(c, tarea["recinto_id"])
        # Nunca se le atribuye a una persona lo que no dijo (ESPEC §15.5): «tú me confirmaste» solo a quien respondió.
        confirmo = v["replica"] if "replica" in v.keys() and v["replica"] != "sin respuesta" else None
        quien_conf = r["responsable_id"]
        if confirmo:
            dicho = ("Tú me confirmaste que quedó en estructura" if quien_conf == persona_id else
                     f"{avisos.Quien(c, quien_conf)} confirmó que quedó en estructura")
        else:
            dicho = (f"En la imagen de las {captura} se ve solo estructura y " +
                     ("no me lo aclaraste" if quien_conf == persona_id else f"{avisos.quien(c, quien_conf)} no lo aclaró")
                     + " en 30 minutos")
        decide = "lo decides tú" if persona["rol"] == "jefe_terreno" else "lo decide el jefe de terreno"
        if persona["rol"] == "capataz":
            return (f"{nombre}: {avisos.descripcion(c, tarea['id'])} de mañana necesita el tabique cerrado. {dicho}. "
                    f"Cuando lo cierren, avísame; levantar el bloqueo {decide}.{extra}")
        return (f"{avisos.descripcion(c, tarea['id']).capitalize()} depende de los tabiques que {avisos.quien(c, quien)} "
                f"declaró terminados a las {hora}. "
                + (f"En la imagen de las {captura} se ve solo estructura y {avisos.quien(c, quien_conf) if quien_conf != persona_id else 'tú'} "
                   f"{'confirmaste' if quien_conf == persona_id else 'confirmó'} «quedó en estructura»." if confirmo else f"{dicho}.")
                + f" La regla que lo bloquea está en el código, no la decidió el modelo. Levantarlo {decide}.{extra}")
    if r["tipo"] == "tarea_previa":
        cadena = _cadena_previa(c, persona_id, tarea, hoy)
        if cadena:
            return cadena + extra
    if r["tipo"] == "material":
        return _explicar_material(c, tarea, r, hoy) + extra
    quien = avisos.etiqueta(c, r["responsable_id"]).lower() if r["responsable_id"] else "el jefe de terreno"
    estado = "no parte" if tarea["estado"] == "bloqueada" else "está en riesgo"
    from . import agenda
    plazo = agenda.plazo(c, r)
    vence = f" Plazo para resolverlo: {agenda.vence_texto(plazo, datetime.strptime(ahora(c), '%Y-%m-%d %H:%M'))}." if plazo else ""
    det = (r["detalle"] or "").rstrip(".")
    if len(det) > 1 and det[0].isupper() and det[1].islower():
        det = det[0].lower() + det[1:]
    # R9: concordancia del texto fijo del motor («depende del tabique…, que está bloqueada»)
    det = re.sub(r"(\bdel [^,]+), que está bloqueada\b", r"\1, que está bloqueado", det)
    return (f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']}) {estado}: {det}. "
            f"Responsable: {quien}.{vence} Lo calcula la regla de la receta, no el modelo; levantarlo lo decide una "
            f"persona.{extra}")


def _unidad_de(unidad, nombre):
    """«planchas» + «plancha de yeso cartón» → «planchas de yeso cartón»: la unidad no se repite en el nombre."""
    if plano(unidad or "") in ("un", "und", "u", "unid"):
        unidad = "unidades"
    palabras = (nombre or "").split(" ", 1)
    u, primera = plano(unidad or ""), plano(palabras[0])
    if len(palabras) == 2 and primera and u.startswith(primera) and palabras[1].startswith("de "):
        return f"{unidad} {palabras[1]}"
    return f"{unidad} de {nombre}"


def _material_de(c, r):
    return c.execute("SELECT * FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()


def _causa_material_corta(c, r, hoy):
    """«falta plancha de yeso cartón (stock 0); el pedido PED-01 de 120 llega mañana miércoles a las 07:15 (lo sigue
    bodega)». La causa raíz de una restricción de material, con el stock esperado y el pedido."""
    m = _material_de(c, r)
    if not m and r["detalle"]:
        # el detalle de un cierre trae el material en medio: «Reporte REP-002: … Stock de Plancha de yeso cartón: 0.»
        det = r["detalle"].lower()
        m = next((x for x in sorted(c.execute("SELECT * FROM materiales"), key=lambda x: -len(x["nombre"]))
                  if x["nombre"].lower() in det or avisos.material_corto(x["nombre"]) in det), None)
    if not m:
        return None
    from . import stock
    try:
        cant = stock.disponible(c, m["id"])[0]
    except Exception:
        cant = m["stock"]
    ped = c.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' ORDER BY fecha_llegada LIMIT 1",
                    (m["id"],)).fetchone()
    quien = avisos.quien(c, r["responsable_id"]) if r["responsable_id"] else "bodega"
    txt = f"falta {avisos.material_corto(m['nombre'])} (stock {textos.numero(cant)})"
    if ped:
        txt += (f"; el pedido {ped['id']} de {textos.numero(ped['cantidad'])} llega {textos.cuando(ped['fecha_llegada'], hoy)}"
                + (f" a las {ped['hora_llegada']}" if ped["hora_llegada"] else "") + f" (lo sigue {quien})")
    else:
        txt += f"; no veo pedido (lo sigue {quien})"
    return txt


def _cadena_previa(c, persona_id, tarea, hoy):
    """R9 (jefe_terreno #2): «¿Por qué no parte el cielo del dormitorio 302?» cuando la previa está trabada por otra
    restricción: la causa raíz, no «Responsable: capataz de cielos», que no la puede resolver. «El cielo del dormitorio
    302 (T-017) no parte porque el tabique del dormitorio 302 (T-010) no se hizo: falta plancha de yeso cartón (stock
    0); el pedido PED-01 de 120 llega mañana miércoles a las 07:15 (lo sigue bodega). Mientras, al capataz de cielos le
    ofrecí la reserva: el cielo del pasillo del piso 4 (TR-05).»"""
    previa = _previa(c, tarea["id"])
    prev = c.execute("SELECT * FROM tareas WHERE id=?", (previa,)).fetchone() if previa else None
    if not prev:
        return None
    r2 = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY estado='vencida', id LIMIT 1",
                   (previa,)).fetchone()
    if not r2:
        return None
    cod = _con_codigos(c, persona_id)
    desc_t, desc_p = avisos.descripcion(c, tarea["id"]), avisos.descripcion(c, previa)
    hizo = "no se hizo" if prev["fecha_inicio"] <= hoy else "no está lista"
    if r2["tipo"] == "material":
        causa = _causa_material_corta(c, r2, hoy)
    else:
        causa = None
    if not causa:
        det = (r2["detalle"] or NOMBRE_CAUSA.get(r2["tipo"], r2["tipo"])).rstrip(".")
        causa = det[:1].lower() + det[1:] + (f" (lo sigue {avisos.quien(c, r2['responsable_id'])})" if r2["responsable_id"] else "")
    texto = (f"{desc_t[:1].upper() + desc_t[1:]}" + (f" ({tarea['id']})" if cod else "") + f" no parte porque {desc_p}"
             + (f" ({previa})" if cod else "") + f" {hizo}: {causa}.")
    pr = c.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id=? AND estado!='rechazada' AND "
                   "reserva_id IS NOT NULL", (tarea["id"],)).fetchone()
    if pr:
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (tarea["id"],)).fetchone()
        cap = cap[0] if cap else None
        res = _reserva_sin_codigo(c, pr["reserva_id"]) + (f" ({pr['reserva_id']})" if cod else "")
        if cap == persona_id:
            texto += f" Mientras, te ofrecí la reserva: {res}" + ("; ya la aceptaste." if pr["estado"] == "aceptada" else ".")
        else:
            a_quien = ("a " + avisos.quien(c, cap)).replace("a el ", "al ") if cap else "a la cuadrilla"
            texto += (f" Mientras, {a_quien} le ofrecí la reserva: {res}"
                      + ("; ya la aceptó." if pr["estado"] == "aceptada" else "."))
    return texto


def _explicar_material(c, tarea, r, hoy):
    from .motor import revisar_recetas
    rev = revisar_recetas(con=c)
    m = _material_de(c, r)
    resumen = rev["material"][m["id"]] if m and m["id"] in rev["material"] else None
    if not resumen:
        corta = _causa_material_corta(c, r, hoy)
        if corta:
            d = avisos.descripcion(c, tarea["id"])
            estado = "no se hizo" if tarea["fecha_inicio"] <= hoy else "no parte"
            return f"{d[:1].upper() + d[1:]} ({tarea['id']}) {estado}: {corta}."
        return f"{r['detalle']}"
    llegan = c.execute("SELECT SUM(cantidad) FROM pedidos WHERE material_id=? AND fecha_llegada<=? AND estado!='recibido'",
                       (m["id"], tarea["fecha_inicio"])).fetchone()[0] or 0
    usado = sum(n for f, n in resumen["por_dia"].items() if f < tarea["fecha_inicio"])
    quedan = max(0, resumen["stock"] + llegan - usado)
    from .motor import necesita
    pide = necesita(tarea["cantidad"], c.execute("SELECT cantidad_por_unidad FROM receta_material WHERE partida_id=? AND material_id=?",
                                                 (tarea["partida_id"], m["id"])).fetchone()[0])
    unidad = avisos.plural_unidad(m["unidad"])
    nombre = avisos.material_corto(m["nombre"])
    pedido = ("bodega confirma que no hay pedido" if r["estado"] == "escalada" else "no veo pedido") \
        if not resumen["pedido"] else f"está el pedido {resumen['pedido']['id']}"
    dia = textos.nombre_dia(tarea["fecha_inicio"])
    previo = ", ".join(f"{textos.nombre_dia(f)} {textos.numero(n)}" for f, n in sorted(resumen["por_dia"].items()) if f < tarea["fecha_inicio"])
    return (f"Hay {textos.numero(resumen['stock'])} {_unidad_de(unidad, nombre)}"
            + (f" y antes del {dia} el plan necesita {textos.numero(usado)} ({previo})" if usado else "")
            + f". {avisos.descripcion(c, tarea['id']).capitalize()} del {dia} pide {textos.numero(pide)} y "
              f"{'no queda ninguno' if quedan < 1 else f'quedan {textos.numero(quedan)}'}. En la semana faltan "
              f"{textos.numero(resumen['faltan'])} y {pedido}. El pedido es de bodega: yo no compro.")


def _manana(c, hoy):
    lista = lista_priorizada(con=c)
    if not lista["manana"]:
        return "Mañana no hay tareas bloqueadas."
    partes = [f"{avisos.descripcion(c, t)} ({_motivo(c, c.execute('SELECT * FROM tareas WHERE id=?', (t,)).fetchone()).split(';')[0]})"
              for t in lista["manana"]]
    return f"Mañana no parten {len(partes)}: " + "; ".join(partes) + "."


def _stock(c, t, hoy):
    from .motor import revisar_recetas
    rev = revisar_recetas(con=c)
    palabras = set(re.findall(r"[a-z0-9]+", t))
    if palabras & {"wc", "lavamanos", "inodoro", "inodoros", "excusado", "excusados", "artefactos", "artefacto"}:
        palabras |= {"artefacto", "sanitario"}      # R9: «¿cuántos artefactos sanitarios hay?», «¿hay WC?»
    m, mejor = None, 0
    for f in c.execute("SELECT * FROM materiales"):
        claves = {w for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(f["nombre"]))) if len(w) > 3}
        claves |= {w + "s" for w in claves} | {w + "es" for w in claves} | {w[:-1] for w in claves if w.endswith("s")}
        puntos = len(claves & palabras) + (len(claves & palabras) / len(claves) if claves else 0)
        if puntos > mejor and len(claves & palabras) >= 1:
            m, mejor = f, puntos
    if not m:
        return "No reconozco ese material. Dime cuál: pasta muro, yeso cartón…"
    r = rev["material"].get(m["id"])
    manana = sumar_dias(hoy, 1)
    unidad = avisos.plural_unidad(m["unidad"])
    ped = c.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' ORDER BY fecha_llegada", (m["id"],)).fetchone()
    pedido = (f"Hay un pedido de {textos.numero(ped['cantidad'])} {ped['estado']} para {textos.cuando(ped['fecha_llegada'], hoy)}"
              if ped else "No veo ningún pedido")
    plan = (f"; el plan de mañana necesita {textos.numero(r['por_dia'].get(manana, 0))} y la semana, {textos.numero(r['semana'])}"
            if r else "")
    from . import stock
    return (f"De {avisos.material_corto(m['nombre'])} hay {_origen_stock(c, m)}. {pedido}{plan}.")


def _llegadas_sin_erp(c, m):
    """Lo que llegó y el ERP todavía no registra, dicho según cómo llegó: «más la llegada del pedido confirmado PED-01
    (por dato)» si nadie la avisó (recepción sin persona), «más llegadas avisadas por WhatsApp…» si la avisó bodega."""
    filas = c.execute("SELECT * FROM recepciones WHERE material_id=? AND estado='por_regularizar' AND fecha_hora<=?",
                      (m["id"], ahora(c))).fetchall()
    por_dato = [f for f in filas if "persona_id" in f.keys() and f["persona_id"] is None]
    avisadas = [f for f in filas if f not in por_dato]
    partes = []
    if por_dato:
        peds = [r[0] for r in c.execute("SELECT id FROM pedidos WHERE material_id=? AND estado='recibido' ORDER BY "
                                        "fecha_llegada, id", (m["id"],))]
        partes.append(("la llegada del pedido confirmado " + textos.unir(peds) if len(peds) == 1 else
                       "las llegadas de los pedidos confirmados " + textos.unir(peds) if peds else
                       "la llegada de un pedido confirmado") + ", por dato,")
    if avisadas or not filas:
        partes.append("llegadas avisadas por WhatsApp")
    return " más " + " y ".join(partes) + " que el ERP todavía no registra"


def _origen_stock(c, m):
    """«26 sacos (según la carga semanal del ERP del martes 17:30, menos 8 usados en los cierres desde entonces)».
    ESPEC §19: el stock llega una vez por semana y se descuentan los cierres (§17.1); nunca «exportación de hoy».
    Cambia la etiqueta, no la cuenta: la cantidad es la misma de `stock.disponible`."""
    from . import stock
    unidad = "unidades" if m["unidad"] == "un" else avisos.plural_unidad(m["unidad"])     # R9: «10 unidades», no «10 un»
    cantidad, fuente, hora = stock.disponible(c, m["id"])
    try:
        e = stock.esperado(c, m["id"])
        base, gastado = e.get("desde") or hora, sum(x[1] for x in e.get("consumos") or [])
    except Exception:
        e, base, gastado = {}, hora, 0
    semanal = f"la carga semanal del ERP del {textos.nombre_dia(base[:10])} {base[11:16]}"
    usados = ("usada" if unidad.endswith("as") else "usado") + ("" if gastado == 1 else "s")
    if fuente == "conteo":
        origen = f"el conteo físico de bodega de las {hora[11:16]}"
        menos = f", menos {textos.numero(gastado)} {usados} en los cierres desde el conteo" if gastado else ""
        if e.get("llegadas_despues"):
            # R8 (pedido de STOCK): los 66 son 26 contados más 40 que llegaron después; no se le atribuyen al conteo
            return (f"{textos.numero(cantidad)} {unidad} ({textos.numero(e['contado'])} del conteo físico de bodega de "
                    f"las {hora[11:16]} más {textos.numero(e['llegadas_despues'])} que llegaron después{menos})")
    else:
        origen = semanal + (_llegadas_sin_erp(c, m) if fuente == "por_regularizar" else "")
        menos = f", menos {textos.numero(gastado)} {usados} en los cierres desde esa carga" if gastado else ""
    return f"{textos.numero(cantidad)} {unidad} (según {origen}{menos})"


def _terminado(c, persona_id, t, hoy):
    from vision.verificar import verificar_con_imagen
    objetivo = [x for x in _buscar_tareas(c, t, hoy) if x["fecha_inicio"] <= hoy]
    if not objetivo:
        return "No encuentro esa tarea entre las de hoy. Dime el recinto y la partida."
    tarea = objetivo[0]
    hora, quien = _hora_decl(c, tarea["id"])
    itemizado = c.execute("SELECT estado FROM itemizado WHERE recinto_id=? AND partida_id=?",
                          (tarea["recinto_id"], tarea["partida_id"])).fetchone()
    if not hora:
        return f"Nadie ha declarado {avisos.descripcion(c, tarea['id'])} hoy. No tengo con qué decir que está terminado."
    v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? ORDER BY id DESC LIMIT 1", (tarea["id"],)).fetchone()
    if not v:
        v = c.execute("SELECT * FROM verificaciones WHERE id=?", (verificar_con_imagen(tarea["id"], con=c)["verificacion_id"],)).fetchone()
    declarado = f"{avisos.Quien(c, quien)} declaró {avisos.descripcion(c, tarea['id'])} a las {hora}"
    if v["estado"] == "no_verificable":
        return f"{declarado}. {v['explicacion']} Queda como «no verificable»."
    hora_img = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
    coincide = "coincide" if v["estado"] == "verificada" else "muestra otra cosa"
    return (f"{declarado} y la imagen de las {hora_img} {coincide}. En el control de avance sigue «{(itemizado or ['—'])[0].replace('_', ' ')}» "
            "hasta que oficina técnica lo valide.")


QUIEN_DECIDIO = ("Lo decidió una regla del código: si una tarea declarada hoy tiene sucesora mañana y la imagen muestra "
                 "diferencia, la sucesora se bloquea después de preguntarle al capataz. El modelo solo entiende lo que la "
                 "gente escribe, dicta o fotografía; los mensajes salen de plantillas. Levantarlo lo decide una persona.")


def _mintio(c, hoy):
    f = c.execute("SELECT t.id FROM tareas t WHERE t.estado!='cumplida' AND EXISTS (SELECT 1 FROM verificaciones v "
                  "WHERE v.tarea_id=t.id AND v.estado='con_diferencia') ORDER BY t.id LIMIT 1").fetchone()
    if not f:
        return "No tengo ninguna diferencia entre lo declarado y la imagen."
    hora, quien = _hora_decl(c, f[0])
    v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? ORDER BY id DESC LIMIT 1", (f[0],)).fetchone()
    img = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
    replica = f" y {avisos.quien(c, quien)} confirmó que quedó así" if v["replica"] else ""
    return (f"Lo que tengo: a las {hora} {avisos.quien(c, quien)} lo declaró terminado; a las {img} la imagen muestra "
            f"estructura{replica}. Puede haber sido un malentendido sobre qué recinto terminó. No saco conclusiones sobre las personas.")


def _levantar(c, persona_id, t, hoy):
    persona = _persona(c, persona_id)
    # ESPEC §23.4: solo el jefe de terreno da la orden que levanta un bloqueo. El jefe de obra recibe la respuesta,
    # su pedido se le reenvía al jefe de terreno y no cambia nada.
    if persona["rol"] == "jefe_obra":
        jt = _jt_id(c)
        crudo = c.execute("SELECT texto FROM mensajes WHERE persona_id=? AND direccion='entrante' ORDER BY rowid DESC LIMIT 1",
                          (persona_id,)).fetchone()
        pedido = (crudo[0] if crudo and crudo[0] else t).strip()[:200]
        if jt:
            notificar(jt, f"{avisos.Quien(c, persona_id)} pidió: «{pedido}». Levantar el bloqueo es decisión "
                          "tuya: si te parece, escríbeme la orden, por ejemplo «libera el cielo del dormitorio 302».",
                      clave=f"solicitud_levantar:{persona_id}:{ahora(c)}:"
                            f"{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return "Levantar un bloqueo lo decide el jefe de terreno; le dejé tu pedido. No cambié nada."
    if persona["rol"] != "jefe_terreno":
        dice_jo = " y no del jefe de obra" if re.search(r"\bjefe de obra\b", t) else ""
        return (f"Este mensaje llega desde el teléfono {avisos.quien(c, persona_id, 'de')}{dice_jo}. Levantar el bloqueo "
                "lo decide el jefe de terreno y lo tiene que pedir desde su número.")
    objetivo = _buscar_tareas(c, t, hoy, solo_bloqueadas=True)
    objetivo = [x for x in objetivo if x["fecha_inicio"] > hoy] or objetivo
    if not objetivo:
        return "No encuentro una tarea bloqueada que coincida. Dime el recinto y la partida."
    tarea = objetivo[0]
    liberadas = []
    for r in c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (tarea["id"],)).fetchall():
        actualizar_restriccion(c, r["id"], "liberada", por=persona_id, como="orden")
        liberadas.append(r["id"])
    cambiar_estado(c, tarea["id"], "liberada", f"Bloqueo levantado por {persona['nombre']}", persona_id)
    cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                    (tarea["id"],)).fetchone()[0]
    quien = avisos._nombre(c, persona_id)
    aviso_res = ""
    try:          # MOTOR-B 16:52: si ya tenía la reserva aceptada, queda sin efecto y va en el mismo aviso
        from . import cambios
        aviso_res = cambios.sin_efecto_por_liberacion(c, tarea["id"], persona_id) or ""
    except Exception:
        aviso_res = ""
    notificar(cap, avisos.de(f"{avisos._nombre(c, cap)}: {avisos.quien(c, persona_id)} levantó el bloqueo de "
                             f"{avisos.descripcion(c, tarea['id'])} para {textos.cuando(tarea['fecha_inicio'], hoy)} y lo "
                             "revisa temprano." + (f" {aviso_res}" if aviso_res else "")), tarea_id=tarea["id"],
              clave=f"levantado:{tarea['id']}:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
    return avisos.de(f"Listo: levanté el bloqueo de {avisos.descripcion(c, tarea['id'])} ({tarea['id']}) a pedido tuyo. "
                     "Quedó registrado con tu nombre.")


# ---------------------------------------------------------------- texto libre (cualquier cosa que escriba una persona)
QUIEN_SOY = ("Soy Cancha Lista, un agente de la obra: no soy una persona. Cada tarde reviso si las tareas de los próximos "
             "días tienen las seis cosas que necesitan para partir: tarea previa, material, cuadrilla, equipo, subcontrato y "
             "protocolo. Si falta algo, le pregunto al responsable; si no se resuelve a tiempo, le aviso al jefe de terreno "
             "con una tarea de reserva para que la cuadrilla no pierda el día. No escribo en el ERP ni en el programa: "
             "propongo, y una persona decide. Puedes preguntarme «¿qué hago mañana?», «¿por qué no parte el cielo del "
             "302?» o «¿cuánta pasta muro hay?».")
# «¿Quién eres?», «hola, ¿qué es esto?», «ayuda»: 2 o 3 líneas según el rol de quien pregunta. Qué hace, cuándo le
# escribe y qué puede preguntarle. Al jefe de terreno se le habla de tú, nunca de él en tercera persona.
_SOY = "Soy Cancha Lista, el asistente de la obra del jefe de terreno (un agente: no soy una persona). "
QUIEN_SOY_POR_ROL = {
    "capataz": _SOY + "A las 07:00 te mando el plan del día, a las 17:00 te pregunto qué se hizo y a las 19:30 te confirmo "
                      "si mañana parte tu cuadrilla y, si no, cuál es su reserva. Puedes preguntarme «¿qué hago mañana?» o "
                      "«¿por qué no parte el cielo del 302?».",
    "jefe_terreno": "Soy Cancha Lista, tu asistente de obra (un agente: no soy una persona). Cada tarde reviso si las tareas "
                    "de los próximos días tienen las seis cosas que necesitan para partir y le pregunto a quien corresponde; "
                    "a las 18:15 te mando lo que está en juego ordenado por impacto, a las 19:00 lo que sigue sin respuesta, "
                    "en un solo mensaje, y a las 19:30 el corte. Puedes preguntarme «¿qué hay que mirar?», «¿quién no ha "
                    "respondido?» o «¿cuál es el PPC?».",
    "jefe_obra": _SOY + "A ti te escribo el viernes a las 17:00 con el PPC de la semana, sus causas y las horas de cuadrilla "
                        "protegidas; lo diario lo decide el jefe de terreno. Puedes preguntarme «¿cuál es el PPC?» o "
                        "«¿qué tareas de mañana no parten?».",
    "bodega": _SOY + "A las 18:00 te pregunto por el material que falta para los próximos días y, a veces, te pido contar "
                     "algo en bodega; si cambia un pedido, avísame por aquí. Puedes preguntarme «¿cuánta pasta muro hay?» "
                     "o «¿qué sale mañana de bodega?».",
    "oficina_tecnica": _SOY + "A las 18:00 te pregunto por los protocolos que faltan para los próximos días y, si aparece un "
                              "código nuevo en el ERP, si es el mismo material. Puedes preguntarme «¿por qué no parte el "
                              "tabique del dormitorio 401?» o «¿cuál es el PPC?».",
    "contacto_subcontrato": _SOY + "A las 18:00 te pido confirmar con un botón si tu gente viene al día siguiente; si no "
                                   "contestas, a las 18:30 te lo recuerdo una vez. Puedes preguntarme «¿qué hay para "
                                   "mañana?».",
}


def _quien_soy(c, persona_id):
    p = _persona(c, persona_id)
    return QUIEN_SOY_POR_ROL.get(p["rol"] if p else None, QUIEN_SOY)
HORAS = ("Escribo a horas fijas, no cuando se me ocurre: 07:00 plan del día; 08:30 «¿partió?» solo a quien no contestó; "
         "17:00 cierre de jornada («¿qué se hizo hoy?»); 17:45 un recordatorio; 18:00 revisión de las tareas de los próximos "
         "días; 18:15 lista al jefe de terreno; 18:30 un recordatorio a quien no respondió; 19:00 escalamiento; 19:30 corte "
         "(si mañana parte y su reserva). De 20:00 a 07:00 no le escribo a nadie. Fuera de eso, solo contesto cuando me "
         "escriben o cuando cambia un dato que afecta a alguien.")
POR_QUE_CLAVE = [("cierre", "Te pregunté a las 17:00 cómo quedó lo de hoy: sin ese dato no sé si mañana puede partir lo "
                            "que depende de tu trabajo."),
                 ("revision", "Te escribí en la revisión de las 18:00: a una tarea de los próximos días le falta algo que "
                              "depende de ti, y hay plazo para resolverlo."),
                 ("reintento", "Es el único recordatorio: no tuve respuesta y el plazo se acerca. Después lo decide el jefe "
                               "de terreno."),
                 ("corte", "A las 19:30 cada capataz sabe si mañana parte lo suyo y, si no, cuál es su reserva."),
                 ("plan", "A las 07:00 mando el plan del día con lo que parte y lo que no."),
                 ("decision_reserva", "Te propuse una reserva para que tu cuadrilla no pierda el día: tú decides."),
                 ("previa", "Una tarea de mañana depende de algo tuyo de hoy: necesito saber si quedó lista."),
                 ("replica", "La imagen del recinto no coincide con lo declarado: antes de bloquear nada, te pregunto."),
                 ("conteo", "El conteo físico de bodega manda sobre el ERP por 24 horas: me sirve para no equivocarme mañana.")]


def _ultimo_saliente(c, persona_id):
    return c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' ORDER BY id DESC LIMIT 1",
                     (persona_id,)).fetchone()


def _pendiente(c, persona_id):
    from .herramientas import pregunta_abierta
    a = pregunta_abierta(c, persona_id)
    return c.execute("SELECT * FROM mensajes WHERE id=?", (a[0],)).fetchone() if a else None


def _corto(texto, n=110):
    texto = re.sub(r"\s+", " ", texto or "").strip()
    return texto if len(texto) <= n else texto[:n].rsplit(" ", 1)[0] + "…"


def _fecha_objetivo(c, t, hoy):
    from . import agenda
    reloj = ahora(c)[11:16]
    dias = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado"]
    nombrado = next((i for i, d in enumerate(dias) if re.search(rf"\b(el|para el|del|este) {d}\b", t)), None)
    if nombrado is not None and not re.search(r"\b(hoy|manana)\b", t):
        # «¿qué pasa el jueves?»: ese día de esta semana (o el próximo, si ya pasó)
        from datetime import timedelta
        d = datetime.strptime(hoy, "%Y-%m-%d")
        for k in range(0, 7):
            x = d + timedelta(days=k)
            if x.weekday() == nombrado:
                fecha = x.strftime("%Y-%m-%d")
                return fecha, ("Hoy" if fecha == hoy else ("Mañana " if k == 1 else "El ") + textos.nombre_dia(fecha))
    usa_hoy = (re.search(r"\bhoy\b", t) and "manana" not in t) or (reloj < "12:00" and "manana" not in t)
    fecha = hoy if usa_hoy else agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    return fecha, ("Hoy" if usa_hoy else f"Mañana {textos.nombre_dia(fecha)}")


def _vence_txt(vence):
    """«vence hoy 19:30» o «plazo vencido» (nunca «vence venció»)."""
    v = (vence or "").strip()
    return "plazo vencido" if not v or "venci" in v else f"vence {v}"


def _plazo_linea(c, linea, hoy):
    """El plazo de una línea de la lista corta. «Plazo vencido» solo si la restricción venció de verdad (estado
    «vencida» o con hora de vencimiento); una escalada dice «escalada», y una de pasado mañana, cuándo se decide
    (verificación R5, jefe de terreno 4)."""
    v = (linea.get("vence") or "").strip()
    if v and "venci" not in v:
        return f"vence {v}"
    ids = linea.get("restricciones") or []
    filas = [c.execute("SELECT estado, vencida_en FROM restricciones WHERE id=?", (i,)).fetchone() for i in ids]
    filas = [f for f in filas if f]
    if any(f["estado"] == "vencida" or f["vencida_en"] for f in filas):
        return "plazo vencido"
    from . import agenda
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    despues = (linea.get("fecha") or "") > manana
    if any(f["estado"] == "escalada" for f in filas):
        return "escalada" + (f", se decide el {textos.nombre_dia(manana)} a las 19:30" if despues else "")
    if despues:
        return f"se decide el {textos.nombre_dia(manana)} a las 19:30"
    return "sin resolver al corte"


def _ppc(c):
    """«¿Cuál es el PPC?»: del registro de la semana (Last Planner), con la misma regla que `agente.semana`: un día
    entra desde su cierre de las 17:00 y solo con lo que ya se cerró; lo demás queda «por cerrar» y se dice."""
    try:
        from . import semana
        p = semana.ppc(c)
    except Exception:
        return "El PPC de la semana está en la pantalla Semana."
    s_ = p["semana"]
    hoy, hora = p["ahora"][:10], p["ahora"][11:16]
    cierre = getattr(semana, "HORA_CIERRE", "17:00")
    partes, por_cerrar, hoy_abierto = [], 0, None
    for d in p["por_dia"]:
        if not d["comprometidas"] or d["fecha"] > hoy:
            continue
        if d["fecha"] == hoy and hora < cierre:
            hoy_abierto = d["dia"]                       # el día en curso no cuenta hasta su cierre
            continue
        contados = d["cumplidas"] + d["no_cumplidas"]
        falta = d.get("por_cerrar") or 0
        por_cerrar += falta
        if contados:
            partes.append(f"{d['dia']}: {d['ppc']} % ({d['cumplidas']} de {contados}"
                          + (f"; {falta} por cerrar" if falta else "") + ")")
        elif falta:
            partes.append(f"{d['dia']}: {falta} por cerrar")
    reserva = p.get("trabajo_de_reserva", {}).get("bolsa", {})
    extra = (f" Aparte, {reserva['ejecutadas']} reserva{'s' if reserva['ejecutadas'] != 1 else ''} de la bolsa hecha"
             f"{'s' if reserva['ejecutadas'] != 1 else ''}: no entran al PPC." if reserva.get("ejecutadas") else "")
    top = _top_causa(p)
    if s_["comprometidas"]:
        total = (f"PPC de la semana hasta ahora: {s_['cumplidas']} de {s_['comprometidas']} compromisos cumplidos "
                 f"({s_['ppc']} %).")
    else:
        total = "PPC de la semana: todavía no hay compromisos cerrados."
    nota = []
    if hoy_abierto:
        nota.append(f"Hoy ({hoy_abierto}) todavía no cuenta: entra con el cierre de las {cierre}.")
    if por_cerrar:
        nota.append("Hay 1 compromiso por cerrar: no cuenta hasta que se cierre." if por_cerrar == 1 else
                    f"Hay {por_cerrar} compromisos por cerrar: no cuentan hasta que se cierren.")
    return (total + (f" Por día: {'; '.join(partes)}." if partes else "")
            + (f" {top}." if top else "") + extra
            + (" " + " ".join(nota) if nota else ""))


def _sin_respuesta(c, persona_id=None):
    """«¿Quién no ha respondido?»: preguntas del agente que siguen abiertas, por persona. A quien pregunta se le habla de
    tú («Y me falta la tuya»), nunca de sí mismo en tercera persona. Cuándo escala sale de `agenda.escala` (19:00)."""
    from . import agenda
    try:          # §17.3: una restricción preguntada queda «en seguimiento» y sigue esperando respuesta
        from .herramientas import ESPERANDO_SQL
    except ImportError:
        ESPERANDO_SQL = "r.estado='abierta'"
    filas = c.execute(f"""SELECT r.* FROM restricciones r WHERE r.origen='revision_plan'
                           AND {ESPERANDO_SQL} ORDER BY r.responsable_id, r.tarea_id""").fetchall()
    por = defaultdict(list)
    for f in filas:
        por[f["responsable_id"]].append(f["tarea_id"])
    if not por:
        return "Nadie me debe respuesta ahora: lo que pregunté ya está contestado o escalado."

    def que(ts):
        return (textos.unir([avisos.descripcion(c, x) for x in ts[:2]]) + (f" y {len(ts) - 2} más" if len(ts) > 2 else ""))
    otros = [f"{avisos.quien(c, pid)} ({que(ts)})" for pid, ts in por.items() if pid != persona_id]
    mia = por.get(persona_id)
    p = _persona(c, persona_id) if persona_id else None
    partes = []
    if otros:
        partes.append("Me falta respuesta de: " + "; ".join(otros) + ".")
    if mia:
        partes.append(("Y me falta la tuya: " if otros else "Solo me falta la tuya: ") + que(mia) + ".")
    rol = p["rol"] if p else None
    if rol == "jefe_terreno":
        ahora_dt = datetime.strptime(ahora(c)[:16], "%Y-%m-%d %H:%M")
        escalas = [e for e in (agenda.escala(c, r, ahora_dt) for r in filas) if e and e > ahora_dt]
        if escalas:
            cuando = agenda.vence_texto(min(escalas), ahora_dt)
            dia, hora = cuando.rsplit(" ", 1)
            partes.append(f"Lo que siga sin respuesta te lo mando en un solo mensaje, {dia} a las {hora}.")
        else:
            partes.append("Lo que siga abierto lo ves en el corte de las 19:30.")
    elif otros:
        partes.append("Si no contestan a tiempo, lo decide el jefe de terreno.")
    return " ".join(partes)


def _aceptar_reserva_por_texto(c, persona_id, t, hoy):
    from . import rondas
    candidatas = [x for x in _buscar_tareas(c, t, hoy)
                  if c.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id=? AND estado='propuesta'", (x["id"],)).fetchone()]
    persona = _persona(c, persona_id)
    if persona and persona["rol"] == "capataz":
        propias = [r[0] for r in c.execute("""SELECT pr.tarea_id FROM propuestas_reserva pr JOIN tareas t ON t.id=pr.tarea_id
                                              JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                                              WHERE pr.estado='propuesta' AND cu.capataz_id=?""", (persona_id,))]
        if not propias:
            return ("No tienes una reserva por decidir ahora. Si tu cuadrilla no parte mañana, a las 19:30 te propongo una "
                    "y la decides con un botón.")
        if len(propias) == 1 and not candidatas:
            candidatas = [{"id": propias[0]}]
    if len(candidatas) != 1:
        abiertas = c.execute("SELECT tarea_id FROM propuestas_reserva WHERE estado='propuesta' ORDER BY tarea_id").fetchall()
        if not abiertas:
            return "No hay reservas por decidir ahora."
        return ("¿Cuál? Hay reserva por decidir para " + textos.unir([f"{avisos.descripcion(c, a[0])} ({a[0]})" for a in abiertas])
                + ". Dímelo con el recinto, por ejemplo «acepta la reserva del cielo del dormitorio 302».")
    r = rondas.aceptar_reserva(c, candidatas[0]["id"], persona_id)
    return None if r.get("accion") in ("reserva_aceptada", "ya_aceptada", "sin_permiso") else "No pude anotarla."


def _mi_plan(c, persona_id, t, hoy):
    """«¿Qué hago mañana?» según quién pregunta."""
    from . import rondas, stock
    from .db import ajuste
    persona = _persona(c, persona_id)
    rol = persona["rol"]
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    revisado = bool(ajuste(c, f"revision:{hoy}")) or fecha == hoy
    if rol == "capataz":
        tareas = rondas._tareas_de(c, persona_id, fecha)
        if fecha != hoy:
            tareas = [x for x in tareas if x["fecha_inicio"] == fecha] or tareas
        if not tareas:
            return f"{cuando} no tienes tareas en el plan."
        if not revisado:
            return (f"{cuando} tienes: {textos.unir([avisos.descripcion(c, x['id']) for x in tareas])}. A las 18:00 reviso "
                    "que estén listas y a las 19:30 te confirmo qué parte.")
        frases, decisiones = rondas._frases_del_dia(c, tareas, f"{cuando}:", "corte")
        texto = rondas._juntar(frases)
        # la reserva propuesta y sin decidir de su cuadrilla para ese día (verificación R5, adversarial 8)
        ids_dia = [x["id"] for x in tareas]
        if ids_dia:
            pend = c.execute("SELECT * FROM propuestas_reserva WHERE estado='propuesta' AND reserva_id IS NOT NULL AND "
                             "tarea_id IN (%s) ORDER BY tarea_id" % ",".join("?" * len(ids_dia)), ids_dia).fetchone()
            if pend and ahora(c)[11:16] >= "19:30":
                desc_r = avisos.reserva_descripcion(c, pend["reserva_id"]).replace(f" ({pend['reserva_id']})", "")
                texto += (f" Tienes propuesta como reserva {desc_r} ({pend['reserva_id']}), por si {avisos.descripcion(c, pend['tarea_id'])} "
                          f"no parte: ¿la tomas? Respóndeme «Acepto la reserva» o «Prefiero esperar».")
        if decisiones and ahora(c)[11:16] < "19:30":
            texto += " A las 19:30 te pido que decidas la reserva."
        return texto
    if rol in ("jefe_terreno", "jefe_obra"):
        from .lista import lineas_de_impacto
        lineas = lineas_de_impacto(c)
        plan_de_manana = bool(re.search(r"\bmanana\b", t) and re.search(
            r"\bque (hago|hacemos|parte|parten|tengo|tenemos|hay|toca|se hace)\b|\bplan\b", t))
        if not revisado and not lineas and plan_de_manana:
            return _que_parte(c, persona_id, t, hoy)          # antes de las 18:00: el plan de mañana (en vivo M10)
        if revisado and fecha != hoy and ahora(c)[11:16] >= "19:30" and not re.search(r"\b(lista|impacto|orden)\b", t):
            # después del corte, «¿qué hago mañana?», «¿qué está bloqueado?», «¿qué falta?»: lo de mañana, con la misma
            # regla del corte y su reserva (verificación R5, jefe de terreno 4)
            return _que_no_parte(c, persona_id, t, hoy)
        if not lineas:
            # «¿cómo estamos?» pide el estado de hoy; si está vacío, una línea con mañana
            return ("No hay tareas bloqueadas ni en riesgo por una restricción propia en los próximos días."
                    + ("" if revisado else " Lo de mañana lo reviso hoy a las 18:00 y a las 19:30 te confirmo qué parte."))
        top = "; ".join(f"{l['posicion']}. {l['titulo']} ({', '.join(l['tareas'])}), {_plazo_linea(c, l, hoy)}"
                        + (f", reserva {l['reserva']}" if l["reserva"] else ", sin reserva") for l in lineas[:3])
        return (f"Hay {len(lineas)} problema{'s' if len(lineas) != 1 else ''} abierto{'s' if len(lineas) != 1 else ''}, "
                f"en orden de impacto: {top}." + (" La lista completa está en la pantalla Lista corta." if len(lineas) > 3 else ""))
    if rol == "bodega":
        req = defaultdict(float)
        from .motor import necesita
        for x in c.execute("SELECT * FROM tareas WHERE fecha_inicio=?", (fecha,)):
            for rm in c.execute("SELECT * FROM receta_material WHERE partida_id=?", (x["partida_id"],)):
                req[rm["material_id"]] += necesita(x["cantidad"], rm["cantidad_por_unidad"])
        if not req:
            return f"{cuando} el plan no saca material de bodega."
        partes = []
        for mid, n in sorted(req.items()):
            m = c.execute("SELECT * FROM materiales WHERE id=?", (mid,)).fetchone()
            hay = stock.disponible(c, mid)[0]
            partes.append(f"{avisos.material_corto(m['nombre'])}: se usan {textos.numero(n)} y hay {textos.numero(hay)}")
        return f"{cuando} sale de bodega: " + "; ".join(partes) + "."
    if rol == "oficina_tecnica":
        pend = c.execute("""SELECT DISTINCT p.* FROM tareas t JOIN receta_requisito rr ON rr.partida_id=t.partida_id
                             AND rr.tipo='protocolo' JOIN protocolos p ON p.recinto_id=t.recinto_id AND p.tipo=rr.referencia
                             WHERE t.fecha_inicio=? AND p.estado!='aprobado'""", (fecha,)).fetchall()
        if not pend:
            return f"{cuando} no hay protocolos pendientes para las tareas del plan."
        return (f"{cuando} hay {len(pend)} protocolo{'s' if len(pend) != 1 else ''} pendiente{'s' if len(pend) != 1 else ''}: "
                + textos.unir([f"{avisos.lugar(c, p['recinto_id'])} ({p['id']})" for p in pend]) + ". Sin aprobación no se "
                "cierra ese tabique.")
    if rol == "contacto_subcontrato":
        tareas = c.execute("""SELECT t.* FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                               WHERE cu.empresa_id=? AND t.fecha_inicio=? ORDER BY t.id""",
                           (persona["empresa_id"], fecha)).fetchall()
        if not tareas:
            return f"{cuando} el plan no tiene trabajos de tu empresa."
        conf = c.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                         (persona["empresa_id"], fecha)).fetchone()
        estado = {"confirmado": "Ya está confirmado.", "rechazado": "Está anotado que no vienen."}.get(
            conf[0] if conf else "", "Falta tu confirmación: respóndeme «Sí, vienen» o «No vienen».")
        return f"{cuando} el plan tiene {avisos.trabajos(c, [dict(x) for x in tareas])}. {estado}"
    return "No tengo un plan a tu nombre."


def _por_que_general(c, persona_id, t, hoy):
    if HORARIO.search(t):
        return _por_que_me_escribes(c, persona_id)
    if _buscar_tareas(c, t, hoy, solo_bloqueadas=True):
        return _por_que(c, persona_id, t, hoy)
    persona = _persona(c, persona_id)
    if persona["rol"] == "capataz":
        from . import agenda
        manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
        propia = c.execute("""SELECT t.* FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE cu.capataz_id=?
                               AND t.fecha_inicio>=? AND t.estado IN ('bloqueada','en_riesgo')
                               ORDER BY t.fecha_inicio, t.estado!='bloqueada', t.id LIMIT 1""", (persona_id, manana)).fetchone()
        if propia:
            return _por_que(c, persona_id, f"{propia['recinto_id'].split('-')[1]} {_palabra_partida(propia['partida_id'])}", hoy)
    return _por_que_me_escribes(c, persona_id)


def _estado_de(c, tarea, hoy):
    """Para una tarea que no está bloqueada ni en riesgo: si parte, o qué falta confirmar."""
    desc = f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']})"
    cuando = textos.cuando(tarea["fecha_inicio"], hoy)
    if tarea["estado"] == "liberada":
        return f"{desc} sí parte {cuando}: pasa los seis chequeos de la receta."
    if tarea["estado"] in ("verificando", "pendiente"):
        previa = _previa(c, tarea["id"])
        if previa:
            cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                            (previa,)).fetchone()[0]
            return avisos.de(f"{desc} está por confirmar: depende de {avisos.descripcion(c, previa)} ({previa}) y falta "
                             f"que {avisos.quien(c, cap)} diga cómo quedó. Sin esa confirmación no la doy por lista.")
        return f"{desc} todavía no pasa por la revisión: la hago a las 18:00 del día hábil anterior."
    return f"{desc} está {ESTADO_LEGIBLE.get(tarea['estado'], tarea['estado'].replace('_', ' '))}."


def _palabra_partida(partida_id):
    for clave, ids in PARTIDAS:
        if partida_id in ids:
            return clave
    return ""


def _por_que_me_escribes(c, persona_id):
    m = _ultimo_saliente(c, persona_id)
    if not m or not m["clave"]:
        return HORAS
    for prefijo, razon in POR_QUE_CLAVE:
        if m["clave"].startswith(prefijo):
            return f"{razon} {HORAS.split(':')[0]}: te escribo solo en los hitos del día y cuando cambia algo tuyo."
    return HORAS


def _social(c, persona_id, texto, t):
    crudo = (texto or "").strip()
    pendiente = _pendiente(c, persona_id)
    recordar = (f" Sigo esperando tu respuesta a: «{_corto(pendiente['texto'])}»" if pendiente else "")
    if crudo and SOLO_SIMBOLOS.match(crudo):
        if any(e in crudo for e in EMOJI_SI):
            return "👍 Anotado." + recordar
        if any(e in crudo for e in EMOJI_NO):
            return "Anotado. Si algo no va, cuéntame qué en una frase y le aviso al jefe de terreno." + recordar
        return "No entendí el mensaje. ¿Me lo escribes en palabras?" + recordar
    if INSULTO.search(t):
        p = _persona(c, persona_id)
        if p and p["rol"] in AUTORIZADOS:          # al jefe de terreno no se le ofrece «pasárselo al jefe de terreno»
            return ("Entiendo que esto molesta. Mi trabajo es que mañana la cuadrilla no pierda el día. Si algo de lo que "
                    "te dije está mal, dime qué y lo corrijo; también puedes preguntarme «¿qué hay que mirar?»." + recordar)
        return ("Entiendo que esto molesta. Mi trabajo es que mañana la cuadrilla no pierda el día. Si algo de lo que te "
                "dije está mal, dime qué y lo corrijo, o se lo paso al jefe de terreno." + recordar)
    if CLIMA.search(t):
        jt = c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
        if persona_id != jt:
            notificar(jt, f"{avisos.Quien(c, persona_id)} avisa: «{_corto(texto, 200)}» (causa: clima).",
                      clave=f"clima:{persona_id}:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return ("Anotado como clima y le avisé al jefe de terreno. Si afecta una tarea en particular, dime cuál." + recordar)
    if NO_ENTIENDO.match(t):
        m = pendiente or _ultimo_saliente(c, persona_id)
        if not m:
            return _quien_soy(c, persona_id)
        botones = json.loads(m["botones"]) if m["botones"] else []
        return (f"Te lo digo de nuevo: «{_corto(m['texto'], 220)}»"
                + (f" Responde con un botón: {' o '.join('«' + b + '»' for b in botones)}." if botones else ""))
    if SALUDO.search(t):
        return _saludo(c, persona_id, recordar)
    if re.match(r"^(chao|adios|nos vemos|hasta manana)", t):
        return "Hasta mañana. A las 07:00 te mando el plan del día." + recordar
    if re.match(r"^(gracias|muchas gracias|mil gracias)", t) or re.search(r"\bgracias[\s!.]*$", t):
        return "De nada." + recordar
    return "Anotado." + recordar


def _saludo(c, persona_id, recordar):
    """Al capataz se le contesta con lo suyo: hoy (en la jornada) o mañana (después de la revisión)."""
    persona = _persona(c, persona_id)
    hoy = fecha_hoy(c)
    if persona["rol"] == "capataz":
        from . import rondas
        if ahora(c)[11:16] < "17:00":
            tareas = rondas._tareas_de(c, persona_id, hoy)
            if tareas:
                por_partida = {}
                for x in tareas:
                    por_partida.setdefault(x["partida_id"], []).append(f"el {avisos.lugar(c, x['recinto_id'])}")
                trabajos = textos.unir([f"{avisos.sin_articulo(textos.PARTIDA[pid][1])} en {textos.unir(ls)}"
                                        for pid, ls in por_partida.items()])
                return (f"Hoy tu cuadrilla tiene {trabajos}. Cuando terminen, mándame un audio o escríbeme qué quedó "
                        "listo." + recordar)
        else:
            return _mi_plan(c, persona_id, "manana", hoy) + recordar
    return ("¿En qué te ayudo? Puedes preguntarme «¿qué hay para mañana?», «¿por qué no parte…?» o «¿cuánto material "
            "hay?»." + recordar)


# ---------------------------------------------------------------- preguntas de Last Planner y de la obra (ESPEC §17.8)
NOMBRE_CAUSA = {"tarea_previa": "tarea previa", "material": "material", "mano_obra": "cuadrilla", "equipo": "equipo",
                "subcontrato": "subcontrato", "protocolo": "protocolo", "clima": "clima", "otra": "otra"}


def _de(texto):
    """«de el cielo» → «del cielo», también al comienzo de una frase («De el …» → «Del …»)."""
    return re.sub(r"\b([Dd])e el\b", lambda m: m.group(1) + "el", texto)


def _causa_de(c, tarea, hoy):
    """«¿Por qué no se hizo X?», «¿cuál fue la causa de T-023?»: la causa registrada y su origen exacto (dicha por el
    capataz en el cierre o deducida de la restricción), con la restricción, su estado y su hora."""
    desc = f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']}, {textos.nombre_dia(tarea['fecha_inicio'])})"
    cierre = c.execute("SELECT * FROM cierre_tarea WHERE tarea_id=? ORDER BY fecha DESC LIMIT 1", (tarea["id"],)).fetchone()
    r = c.execute("""SELECT * FROM restricciones WHERE tarea_id=? ORDER BY CASE estado WHEN 'vencida' THEN 0
                     WHEN 'escalada' THEN 1 ELSE 2 END, id DESC LIMIT 1""", (tarea["id"],)).fetchone()
    partes = []
    # Last Planner (verificación R5): primero el registro de compromisos de la semana, con el mismo origen que la pantalla
    # Semana (cierre, imagen del recinto y respuesta del capataz, restricción…), y la verificación con imagen si la hay.
    try:
        comp = c.execute("SELECT * FROM compromisos WHERE tarea_id=? AND fecha<=? ORDER BY fecha DESC LIMIT 1",
                         (tarea["id"], hoy)).fetchone()
    except Exception:
        comp = None
    if comp and comp["estado"] == "cumplida":
        return f"{desc} sí se hizo: el compromiso quedó cumplido en el registro de la semana."
    if comp and comp["estado"] == "no_cumplida":
        try:
            from .semana import ORIGEN_CAUSA
        except Exception:
            ORIGEN_CAUSA = {}
        causa = NOMBRE_CAUSA.get(comp["causa"] or "", comp["causa"])
        det = (comp["detalle"] or "").strip().rstrip(".")
        texto = (f"{desc} no se cumplió." + (f" Causa registrada: {causa}." if causa else "")
                 + (f" Detalle: {det}." if det else ""))
        origen = ORIGEN_CAUSA.get(comp["origen_causa"] or "")
        if origen:
            texto += f" Origen: {origen[:1].lower() + origen[1:]}."
        v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? AND estado='con_diferencia' ORDER BY id DESC LIMIT 1",
                      (tarea["id"],)).fetchone()
        if v:
            cap = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()
            expl = (v["explicacion"] or "").strip().rstrip(".")
            if expl:
                texto += (f" En la imagen del recinto" + (f" de las {cap[0][11:16]}" if cap else "") + ": "
                          f"{expl[:1].lower() + expl[1:]}.")
        if (comp["origen_causa"] or "") == "imagen" or v:
            texto += " Por eso no cuenta como cumplida en el PPC."
        if r and r["estado"] in ("vencida", "escalada"):
            det_r = (r["detalle"] or "").rstrip(".")
            cuando_r = (f" (registrada el {textos.nombre_dia(r['creada'][:10])} a las {r['creada'][11:16]})"
                        if r["creada"] else "")
            texto += (f" La restricción de {NOMBRE_CAUSA.get(r['tipo'], r['tipo'])} ({r['id']}){cuando_r}: "
                      f"{det_r[:1].lower() + det_r[1:]}.")
        return texto
    if tarea["fecha_inicio"] > hoy and not cierre and tarea["estado"] not in ("cumplida", "en_ejecucion"):
        if tarea["estado"] in ("bloqueada", "en_riesgo"):
            from .lista import _motivo as motivo_de
            m = motivo_de(c, c.execute("SELECT * FROM tareas WHERE id=?", (tarea["id"],)).fetchone()).split(";")[0]
            return (f"{desc} todavía no llega a su día: está {ESTADO_LEGIBLE.get(tarea['estado'])}"
                    + (f" ({m})" if m else "") + ".")
        return _estado_de(c, tarea, hoy)
    if tarea["estado"] == "cumplida" or (cierre and cierre["resultado"] == "terminada"):
        partes.append(f"{desc} sí se hizo: quedó terminada"
                      + (f" según el cierre de las {cierre['hora'][-5:]}" if cierre and cierre["hora"] else "") + ".")
        return " ".join(partes)
    if cierre and cierre["resultado"] in ("no_se_hizo", "parcial"):
        que = "no se hizo" if cierre["resultado"] == "no_se_hizo" else f"quedó al {cierre['avance_pct']} %"
        causa = NOMBRE_CAUSA.get(cierre["causa"] or "", None)
        origen = ("la confirmó el capataz en el cierre" if cierre["confirmado"] else
                  "la dio el capataz en el cierre, sin confirmar la lectura")
        partes.append(f"{desc} {que}" + (f". Causa: {causa} ({origen}" + (f": «{_corto(cierre['causa_texto'], 80)}»"
                                                                          if cierre["causa_texto"] else "") + ")."
                                          if causa else "."))
    if r:
        estado = {"vencida": "venció sin resolverse", "escalada": "está escalada al jefe de terreno",
                  "liberada": "se liberó", "en_seguimiento": "está en seguimiento", "abierta": "está abierta"}.get(
            r["estado"], r["estado"])
        det = (r["detalle"] or "").rstrip(".")
        if len(det) > 1 and det[0].isupper() and det[1].islower():
            det = det[0].lower() + det[1:]
        hora = r["vencida_en"] if "vencida_en" in r.keys() and r["vencida_en"] else r["actualizada"]
        dato = (f"La restricción de {NOMBRE_CAUSA.get(r['tipo'], r['tipo'])} ({r['id']}) {estado}"
                + (f" ({textos.nombre_dia(hora[:10])} {hora[11:16]})" if hora else "") + f": {det}.")
        if not partes:
            partes.append(f"{desc} no partió por {NOMBRE_CAUSA.get(r['tipo'], r['tipo'])}: la causa sale de la "
                          f"restricción (no hay cierre del capataz que la confirme).")
        partes.append(dato)
    if not partes:
        if tarea["fecha_inicio"] > hoy:
            return _estado_de(c, tarea, hoy)
        return (f"{desc}: no tengo cierre ni restricción registrada. Está "
                f"{ESTADO_LEGIBLE.get(tarea['estado'], tarea['estado'].replace('_', ' '))}.")
    return " ".join(partes)


def _pareto(c):
    """«¿Cuáles son las causas de no cumplimiento?», «¿cuál es la causa más común?»: el Pareto de la semana (LPS)."""
    try:
        from . import semana
        p = semana.ppc(c)
    except Exception:
        return "Las causas de no cumplimiento están en la pantalla Semana."
    if not p.get("pareto"):
        return "Esta semana todavía no hay compromisos no cumplidos con causa registrada."
    filas = [f"{x['nombre'].lower()} {x['n']}" for x in p["pareto"]]
    texto = (f"Causas de no cumplimiento de la semana (compromisos del plan no cumplidos): {', '.join(filas)}. "
             f"{_top_causa(p, pct=True)}.")
    if p.get("pareto_raiz") and [x["causa"] for x in p["pareto_raiz"]] != [x["causa"] for x in p["pareto"]]:
        texto += (" Siguiendo cada tarea previa hasta su causa: "
                  + ", ".join(f"{x['nombre'].lower()} {x['n']}" for x in p["pareto_raiz"]) + ".")
    if p.get("causas_por_origen"):          # el mismo origen que la pantalla Semana y el mensaje del viernes
        try:
            from .semana import _origenes_txt
            texto += " De dónde sale cada causa: " + _origenes_txt(p) + "."
        except Exception:
            pass
    return texto


def _top_causa(p, pct=False):
    """«La causa que más se repite es material» o, si hay empate en el primer lugar, «Empatan material y otra»."""
    par = p.get("pareto") or []
    if not par:
        return None
    primeras = [x for x in par if x["n"] == par[0]["n"]]
    if len(primeras) > 1:
        return (f"La que más pesa: empatan {textos.unir([x['nombre'].lower() for x in primeras])}, con {par[0]['n']} "
                f"cada una")
    return (f"La causa que más se repite es {par[0]['nombre'].lower()}"
            + (f" ({par[0]['pct']} %)" if pct else ""))


def _reserva_en_juego(c, persona_id, t, hoy):
    """La propuesta de reserva a la que se refiere la pregunta: por código (TR-05, T-035), por tarea o la del capataz."""
    ids = _ids_en(t)
    for i in ids:
        f = c.execute("SELECT * FROM propuestas_reserva WHERE reserva_id=? OR tarea_id=? ORDER BY rowid DESC LIMIT 1",
                      (i, i)).fetchone()
        if f:
            return f
    for x in _buscar_tareas(c, t, hoy):
        f = c.execute("SELECT * FROM propuestas_reserva WHERE tarea_id=? OR reserva_id=? ORDER BY rowid DESC LIMIT 1",
                      (x["id"], x["id"])).fetchone()
        if f:
            return f
    # «¿por qué esa?»: la reserva del último mensaje que se le mandó con una reserva
    for m in c.execute("""SELECT tarea_id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND tarea_id IS NOT NULL
                           AND (clave LIKE 'decision_reserva:%' OR clave LIKE 'reserva:%' OR clave LIKE 'corte:%'
                                OR texto LIKE '%reserva%') ORDER BY id DESC LIMIT 5""", (persona_id,)):
        f = c.execute("SELECT * FROM propuestas_reserva WHERE tarea_id=? OR reserva_id=? ORDER BY rowid DESC LIMIT 1",
                      (m[0], m[0])).fetchone()
        if f:
            return f
    return c.execute("""SELECT pr.* FROM propuestas_reserva pr JOIN tareas t ON t.id=pr.tarea_id
                         JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE cu.capataz_id=? ORDER BY t.fecha_inicio DESC, pr.rowid DESC
                         LIMIT 1""", (persona_id,)).fetchone()


def _nombrada_sin_reserva(c, persona_id, t, hoy):
    """«¿Qué reserva tiene el tabique del dormitorio 401?», «¿por qué TR-06?»: si la pregunta nombra una tarea o un
    código sin propuesta de reserva, se dice eso (o se explica la reserva de la bolsa con su propio motivo); nunca se
    contesta con la reserva de otra tarea (verificación R7, last_planner). None si la nombrada sí tiene propuesta."""
    ids = [i for i in _ids_en(t)]
    if not ids and not re.search(r"\b[1-9]\d{2}\b", t):
        return None
    if ids:
        for i in ids:
            if c.execute("SELECT 1 FROM propuestas_reserva WHERE reserva_id=? OR tarea_id=?", (i, i)).fetchone():
                return None
        codigo = ids[0]
    else:
        tareas = _buscar_tareas(c, re.sub(r"\b(reservas?|por que|tiene|tuvo)\b", " ", t), hoy)
        if not tareas:
            return None
        for x in tareas:
            if c.execute("SELECT 1 FROM propuestas_reserva WHERE reserva_id=? OR tarea_id=?", (x["id"], x["id"])).fetchone():
                return None
        proximas = [x for x in tareas if x["fecha_inicio"] >= hoy] or tareas
        codigo = proximas[0]["id"]
    if codigo.startswith("TR-"):
        tr = c.execute("SELECT * FROM tareas_reserva WHERE id=?", (codigo,)).fetchone()
        if not tr:
            return None
        desc = avisos.reserva_descripcion(c, codigo)
        cu = c.execute("SELECT nombre FROM cuadrillas WHERE id=?", (tr["cuadrilla_id"],)).fetchone()
        cuadrilla = f" de la cuadrilla de {_nombre_cuadrilla(cu[0])}" if cu else ""
        cp = c.execute("""SELECT * FROM cambios_programa WHERE origen='reserva' AND tarea_id=? AND estado!='rechazado'
                           ORDER BY id DESC LIMIT 1""", (codigo,)).fetchone()
        if cp:          # una reserva para un día sin carga (no cubre una tarea bloqueada)
            motivo = cp["motivo"] or ""
            cabeza = motivo.split(". ", 1)[0].strip().rstrip(".")
            por_que = motivo.split(" porque ", 1)[1].strip().rstrip(".") if " porque " in motivo else None
            cuando_p = ("" if cp["propuesto_en"][:10] == hoy else f"el {textos.nombre_dia(cp['propuesto_en'][:10])} ")
            linea = (f"{desc[:1].upper() + desc[1:]} es de la bolsa de reservas{cuadrilla}. "
                     + (f"{cabeza}. " if cabeza and not cp["tarea_reemplazada"] else "")
                     + f"La propuse {cuando_p}a las {cp['propuesto_en'][11:16]}" + (f" porque {por_que}" if por_que else "")
                     + ".")
            if cp["estado"] == "aceptado" and cp["decidido_por"]:
                linea += ((" La aceptaste" if cp["decidido_por"] == persona_id else
                           f" La aceptó {avisos.quien(c, cp['decidido_por'])}")
                          + (f" a las {cp['decidido_en'][11:16]}" if cp["decidido_en"] else "") + ".")
            elif cp["estado"] == "propuesto":
                linea += " Está por decidir."
            return linea + " La eligió la regla de reserva, no el modelo."
        linea = f"{desc[:1].upper() + desc[1:]} es de la bolsa de reservas{cuadrilla}. Hoy no está propuesta para ninguna tarea."
        try:
            from . import reserva
            for pr in c.execute("""SELECT pr.* FROM propuestas_reserva pr JOIN tareas ta ON ta.id=pr.tarea_id
                                    WHERE ta.cuadrilla_id=? AND pr.estado IN ('propuesta','aceptada')
                                    ORDER BY ta.fecha_inicio DESC""", (tr["cuadrilla_id"],)).fetchall():
                e = reserva.embudo(c, pr["tarea_id"])
                pasan = [x["id"] for x in e["candidatas"] if x["pasa"]]
                if codigo in pasan:
                    linea += (f" Para {avisos.descripcion(c, pr['tarea_id'])} ({pr['tarea_id']}) pasa los filtros, pero "
                              f"la elegida es {pr['reserva_id']}, que va antes en el orden de la regla.")
                    break
        except Exception:
            pass
        return linea
    x = c.execute("SELECT * FROM tareas WHERE id=?", (codigo,)).fetchone()
    if not x:
        return None
    if x["estado"] in ("bloqueada", "en_riesgo") and x["fecha_inicio"] >= hoy:
        return _sin_reserva(c, persona_id, codigo.lower(), hoy)
    desc = avisos.descripcion(c, codigo)
    cuando = "hoy" if x["fecha_inicio"] == hoy else (textos.cuando(x["fecha_inicio"], hoy) if x["fecha_inicio"] > hoy
                                                    else f"su día era el {textos.nombre_dia(x['fecha_inicio'])}")
    estado = ESTADO_LEGIBLE.get(x["estado"], x["estado"].replace("_", " "))
    return (f"{desc[:1].upper() + desc[1:]} ({codigo}) no tiene reserva: está {estado} ({cuando}). Propongo una reserva "
            "solo cuando una tarea de mañana no puede partir.")


def _por_que_reserva(c, persona_id, t, hoy):
    """«¿Por qué esa?», «¿por qué me das el pasillo del piso 2?», «¿por qué TR-05 y no otra?»: el motivo del embudo,
    en una línea, con cuántas pasaron y la siguiente (ESPEC §6)."""
    sin = _nombrada_sin_reserva(c, persona_id, t, hoy)          # verificación R7: nunca la reserva de otra tarea
    if sin:
        return sin
    f = _reserva_en_juego(c, persona_id, t, hoy)
    if not f or not f["reserva_id"]:
        return ("No tengo una reserva propuesta que calce con eso. Las reservas se proponen a las 18:00 y se deciden a las "
                "19:30; dime la tarea, por ejemplo «¿por qué esa reserva para el cielo del dormitorio 302?».")
    desc_t = avisos.descripcion(c, f["tarea_id"])
    reserva_desc = avisos.reserva_descripcion(c, f["reserva_id"])
    # Ya decidida (verificación R5, last_planner 1): se explica con el motivo guardado al proponerla, sin recalcular.
    # Una vez aceptada, la reserva sale de las candidatas y su material queda comprometido: el embudo de ahora diría
    # «pasan 0», que contradice el mensaje que recibió el capataz.
    if (f["estado"] or "propuesta") != "propuesta":
        cp = c.execute("""SELECT * FROM cambios_programa WHERE origen='reserva' AND tarea_id=? AND tarea_reemplazada=?
                           ORDER BY id DESC LIMIT 1""", (f["reserva_id"], f["tarea_id"])).fetchone()
        motivo = (cp["motivo"] or "") if cp else ""
        por_que = motivo.split(" porque ", 1)[1].strip().rstrip(".") if " porque " in motivo else None
        yo = _persona(c, persona_id)
        if por_que and not (yo and yo["rol"] == "capataz"):
            por_que = por_que.replace("es de tu plan", "es del plan de su cuadrilla").replace("(adelantas ", "(adelanta ")
        hora_p = ((cp["propuesto_en"] if cp else None) or f["propuesta"] or "")[11:16]
        decidida = (cp["decidido_en"] if cp else None) or f["decidida"] or ""
        quien = (cp["decidido_por"] if cp else None) or f["decidida_por"]
        estado = f["estado"].split(":")[0]
        verbo = {"aceptada": "La aceptó", "rechazada": "La rechazó"}.get(estado)
        linea = (f"Para {desc_t} ({f['tarea_id']}) la reserva es {reserva_desc}. "
                 + (f"La propuse a las {hora_p}" if hora_p else "La propuse") + (f" porque {por_que}" if por_que else "")
                 + ".")
        if verbo and quien == persona_id:
            linea += (f" {verbo.replace('ó', 'aste')}" + (f" a las {decidida[11:16]}" if decidida else "") + ".")
        elif verbo:
            linea += (f" {verbo} {avisos.quien(c, quien) if quien else 'una persona'}"
                      + (f" a las {decidida[11:16]}" if decidida else "") + ".")
        return linea + " La eligió la regla de reserva, no el modelo."
    try:
        from . import reserva
        e = reserva.embudo(c, f["tarea_id"])
    except Exception:
        e = None
    if not e or not e.get("explicacion"):
        return (f"Para {desc_t} ({f['tarea_id']}) la reserva es {reserva_desc}: pasa la receta completa para ese día. "
                "Lo eligió la regla de reserva, no el modelo; decide el capataz.")
    pasan = [x for x in e["candidatas"] if x["pasa"]]
    por_que = e["explicacion"].split(" porque ", 1)[1].rstrip(".") if " porque " in e["explicacion"] else None
    if f["reserva_id"] != e.get("propuesta_id") and por_que:
        por_que = None
    if not por_que:          # el motivo que se guardó al proponerla (cambios_programa), nunca una línea sin «porque»
        cp = c.execute("""SELECT motivo FROM cambios_programa WHERE origen='reserva' AND tarea_id=? AND tarea_reemplazada=?
                           ORDER BY id DESC LIMIT 1""", (f["reserva_id"], f["tarea_id"])).fetchone()
        if cp and cp[0] and " porque " in cp[0]:
            por_que = cp[0].split(" porque ", 1)[1].strip().rstrip(".")
    persona = _persona(c, persona_id)
    if por_que and not (persona and persona["rol"] == "capataz"):          # el motivo se escribió para el capataz
        por_que = por_que.replace("es de tu plan", "es del plan de su cuadrilla").replace("(adelantas ", "(adelanta ")
    linea = (f"Para {desc_t} ({f['tarea_id']}) la reserva es {reserva_desc}"
             + (f" porque {por_que}" if por_que else "") + f". De {len(e['candidatas'])} candidatas pasan los filtros "
             f"{len(pasan)}")
    otras = [x for x in pasan if x["id"] != f["reserva_id"]]
    if otras:
        o = otras[0]
        linea += f"; la siguiente es {o['descripcion']} ({o['id']})"
    # la falla, no el nombre del filtro: «2 con la tarea previa sin terminar», nunca «2 por predecesoras terminadas»
    descartes = defaultdict(int)
    for x in e["candidatas"]:
        if not x["pasa"]:
            descartes[reserva.MOTIVO_CORTO.get(x["descarte"]["filtro"], x["descarte"]["nombre"].lower())] += 1
    if descartes:
        linea += ". Quedaron fuera " + textos.unir([f"{n} {k}" for k, n in sorted(descartes.items(),
                                                                                key=lambda z: (-z[1], z[0]))])
    return linea + ". Lo calcula la regla de reserva, no el modelo; decide el capataz."


def _que_es(c, persona_id, codigo, hoy):
    """«¿Qué es TR-05?»: qué tarea es y para qué está propuesta."""
    try:
        desc = avisos.reserva_descripcion(c, codigo)
    except Exception:
        desc = None
    t = c.execute("SELECT * FROM tareas WHERE id=?", (codigo,)).fetchone()
    if not desc and not t:
        return f"No encuentro {codigo} en el plan ni en la bolsa de reservas."
    desc = (desc or avisos.descripcion(c, codigo)).replace(f" ({codigo})", "")
    base = (f"{codigo} es {desc}: " + ("una tarea de la bolsa de reservas (trabajo que se puede adelantar si una tarea "
                                       "del plan no parte)." if codigo.startswith("TR-") else
                                       f"una tarea del plan, programada para el {textos.nombre_dia(t['fecha_inicio'])}."))
    f = c.execute("SELECT * FROM propuestas_reserva WHERE reserva_id=? ORDER BY rowid DESC LIMIT 1", (codigo,)).fetchone()
    if f:
        base += (f" Está propuesta como reserva para {avisos.descripcion(c, f['tarea_id'])} ({f['tarea_id']}), estado: "
                 f"{(f['estado'] or 'propuesta').split(':')[0]}.")
    return base


def _llegada(c, t, hoy):
    """«¿Cuándo llegan las planchas?», «¿llegó la plancha?», «¿qué pasa con la pasta muro?», «¿a qué hora llega el
    material?»: pedidos y llegadas del material, con su fuente."""
    palabras = set(re.findall(r"[a-z0-9]+", t))
    m, mejor = None, 0
    for f in c.execute("SELECT * FROM materiales"):
        claves = {w for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(f["nombre"]))) if len(w) > 3}
        claves |= {w[:-1] for w in claves if w.endswith("s")} | {w + "s" for w in claves}
        n = len(claves & palabras)
        if n > mejor:
            m, mejor = f, n
    if not m:
        if re.search(r"\b(los de|subcontrato|puertas|ventanas|maestros|gente)\b", t):
            return None
        pend = c.execute("SELECT * FROM pedidos WHERE estado!='recibido' ORDER BY fecha_llegada").fetchall()
        if not pend:
            return "No veo pedidos pendientes de llegada."
        return "Pedidos pendientes: " + "; ".join(
            f"{p['id']}, {textos.numero(p['cantidad'])} "
            f"{_unidad_de(avisos.plural_unidad(c.execute('SELECT unidad FROM materiales WHERE id=?', (p['material_id'],)).fetchone()[0]), avisos.material_corto(c.execute('SELECT nombre FROM materiales WHERE id=?', (p['material_id'],)).fetchone()[0]))} "
            f"para {textos.cuando(p['fecha_llegada'], hoy)}" + (f" a las {p['hora_llegada']}" if p["hora_llegada"] else "")
            + f" ({p['estado']})" for p in pend) + ". Dime cuál material y te doy el detalle."
    unidad, nombre = avisos.plural_unidad(m["unidad"]), avisos.material_corto(m["nombre"])
    rec = c.execute("SELECT * FROM recepciones WHERE material_id=? ORDER BY fecha_hora DESC LIMIT 1", (m["id"],)).fetchone()
    ped = c.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' ORDER BY fecha_llegada", (m["id"],)).fetchone()
    partes = []
    if rec and ("persona_id" in rec.keys() and rec["persona_id"] is None):
        # llegada «por dato» de un pedido confirmado (STOCK, datos_simulados #1): nadie la avisó por WhatsApp
        ped_r = c.execute("SELECT id FROM pedidos WHERE material_id=? AND estado='recibido' ORDER BY fecha_llegada DESC "
                          "LIMIT 1", (m["id"],)).fetchone()
        partes.append(f"Llegaron {textos.numero(rec['cantidad'])} {_unidad_de(unidad, nombre)} el "
                      f"{textos.nombre_dia(rec['fecha_hora'][:10])} a las {rec['fecha_hora'][11:16]}"
                      + (f" (pedido confirmado {ped_r[0]}, por dato)." if ped_r else " (por dato)."))
    elif rec:
        partes.append(f"Sí: bodega avisó que llegaron {textos.numero(rec['cantidad'])} {_unidad_de(unidad, nombre)} el "
                      f"{textos.nombre_dia(rec['fecha_hora'][:10])} a las {rec['fecha_hora'][11:16]}.")
    elif re.search(r"\bllego\b|\bllegaron\b", t):
        partes.append(f"Todavía no tengo registrada la llegada de {nombre}.")
    if ped:
        partes.append(f"Hay un pedido ({ped['id']}) de {textos.numero(ped['cantidad'])} {unidad} {ped['estado']} para "
                      f"{textos.cuando(ped['fecha_llegada'], hoy)}" + (f" a las {ped['hora_llegada']}" if ped["hora_llegada"] else "")
                      + (". No tengo hora confirmada" if not ped["hora_llegada"] and re.search(r"\ba que hora\b", t) else "")
                      + ". Cuando bodega avise la llegada, se recalcula lo que depende de eso y le aviso a quien corresponda.")
    elif not rec:
        partes.append(f"No veo pedidos de {nombre} por llegar. El pedido es de bodega: yo no compro.")
    partes.append(f"En bodega hay {_origen_stock(c, m)}.")
    return " ".join(partes)


GENTE = {"puertas": "CUA-CAR", "puerta": "CUA-CAR", "ventanas": "CUA-CAR", "carpinteria": "CUA-CAR", "carpinteros": "CUA-CAR",
         "ceramica": "CUA-CER", "ceramicos": "CUA-CER", "ceramistas": "CUA-CER", "pintura": "CUA-PIN", "pintores": "CUA-PIN",
         "tabiques": "CUA-TAB", "tabiqueria": "CUA-TAB", "tabiqueros": "CUA-TAB", "cielos": "CUA-CIE", "cielo": "CUA-CIE",
         "sanitaria": "CUA-SAN", "gasfiter": "CUA-SAN", "gasfiteres": "CUA-SAN", "electricos": "CUA-ELE",
         "electrica": "CUA-ELE", "electricistas": "CUA-ELE"}


def _llegada_gente(c, t, hoy, persona_id=None):
    """«¿A qué hora llegan los de las puertas?» (ESPEC §17.8, en vivo M9): la gente de una cuadrilla o subcontrato, no el
    material. Contesta con lo que hay en datos: la confirmación, la hora si alguien la escribió, o que no hay hora."""
    if not re.search(r"\b(los de|las de|la gente|el subcontrato|subcontrato|maestros|carpinteros|ceramistas|pintores|"
                     r"tabiqueros|gasfiter\w*|electricistas|cuadrilla)\b", t):
        return None
    cid = next((GENTE[w] for w in re.findall(r"[a-z]+", t) if w in GENTE), None)
    cu = c.execute("SELECT * FROM cuadrillas WHERE id=?", (cid,)).fetchone() if cid else None
    if not cu:
        return None
    from . import agenda
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    if not re.search(r"\b(hoy|manana)\b", t):
        prox = c.execute("SELECT min(fecha_inicio) FROM tareas WHERE cuadrilla_id=? AND fecha_inicio>=? AND "
                         "estado NOT IN ('cumplida','no_cumplida')", (cu["id"], fecha)).fetchone()[0]
        if prox and prox != fecha:
            fecha, cuando = prox, textos.cuando(prox, hoy).capitalize()
    tareas = [dict(x) for x in c.execute("SELECT * FROM tareas WHERE cuadrilla_id=? AND fecha_inicio=? ORDER BY id",
                                         (cu["id"], fecha))]
    quien = f"la cuadrilla de {plano(cu['nombre']).lower()}" if cu["empresa_id"] == "EMP-CON" else \
        f"el subcontrato de {cu['nombre'].lower()}"
    if not tareas:
        return f"{cuando} el plan no tiene trabajos para {quien}."
    partes = [f"{cuando} {quien} tiene {avisos.trabajos(c, tareas)}."]
    conf = c.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                     (cu["empresa_id"], fecha)).fetchone()
    estado = conf[0] if conf else None
    reloj = ahora(c)[11:16]
    if estado == "confirmado":
        partes.append("Está confirmado que vienen.")
    elif estado == "rechazado":
        partes.append("Avisaron que no vienen: lo decide el jefe de terreno.")
    elif reloj < "18:00" and fecha > hoy:
        partes.append("Todavía no tengo su confirmación: se la pregunto a las 18:00, en la revisión.")
    else:
        jt = c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()
        partes.append("Todavía no confirman. Si no contestan, " + ("lo ves tú en el corte de las 19:30." if jt and
                      jt[0] == persona_id else "lo ve el jefe de terreno en el corte de las 19:30."))
    contactos = [r[0] for r in c.execute("SELECT id FROM personas WHERE empresa_id=? OR id=?", (cu["empresa_id"], cu["capataz_id"]))]
    hora = None
    for m in c.execute(f"""SELECT texto, fecha_hora FROM mensajes WHERE direccion='entrante' AND texto IS NOT NULL
                           AND persona_id IN ({','.join('?' * len(contactos))}) ORDER BY id DESC LIMIT 30""", contactos):
        if re.search(r"\ba las \d{1,2}([:.]\d{2})?\b|\ben la tarde\b|\bdespues de(l)? almuerzo\b", plano(m["texto"])):
            hora = m
            break
    if hora:
        partes.append(f"Hora: a las {str(hora['fecha_hora'])[11:16]} escribieron «{hora['texto'].strip()[:120]}».")
    else:
        partes.append("No tengo hora de llegada confirmada" + (": lo pregunto a las 18:00." if reloj < "18:00" and fecha > hoy
                                                               else "."))
    return " ".join(partes)


def _equipo(c, t, hoy):
    """«¿Hay andamio el jueves?»: disponibilidad del equipo ese día."""
    from . import agenda
    equipos = c.execute("SELECT * FROM equipos").fetchall()
    palabras = set(re.findall(r"[a-z]+", t))
    elegidos = [e for e in equipos if {w.rstrip("s") for w in re.findall(r"[a-z]+", plano(e["nombre"])) if len(w) > 3}
                & {w.rstrip("s") for w in palabras}] or equipos
    dia = next((d for d in ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado"] if d in t), None)
    from datetime import timedelta
    if dia:
        base = datetime.strptime(hoy, "%Y-%m-%d")
        n = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado"].index(dia)
        fecha = (base + timedelta(days=(n - base.weekday()) % 7)).strftime("%Y-%m-%d")
    else:
        fecha = hoy if re.search(r"\bhoy\b", t) else agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    partes = []
    for e in elegidos[:3]:
        d = c.execute("SELECT * FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?", (e["id"], fecha)).fetchone()
        nombre = e["nombre"][:1].lower() + e["nombre"][1:]
        if d:
            nota = (d["nota"] or "").rstrip(".")
            nota = nota[:1].lower() + nota[1:] if len(nota) > 1 and nota[1].islower() else nota
            partes.append(f"{nombre}: {d['disponibles']} disponible{'s' if d['disponibles'] != 1 else ''}"
                          + (f" ({nota})" if nota and d["disponibles"] < 1 else ""))          # la nota explica un 0
        else:
            partes.append(f"{nombre}: sin dato de disponibilidad")
    return f"{textos.cuando(fecha, hoy).capitalize()}, " + "; ".join(partes) + "."


def _horas_hombre(c):
    """«¿Cuántas horas-hombre se pierden?»: las de las tareas en riesgo o bloqueadas de la lista corta."""
    from .lista import lineas_de_impacto
    lineas = lineas_de_impacto(c)
    if not lineas:
        return "Ahora no hay horas-hombre en riesgo: no hay tareas bloqueadas ni en riesgo en los próximos días."
    total = sum(l.get("hh_en_riesgo") or 0 for l in lineas)
    manana = [l for l in lineas if l["tramo"] == "manana"]
    hh_m = sum(l.get("hh_en_riesgo") or 0 for l in manana)
    con_res = sum(l.get("hh_en_riesgo") or 0 for l in lineas if l["con_reserva"])
    return (f"En la lista corta hay {textos.numero(round(total, 1))} horas-hombre en riesgo"
            + (f", {textos.numero(round(hh_m, 1))} de ellas mañana" if manana else "")
            + (f"; {textos.numero(round(con_res, 1))} tienen reserva propuesta" if con_res else "")
            + ". Fórmula: trabajadores × 8 h × jornadas de la tarea (máximo una).")


def _que_parte(c, persona_id, t, hoy):
    """«¿Qué parte mañana?»: primero lo que parte, después lo que no."""
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    filas = c.execute("SELECT * FROM tareas WHERE fecha_inicio=? ORDER BY id", (fecha,)).fetchall()
    if not filas:
        return f"{cuando} no hay tareas en el plan."
    from .db import ajuste
    if fecha != hoy and not ajuste(c, f"revision:{hoy}"):
        # antes de la revisión de las 18:00 no hay «parte / no parte»: el plan semanal y cuándo se confirma (M10)
        por = defaultdict(list)
        for x in filas:
            cu = c.execute("SELECT nombre FROM cuadrillas WHERE id=?", (x["cuadrilla_id"],)).fetchone()
            por[cu[0] if cu else "otras"].append(x)
        detalle = "; ".join(f"{nombre.lower()}: " + textos.unir([avisos.descripcion(c, x["id"]) for x in xs[:3]])
                            + (f" y {len(xs) - 3} más" if len(xs) > 3 else "") for nombre, xs in por.items())
        return (f"{cuando} el plan tiene {len(filas)} tarea{'s' if len(filas) != 1 else ''}. Por cuadrilla, {detalle}. "
                "A las 18:00 reviso que estén listas y a las 19:30 te confirmo qué parte.")
    parten = [x for x in filas if x["estado"] in ("liberada", "en_ejecucion", "cumplida")]
    no = [x for x in filas if x["estado"] == "bloqueada"]
    riesgo = [x for x in filas if x["estado"] not in ("liberada", "en_ejecucion", "cumplida", "bloqueada")]
    partes = []
    if parten:
        partes.append(f"{cuando} parten {len(parten)}: " + textos.unir([avisos.descripcion(c, x["id"]) for x in parten[:8]])
                      + (f" y {len(parten) - 8} más" if len(parten) > 8 else "") + ".")
    # §17.8: la cifra y la lista calzan siempre (se nombran todas; son pocas)
    if no:
        partes.append(f"No parte{'n' if len(no) != 1 else ''} {len(no)}: " + "; ".join(
            f"{avisos.descripcion(c, x['id'])} ({x['id']}" + (f", {_motivo(c, x).split(';')[0]}" if _motivo(c, x) else "")
            + ")" for x in no) + ".")
    if riesgo:
        partes.append(f"Por confirmar o en riesgo: {len(riesgo)} (" + ", ".join(x["id"] for x in riesgo) + ").")
    return " ".join(partes) or f"{cuando} no hay tareas en el plan."


ESPECIALIDAD = {"cielo": "cielos", "cielos": "cielos", "pintura": "pintura", "pintores": "pintura", "tabique": "tabiqueria",
                "tabiqueria": "tabiqueria", "ceramica": "ceramica", "ceramicos": "ceramica", "sanitario": "sanitario",
                "sanitaria": "sanitario", "gasfiter": "sanitario", "electrico": "electrico", "electricos": "electrico",
                "electrica": "electrico", "carpinteria": "carpinteria", "puertas": "carpinteria"}


def _capataz_de(c, t):
    """«la cuadrilla de cielos» → el capataz de cielos."""
    for palabra in re.findall(r"[a-z]+", t):
        esp = ESPECIALIDAD.get(palabra)
        if esp:
            for p in c.execute("SELECT * FROM personas WHERE rol='capataz'"):
                if esp[:5] in plano(p["nombre"]):
                    return p
    return None


def _obra_no_reconocida(t):
    """Una pregunta que parece de la obra pero no está entre las que entiendo: no se dice «Eso no lo sé»."""
    return bool(re.search(r"\b(obra|tarea|tareas|recinto|cuadrilla|reserva|plan|manana|hoy|parto|parte|partimos|material|"
                          r"bodega|pedido|cielo|tabique|pintura|ceramica|puerta|ventana|sanitari\w*|electric\w*|depto|"
                          r"departamento|piso|bano|estar|dormitorio|pasillo|andamio|protocolo|subcontrato|maestros?|gente|"
                          r"capataz|jefe|ppc|causa|atraso|semana|stock|sacos?|planchas?|pasta|yeso|imagen|falta|"
                          r"restriccion\w*|bloque\w*|problemas?|escal\w*|lista|erp|project|gantt|programa|corte|"
                          r"\d{3}|tr-?\d+|t-?\d+)\b", t))


FUERA_DE_TEMA = ("Eso no lo sé: solo manejo lo de la obra. Puedo decirte qué parte mañana, por qué una tarea no parte, "
                 "cuánto material hay, si algo está terminado, el PPC de la semana o quién no ha respondido.")
CADA_CUANTO = ("Las bases de la obra (el programa, la receta de cada partida, el kárdex, las órdenes de compra y los "
               "protocolos) las leo una vez a la semana, con la carga semanal que oficina técnica sube en /obra. Lo del "
               "día me llega al momento por WhatsApp, de quien lo sabe: el capataz en el cierre, bodega cuando llega "
               "material o cuando cuenta, oficina técnica cuando libera un protocolo. A las 18:00 recalculo con eso: el "
               "stock esperado es la carga semanal o el último conteo, más lo que llegó, menos lo que usaron los cierres "
               "y lo ya comprometido.")
SUGERENCIAS = ("Prueba así: «¿qué hago mañana?», «¿qué parte mañana?», «¿por qué no parte el cielo del dormitorio 302?», "
               "«¿por qué no se hizo T-023?», «¿cuándo llegan las planchas?», «¿hay andamio el jueves?», «¿qué falta?», "
               "«¿cuál es el PPC?», «¿cuáles son las causas de no cumplimiento?» o «¿quién no ha respondido?».")


DE_DONDE = re.compile(r"\bde donde (sacas|sacaste|sale|salio|viene|vienen|lo sacas|sacas eso|sacas ese|sacas esa)\b|"
                      r"\bcual es (la|tu) fuente\b|\bque fuente\b|\bcomo (lo )?sabes\b|\bde donde es ese (dato|numero)\b")


def _de_donde(c, persona_id, t=""):
    """«¿De dónde sacas eso?» (ESPEC §19): las fuentes del último dato que le di. Las bases llegan una vez por semana;
    lo que cambia en la semana llega por WhatsApp. El desglose del stock de un material solo si la pregunta lo nombra
    o apunta al mensaje anterior con un pronombre («¿y eso de dónde sale?»); «¿de dónde sacas los datos?» es genérica."""
    if t and not re.search(r"\b(eso|ese|esa|esto|este|esta|esos|esas|ese dato|ese numero|lo)\b", t):
        previo = t          # genérica o con el material en la misma pregunta
    else:
        previo = c.execute("""SELECT texto FROM mensajes WHERE persona_id=? AND direccion='saliente'
                              ORDER BY id DESC LIMIT 1""", (persona_id,)).fetchone()
        previo = plano(previo[0]) if previo else ""
    partes, mejor, elegido = [], (0, 0), None
    palabras = set(re.findall(r"[a-z0-9]+", previo))
    for m in c.execute("SELECT * FROM materiales"):
        base = {w for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(m["nombre"]))) if len(w) > 3}
        n = len({w for w in base if w in palabras or w + "s" in palabras})
        puntos = (n, n / len(base) if base else 0)
        if n and puntos > mejor:
            mejor, elegido = puntos, m
    if elegido:
        partes.append(f"De {avisos.material_corto(elegido['nombre'])}: {_origen_stock(c, elegido)}.")
    partes.append("Las bases de la obra llegan una vez por semana, con la carga semanal que oficina técnica sube en "
                  "/obra: el programa semanal, la receta de cada partida, el kárdex del ERP de bodega con sus órdenes de "
                  "compra y la planilla de protocolos. Lo del día me llega al momento por WhatsApp, de quien lo sabe: el "
                  "cierre de las 17:00 de cada capataz, las llegadas y los conteos de bodega, y las respuestas de la "
                  "revisión de las 18:00. El stock es la carga "
                  "semanal (o el último conteo) más las llegadas avisadas, menos lo usado en los cierres. La cuenta la hace "
                  "el código con reglas; el modelo solo entiende lo que la gente escribe.")
    return " ".join(partes)


def _nuevas(c, persona_id, texto, t, hoy):
    """Intenciones agregadas en la ronda 4 (ESPEC §17.8). Devuelve la respuesta o None."""
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    ids = _ids_en(t)
    if DE_DONDE.search(t):
        return _de_donde(c, persona_id, t)
    if re.search(r"\bque es (el |la )?(tr|t)\s?-?\s?\d", t) and ids:
        return _que_es(c, persona_id, ids[0], hoy)
    nombra_tarea = bool(ids) or bool(re.search(r"\b[1-9]\d{2}\b", t) and re.search(
        r"\b(cielo|tabique|pintura|ceramica|puerta|ventana|mano|pasillo|estar|dormitorio|bano|cocina|enchufe|"
        r"artefacto|sanitari\w*|electric\w*)\b", t))
    if re.search(r"por que no se (cumplio|cumplieron|hizo|hicieron|termino)|que (le )?paso (a|con) |que pasa con ", t) \
            and nombra_tarea and not re.search(r"\b(plancha|saco|pasta|yeso|material|pedido|stock)\w*\b", t):
        # «¿por qué no se cumplió T-010?», «¿qué pasó con el tabique del 302?»: la tarea, no el Pareto ni los pedidos
        objetivo = _buscar_tareas(c, t, hoy)
        if objetivo:
            pasadas = [x for x in objetivo if x["fecha_inicio"] <= hoy]
            if pasadas:
                return _causa_de(c, pasadas[0], hoy)
            x = objetivo[0]
            return _por_que(c, persona_id, t, hoy) if x["estado"] in ("bloqueada", "en_riesgo") else _estado_de(c, x, hoy)
    if re.search(r"\bque pasa con (las|los) (tareas|compromisos) que no se cumpl", t):
        return _no_cumplidas(c)
    if re.search(r"causas? (de|del) no cumplimiento|causas? (mas|que mas) (comun|repite|pesa)|causa mas comun|pareto|"
                 r"cuales (son|fueron) las causas|por que no se cumpl", t):
        return _pareto(c)
    if re.search(r"por que no se (hizo|hicieron|cumplio|termino)|cual (fue|es) la causa|que causa|causa de (la |el )?(t|tr)?",
                 t) or (re.search(r"\bcausa\b", t) and ids):
        objetivo = _buscar_tareas(c, t, hoy)
        if not objetivo:
            return "Dime cuál tarea: el código (por ejemplo T-023) o el recinto y la partida."
        pasadas = [x for x in objetivo if x["fecha_inicio"] <= hoy] or objetivo
        return _causa_de(c, pasadas[0], hoy)
    if re.search(r"por que (esa|esta|ese|este)\b(?! (bloquead|en riesgo|parad|frenad|atrasad|terminad|list|pendiente|"
                 r"escalad|sin))|por que me (das|diste|propones|propusiste|toca|tocan)|por que (la |el )?reserva|"
                 r"reserva .*y no otra|por que (tr|t)\s?-?\s?\d+|y no otra|por que (el |la )?pasillo", t) or \
            (re.search(r"\bpor que\b", t) and re.search(r"\breserva\b|\btr\s?-?\s?\d", t)):
        return _por_que_reserva(c, persona_id, t, hoy)
    if re.search(r"por que no (puedo|podemos|parto|partimos|puede|pueden)\b", t):
        objetivo = _buscar_tareas(c, t, hoy)
        if objetivo:
            futuras = [x for x in objetivo if x["fecha_inicio"] > hoy] or objetivo
            x = futuras[0]
            return _por_que(c, persona_id, t, hoy) if x["estado"] in ("bloqueada", "en_riesgo") else _estado_de(c, x, hoy)
        return _por_que_general(c, persona_id, t, hoy)
    if re.search(r"\bpor que no (parte|va|sale|se hace)\b", t) and ids:
        objetivo = _buscar_tareas(c, t, hoy)
        if objetivo:
            x = objetivo[0]
            return _por_que(c, persona_id, t, hoy) if x["estado"] in ("bloqueada", "en_riesgo") else _estado_de(c, x, hoy)
    if re.search(r"\bque hace (la cuadrilla|el capataz|la gente)?|\bque (le )?toca a (la cuadrilla|los de|el capataz)", t) \
            and _capataz_de(c, t):
        cap = _capataz_de(c, t)
        if cap["id"] == persona_id:          # el propio capataz: se le habla de tú, sin mezclar «tienes… le confirmo»
            return _mi_plan(c, persona_id, t, hoy)
        plan = _mi_plan(c, cap["id"], t, hoy).replace(" tienes ", " tiene ").replace(" tienes:", " tiene:") \
            .replace("te confirmo", "le confirmo al capataz").replace("te pido que decidas", "le pido al capataz que decida") \
            .replace("te pido", "le pido al capataz").replace("te digo", "le digo al capataz") \
            .replace("Tu cuadrilla", "Su cuadrilla").replace("tu cuadrilla", "su cuadrilla").replace("tu reserva", "su reserva") \
            .replace("Tu reserva", "Su reserva")
        plan = re.sub(r"\s*Cuéntame[^.]*\.", "", plan)
        return f"Cuadrilla {avisos.quien(c, cap['id'], 'de')}. {plan}"
    if re.search(r"\b(cuando|a que hora) (llega|llegan|viene|vienen|sale|entra|entran)\b|\bllego\b|\bllegaron\b|"
                 r"\bque (pasa|paso) con\b|\bhay pedido\b|\bel pedido\b", t):
        if re.search(r"\bque (pasa|paso) con\b", t):
            r = _stock(c, t, hoy)
            if not r.startswith("No reconozco"):
                return r
        r = _llegada_gente(c, t, hoy, persona_id) or _llegada(c, t, hoy)
        if r:
            return r
    if re.search(r"\b(andamios?|alzaprimas?|equipos?|elevador|betonera)\b", t) and re.search(
            r"\b(hay|habra|queda|quedan|tengo|tenemos|disponible|libre|libres)\b", t):
        return _equipo(c, t, hoy)
    if re.search(r"horas?[ -]?hombre|\bhh\b|horas de cuadrilla", t):
        if re.search(r"\b(riesgo|pierden|perder|perdemos|se pierde|en juego)\b", t):
            return _horas_hombre(c)
        return _metricas(c, persona_id, t, hoy)
    if re.search(r"\bque (parte|parten) (manana|hoy)\b|\bque se hace (manana|hoy)\b", t) and rol in AUTORIZADOS + (
            "oficina_tecnica",):
        return _que_parte(c, persona_id, t, hoy)
    if re.search(r"\bque falta\b|\bque nos falta\b|\bque me falta\b", t):
        if rol == "capataz":
            return _mi_plan(c, persona_id, "manana", hoy)
        return _mi_plan(c, persona_id, t, hoy) if rol in AUTORIZADOS else None
    if re.search(r"\b(parto|parte|partimos|parten|salgo|salimos|vamos)\b.*\b(manana|hoy|lunes|martes|miercoles|jueves|viernes|"
                 r"sabado)\b|\b(manana|hoy)\b.*\b(parto|parte|partimos|parten)\b", t) and rol == "capataz":
        return _mi_plan(c, persona_id, t, hoy)
    return None


# ---------------------------------------------------------------- ronda 5 (CONSULTAS): preguntas comunes del jurado y de la obra
PRINCIPIO = ("El modelo entiende lo que la gente escribe, dicta o fotografía; el código decide, calcula y redacta con "
             "plantillas; las personas aprueban lo que cambia el compromiso. En la obra: qué parte y qué no, el orden de la "
             "lista y la reserva salen de reglas fijas del código; la reserva la acepta el capataz, y mover una fecha o "
             "levantar un bloqueo lo decide el jefe de terreno.")
IA_DECIDE = re.compile(r"\b(ia|inteligencia artificial|modelo(?! (de negocios?|de cobro|comercial)\b)|gemini|llm|chatgpt|"
                       r"gpt|algoritmo)\b|"
                       r"quien (decide|toma las decisiones|manda aqui)\b|quien lo decid|"
                       r"lo (decidio|decide|decidiste|decides) (la ia|el modelo|el codigo|una persona|alguien|el sistema)")
DATOS_FRESCOS = re.compile(r"(cada cuanto|cuando|como|con que frecuencia|que tan seguido|cada cuantos dias) .*"
                           r"(actualiz\w*|carga\w*|recib\w*|llega\w*|renuev\w*) .*(datos|bases?|informacion|stock|programa|"
                           r"bodega|kardex|erp)|(datos|bases?|informacion) .*(actualiz\w*|al dia)\b|"
                           r"cada cuanto (actualiz\w*|se actualiz\w*|cargas|se cargan?)")
CARGA_SEMANAL = ("Basta con actualizar una vez a la semana el programa y la bodega, con los archivos que la obra ya tiene. "
                 "Lo que cambia en la semana lo traigo por WhatsApp, de quien lo sabe: el capataz en el cierre, el bodeguero "
                 "cuando llega material o cuando le pido un conteo, la oficina técnica cuando libera un protocolo. Si la obra "
                 "tiene algo más frecuente, se aprovecha, pero no es requisito.")
QUE_ES_RESERVA = ("Una tarea de reserva es trabajo listo para hacer que la cuadrilla puede tomar si su tarea de mañana no "
                  "puede partir, para que no pierda el día. Sale de su propio plan (una tarea que se puede adelantar) o de la "
                  "bolsa de reservas, y tiene que pasar los mismos seis chequeos, con el recinto libre, la tarea previa "
                  "terminada y al menos media jornada de trabajo. La propone el código; la acepta el capataz.")
COMO_ELIGE_RESERVA = ("Entre las candidatas de la misma cuadrilla que pasan todos los filtros (los seis chequeos, recinto "
                      "libre, tarea previa terminada y al menos media jornada), elijo así: primero las del propio plan, "
                      "después la que destraba más tareas (y, a igualdad, la de menos holgura), la más cerca, la que mejor "
                      "llena la jornada y, al final, el código de la tarea. Es una regla fija, no la elige el modelo; decide "
                      "el capataz.")
ORDEN_LISTA = ("La lista va en orden de impacto, con una regla fija: primero lo que vence antes; a igual plazo, lo que no "
               "tiene reserva; después la de menor holgura, la que tiene más tareas detrás y la de más horas-hombre en "
               "riesgo; al final, el código de la tarea. Así atiendes primero lo que se pierde primero. No lo ordena el "
               "modelo.")
QUE_ES_RESTRICCION = ("Una restricción es algo que le falta a una tarea para poder partir: la tarea previa, el material, la "
                      "cuadrilla, el equipo, el subcontrato o el protocolo. La detecto en la revisión de las 18:00 (o en el "
                      "cierre de las 17:00), le pregunto a quien la puede resolver y, si no se resuelve a tiempo, la escalo.")
SISTEMAS = re.compile(r"\b(erp|ms project|project|gantt|carta gantt|programa oficial|iconstruye|sap|softland|primavera|p6|"
                      r"base de datos)\b|\b(cambia\w*|modific\w*|actualiz\w*|toca\w*|escrib\w*|mueve\w*|carga\w*|sube\w*) "
                      r"(el |los cambios (al|del) |los cambios en el |al )?programa\b|\bprograma de (la )?obra\b|"
                      r"\bdonde (se refleja\w*|queda\w*|quedo|se guarda\w*|se anota\w*|se registra\w*) (el |la |los |las |ese |"
                      r"esa )?(cambio|cambios|reserva|reservas|reprogramacion|decision|aprobacion|eso)\b|"
                      r"\bque cambios\b|\bcambios (aprobados|aceptados|de hoy)\b")
COMPRAS = re.compile(r"\bcompr(as|a|o|aste|an|amos|ar)\b|\bpedidos? al proveedor\b|\bhace[rs]? pedidos\b|"
                     r"\bordenes? de compra\b|\bpid(e|es|en) (el |los )?material\w*\b|\bpedir (el |los )?material\w*\b")
ESCALA = re.compile(r"si (nadie|no) (me |te |le )?(responde|contesta|responden|contestan)|"
                    r"(cuando|a que hora|como) (me |le |lo )?(escalas|escala|escalaste|escalan)\b|"
                    r"que pasa si (no )?(nadie )?(me |te )?(responde|contesta|responden|contestan)|"
                    r"que pasa si (el |la )?(bodeguero|bodega|oficina tecnica|capataz|jefe de terreno)( de \w+)? no "
                    r"(responde|contesta)")
SUB_NO_VIENE = re.compile(r"(que pasa|que haces|que hago) si (el |los de |la gente del )?(subcontrato|subcontratista|"
                          r"los de \w+)\w* (no (viene|vienen|llega|llegan|confirma|confirman)|falla)")
ANAFORA = re.compile(r"^(y )?(eso|esa|ese|esto|esta|cual es esa|cual es ese|cual es|cual|que es eso|que es esa|que es ese|"
                     r"que es esto|como es eso|cual seria|cual era)[\s?!.¿]*$")
SIN_RESERVA = re.compile(r"\bno (hay|tiene|tengo|tienen|tenemos|me das|me diste|le diste|le das|me toca|le toca|tuvo) "
                         r"(una |ninguna )?reserva\b|\bsin reserva\b|\bno hay (una |ninguna )?reserva\b")
ESTADO_LEGIBLE = {"en_ejecucion": "en ejecución", "en_riesgo": "en riesgo", "bloqueada": "bloqueada", "liberada": "liberada",
                  "cumplida": "cumplida", "no_cumplida": "no cumplida", "verificando": "por confirmar",
                  "pendiente": "pendiente", "desviada": "reemplazada por su reserva"}
VIVAS = ("abierta", "en_seguimiento", "escalada")


# ESPEC §20: las cinco preguntas del kickoff. Respuesta corta de §20 y una o dos frases de la completa, con sus palabras;
# solo cambia la persona del verbo cuando habla el agente («pregunto» en vez de «pregunta»).
P20_DUENO = ("Soy el agente del jefe de terreno: mi dueño es el jefe de terreno. Todo lo diario le llega a él, y él decide "
             "lo que cambia el compromiso. Los capataces, bodega, oficina técnica y los subcontratos le contestan por "
             "WhatsApp.")
P20_CUANDO = ("Actúo la tarde anterior, de 17:00 a 19:30, y a las 07:00. Nunca de noche. Por reloj, plazos y eventos: 17:00 "
              "cierre de jornada, 18:00 revisión de la receta de mañana, 18:15 lista corta, 18:30 un recordatorio, 19:00 un "
              "solo escalamiento, 19:30 corte y reserva, 07:00 plan, 08:30 «¿Partió?» y el viernes el PPC. El modelo nunca "
              "decide cuándo escribir: lo decide una regla.")
P20_HASTA = ("Pregunto, insisto, escalo y propongo. No cambio el programa. Sola: reviso las 6 variables de cada tarea de "
             "mañana, pregunto a quien resuelve, recuerdo, escalo, libero la restricción cuando la respuesta o el dato lo "
             "confirman, ordeno por impacto, propongo la reserva y llevo el registro de Last Planner. No sola: no "
             "reprogramo, no compro y no escribo en el ERP ni en MS Project. La reserva la acepta el capataz; la "
             "reprogramación la decide el jefe de terreno con un botón. Dejo el paquete de cambios (CSV y XML de MS "
             "Project) para el planificador.")
P20_CORRIGE = ("Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué. Cada lectura de un audio o texto "
               "se confirma antes de registrarse («Entendí: … ¿Correcto?» con «Sí, correcto / Corregir»). Ante una "
               "diferencia, primero pregunto (derecho a réplica).")
P20_EQUIVOCAS = ("Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué. Ante una diferencia, primero "
                 "pregunto (derecho a réplica). Lo que cambia el compromiso lo aprueba una persona con un botón; si un dato "
                 "mío está mal, dime cuál y lo corrijo.")
P20_NECESITA = ("Necesito WhatsApp y una carga semanal del programa y la bodega. Sin TI para partir. El número de WhatsApp de "
                "la empresa y los teléfonos de los roles. Una carga semanal del programa, el kárdex y las órdenes, y los "
                "protocolos: archivos que la obra ya tiene.")
P20_APRENDE = ("Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué. No aprendo solo con tus "
               "mensajes: registro las causas de cada semana y el jefe de terreno corrige lo que haga falta (puede cambiar "
               "una reserva o reprogramar). Las causas de cada semana muestran qué revisar primero: la obra aprende.")
P20_CONFIAR = (P20_CORRIGE + " Lo que cambia el compromiso lo aprueba una persona con un botón, y todo lo que hago queda en "
               "la bitácora para revisarlo.")
P20_TI = (P20_NECESITA + " Para partir no hace falta TI (nivel 1): nunca escribo en el ERP. Los niveles 2 y 3 "
          "(exportaciones automáticas o una API de solo lectura) son opcionales.")
P20_COSTO = P20_NECESITA + " Costo variable menor a US$ 50 por obra al mes (estimación)."
# Raíces, no frases exactas (verificación R5): tercera persona, clíticos («usarlo», «implementarlo») y sin «?».
P20 = (
    (re.compile(r"\b(quien es (tu|el|su) dueno|de quien (eres|es (el agente|cancha lista|esto|el bot))|para quien trabajas|"
                r"quien es tu jefe|a quien (le )?(respondes|reportas|rindes)|tu dueno|tienes dueno|su dueno|el dueno|"
                r"de quien recibes ordenes|quien te (usa|manda|maneja|da ordenes|da las ordenes|administra)|"
                r"quien manda(?! aqui)|quien es el responsable( del agente| de cancha lista)?|quien (lo|la) usa|"
                r"quien responde por (ti|el agente))\b"), P20_DUENO),
    (re.compile(r"\bcuando (actuas|actua|actuan|escribes|escribe|trabajas|trabaja|funcionas|funciona|te activas|se activa|"
                r"intervienes|interviene|me vas a escribir|mandas)\b|"
                r"\ba que hora (trabajas|trabaja|actuas|actua|funcionas|funciona|te activas|se activa|dejas de|deja de|"
                r"paras|terminas|empiezas|partes)\b|\ben que momento (actuas|actua|escribes|escribe|intervienes|trabajas)\b|"
                r"\bde noche\b|\bmadrugada\b|\b(escrib|trabaj|actu|mand|avis|molest|habl)\w*\b.*\b(noche|a las ([1-5]|una|"
                r"dos|tres|cuatro|cinco)(?![:\d]))\b|\bfin(es)? de semana\b.*\b(escrib|trabaj|actu)\w*|\bhorario de(l agente| "
                r"trabajo)\b"), P20_CUANDO),
    (re.compile(r"\bhasta donde (llegas|llega|puedes|puede|actuas|actua|llegan)\b|\bque (haces|hace|hace el agente|hace "
                r"cancha lista|decides|puedes hacer) (tu )?sol[oa]\b|\bsin (pedir )?permiso\b|\bque (no haces|cosas no "
                r"haces|no puedes hacer|no hace el agente|no hace)\b|\bautonom\w*\b|\bactu(as|a|an) sol[oa]s?\b|"
                r"\b(puede|puedes) (llegar|actuar|hacer cosas|decidir) sol[oa]\b|\bque decides( tu)?\b|"
                r"\b(llega|llegas) sol[oa]\b"), P20_HASTA),
    (re.compile(r"\b(si te equivocas|te equivocas|si te equivocaste|y si fallas|si fallas|si hay un error|"
                r"(te|se) equivoc\w*|si (el agente )?se equivoca\w*|entiendes mal|entendiste mal|entiende mal|"
                r"dato (incorrecto|equivocado|malo) tuyo)\b"), P20_EQUIVOCAS),
    (re.compile(r"\bcomo (te corrijo|se corrige|te corrigen|se te corrige|corrijo un error|corrijo algo|se corrigen)\b|"
                r"\bcomo (te )?corrijo\b|\b(se )?corrig\w* (el agente|a cancha lista)\b"), P20_CORRIGE),
    (re.compile(r"\b(como|que) aprend\w*|\baprend(es|e|io|iste)\b|\bentren\w*\b|\bmachine learning\b"), P20_APRENDE),
    (re.compile(r"\bconfi(ar|o|amos|able|ables|anza)\b"), P20_CONFIAR),
    (re.compile(r"\bnecesit\w* (a |de )?(ti|informatica)\b|\b(sin|con|el area de|area de|equipo de|los de) (ti|informatica)\b"
                r"(?! (te|me|lo))|\binformatica\b|\binstal(arlo|arla|arte)\b|\bhay que instalar (algo|nada|un programa|"
                r"una app|una aplicacion)\b|\b(instalar|instala|instalas) (algo|una app|una aplicacion|un programa|"
                r"software)\b"), P20_TI),
    (re.compile(r"^(y )?cuanto (cuesta|vale|cobran|cuestas|sale)( el agente| cancha lista| esto| el servicio| usarlo| "
                r"usarte| al mes| por obra)?[\s?!.¿]*$|\bcuanto (cuesta|vale|sale|cobran por) (el agente|cancha lista|"
                r"usarlo|usarte|implementarlo|el servicio)\b|\b(precio|costo) (del agente|de cancha lista|mensual|por obra|"
                r"del servicio)\b"), P20_COSTO),
    (re.compile(r"\b(que |se )?(necesitas|se necesita|necesita|necesitan|necesitamos|necesitaria|requiere\w*|piden|pide)\b.*"
                r"\b(funcionar|usarte|usarlo|usarla|usar|implementar\w*|partir|empresa|ocupar\w*)\b|\bpara implementarte\b|"
                r"\bcomo (te|lo|la) implement\w*|\brequisitos?\b|^(y )?que necesitas[\s?!.¿]*$|\bque necesitas (tu|de nosotros)\b"),
     P20_NECESITA),
)


def _jt_id(c):
    f = c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()
    return f[0] if f else None


def _sistemas(c, persona_id, t, hoy, base=None):
    """ESPEC §8: no escribimos en el ERP ni en MS Project; lo aceptado queda en cuatro lugares."""
    if base:
        return _sistemas_texto(c, t, base)
    if COMPRAS.search(t) and not re.search(r"\b(erp|project|gantt|programa)\b", t):
        return ("No compro ni hago pedidos al proveedor: eso es de bodega o adquisiciones. Yo le pregunto a bodega por el "
                "material que piden las tareas de los próximos días y, si no hay, se lo escalo al jefe de terreno.")
    if re.search(r"\b(conecta\w*|integra\w*|lee\w*|lees|leer)\b", t):
        base = ("Leo los archivos que la obra ya tiene, una vez por semana: el programa, la carga del ERP de bodega con sus "
                "órdenes de compra y la planilla de protocolos. No escribo en el ERP ni en MS Project. ")
    elif re.search(r"\b(quien|quienes) (carga|cargan|sube|suben|actualiza|actualizan|pasa|pasan)\b", t):
        base = "Los carga oficina técnica: yo no escribo en el ERP ni en MS Project. "
    elif re.search(r"\b(descont\w*|stock)\b", t):
        base = ("No escribo en el ERP: el stock lo descuento en mi propia cuenta (carga semanal más llegadas avisadas, menos "
                "lo usado en los cierres), y el ERP lo lleva bodega. ")
    else:
        base = "No escribo en el ERP ni en MS Project: el programa oficial tiene dueño y lo firma planificación. "
    return _sistemas_texto(c, t, base)


def _sistemas_texto(c, t, base):
    """La base de la respuesta, los cuatro lugares de §8 y los cambios del paquete (leídos de cambios_programa)."""
    cuatro = ("Lo que una persona aprueba (una reserva, mover una fecha) queda en cuatro lugares: el plan de mañana de "
              "Cancha Lista, el registro Last Planner de la semana, el paquete de cambios para el programa (CSV y XML de "
              "MS Project, en la pantalla «Cambios al programa») que oficina técnica revisa y carga en su ciclo normal, y "
              "la bitácora de la tarea.")
    texto = base + cuatro
    # los cambios del paquete, desde la tabla (nunca escritos a mano)
    try:
        filas = c.execute("SELECT * FROM cambios_programa ORDER BY id").fetchall()
    except Exception:
        filas = []
    aceptados = [f for f in filas if f["estado"] == "aceptado"]
    propuestos = [f for f in filas if f["estado"] == "propuesto"]
    cap = _capataz_de(c, t)
    if cap:
        cuad = {r[0] for r in c.execute("SELECT id FROM cuadrillas WHERE capataz_id=?", (cap["id"],))}
        de_cap = [f for f in aceptados if (c.execute("SELECT cuadrilla_id FROM tareas WHERE id=?",
                                                       (f["tarea_reemplazada"] or f["tarea_id"],)).fetchone() or [None])[0]
                  in cuad]
        if de_cap:
            aceptados = de_cap

    def desc(i):
        try:
            d = avisos.reserva_descripcion(c, i) if i.startswith("TR-") else avisos.descripcion(c, i)
        except Exception:
            d = None
        return f"{d.replace(f' ({i})', '')} ({i})" if d else i

    def linea(f):
        return (f"{f['id']}, {desc(f['tarea_id'])}" + (f" en lugar de {desc(f['tarea_reemplazada'])}"
                                                      if f["tarea_reemplazada"] else "")
                + (f", aprobado a las {f['decidido_en'][11:16]}" if f["decidido_en"] else ""))
    if aceptados:
        n = len(aceptados)
        texto += (f" En el paquete va{'n' if n != 1 else ''} {n} cambio{'s' if n != 1 else ''} aprobado"
                  f"{'s' if n != 1 else ''}: " + "; ".join(linea(f) for f in aceptados[:5])
                  + (f" y {len(aceptados) - 5} más" if len(aceptados) > 5 else "") + ".")
    elif filas:
        texto += (" Todavía no hay cambios aprobados" + (f"; hay {len(propuestos)} propuesto{'s' if len(propuestos) != 1 else ''}"
                                                         " esperando decisión" if propuestos else "") + ".")
    return texto


def _restricciones(c, persona_id, t, hoy):
    """«¿Cuántas restricciones hay abiertas?», «¿qué restricciones liberaste?»: con la misma regla de la vista
    (vivas = abierta, en seguimiento o escalada; si su tarea ya llegó a su día, cuenta como no resuelta a tiempo)."""
    filas = [dict(r) for r in c.execute("""SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                                            ORDER BY t.fecha_inicio, r.id""")]
    reloj = ahora(c)
    vivas = [r for r in filas if r["estado"] in VIVAS and r["fecha_inicio"] > hoy]
    vencidas = [r for r in filas if r["estado"] == "vencida" or (r["estado"] in VIVAS and r["fecha_inicio"] <= hoy)]
    liberadas = [r for r in filas if r["estado"] == "liberada"]
    por_resp = [r for r in liberadas if r.get("liberada_como") == "respuesta" and (r.get("liberada_en") or "") <= reloj]
    es_jt = persona_id == _jt_id(c)
    if re.search(r"\b(liberad\w*|liberaste|liberaron|resolviste|resuelt\w*|destrabaste|levantaste)\b", t):
        if not liberadas:
            return (f"Todavía no se ha liberado ninguna restricción. Hay {len(vivas)} abierta{'s' if len(vivas) != 1 else ''}"
                    " esperando respuesta o decisión.")
        partes = []
        for r in liberadas[:6]:
            cuando_lib = ""
            if r.get("liberada_en"):
                cuando_lib = (f" a las {r['liberada_en'][11:16]}" if r["liberada_en"][:10] == hoy else
                              f" el {textos.nombre_dia(r['liberada_en'][:10])} a las {r['liberada_en'][11:16]}")
            if (r.get("liberada_como") or "") == "dato" or (r.get("liberada_por") or "") in ("agente", "sistema") or \
                    (r.get("liberada_por") and not c.execute("SELECT 1 FROM personas WHERE id=?",
                                                             (r["liberada_por"],)).fetchone()):
                # un dato, no una persona: nunca «por el persona sin registrar» (verificación R5)
                fuente = {"material": "con el dato de bodega (una llegada o un conteo)",
                          "protocolo": "con el dato de la planilla de protocolos",
                          "tarea_previa": "con el cierre de la tarea previa"}.get(r["tipo"], "con un dato que lo confirmó")
                como_txt = f"{fuente}{cuando_lib}"
            else:
                como = {"respuesta": "con la respuesta de", "orden": "por orden de"}.get(r.get("liberada_como") or "",
                                                                                        "con la respuesta de")
                quien = avisos.quien(c, r["liberada_por"]) if r.get("liberada_por") else "una persona"
                como_txt = f"{como} {quien}{cuando_lib}"
            partes.append(f"{avisos.descripcion(c, r['tarea_id'])} ({r['tarea_id']}, {NOMBRE_CAUSA.get(r['tipo'], r['tipo'])}),"
                          f" {como_txt}")
        return (f"Liberadas: {len(liberadas)} ({len(por_resp)} por una respuesta por WhatsApp): " + "; ".join(partes)
                + (f" y {len(liberadas) - 6} más" if len(liberadas) > 6 else "") + ".")
    # «Esperando respuesta» con la misma definición que «¿quién no ha respondido?» (herramientas.ESPERANDO_SQL):
    # dos consultas seguidas no se contradicen (verificación R5, arquitectura 7).
    try:
        from .herramientas import ESPERANDO_SQL
    except ImportError:
        ESPERANDO_SQL = "r.estado='abierta'"
    esperando = {x[0] for x in c.execute(f"SELECT r.id FROM restricciones r WHERE r.origen='revision_plan' "
                                         f"AND {ESPERANDO_SQL}")}
    from . import rondas

    def situacion(r):
        if r["estado"] == "escalada":
            return "escalada"
        if r["id"] in esperando:
            return "esperando respuesta"
        if r["estado"] == "abierta":
            return "por preguntar"
        tarea = c.execute("SELECT estado FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()
        if tarea and tarea[0] == "bloqueada":
            try:
                res = rondas._reserva_de(c, r["tarea_id"])
            except Exception:
                res = None
            if res and res.get("reserva_id") and res["estado"] != "rechazada":
                return (f"tarea bloqueada, con reserva {res['reserva_id']} "
                        + ("aceptada" if res["estado"] == "aceptada" else "propuesta"))
            return "tarea bloqueada"
        return "en seguimiento"
    sit = {r["id"]: situacion(r) for r in vivas}
    cuenta = defaultdict(int)
    for s in sit.values():
        cuenta["con reserva" if s.startswith("tarea bloqueada, con reserva") else s] += 1
    detalle = []
    if cuenta["esperando respuesta"]:
        detalle.append(f"{cuenta['esperando respuesta']} esperando respuesta")
    if cuenta["escalada"]:
        detalle.append(f"{cuenta['escalada']} escalada{'s' if cuenta['escalada'] != 1 else ''} "
                       + ("a ti" if es_jt else "al jefe de terreno"))
    if cuenta["con reserva"]:
        detalle.append(f"{cuenta['con reserva']} con la tarea bloqueada y su reserva")
    if cuenta["tarea bloqueada"]:
        detalle.append(f"{cuenta['tarea bloqueada']} con la tarea bloqueada")
    if cuenta["en seguimiento"]:
        detalle.append(f"{cuenta['en seguimiento']} en seguimiento")
    if cuenta["por preguntar"]:
        detalle.append(f"{cuenta['por preguntar']} por preguntar")
    texto = (f"Hay {len(vivas)} restricci{'ones' if len(vivas) != 1 else 'ón'} abierta{'s' if len(vivas) != 1 else ''}"
             + (f": {textos.unir(detalle)}" if detalle else "") + f". Liberadas: {len(liberadas)}"
             + (f" ({len(por_resp)} por una respuesta por WhatsApp)" if liberadas else "")
             + (f". No resueltas a tiempo: {len(vencidas)}" if vencidas else "") + ".")
    if vivas:
        texto += " Abiertas: " + "; ".join(
            f"{avisos.descripcion(c, r['tarea_id'])} ({r['tarea_id']}, {textos.nombre_dia(r['fecha_inicio'])}): "
            f"{NOMBRE_CAUSA.get(r['tipo'], r['tipo'])}, {sit[r['id']]}" for r in vivas[:6]) \
            + (f"; y {len(vivas) - 6} más" if len(vivas) > 6 else "") + "."
    return texto


def _que_no_parte(c, persona_id, t, hoy):
    """«¿Qué no parte mañana?» / «¿qué no parte hoy?»: las tareas de ESE día que no parten o siguen abiertas, con la misma
    regla del corte de las 19:30 (bloqueada, en riesgo o por confirmar), su causa y su reserva. Lo de otros días, aparte."""
    from . import rondas
    from .db import ajuste
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    filas = [dict(x) for x in c.execute("SELECT * FROM tareas WHERE fecha_inicio=? ORDER BY id", (fecha,))]
    if not filas:
        return f"{cuando} no hay tareas en el plan."
    revisado = fecha == hoy or bool(ajuste(c, f"revision:{hoy}"))
    con_codigo = _con_codigos(c, persona_id)
    no, abiertas = [], []
    for x in filas:
        if x["estado"] not in ("bloqueada", "en_riesgo", "verificando"):
            continue
        desc = avisos.descripcion(c, x["id"])
        if x["estado"] == "verificando":
            abiertas.append(f"{desc}: por confirmar la tarea previa" + (f" ({x['id']})" if con_codigo else ""))
            continue
        motivo = rondas._motivo_tarea(c, x["id"])
        if x["estado"] == "en_riesgo":
            abiertas.append(f"{desc}: en riesgo, {motivo}" + (f" ({x['id']})" if con_codigo else ""))
            continue
        res = rondas._reserva_de(c, x["id"])
        codigos = x["id"]
        if res and res["estado"] != "rechazada" and res.get("reserva_id"):
            reserva = (f"reserva {'aceptada' if res['estado'] == 'aceptada' else 'propuesta'}: "
                       f"{_reserva_sin_codigo(c, res['reserva_id'])}")
            codigos += f", reserva {res['reserva_id']}"
        else:
            reserva = "sin reserva"
        no.append(f"{desc}: {motivo}, {reserva}" + (f" ({codigos})" if con_codigo else ""))
    partes = []
    if no:
        partes.append(f"{cuando} no parte{'n' if len(no) != 1 else ''} {len(no)} de {len(filas)}: " + "; ".join(no) + ".")
    if abiertas:
        partes.append(("Además, " if no else f"{cuando} ") + f"sigue{'n' if len(abiertas) != 1 else ''} abierta"
                      f"{'s' if len(abiertas) != 1 else ''} {len(abiertas)}: " + "; ".join(abiertas) + ".")
    if not partes:
        if not revisado:
            return (f"{cuando} todavía no lo sé: a las 18:00 reviso las {len(filas)} tareas del plan y a las 19:30 te "
                    "confirmo qué parte.")
        return f"{cuando} parte todo el plan: {len(filas)} tarea{'s' if len(filas) != 1 else ''}."
    if no or abiertas:
        partes.append("Lo demás parte." if revisado else "La revisión completa la hago a las 18:00.")
    try:
        from .lista import lineas_de_impacto
        otras = [l for l in lineas_de_impacto(c) if l.get("fecha") and l["fecha"] > fecha]
    except Exception:
        otras = []
    if otras:
        partes.append("Para después: " + "; ".join(f"{textos.nombre_dia(l['fecha'])}, {l['titulo'][:1].lower() + l['titulo'][1:]} ({', '.join(l['tareas'])})"
                                                   for l in otras[:3])
                      + (f"; y {len(otras) - 3} más en la Lista corta" if len(otras) > 3 else "") + ".")
    return " ".join(partes)


def _que_hice(c, persona_id, t, hoy):
    """«¿Qué hiciste hoy?» (lo que anotó el agente en su bitácora) y «¿a quién le escribiste?» (mensajes de hoy)."""
    if re.search(r"\b(a quien|a quienes)\b", t):
        filas = c.execute("""SELECT persona_id, count(*) n FROM mensajes WHERE direccion='saliente' AND fecha_hora LIKE ?
                              AND (clave IS NULL OR clave NOT LIKE 'consulta:%') GROUP BY persona_id ORDER BY n DESC,
                              persona_id""", (hoy + "%",)).fetchall()
        if not filas:
            return "Hoy todavía no le he escrito a nadie: el primer mensaje del día sale a las 07:00."
        partes = [("a ti" if f[0] == persona_id else avisos.quien(c, f[0])) + f" ({f[1]})" for f in filas]
        return (f"Hoy le escribí a {len(filas)} persona{'s' if len(filas) != 1 else ''} (sin contar las respuestas a "
                "preguntas): " + "; ".join(partes) + ".")
    filas = c.execute("SELECT fecha_hora, titulo FROM acciones_agente WHERE fecha_hora LIKE ? AND tipo!='frescura' "
                      "ORDER BY fecha_hora, id", (hoy + "%",)).fetchall()
    if not filas:
        return "Hoy todavía no hay hitos: el primero es el plan de las 07:00."
    return "Hoy: " + "; ".join(f"{f[0][11:16]} {f[1][:1].lower() + f[1][1:]}" for f in filas[-8:]) + "."


def _subcontrato(c, persona_id, t, hoy):
    """«¿Confirmó el subcontrato?», «¿vienen los de las puertas?»: la confirmación de cada subcontrato con trabajo ese día."""
    r = _llegada_gente(c, t if re.search(r"\b(los de|subcontrato|cuadrilla)\b", t) else "los de " + t, hoy, persona_id)
    if r:
        return r
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    filas = c.execute("""SELECT DISTINCT cu.empresa_id, cu.nombre FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                          WHERE t.fecha_inicio=? AND cu.empresa_id!='EMP-CON' ORDER BY cu.nombre""", (fecha,)).fetchall()
    if not filas:
        return f"{cuando} no hay trabajos de subcontrato en el plan."
    por = defaultdict(list)
    for f in filas:
        conf = c.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                         (f["empresa_id"], fecha)).fetchone()
        est = conf[0] if conf and conf[0] in ("confirmado", "rechazado") else "falta"
        por[est].append(f["nombre"].lower())
    partes = []
    if por["falta"]:
        partes.append("falta la confirmación del subcontrato de " + textos.unir(por["falta"]))
    if por["rechazado"]:
        partes.append("avisó que no viene el subcontrato de " + textos.unir(por["rechazado"]))
    if por["confirmado"]:
        partes.append(("los demás confirmaron" if partes else "confirmaron todos") + f" ({textos.unir(por['confirmado'])})")
    return f"{cuando}: " + "; ".join(partes) + "."


def _protocolo(c, persona_id, t, hoy):
    """«¿Está aprobado el protocolo del 401?», «¿cuándo se cierra el 302?»: el protocolo de instalaciones del recinto y
    las tareas de tabique que dependen de él."""
    deptos = re.findall(r"\b([1-9]\d{2})\b", t)
    if not deptos:
        pend = c.execute("SELECT * FROM protocolos WHERE estado!='aprobado' ORDER BY id").fetchall()
        if not pend:
            return "Todos los protocolos están aprobados."
        return ("Protocolos pendientes: " + "; ".join(f"{avisos.lugar(c, p['recinto_id'])} ({p['id']})" for p in pend)
                + ". Los aprueba oficina técnica; sin aprobación no se cierra ese tabique.")
    tipos = {TIPOS[p] for p in re.findall(r"[a-z]+", t) if p in TIPOS}
    prots = [p for p in c.execute("SELECT p.* FROM protocolos p JOIN recintos r ON r.id=p.recinto_id WHERE r.depto=? "
                                  "ORDER BY p.id", (deptos[0],)) if not tipos or
             c.execute("SELECT tipo FROM recintos WHERE id=?", (p["recinto_id"],)).fetchone()[0] in tipos]
    if not prots:
        return f"No tengo protocolos del departamento {deptos[0]}."
    partes = []
    for p in prots:
        lugar = avisos.lugar(c, p["recinto_id"])
        if p["estado"] == "aprobado":
            tab = c.execute("SELECT id, fecha_inicio, estado FROM tareas WHERE recinto_id=? AND partida_id LIKE 'TAB%' "
                            "AND estado NOT IN ('cumplida') ORDER BY fecha_inicio", (p["recinto_id"],)).fetchone()
            partes.append(f"{lugar}: aprobado" + (f" el {textos.nombre_dia(p['fecha'])}" if p["fecha"] else "")
                          + (f"; el tabique ({tab['id']}, {textos.nombre_dia(tab['fecha_inicio'])}) está "
                             f"{ESTADO_LEGIBLE.get(tab['estado'], tab['estado'])}" if tab else ""))
        else:
            tabs = c.execute("SELECT id, fecha_inicio, estado FROM tareas WHERE recinto_id=? AND partida_id LIKE 'TAB%' "
                             "AND estado NOT IN ('cumplida') ORDER BY fecha_inicio", (p["recinto_id"],)).fetchall()
            extra = ""
            if tabs:
                x = tabs[0]
                extra = (f"; el tabique ({x['id']}, {textos.nombre_dia(x['fecha_inicio'])}) "
                         + ("no parte hasta que se apruebe" if x["estado"] == "bloqueada" else "lo necesita aprobado para cerrarse"))
            r = c.execute("SELECT * FROM restricciones WHERE tarea_id IN (SELECT id FROM tareas WHERE recinto_id=?) AND "
                          "tipo='protocolo' AND estado IN ('abierta','en_seguimiento','escalada') ORDER BY id LIMIT 1",
                          (p["recinto_id"],)).fetchone()
            seg = (" (escalado al jefe de terreno)" if r and r["estado"] == "escalada" else
                   " (se lo pregunté a oficina técnica)" if r else "")
            partes.append(f"{lugar}: pendiente{seg}{extra}")
    return "Protocolo de instalaciones en tabique: " + "; ".join(partes) + ". Lo aprueba oficina técnica."


def _escalaste(c, persona_id, t, hoy):
    """«¿Por qué escalaste la pasta muro?»: la restricción escalada que calza con el texto y su explicación."""
    escaladas = c.execute("""SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                              WHERE r.estado='escalada' ORDER BY t.fecha_inicio, r.id""").fetchall()
    if not escaladas:
        return "Ahora no tengo nada escalado."
    palabras = set(re.findall(r"[a-z0-9]+", t))
    elegida = None
    for r in escaladas:
        det = set(re.findall(r"[a-z0-9]+", plano(r["detalle"] or ""))) | set(re.findall(r"[a-z0-9]+", plano(
            avisos.descripcion(c, r["tarea_id"])))) | {r["tarea_id"].lower()}
        if {w for w in palabras if len(w) > 3} & det:
            elegida = r
            break
    if not elegida:
        objetivo = [x["id"] for x in _buscar_tareas(c, t, hoy)]
        elegida = next((r for r in escaladas if r["tarea_id"] in objetivo), None)
    if not elegida:
        return ("Escalé " + textos.unir([f"{avisos.descripcion(c, r['tarea_id'])} ({r['tarea_id']})" for r in escaladas[:5]])
                + ". Pregúntame por una, por ejemplo «¿por qué escalaste la pasta muro?».")
    tarea = c.execute("SELECT t.*, r.depto, r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?",
                      (elegida["tarea_id"],)).fetchone()
    hora = (elegida["actualizada"] or "")[11:16]
    regla = ("Un «no» o un «no sé» de quien lo resuelve se escala al tiro; si nadie responde, a las 19:00.")
    if elegida["tipo"] == "material":
        expl = _explicar_material(c, tarea, elegida, hoy)
        return (f"Lo escalé a las {hora}: " + expl[:1].lower() + expl[1:] + " " + regla)
    det = (elegida["detalle"] or "").rstrip(".")
    return (f"Lo escalé a las {hora}: {avisos.descripcion(c, tarea['id'])} ({tarea['id']}, "
            f"{textos.nombre_dia(tarea['fecha_inicio'])}): {det[:1].lower() + det[1:] if det else NOMBRE_CAUSA.get(elegida['tipo'])}. "
            + regla)


def _sin_reserva(c, persona_id, t, hoy):
    """«¿Por qué tabiquería no tiene reserva?», «¿por qué no tengo reserva?»: el embudo de esa cuadrilla, con la misma
    lógica de `agente/reserva.py` (las candidatas, por qué cae cada una y quién decide)."""
    from . import agenda, reserva
    persona = _persona(c, persona_id)
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    ids = [i for i in _ids_en(t) if i.startswith("T-")]
    cuadrillas = set()
    if not ids:
        cap = _capataz_de(c, t) or (persona if persona and persona["rol"] == "capataz" else None)
        if cap:
            cuadrillas = {r[0] for r in c.execute("SELECT id FROM cuadrillas WHERE capataz_id=?", (cap["id"],))}
    objetivo = [x for x in _buscar_tareas(c, t, hoy) if x["estado"] in ("bloqueada", "en_riesgo")] if not cuadrillas else []
    if ids:
        objetivo = [dict(x) for x in c.execute("SELECT * FROM tareas WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)]
    if cuadrillas:
        objetivo = [dict(x) for x in c.execute(
            "SELECT * FROM tareas WHERE cuadrilla_id IN (%s) AND fecha_inicio>=? AND estado IN ('bloqueada','en_riesgo') "
            "ORDER BY fecha_inicio, estado!='bloqueada', id" % ",".join("?" * len(cuadrillas)), (*cuadrillas, manana))]
    objetivo = [x for x in objetivo if x["fecha_inicio"] >= hoy] or objetivo

    def tiene_reserva(x):
        f = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=? AND estado!='rechazada' AND "
                      "reserva_id IS NOT NULL", (x["id"],)).fetchone()
        return bool(f)
    sin = [x for x in objetivo if not tiene_reserva(x)]
    if not objetivo:
        if cuadrillas:
            return ("Tu cuadrilla no tiene tareas bloqueadas en los próximos días: no necesita reserva."
                    if persona and persona["rol"] == "capataz" else
                    "Esa cuadrilla no tiene tareas bloqueadas en los próximos días: no necesita reserva.")
        return "Dime la tarea o la cuadrilla, por ejemplo «¿por qué tabiquería no tiene reserva?»."
    if not sin:
        x = objetivo[0]
        return _por_que_reserva(c, persona_id, x["id"].lower(), hoy)
    x = sin[0]
    e = reserva.embudo(c, x["id"])
    desc = avisos.descripcion(c, x["id"])
    cuando = textos.cuando(x["fecha_inicio"], hoy)
    estado = avisos.segun(desc, "no parte", "no parten") if x["estado"] == "bloqueada" else "está en riesgo"
    from .lista import _motivo
    motivo = _motivo(c, c.execute("SELECT * FROM tareas WHERE id=?", (x["id"],)).fetchone()).split(";")[0]
    cabeza = f"{desc[:1].upper() + desc[1:]} ({x['id']}) {estado} {cuando}" + (f" ({motivo})" if motivo else "") + "."
    if e.get("propuesta"):
        return (cabeza + f" En la revisión no quedó reserva; con los datos de ahora la regla encuentra "
                f"{e['propuesta']['descripcion']} ({e['propuesta']['id']}). Lo decide el jefe de terreno.")
    es_capataz = persona and persona["rol"] == "capataz"
    if es_capataz:          # R8c: la frase de MOTOR-C en lenguaje de obra, sin códigos ni jornadas con decimales
        try:
            from . import rondas
            cuerpo = f"No hay reserva: {rondas.frase_capataz_sin_reserva(c, e)}".rstrip(".") + "."
        except Exception:
            cuerpo = f"No hay reserva: {reserva.frase_sin_reserva(e)}."
    else:
        cuerpo = reserva.texto_sin_reserva_jt(e)
        if persona_id != _jt_id(c):
            cuerpo = cuerpo.replace("Tú decides", "Lo decide el jefe de terreno:").replace(": si", ": si")
    chicas = {y["id"] for y in e.get("solo_tamano") or []}
    resto = defaultdict(int)
    for d in e.get("descartadas") or []:
        if d["id"] not in chicas:
            resto[reserva.MOTIVO_CORTO.get(d["filtro"], d["filtro"])] += 1
    if chicas and resto:
        cuerpo += (f" Del resto de {'tus' if es_capataz else 'sus'} {len(e['candidatas'])} candidatas: "
                   + textos.unir([f"{n} {k}" for k, n in sorted(resto.items(), key=lambda z: (-z[1], z[0]))]) + ".")
    return cabeza + " " + cuerpo + (" Lo calcula una regla fija." if es_capataz else
                                     " Lo calcula la regla de reserva, no el modelo.")


def _anafora(c, persona_id, t, hoy):
    """«¿Y eso?», «¿cuál es esa?» justo después de una reserva: se vuelve a explicar la propuesta."""
    m = _ultimo_saliente(c, persona_id)
    if m and m["texto"] and "reserva" in plano(m["texto"]):
        f = _reserva_en_juego(c, persona_id, "", hoy)
        if f and f["reserva_id"]:
            desc_r = avisos.reserva_descripcion(c, f["reserva_id"]).replace(f" ({f['reserva_id']})", "")
            from . import rondas
            botones = " o ".join(f"«{b}»" for b in getattr(rondas, "BOTONES_RESERVA", []) or [])
            return (f"Es la tarea de reserva que te propuse: {desc_r} ({f['reserva_id']}), para que la cuadrilla no pierda "
                    f"el día si {avisos.descripcion(c, f['tarea_id'])} ({f['tarea_id']}) no parte. "
                    + _por_que_reserva(c, persona_id, f["reserva_id"].lower(), hoy)
                    + (f" Respóndeme con un botón: {botones}." if botones and f["estado"] == "propuesta" else ""))
    if m:
        return f"Te lo digo de nuevo: «{_corto(m['texto'], 220)}»"
    return None


def _r5(c, persona_id, texto, t, hoy):
    """Preguntas comunes que caían en «Eso no lo sé» (verificación R4). Devuelve la respuesta o None."""
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    if IA_DECIDE.search(t) and not re.search(r"\beres\b", t) and not ("bloque" in t and re.search(
            r"quien decidio|tu o el modelo|inteligencia artificial|el modelo", t)):
        return PRINCIPIO
    for patron, respuesta in P20:
        if patron.search(t) or patron.search(t.strip(" ?!.¿¡")):
            if respuesta is P20_NECESITA and re.search(r"\b(tarea|cuadrilla|manana|hoy|cielo|tabique|pintura|ceramica|"
                                                        r"puerta|ventana|material|recinto|\d{3}|t-?\d+)\b", t):
                continue          # «¿qué necesita el cielo del 302 para partir?» es de la obra, no del agente
            return respuesta
    if DATOS_FRESCOS.search(t):
        return CARGA_SEMANAL
    if re.search(r"\bque (es|son) (una |la |las )?(tareas? )?(de )?reservas?\b|\bpara que (sirve|es) la reserva\b|"
                 r"\bque es la bolsa\b", t) and not _ids_en(t):
        return QUE_ES_RESERVA
    if re.search(r"\bcomo (eliges|elegiste|escoges|decides|calculas|buscas) (la |las |una )?reservas?\b|"
                 r"\bcomo se elige la reserva\b|\bcriterio de (la )?reserva\b", t):
        return COMO_ELIGE_RESERVA
    if re.search(r"\b(orden(as|aste|a)?|prioriz\w*|ordenada|ordenado)\b", t) and re.search(r"\b(lista|problemas|impacto|"
                                                                                          r"orden)\b", t) and \
            re.search(r"\b(como|por que|que criterio|en que orden|cual es el criterio|con que)\b", t):
        return ORDEN_LISTA
    if re.search(r"\bque es (una |la )?restriccion\b", t):
        return QUE_ES_RESTRICCION
    if re.search(r"\bque (datos|informacion|archivos) (necesitas|ocupas|usas|pides)\b|\bque necesitas (de la obra|para "
                 r"funcionar|para partir)\b|\bcon que datos\b", t):
        return ("Los archivos que la obra ya tiene, una vez por semana: el programa, la receta de cada partida, la carga "
                "del ERP de bodega con sus órdenes de compra y la planilla de protocolos. Lo diario me llega por WhatsApp "
                "de quien lo sabe: el cierre de las 17:00 de cada capataz, las respuestas de la revisión de las 18:00 y "
                "las llegadas y conteos de bodega.")
    if re.search(r"\b(mandarte|enviarte|mando|envio|mandar|enviar)\b.*\b(audio|audios|nota de voz|foto|fotos)\b", t):
        return ("Sí: me puedes escribir, mandar un audio o una foto. El modelo solo entiende lo que dices; lo que cambia "
                "algo te lo leo de vuelta para que lo confirmes con un botón.")
    if re.search(r"\b(cual es|cual seria|que) (la |es la )?reserva (del|de la|de|para)\b", t):
        return _por_que_reserva(c, persona_id, t, hoy)
    if SIN_RESERVA.search(t):
        return _sin_reserva(c, persona_id, t, hoy)
    if SISTEMAS.search(t) and not re.search(r"\bcuant[oa]s?\b", t) or COMPRAS.search(t):
        return _sistemas(c, persona_id, t, hoy)
    if "restriccion" in t:
        if re.search(r"\bpor que\b", t) and _buscar_tareas(c, t, hoy, solo_bloqueadas=True):
            return _por_que(c, persona_id, t, hoy)
        return _restricciones(c, persona_id, t, hoy)
    if SUB_NO_VIENE.search(t):
        dueno = "te lo escalo" if persona_id == _jt_id(c) else "se lo escalo al jefe de terreno"
        decide = "lo decides tú" if persona_id == _jt_id(c) else "lo decide el jefe de terreno"
        return ("Si el subcontrato dice que no viene, o no confirma a tiempo, sus tareas de mañana no parten: " + dueno
                + " (un «no» al tiro; el silencio, a las 19:00) y a las 19:30 van en el corte, con la reserva de la "
                "cuadrilla si la tiene. Reasignar gente o avisarle que no venga " + decide + ".")
    if ESCALA.search(t):
        if persona_id == _jt_id(c):
            return ("Si alguien no responde, a las 18:30 le recuerdo una sola vez; a las 19:00 te mando en un solo mensaje "
                    "todo lo que sigue sin respuesta, y a las 19:30 va en el corte, con su reserva si la tiene. Un «no» o un "
                    "«no sé» te lo escalo al tiro. Ahí decides tú.")
        return ("Si no respondes, a las 18:30 te lo recuerdo una sola vez; a las 19:00 lo ve el jefe de terreno, en un "
                "solo mensaje con todo lo que sigue sin respuesta, y él decide.")
    if not re.search(r"\bpor que\b", t) and re.search(r"\b(que hiciste|que has hecho|que haz hecho|que hizo el agente|a quien(es)? (le |les )?(escribiste|"
                 r"preguntaste|mandaste|avisaste|has escrito))\b", t):
        return _que_hice(c, persona_id, t, hoy)
    if re.search(r"\b(confirmo|confirmaron|confirma|confirman|viene|vienen)\b", t) and re.search(
            r"\b(subcontrato\w*|los de|las puertas|puertas|ventanas|carpinter\w*)\b", t) and not re.search(
            r"\b(cuando|a que hora)\b", t):
        return _subcontrato(c, persona_id, t, hoy)
    if "protocolo" in t or re.search(r"\bcuando se (cierra|cierran)\b", t):
        return _protocolo(c, persona_id, t, hoy)
    if re.search(r"\bpor que (escalaste|escalo|lo escalaste|me escalaste|se escalo)\b", t):
        return _escalaste(c, persona_id, t, hoy)
    if re.search(r"\bcuant[ao]s (tareas )?(parten|salen|van)\b|\bcuantas tareas (hay|tenemos)\b", t):
        return _que_parte(c, persona_id, t, hoy)
    if rol == "capataz" and re.search(r"\b(mi cuadrilla|mi gente|lo mio|mis maestros|mi equipo)\b", t) and re.search(
            r"\b(manana|hoy|pasa|parte|toca|que)\b", t):
        return _mi_plan(c, persona_id, t, hoy)
    if rol != "capataz" and re.search(r"(?<!por )\bque (no parte|no parten|tareas (de manana |de hoy )?no (pueden|parten|van))\b|"
                                      r"\bque se (cae|cayo|para)\b", t):
        return _que_no_parte(c, persona_id, t, hoy)
    if not re.search(r"\bpor que\b", t) and re.search(
            r"\bque problemas hay\b|\bque (esta|hay|tenemos|quedo) bloquead\w*|\bque esta (frenad|parad)\w*|"
            r"\bhay problemas\b|\bque tareas estan bloqueadas\b", t):
        return _mi_plan(c, persona_id if rol in AUTORIZADOS or rol == "capataz" else (_jt_id(c) or persona_id), t, hoy)
    if ANAFORA.match(t.strip()):
        return _anafora(c, persona_id, t, hoy)
    return None


# ---------------------------------------------------------------- ronda 6 (CONSULTAS): verificación R5
SOBRE_MI = ("Sobre mí te puedo contar: ¿quién es mi dueño?, ¿cuándo actúo?, ¿hasta dónde llego sola?, ¿cómo se me "
            "corrige? y ¿qué necesito para funcionar en una empresa real? Escríbeme la que quieras.")
SOBRE_EL_AGENTE = re.compile(r"\b(tu|tus|te|ti|contigo|eres|estas|usted|ustedes|son|agente|el agente|cancha lista|"
                             r"el bot|este bot|la app|el sistema|api)\b")
AGENTE_PROPONE = ("Soy un agente: hago el trabajo, no solo lo anoto. Pregunto, persigo, escalo y propongo, y no escribo "
                  "en el ERP ni en MS Project. Lo que cambia el compromiso lo aprueba una persona con un botón: la "
                  "reserva, el capataz; la reprogramación, el jefe de terreno.")
PROPONE = re.compile(r"\b(son|eres|es) (un |una )?(agente|chatbot|bot)\b.*\b(o|u)\b|\bagente o (un |una )?(chatbot|bot|"
                     r"solo|asistente)\b|\bchatbot\b|\bsolo (propones|proponen|propone|sugieres|sugieren|recomiendas|"
                     r"anotas|registras)\b|\bdecides o (propones|sugieres)\b|\b(tomas|toma|toman) decisiones\b|"
                     r"\bquien (aprueba|acepta|puede aceptar|puede aprobar|autoriza) (los cambios|el cambio|un cambio|"
                     r"la reserva|las reservas|una reserva|la reprogramacion)\b|\bsi se acepta\b|\bdonde se refleja\b|"
                     r"\bdonde se ve (el|ese|un|los) cambios?\b|"
                     r"\bmueves (las |la )?fechas?\b|\b(puedes|podis|puede|sabes) reprogramar\b|\breprogramas\b|"
                     r"\bte tienen que (aprobar|autorizar)\b|\bpaquete de cambios\b|\boficina tecnica (tiene|debe) que "
                     r"cargar\b|\bque (tiene que )?carga\w* oficina tecnica\b|\bque es el (xml|mspdi|csv)\b|\bel xml\b|"
                     r"\bque pasa (cuando|si) (acepto|aceptas|aceptan|se acepta|el capataz acepta) (una |la )?reserva\b")
NOTA_CODIGOS = ("Propongo la equivalencia por nombre y unidad: material del presupuesto, del ERP y de bodega, con la "
                "conversión de unidades, y tarea del programa con su partida. Oficina técnica la confirma una sola vez y "
                "desde ahí el cruce es automático. Un código nuevo se pregunta una vez.")
DATO_VIEJO = ("Para el material tomo el dato más confiable, en este orden: un conteo físico confirmado en las últimas 24 "
              "horas; después, las llegadas «recibidas, por regularizar» que avisa el bodeguero; al final, la carga "
              "semanal del ERP. Si el margen es estrecho, el material es crítico o lleva más de 7 días sin conteo, antes "
              "de comprometer la tarea le pido al bodeguero un conteo dirigido en su mensaje de las 18:00, y el conteo "
              "manda por 24 horas. Si el consumo de los cierres y las salidas difieren en más de 15 %, aviso al bodeguero "
              "y a oficina técnica. Y si una carga semanal tiene más de 8 días, se la pido a su responsable dentro de su "
              "mensaje de las 18:00.")
LP_RELACION = ("Last Planner tiene cuatro niveles. Debería (el programa): lo leo. Puede (plan intermedio y restricciones): "
               "lo hago a diario, de mañana a 5 días hábiles reviso la receta y salgo a liberar restricciones. Se hará "
               "(plan semanal): mantengo las reservas listas y confirmo el plan a las 07:00. Se hizo: recojo el cierre, "
               "calculo el PPC y las causas, y el viernes mando el Pareto. No reemplazo la reunión semanal ni al "
               "planificador: llego a esa reunión con los datos ya reunidos.")
QUE_ES_PPC = ("El PPC es el porcentaje de compromisos del plan semanal que se cumplieron: cumplidos sobre comprometidos, "
              "por día y por semana. Una tarea del plan adelantada como reserva cuenta el día que se hizo; las reservas de "
              "la bolsa van aparte y no entran. Una tarea con diferencia en la imagen del recinto sin resolver (por "
              "ejemplo, un tabique que quedó en estructura) no cuenta como cumplida.")
RESERVAS_EN_PPC = ("Una tarea del plan adelantada como reserva sí cuenta en el PPC, el día que se hizo, porque estaba "
                   "comprometida esta semana. Las reservas de la bolsa no entran al PPC: se informan aparte, como trabajo "
                   "de reserva y horas protegidas.")
REALISTA = ("No lo afirmamos. Es una semana simulada para mostrar los mecanismos: de las tareas cumplidas, las que "
            "partieron por una respuesta o una reserva tienen nombre y código. El piloto lo mide contra la línea base de "
            "la obra.")
QUE_ES_RECETA = ("La receta es lo que una tarea necesita para partir, en seis variables: la tarea previa (que deja el "
                 "frente libre), el material, la cuadrilla, el equipo, el subcontrato y el protocolo. Cada tarde reviso "
                 "las seis para las tareas de los próximos días; si las seis pasan, la tarea queda liberada.")
ESTADOS_TAREA = ("Liberada: los seis chequeos pasan y la tarea puede partir. En riesgo: algún chequeo está pendiente de "
                 "respuesta y su plazo no ha vencido, o depende de una tarea bloqueada. Bloqueada: un chequeo falló de "
                 "forma definitiva («no hay», «no llega») o venció su plazo sin solución.")
LOOKAHEAD = ("Hago la parte de corto plazo del plan intermedio (lookahead): de mañana a 5 días hábiles reviso la receta de "
             "cada tarea y salgo a liberar lo que falta (make-ready). El plan intermedio de varias semanas sigue siendo "
             "del planificador.")
CLIMA_LP = ("No reviso el clima en la receta: es la séptima precondición de Koskela (condiciones externas) y queda como "
            "alerta en la hoja de ruta. Si llueve y eso frena una tarea, el capataz me lo dice en el cierre y queda como "
            "causa «clima».")
BUFFER = ("La bolsa de reservas es el buffer de trabajo ejecutable de Ballard (workable backlog): tareas que ya pasan la "
          "receta y que una cuadrilla puede tomar si la suya no parte. La reserva la propone el código y la acepta el "
          "capataz.")


def _n(x, s="", p="s"):
    return s if x == 1 else p


def _metricas(c, persona_id, t, hoy):
    """Las cifras del pitch por WhatsApp, con la misma cifra y la misma etiqueta que la pantalla Semana y cifras.json
    (todas leídas de `agente.semana`; nunca escritas a mano). «En riesgo» es otra cifra y va aparte."""
    from . import semana
    pide_prot = bool(re.search(r"proteg\w*|salv\w*|ahorr\w*", t))
    pide_destr = bool(re.search(r"destrab\w*|gracias a (una|las) respuesta", t))
    pide_res = bool(re.search(r"\breservas?\b", t)) and not pide_destr
    partes = []
    h = semana.hh_protegidas(c)
    if pide_prot or pide_res or not pide_destr:
        n, k = h["reservas_aceptadas"], h.get("cubrieron_bloqueada", 0)
        sc = h.get("sin_carga") or []
        if not n:
            partes.append("Todavía no hay reservas aceptadas: 0 HH protegidas.")
        else:
            linea = (f"{n} reserva{_n(n)} aceptada{_n(n)}"
                     + (f"; {'las ' + str(k) + ' que cubrieron' if k != 1 else 'la que cubrió'} una tarea bloqueada "
                        f"protegi{'eron' if k != 1 else 'ó'} {textos.numero(h['hh'])} HH (horas de cuadrilla que se "
                        "habrían perdido)" if k else "; ninguna cubrió una tarea bloqueada: 0 HH protegidas")
                     + (f"; {', '.join(sc)} llen{'aron' if len(sc) != 1 else 'ó'} un día sin carga" if sc else "") + ".")
            if h.get("detalle") and (pide_prot or pide_res):
                linea += " Detalle: " + "; ".join(f"{d['reserva']} por {d['tarea_bloqueada']}, {textos.numero(d['hh'])} HH"
                                                  for d in h["detalle"]) + "."
            partes.append(linea)
        if pide_res:
            try:
                filas = c.execute("SELECT estado, nota_decision FROM cambios_programa WHERE origen='reserva'").fetchall()
            except Exception:
                filas = []
            vencidas = sum(1 for f in filas if f["estado"] == "rechazado" and (f["nota_decision"] or "").startswith("Vencida"))
            # R8 (pedido de STOCK): «Ver otra» o «Cambiada por TR-06» no es un rechazo: se pidió otra reserva
            otras = sum(1 for f in filas if f["estado"] == "rechazado" and (f["nota_decision"] or "").startswith(
                ("Ver otra", "Cambiada por")))
            rech = sum(1 for f in filas if f["estado"] == "rechazado") - vencidas - otras
            pend = sum(1 for f in filas if f["estado"] == "propuesto")
            linea = f"Propuse {len(filas)} reserva{_n(len(filas))} esta semana"
            extra = [f"{x} {e}" for x, e in ((n, "aceptada" + _n(n)), (pend, "por decidir"), (rech, "rechazada" + _n(rech)),
                                               (otras, "cambiada" + _n(otras) + " por otra"),
                                               (vencidas, "sin efecto")) if x]
            partes.append(linea + (f": {textos.unir(extra)}" if extra else "") + ". Las acepta el capataz con un botón.")
    if pide_destr or pide_prot or not pide_res:
        d = semana.hh_destrabadas(c)
        if pide_destr or not pide_prot:
            partes.append(f"HH destrabadas en la semana: {textos.numero(d['hh'])} HH, de {d['tareas']} tarea{_n(d['tareas'])} "
                          f"que parti{'eron' if d['tareas'] != 1 else 'ó'} gracias a una respuesta antes de partir.")
            reloj = ahora(c)
            corte = min(reloj, f"{hoy} 19:30")
            try:
                hoy_lib = semana.liberadas_por_respuesta(c, f"{hoy} 00:00", corte) if reloj[11:16] >= "18:00" else []
            except Exception:
                hoy_lib = []
            if hoy_lib:
                hh_hoy = semana.redondear(sum(semana._hh(c, x["tarea_id"], exactas=True) for x in hoy_lib), 1)
                partes.append(("Al corte de las 19:30 de hoy" if reloj[11:16] >= "19:30" else "Hoy, hasta ahora")
                              + f", una respuesta dejó liberada{_n(len(hoy_lib))} {len(hoy_lib)} tarea{_n(len(hoy_lib))}: "
                              f"{textos.numero(hh_hoy)} HH destrabadas al corte. Entran a la semana cuando parten.")
    partes.append("Fórmula: trabajadores × 8 h × jornadas (máximo una). Las horas-hombre en riesgo de la lista corta son "
                  "otra cifra: pregúntame «¿cuántas HH en riesgo?».")
    return " ".join(partes)


def _no_cumplidas(c):
    """«¿Qué compromisos no se cumplieron?»: los del registro de la semana, con su causa y su origen."""
    from . import semana
    p = semana.ppc(c)
    no = p.get("no_cumplidas") or []
    if not no:
        return "Esta semana no hay compromisos del plan no cumplidos en los días cerrados."
    filas = []
    for x in no:
        causa = NOMBRE_CAUSA.get(x.get("causa") or "", x.get("causa") or "sin causa")
        filas.append(f"{avisos.descripcion(c, x['tarea_id'])} ({x['tarea_id']}, {textos.nombre_dia(x['fecha'])}): {causa}")
    s_ = p["semana"]
    return (f"No se cumplieron {len(no)} compromiso{_n(len(no))} del plan semanal: " + "; ".join(filas) + "."
            + (f" PPC de la semana: {s_['ppc']} % ({s_['cumplidas']} de {s_['comprometidas']})." if s_.get("ppc") is not None
               else "") + " Pregúntame por una, por ejemplo «¿por qué no se cumplió " + no[0]["tarea_id"] + "?».")


def _trazabilidad(c):
    """«¿Qué tareas partieron gracias a una respuesta?»: semana.trazabilidad."""
    from . import semana
    tr = semana.trazabilidad(c)
    if not tr:
        return "Esta semana todavía no hay compromisos cumplidos que partieran por una respuesta o una reserva."
    resp = [x for x in tr if x["partio_por"] == "respuesta"]
    res = [x for x in tr if x["partio_por"] == "reserva"]
    partes = []
    if resp:
        partes.append(f"{len(resp)} partieron gracias a una respuesta: " + ", ".join(x["tarea_id"] for x in resp))
    if res:
        partes.append(f"{len(res)} por una reserva: " + ", ".join(f"{x['tarea_id']} ({x['codigo']})" for x in res))
    return ("De los compromisos cumplidos de la semana, " + "; ".join(partes) + ". Cada uno tiene su código en la "
            "pantalla Semana.")


def _anteriores(c):
    from . import semana
    prev = semana.anteriores(c)
    p = semana.ppc(c)["semana"]
    if not prev:
        return "No tengo el PPC de semanas anteriores de esta obra."
    filas = [f"semana del {int(x['semana_inicio'][8:10])}/{int(x['semana_inicio'][5:7])}: {x['ppc']} % ({x['cumplidas']} de "
             f"{x['comprometidas']})"
             for x in prev if x["ppc"] is not None]
    return ("PPC de las semanas anteriores, con la misma regla (compromisos del plan semanal): " + "; ".join(filas) + "."
            + (f" Esta semana, hasta ahora: {p['ppc']} % ({p['cumplidas']} de {p['comprometidas']})." if p.get("ppc") is not None
               else "") + " En esas semanas no había reservas de la bolsa.")


def _ppc_dia(c, t):
    """«¿Por qué el PPC del martes es 71?»: el día, con lo no cumplido y su causa."""
    from . import semana
    p = semana.ppc(c)
    dias = {"lunes": "lun", "martes": "mar", "miercoles": "mie", "jueves": "jue", "viernes": "vie", "sabado": "sab"}
    clave = next((v for k, v in dias.items() if re.search(rf"\b{k}\b", t)), None)
    d = next((x for x in p["por_dia"] if clave and plano(x["dia"]).startswith(clave)), None)
    if not d or d["ppc"] is None:
        return None
    no = [x for x in p.get("no_cumplidas") or [] if x["fecha"] == d["fecha"]]
    return (f"El {textos.nombre_dia(d['fecha'])}: {d['cumplidas']} de {d['cumplidas'] + d['no_cumplidas']} compromisos "
            f"cumplidos ({d['ppc']} %)." + (" No se cumplieron: " + "; ".join(
                f"{avisos.descripcion(c, x['tarea_id'])} ({x['tarea_id']}), {NOMBRE_CAUSA.get(x['causa'] or '', x['causa'] or 'sin causa')}"
                for x in no) + "." if no else ""))


def _resumen(c, persona_id, t, hoy):
    """«¿Cómo vamos?», «¿cómo va la obra?», «resumen», «¿novedades?»: PPC, mañana, restricciones y reservas, en pocas
    líneas y con las mismas cifras de la pantalla."""
    from . import semana
    from .db import ajuste
    partes = []
    try:
        s_ = semana.ppc(c)["semana"]
        partes.append(f"PPC de la semana hasta ahora: {s_['cumplidas']} de {s_['comprometidas']} compromisos cumplidos "
                      f"({s_['ppc']} %)." if s_["comprometidas"] else "PPC de la semana: todavía no hay días cerrados.")
    except Exception:
        pass
    from . import agenda
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    filas = c.execute("SELECT * FROM tareas WHERE fecha_inicio=? ORDER BY id", (manana,)).fetchall()
    if filas:
        if ajuste(c, f"revision:{hoy}"):
            no = [x["id"] for x in filas if x["estado"] == "bloqueada"]
            abiertas = [x["id"] for x in filas if x["estado"] in ("en_riesgo", "verificando")]
            parten = len(filas) - len(no) - len(abiertas)
            partes.append(f"Mañana {textos.nombre_dia(manana)}: parten {parten} de {len(filas)}"
                          + (f"; no parte{'n' if len(no) != 1 else ''} {len(no)} ({', '.join(no)})" if no else "")
                          + (f"; sigue{'n' if len(abiertas) != 1 else ''} abierta{_n(len(abiertas))} {len(abiertas)} "
                             f"({', '.join(abiertas)})" if abiertas else "") + ".")
        else:
            partes.append(f"Mañana {textos.nombre_dia(manana)}: {len(filas)} tarea{_n(len(filas))} en el plan; a las 18:00 "
                          "reviso que estén listas.")
    try:
        from .lista import lineas_de_impacto
        lineas = lineas_de_impacto(c)
    except Exception:
        lineas = []
    if lineas:
        l0 = lineas[0]
        partes.append(f"En la lista corta hay {len(lineas)} problema{_n(len(lineas))} abierto{_n(len(lineas))}; el primero: "
                      f"{l0['titulo'][:1].lower() + l0['titulo'][1:]} ({', '.join(l0['tareas'])}).")
    else:
        partes.append("No hay tareas bloqueadas ni en riesgo en los próximos días.")
    vivas = c.execute("""SELECT count(*) FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                          WHERE r.estado IN ('abierta','en_seguimiento','escalada') AND t.fecha_inicio>?""", (hoy,)).fetchone()[0]
    lib = c.execute("SELECT count(*) FROM restricciones WHERE estado='liberada'").fetchone()[0]
    esc = c.execute("""SELECT count(*) FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                        WHERE r.estado='escalada' AND t.fecha_inicio>?""", (hoy,)).fetchone()[0]
    partes.append(f"Restricciones: {vivas} abierta{_n(vivas)}" + (f" ({esc} escalada{_n(esc)})" if esc else "")
                  + f" y {lib} liberada{_n(lib)}.")
    try:
        h = semana.hh_protegidas(c)
        pend = c.execute("SELECT count(*) FROM propuestas_reserva WHERE estado='propuesta' AND reserva_id IS NOT NULL").fetchone()[0]
        if h["reservas_aceptadas"] or pend:
            partes.append(f"Reservas: {h['reservas_aceptadas']} aceptada{_n(h['reservas_aceptadas'])}"
                          + (f" ({textos.numero(h['hh'])} HH protegidas)" if h["reservas_aceptadas"] else "")
                          + (f" y {pend} por decidir" if pend else "") + ".")
    except Exception:
        pass
    partes.append("Pregúntame «¿qué no parte mañana?» o «¿quién no ha respondido?» para el detalle.")
    return " ".join(partes)


def _dialogo_reserva(c, persona_id, t, hoy):
    """El capataz con una reserva por decidir: «¿hay otra?», «¿qué pasa si no la acepto?», «¿cuánto demora?»,
    «¿dónde queda el pasillo del piso 4?» (verificación R5, adversarial 8)."""
    f = _reserva_en_juego(c, persona_id, " ".join(_ids_en(t)), hoy)
    if not f or not f["reserva_id"]:
        return None
    desc_r = avisos.reserva_descripcion(c, f["reserva_id"]).replace(f" ({f['reserva_id']})", "")
    desc_t = avisos.descripcion(c, f["tarea_id"])
    tarea = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (f["tarea_id"],)).fetchone()
    dia = textos.nombre_dia(tarea[0]) if tarea else "mañana"
    if re.search(r"\b(otra|otras|opciones|alternativa\w*|algo mas)\b", t):
        try:
            from . import reserva
            e = reserva.embudo(c, f["tarea_id"])
            otras = [x for x in e["candidatas"] if x["pasa"] and x["id"] != f["reserva_id"]]
        except Exception:
            otras = []
        if otras:
            o = otras[0]
            return (f"Sí: la siguiente que pasa la receta es {o['descripcion']} ({o['id']}). Si la prefieres, toca «Ver otra» "
                    f"en el mensaje de la reserva. La propuesta sigue siendo {desc_r} ({f['reserva_id']}).")
        return (f"No hay otra que pase la receta para el {dia}: la única es {desc_r} ({f['reserva_id']}). Si no te sirve, "
                "dime «Prefiero esperar» y le aviso al jefe de terreno.")
    if re.search(r"\b(si no|no la)\b.*\b(acepto|tomo|tomamos|aceptamos|quiero)\b|\bque pasa si no\b", t):
        return (f"Si no la tomas, tu cuadrilla queda sin tarea el {dia} mientras {desc_t} ({f['tarea_id']}) no parta, y le "
                "aviso al jefe de terreno, que puede proponerte otra cosa. Nadie te la impone: decides tú.")
    if re.search(r"\b(cuanto (demora|dura|se demora|tiempo)|cuantos dias|cuantas jornadas)\b", t):
        fila = c.execute("""SELECT x.cantidad, p.rendimiento_dia, p.unidad FROM (SELECT id, partida_id, cantidad FROM tareas
                             UNION ALL SELECT id, partida_id, cantidad FROM tareas_reserva) x JOIN partidas p
                             ON p.id=x.partida_id WHERE x.id=?""", (f["reserva_id"],)).fetchone()
        if fila and fila["rendimiento_dia"]:
            j = fila["cantidad"] / fila["rendimiento_dia"]
            return (f"{desc_r[:1].upper() + desc_r[1:]} ({f['reserva_id']}) son {textos.numero(fila['cantidad'])} "
                    f"{fila['unidad'] or ''} a {textos.numero(fila['rendimiento_dia'])} por día: unas "
                    f"{textos.numero(round(j, 1))} jornada{_n(round(j, 1))} de tu cuadrilla.").replace("  ", " ")
        return None
    if re.search(r"\bdonde (queda|esta|es)\b", t):
        fila = c.execute("""SELECT r.* FROM (SELECT id, recinto_id FROM tareas UNION ALL SELECT id, recinto_id FROM
                             tareas_reserva) x JOIN recintos r ON r.id=x.recinto_id WHERE x.id=?""",
                         (f["reserva_id"],)).fetchone()
        bloq = c.execute("SELECT r.* FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?",
                         (f["tarea_id"],)).fetchone()
        piso = re.search(r"\bpiso (\d)\b", t)
        if piso and fila and int(piso.group(1)) != fila["piso"]:
            return f"El piso {piso.group(1)} no es el de tu reserva: {desc_r} ({f['reserva_id']}) queda en el piso {fila['piso']}."
        if fila:
            return (f"{desc_r[:1].upper() + desc_r[1:]} ({f['reserva_id']}) queda en el piso {fila['piso']}"
                    + (f", departamento {fila['depto']}" if fila["depto"] else "")
                    + (f"; {desc_t} está en el piso {bloq['piso']}" if bloq else "") + ".")
    return None


def _r6(c, persona_id, texto, t, hoy):
    """Lo que la verificación R5 encontró sin respuesta o con la respuesta equivocada. Devuelve la respuesta o None."""
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    limpio = t.strip(" ?!.¿¡")
    if re.match(r"^(y |hola,? |hola |alo,? )?(quien es|quien es usted|usted quien es|y usted|quien sera|quien eres tu|"
                r"quien me escribe|quien habla|de donde me (escriben|escribes)|quien es este numero|quien eres usted)$", limpio):
        return _quien_soy(c, persona_id)
    if re.search(r"\bcodigos?\b.*\b(no calzan|no coinciden|distintos|diferentes|no cuadran)\b|\bhomologa\w*\b", t):
        return NOTA_CODIGOS
    if re.search(r"\beres (el |un |una )?(chatgpt|gpt|gemini|una ia|ia|inteligencia artificial|bot|chatbot)\b", t):
        return SOY_IA          # ESPEC §23.2: un sí honesto, nunca «No»
    if re.search(r"\bse cae (el )?(internet|whatsapp|la senal|la red)\b|\bsin (internet|senal)\b", t):
        return ("Si se cae la conexión, lo que no alcanza a salir queda en la bandeja, con su hora: nunca se pierde y sale "
                "cuando vuelve. La revisión, el orden y la reserva los calcula el código con los datos que ya tengo.")
    if re.search(r"\b(te da|te dan|te dio|te dieron|si alguien te)\b.*\bdato\b|\bdato (incorrecto|equivocado|falso)\b.*\b(te|si)\b",
                 t):
        return P20_EQUIVOCAS
    if re.match(r"^(y )?(que hora es|que horas son|me das la hora|que dia es hoy|que dia es)$", limpio):
        reloj = ahora(c)
        return f"Son las {reloj[11:16]} del {textos.nombre_dia(reloj[:10])} (hora de la obra)."
    if rol in AUTORIZADOS and re.search(r"\b(cual es|muestrame|dame|mandame|ver|como esta|que dice|que hay en) (la |tu )?"
                                        r"lista( corta)?\b", t):
        return _mi_plan(c, persona_id, "lista de impacto", hoy)
    if re.search(r"\bcausas? raiz\b", t) and not _ids_en(t):
        return _pareto(c)
    if re.search(r"\bque pasa con (las|los) (puertas|ventanas|carpinter\w*|subcontrat\w*|de las puertas)\b", t):
        return _subcontrato(c, persona_id, t, hoy)
    if re.search(r"\b(dato|datos|stock|carga|base|bases|informacion|kardex|inventario)\b.*\b(viejo|vieja|viejos|"
                 r"desactualizad\w*|atrasad\w*|antigu\w*|no esta al dia|malo|mala|equivocad\w*|incorrect\w*|no calza|"
                 r"no cuadra|no es real|no coincide)\b|\b(stock|dato|datos|inventario)\b.*\b(esta|estan) al dia\b|"
                 r"\bstock (del erp|del sistema)\b.*\b(mal|malo|falla|no)\b", t):
        return DATO_VIEJO
    if PROPONE.search(t) and not _ids_en(t):
        if re.search(r"\bque es el (xml|mspdi|csv)\b|\bel xml\b", t):
            return ("Es el paquete de cambios en el formato de MS Project (XML, MSPDI), solo con las tareas cambiadas; va "
                    "junto a un CSV. Oficina técnica lo revisa y lo carga en el programa oficial en su ciclo normal. Yo no "
                    "escribo en MS Project.")
        if re.search(r"\bquien (aprueba|acepta|puede aceptar|puede aprobar|autoriza) (la reserva|las reservas|una reserva)\b",
                     t):
            return ("La reserva la acepta el capataz de la cuadrilla con un botón; el jefe de terreno puede cambiarla o dar "
                    "la orden. El jefe de obra no la acepta. Al aceptarse queda en el plan de mañana, en el registro de la "
                    "semana, en el paquete de cambios para MS Project y en la bitácora de la tarea.")
        if re.search(r"\bque pasa (cuando|si) .*reserva\b", t):
            return ("La acepta el capataz de la cuadrilla con un botón. Al aceptarla, la cuadrilla hace la reserva en vez de "
                    "la tarea que no parte, y queda en cuatro lugares: "
                    "el plan de mañana (te llega a las 19:30 y a las 07:00), el registro Last Planner de la semana, el "
                    "paquete de cambios para MS Project que oficina técnica revisa y carga, y la bitácora de la tarea.")
        return _sistemas(c, persona_id, "", hoy, base=AGENTE_PROPONE + " ")
    if re.search(r"\bque reserva (tiene|tuvo|le toca|hay para|le diste|le propusiste)\b", t) or \
            re.match(r"^(y )?cual es (la|mi|su) reserva$", limpio):
        return _por_que_reserva(c, persona_id, t, hoy)
    # Last Planner: conceptos (antes de _ppc, que solo da la cifra)
    if re.search(r"\breservas?\b.*\b(cuentan?|entran?)\b.*\bppc\b|\bppc\b.*\breservas?\b", t):
        return RESERVAS_EN_PPC
    if re.search(r"\b(es )?realista\b|\bsubir \d+ puntos\b|\b\d+ puntos\b.*\bppc\b", t):
        return REALISTA
    if re.search(r"\bque (es|significa) (el |la )?ppc\b|\bcomo (calculas|se calcula|sacas|mides) (el |la )?ppc\b|"
                 r"\bque mide el ppc\b", t):
        return QUE_ES_PPC
    if re.search(r"\bpor que\b.*\bppc\b.*\b(lunes|martes|miercoles|jueves|viernes)\b|\bppc del (lunes|martes|miercoles|"
                 r"jueves|viernes)\b", t):
        r = _ppc_dia(c, t)
        if r:
            return r
    if re.search(r"\blast planner\b|\breunion semanal\b|\bdeberia\b.*\bpuede\b|\bse hara\b|\bse hizo\b.*\bse hara\b", t) \
            and not re.search(r"\bcomo va\b|\bcual es\b", t):
        return LP_RELACION
    if re.search(r"\blookahead\b|\bplan intermedio\b|\bmake[ -]?ready\b", t):
        return LOOKAHEAD
    if re.search(r"\b(revisas|ves|miras|consideras|chequeas) el clima\b|\bclima\b.*\b(receta|revisas|consideras)\b|"
                 r"\bkoskela\b", t):
        return CLIMA_LP
    if re.search(r"\bbuffer\b|\bballard\b|\bworkable\b|\bque es la bolsa\b", t):
        return BUFFER
    if re.search(r"\bque es (la |una )?receta\b|\bque (revisas|chequeas|miras) (en|de) (cada|una) tarea\b|"
                 r"\bque variables\b|\bseis variables\b|\b6 variables\b", t):
        return QUE_ES_RECETA
    if re.search(r"\bque (significa|es) (que )?(una tarea )?(este |esta )?(liberada|en riesgo|bloqueada)\b|"
                 r"\bque es una tarea (liberada|en riesgo|bloqueada)\b", t):
        return ESTADOS_TAREA
    # las cifras del pitch y del registro de la semana
    if re.search(r"\bsemanas? (anterior\w*|pasad\w*)\b|\bppc (de )?antes\b", t):
        return _anteriores(c)
    if re.search(r"\bque (compromisos|tareas) no se (cumplieron|cumplio|cumplen)\b|\bque compromisos (fallaron|no se)\b|"
                 r"\bcuales no se cumplieron\b|(?<!por )\bque no se cumplio\b", t) and not _ids_en(t):
        return _no_cumplidas(c)
    if re.search(r"\bpartieron (gracias|por)\b|\btrazabilidad\b|\bde donde salen los puntos\b", t):
        return _trazabilidad(c)
    if re.search(r"\b(proteg\w*|destrab\w*|salvaste|salvaron|ahorraste)\b", t) and re.search(
            r"\b(hh|horas?|horas?[ -]hombre|cuadrilla|reservas?|cuant\w*|tareas)\b", t) and "restriccion" not in t:
        return _metricas(c, persona_id, t, hoy)
    if re.search(r"\b(cuant[oa]s|que|cuales)\b.*\breservas\b.*\b(aceptad\w*|aceptaron|acepto|propus\w*|propuest\w*|"
                 r"tomaron|tomadas|hay)\b|\breservas (aceptadas|propuestas)\b|\bcuantas reservas\b", t):
        return _metricas(c, persona_id, t + " reservas", hoy)
    # estado general
    if re.search(r"\bcomo (va|esta|anda|vamos con|van) (la obra|todo|las cosas|la semana)\b|\bestado de la obra\b|"
                 r"\bque paso hoy\b|\bnovedades\b|\balgo (que|q) (deba|debo|tenga que|tengo que) saber\b|"
                 r"\bestamos bien para manana\b|\bcomo (termino|cerro|quedo) (el dia|la jornada|la semana)\b|"
                 r"^(y )?(como vamos|como estamos|resumen|dame un resumen|un resumen)$", limpio):
        if rol == "capataz":
            return _mi_plan(c, persona_id, "manana", hoy)
        return _resumen(c, persona_id, t, hoy)
    if rol == "capataz":
        r = None
        if re.search(r"\b(otra|otras|opciones|alternativa\w*)\b|\bsi no (la )?(acepto|tomo|tomamos|aceptamos|quiero)\b|"
                     r"\bque pasa si no\b|\bcuanto (demora|dura|se demora|tiempo)\b|\bdonde (queda|esta)\b", t):
            r = _dialogo_reserva(c, persona_id, t, hoy)
        if r:
            return r
    return None


# ---------------------------------------------------------------- ronda 8 (CONSULTAS): verificación R7 y ESPEC §23
SOY_IA = ("Sí, soy un agente con IA: el modelo entiende lo que escribes o dictas; lo que hago lo deciden reglas y lo "
          "aprueban las personas. No soy ChatGPT.")
NO_PERSONA = ("No soy una persona: soy un agente con IA. El modelo entiende lo que escribes o dictas; lo que hago lo "
              "deciden reglas y lo aprueban las personas. No soy ChatGPT.")
NO_SOLA = "No sola: propongo y el jefe de terreno aprueba."
REPROGRAMAR = (NO_SOLA + " No muevo fechas ni cambio el programa: si una tarea no puede partir, propongo la "
               "reserva o el cambio de fecha. La reserva la acepta el capataz; reprogramar lo decide el jefe de terreno "
               "con un botón, y queda en el paquete de cambios para MS Project.")
REPROGRAMAR_JT = " Para darme la orden: «mueve el cielo del 302 al viernes»; te mando el cambio para que lo apruebes."
ESPECIFICA = re.compile(r"\b(\d{3}|tr?-?\d{2,3}|cielo|tabique|pintura|ceramica|puerta|ventana|bano|estar|dormitorio|"
                        r"pasillo)\b")
NO_DECIDO = ("No: propongo, no decido. Pregunto, insisto y escalo. No cambio el programa: lo que cambia un compromiso lo "
             "aprueba una persona con un botón (la reserva, el capataz; reprogramar y levantar un bloqueo, el jefe de "
             "terreno). Lo único que libero sin botón es una restricción, cuando la respuesta de quien la resuelve o el "
             "dato de bodega lo confirman.")
API_TXT = ("Para partir no hace falta API ni permisos de escritura: leo los archivos que la obra ya tiene, una vez por "
           "semana (nivel 1), y lo aprobado queda en un paquete de cambios (CSV y XML de MS Project) que oficina técnica "
           "carga en su ciclo normal. Una API de solo lectura (nivel 3) es opcional, para escalar. En la etapa de "
           "integración, el mismo paquete se puede escribir por API, con aprobación previa de planificación. No escribo "
           "en el ERP.")
SI_OT_NO_CARGA = ("En terreno no se pierde nada: el cambio aprobado ya está en el plan de Cancha Lista y en el registro "
                  "Last Planner, y la cuadrilla lo recibe a las 19:30 y a las 07:00. El paquete de cambios espera el ciclo "
                  "normal de oficina técnica (diario o el viernes); mientras no lo cargue, el programa oficial sigue como "
                  "estaba. Yo no escribo en MS Project.")
SI_NO_APRUEBA = ("queda rechazado, con quién, cuándo y su motivo, y no cambia nada: la tarea sigue con su fecha y no entra "
                 "al paquete de cambios. Si esa tarea no puede partir, va en el corte de las 19:30 y, al cierre, en el "
                 "registro de la semana con su causa.")
SI_NO_ACEPTA = ("Si el capataz no la acepta («Prefiero esperar»), queda anotado y no cambia nada: la cuadrilla se queda "
                "con su tarea y, si no parte, pierde el día. El jefe de terreno lo ve en la lista y decide: puede cambiar "
                "la reserva, dar la orden o reprogramar. Nadie acepta una reserva por el capataz, salvo el jefe de "
                "terreno; yo nunca.")
CAPATAZ_DICE_NO = ("Un «no» del capataz se anota tal cual, sin discutir. Si es sobre la tarea previa o una restricción, la "
                   "tarea que depende de eso queda bloqueada y se lo escalo al jefe de terreno al tiro; si es sobre la "
                   "reserva, la cuadrilla se queda con su tarea y el jefe de terreno decide. Nada cambia sin que una "
                   "persona lo apruebe.")
SI_ACEPTA = ("La acepta el capataz de la cuadrilla con un botón. Al aceptarla, la cuadrilla hace la reserva en vez de la "
             "tarea que no parte, y queda en cuatro lugares: el plan de mañana (te llega a las 19:30 y a las 07:00), el "
             "registro Last Planner de la semana, el paquete de cambios para MS Project que oficina técnica revisa y "
             "carga, y la bitácora de la tarea.")
ME_EQUIVOCO = ("Se corrige sin problema. Antes de anotar te leo de vuelta lo que entendí («Entendí: … ¿Correcto?») y puedes "
               "tocar «Corregir». Si ya quedó anotado, escríbeme qué cambió y lo corrijo; cada cambio queda con quién, "
               "cuándo y por qué.")
PUEDO_EQUIVOCARME = ("Sí, puedo entender mal un audio o un texto. Confirmo antes de anotar («Entendí: … "
                     "¿Correcto?», con «Sí, correcto» o «Corregir») y cada cambio queda con quién, cuándo y por qué. Las "
                     "cifras y el orden de la lista no los saca el modelo: los calcula el código. Si un dato mío está mal, "
                     "dime cuál y lo corrijo.")
REGISTRO = ("Sí: cada mensaje, cada respuesta y cada cambio quedan en la bitácora de la tarea, con quién, cuándo y por "
            "qué. Lo que cambia el compromiso queda además con quién lo aprobó y a qué hora.")
MIENTE = ("No acuso a nadie. Si lo que declara el capataz no calza con la imagen del recinto, primero le pregunto (derecho "
          "a réplica) y le paso las dos versiones al jefe de terreno, que decide. Una tarea con una diferencia sin "
          "resolver no cuenta como cumplida en el PPC.")
INVENTAS = ("Las cifras no las inventa el modelo: salen de la base de la obra y las calcula el código (stock, PPC, horas y "
            "plazos). El modelo solo entiende lo que la gente escribe, dicta o fotografía, y lo que entiende te lo leo de "
            "vuelta antes de anotarlo. Cada dato tiene su fuente: pregúntame «¿de dónde sacas eso?».")
# R8c (informe 21 §3.1 corregido): al modelo le llega el mensaje o la nota de voz y, si la persona está respondiendo, la
# pregunta del agente (`_interpretar`); nunca una base completa. «Google» solo si lo preguntan (DATOS_GOOGLE).
DATOS_TXT = ("Los datos quedan en la base de la obra: los mensajes, las respuestas y la bitácora de cada tarea. Cada persona "
             "ve su propia conversación por el WhatsApp de la empresa, y el jefe de terreno ve la lista y la bitácora. Al "
             "modelo le llega tu mensaje, o tu nota de voz para transcribirla, y si me estás respondiendo, mi pregunta. "
             "Nunca una base completa: ni el programa, ni el kárdex, ni los precios. El audio no se guarda. Tus datos son "
             "para coordinar la obra, no para evaluarte, y en esta demo todo es ficticio.")
DATOS_GOOGLE = (" El modelo es de Google y lo uso por API: con la cuota pagada, Google no usa esos datos para mejorar sus "
                "productos.")
PRIV_DATOS = re.compile(r"\b(mis|tus|los|nuestros|sus) datos\b|\b(mi|la|nuestra|tu|su) informacion\b|\b(mis|los|nuestros) "
                        r"mensajes\b|\blo que (te |le )?(escribo|digo|dicto|mando|hablamos)\b|\b(las|mis) conversaciones\b|"
                        r"\b(mis|los|tus|nuestros) audios\b|\b(mi|el|tu) audio\b|\b(mis|las|tus) notas de voz\b|"
                        r"\bnotas? de voz\b|\baudios\b|\bgrabaciones\b")
PRIV_PALABRA = re.compile(r"\b(privacidad|privad[oa]s?|confidencial\w*|google|gemini|se filtra\w*|filtra\w*|seguros?|"
                          r"segura|protegid[oa]s?|venden?|vendes|terceros)\b")
PRIV_ACCION = re.compile(r"\b(guardas|guarda|se guarda|se guardan|guardad[oa]s?|almacen\w*|quedan? guardad\w*|donde quedan?|"
                         r"donde (van|se van|terminan?|llegan?)|terminan? en|llegan? a|quien (puede )?(ve|ver|lee|leer|"
                         r"escucha|escuchar|revisa)|quien tiene acceso|que haces con|que hacen con|que pasa con|para que "
                         r"(usas|ocupas|sirven|los usas)|borras|se borran?|escuchas|usas|ocupas)\b")


def _privacidad(t):
    """R8c (revisor obra_config): «¿qué pasa con mis datos?», «¿mi información termina en Google?», «¿dónde quedan
    guardados mis audios?», «¿guardas las notas de voz?», «¿qué haces con mis datos?». Hace falta una palabra de datos
    junto con una de privacidad o una pregunta de guardar, ver o usar: «¿llegó el audio?» o «te mando un audio» no son.
    ESPEC §21.6: una pregunta sobre el agente nunca se contesta con «Eso no lo sé»."""
    datos = PRIV_DATOS.search(t)
    if not ((datos and (PRIV_PALABRA.search(t) or PRIV_ACCION.search(t)))
            or re.search(r"\bprivacidad\b|\bgoogle\b.*\b(datos|informacion|mensajes|audios?)\b|"
                         r"\b(datos|informacion|mensajes|audios?)\b.*\bgoogle\b", t)):
        return None
    return DATOS_TXT + (DATOS_GOOGLE if re.search(r"\b(google|gemini)\b", t) else "")
EXCEL = ("Un Excel espera que alguien lo llene. Yo salgo a buscar lo que falta: cada tarde reviso la receta de las tareas "
         "de mañana, le pregunto por WhatsApp a quien lo resuelve, recuerdo, escalo y propongo la reserva. El PPC y sus "
         "causas salen del cierre de las 17:00, sin planillas.")
SIN_INTERNET = ("Me contestas cuando vuelvas a tener señal: tu mensaje llega con su hora y lo que te mando te espera en "
                "WhatsApp. Si una respuesta no llega a tiempo, a las 18:30 te la recuerdo y a las 19:00 la ve el jefe de "
                "terreno.")
REEMPLAZO = ("No: no reemplazo a nadie. Le quito al jefe de terreno la persecución de cada tarde (preguntar, recordar y "
             "juntar las respuestas) para que llegue a las 07:00 con lo que falta ya conseguido. Las decisiones siguen "
             "siendo suyas: mi dueño es el jefe de terreno.")
JO_RECIBE = ("Al jefe de obra le escribo el viernes a las 17:00: el resumen de la semana, con el PPC, las causas y las horas "
             "protegidas. Lo diario va al jefe de terreno, que es mi dueño y decide. Si el jefe de obra me pregunta algo, "
             "le contesto.")
PASAR_RECETA = ("Pasar la receta es que la tarea tenga las seis cosas que necesita para partir: la tarea previa terminada, "
                "el material, la cuadrilla, el equipo, el subcontrato (si lo lleva) y el protocolo. Si tiene las seis, "
                "parte; si falta una, no parte y le pregunto a quien la puede resolver.")
P20_PILOTO = (P20_NECESITA + " La receta (APU) una vez, y oficina técnica confirma la equivalencia de códigos una vez. "
              "Piloto de 4 semanas en una obra en terminaciones: la primera semana solo mide (el cierre de las 17:00, "
              "como línea base) y de la segunda a la cuarta funcionan la revisión, la persecución y la reserva.")
OBRA_NOMBRADA = re.compile(r"\b(tarea|tareas|cuadrilla|cielo|cielos|tabique|tabiques|pintura|ceramica|puerta|puertas|"
                           r"ventana|ventanas|material|recinto|bano|estar|dormitorio|pasillo|\d{3}|tr-?\d+|t-?\d+)\b")
VERBO_TU = re.compile(r"\b(puedes|podis|sabes|haces|tienes|usas|guardas|ves|lees|mandas|escribes|respondes|contestas|"
                      r"entiendes|recuerdas|aprendes|cobras|necesitas|funcionas|trabajas|hablas|llamas|decides|apruebas|"
                      r"cambias|mueves|reprogramas|compras|pides|inventas|alucinas|mientes|reemplazas|sirves|eres|vas|"
                      r"te equivocas|me escribes|me hablas|me avisas)\b")


def _jt_nombre(c, persona_id):
    return "tú" if persona_id == _jt_id(c) else "el jefe de terreno"


def _r8_agente(c, persona_id, t, limpio, rol):
    """Preguntas sobre el agente (§20, §21.6, §23.2 y §23.3). Nunca «Eso no lo sé»."""
    obra = OBRA_NOMBRADA.search(t)
    # §23.2: un sí honesto
    if re.search(r"\b(eres|es|son|sera|seras|estoy hablando con|hablo con|me (habla|escribe|responde))\b (un |una |el |la )?"
                 r"(ia|inteligencia artificial|bot|chatbot|robot|chatgpt|chat gpt|gpt|gemini|maquina|modelo de lenguaje)\b",
                 t) or re.match(r"^(y )?(eres )?(ia|bot|robot|chatgpt|una ia|un bot)$", limpio):
        return SOY_IA
    if re.search(r"\b(eres|es|son) (un |una )?(humano|persona|persona real|ser humano)\b|\bhablo con (una persona|un humano|"
                 r"alguien)\b", t):
        return NO_PERSONA
    # §23.3: reprogramar nunca empieza con «Sí»
    if not ESPECIFICA.search(t) and re.search(r"\b(puedes|podis|puede|podrias|sabes) (reprogramar|mover (las |la )?(fechas?|tareas?)|cambiar "
                              r"(las |la )?(fechas?|el programa|tareas?|el plan))\b|\breprogramas\b|\b(tu )?mueves (las |la |"
                              r"una |)?(fechas?|tareas?)\b|\bcambias (las |la )?(fechas?|el programa|el plan|tareas?)\b|"
                              r"\b(el agente|cancha lista) (cambia|mueve|reprograma|corre) (las |la )?(fechas?|tareas?|el "
                              r"programa|el plan)?\b|\breprogramar sol[oa]\b", t):
        return REPROGRAMAR + (REPROGRAMAR_JT if rol == "jefe_terreno" else "")
    if re.search(r"\b(tomas|toma|toman) decisiones\b|\b(el agente|cancha lista) (decide|aprueba)\b|\b(decides|apruebas) "
                 r"(algo|cosas|tu|sol[oa])\b|^(y )?(tu )?(decides|apruebas)$", limpio if limpio.startswith(("decides", "apruebas", "tu ", "y ")) else t):
        return NO_DECIDO
    if re.search(r"\b(son|eres|es) (un |una )?agentes?\b|\bque (lo|te|los) hace (un )?agente\b|\bpor que (es|eres|son) "
                 r"(un )?agente\b|\bagente de verdad\b", t) and not PROPONE.search(t):
        return AGENTE_PROPONE
    if re.search(r"\bapi\b|\b(como|se puede|puede|pueden|se pueden) (se )?integra\w*\b|\bintegrar(se|lo|te|la)?\b|"
                 r"\bintegracion\b|\bpermisos? de escritura\b|\ba futuro\b", t) and not re.search(r"\bclave\b", t):
        return API_TXT
    # lo que pasa si nadie aprueba, si se rechaza o si oficina técnica no carga
    if re.search(r"\b(oficina tecnica|ot|planificacion|el planificador)\b.*\bno (lo |la |los )?(carga|cargan|sube|suben|"
                 r"importa|importan)\b|\bsi no (se )?carga\w* el paquete\b", t):
        return SI_OT_NO_CARGA
    if re.search(r"\b(si|cuando) (yo )?(rechazo|rechazas|no apruebo|no lo apruebo)\b", t):
        return "Si lo rechazas, " + SI_NO_APRUEBA.replace("con quién", "con tu nombre").replace(", cuándo", ", la hora")
    if re.search(r"\bsi (el jefe de terreno|el jt|nadie|no se) (no )?(aprueba|lo aprueba|rechaza|lo rechaza)\b|"
                 r"\bsi (rechaza|rechazan) el cambio\b|\bsi se rechaza\b", t):
        return "Si el jefe de terreno no lo aprueba, el cambio " + SI_NO_APRUEBA
    if re.search(r"\bsi (el capataz|la cuadrilla|nadie|no) (no )?(acepta|la acepta|toma|la toma|quiere)\b.*\breserva\b|"
                 r"\bsi (el capataz|nadie) no (acepta|toma)\b|\bsi nadie acepta\b", t):
        return SI_NO_ACEPTA
    if re.search(r"\bsi el capataz (dice|responde|contesta) (que )?no\b", t):
        return CAPATAZ_DICE_NO
    return None


def _r8_p20(c, persona_id, t, limpio, rol, hoy=None):
    """Variantes de las cinco preguntas y de las notas 1 a 3 (verificación R7)."""
    obra = OBRA_NOMBRADA.search(t)
    if re.search(r"\b(cuanto|que tanto) (se )?(demora|tarda|toma|tiempo)\b.*\b(implementa\w*|partir|instalar\w*|empezar|"
                 r"echar a andar|poner en marcha)\b|\bcuanto tiempo (toma|se demora|demora) (partir|implementar\w*)\b|"
                 r"\bcomo (es|seria) el piloto\b|\bpiloto\b", t) and not obra:
        return P20_PILOTO
    if not obra and re.search(r"\bque (necesito|necesitamos|se necesita|hay que hacer|tengo que hacer|tenemos que hacer)\b.*"
                              r"\b(usar\w*|partir|empezar|implementar\w*|ocupar\w*|obra|empresa|constructora)\b|"
                              r"\bcomo (lo |la |te )?(uso|usamos|ocupo|ocupamos|implemento|implementamos)\b|"
                              r"\busar(te|lo|la) en (mi|otra|nuestra|una) (obra|empresa|constructora)\b|"
                              r"^(y )?que (se )?necesita(s|n)?$|^(y )?que necesito$", limpio):
        if rol == "capataz" and re.match(r"^(y )?que (necesito|se necesita)$", limpio):
            return _mi_plan(c, persona_id, "manana" if ahora(c)[11:16] >= "12:00" else "hoy", hoy)
        return P20_NECESITA
    if re.search(r"\b(ti|informatica)\b.*\b(acceso|accesos|permiso|permisos|autoriz\w*)\b|\b(acceso|accesos|permiso|"
                 r"permisos)\b.*\b(ti|informatica)\b", t):
        return P20_TI
    if re.search(r"\bcodigos?\b.*\b(no calza\w*|no coincide\w*|no cuadra\w*|distint\w*|diferente\w*|otro|otra)\b|"
                 r"\b(otro|otra|distinto) codigo\b|\bcruz\w* (los )?codigos\b|\bcodigos? del erp\b.*\b(presupuesto|receta|"
                 r"bodega)\b", t):
        return NOTA_CODIGOS
    if re.search(r"\b(stock|inventario|kardex|dato de bodega)\b.*\b(esta|estan|viene|venga) (mal|malo|equivocad\w*|"
                 r"incorrect\w*)\b|\bsi el stock (esta|viene) mal\b", t):
        return DATO_VIEJO
    if re.search(r"\b(me|nos) (vas a )?(llamar|llamas|llamaras)\b|\bllamas por telefono\b|\bhaces llamadas\b", t):
        return "No llamo por teléfono: escribo por WhatsApp, y me puedes contestar con texto, audio o foto. " + P20_CUANDO
    if re.search(r"\bfin(es)? de semana\b|\bdomingos?\b", t) and not obra:
        return ("El sábado sigo el horario de la obra, que termina más temprano; el domingo y los feriados no escribo. "
                + P20_CUANDO)
    if re.search(r"\bdespert\w*\b", t):
        return "No. " + P20_CUANDO
    if re.search(r"\bcuando (me |nos |le )?(hablas|hablaras|vas a hablar|escribiras|contactas|avisas)\b", t):
        return P20_CUANDO
    if re.search(r"\b(puedes|podis|puede|sabes) (comprar|pedir (el |los )?material\w*|hacer pedidos|pedir\b)|"
                 r"\bcomprar material\b|\bhaces? (los )?pedidos\b|\bpedir material\b", t):
        return ("No compro ni hago pedidos al proveedor: eso es de bodega o adquisiciones. Yo le pregunto a bodega por el "
                "material que piden las tareas de los próximos días y, si no hay, se lo escalo al jefe de terreno.")
    if re.search(r"\b(le )?escribes al jefe de obra\b|\bque (recibe|le llega al|le mandas al|ve) (el )?jefe de obra\b|"
                 r"\bjefe de obra\b.*\b(recibe|le llega|le escribes|le mandas)\b", t):
        return JO_RECIBE
    if re.search(r"\breemplaz\w*\b", t) and not obra and not re.search(r"\b(reunion|last planner|planificacion)\b", t):
        return REEMPLAZO
    if re.search(r"\b(puedes|podis|puede) equivocarte\b|\bte puedes equivocar\b|\bte equivocas\b(?! (en|con))", t) and \
            not re.search(r"\bsi\b", t):
        return PUEDO_EQUIVOCARME
    if re.search(r"\b(si|cuando) (yo )?me equivoco\b|\bme equivoque\b|\b(puedo|podemos|se puede) corregir\b|"
                 r"\bcomo corrijo\b", t):
        return ME_EQUIVOCO
    if re.search(r"\b(guardas|queda|quedan|llevas|hay) (un )?(registro|bitacora)\b|\bregistro de todo\b", t) and not obra:
        return REGISTRO
    if re.search(r"\b(miente|mienten|mintiera|miento|engana|enganan|mentir)\b", t):
        return MIENTE
    if re.search(r"\binvent\w*\b|\balucin\w*\b", t):
        return INVENTAS
    if re.search(r"\b(mis |los |nuestros )?datos\b.*\b(seguros?|privad\w*|protegid\w*)\b|\bdonde (quedan|se guardan|guardas) "
                 r"(los |mis )?(datos|mensajes)\b|\bquien (ve|lee|puede ver) (los |mis )?(mensajes|datos|conversacion\w*)\b|"
                 r"\bguardas (mis )?(datos|mensajes)\b", t):
        return DATOS_TXT
    if re.search(r"\bexcel\b|\bplanilla\b.*\b(diferencia|mejor|distinto|igual)\b", t) and not re.search(r"\bprotocolo", t):
        return EXCEL
    if re.search(r"\b(no tengo|sin|me quedo sin|no hay) (internet|senal|datos moviles|cobertura)\b", t):
        return SIN_INTERNET
    return None


ALIAS_CUADRILLA = {"carpinteria": "CAR", "carpinteros": "CAR", "pintores": "PIN", "gasfiter": "SAN", "gasfiteria": "SAN",
                   "electricistas": "ELE", "ceramistas": "CER", "ceramicos": "CER", "yeseros": "TAB", "volcanita": "TAB"}


def _cuadrilla_nombrada(c, t):
    """«cielos», «la cuadrilla de pintura», «el subcontrato de carpintería» → la fila de la cuadrilla (o None)."""
    filas = c.execute("SELECT * FROM cuadrillas ORDER BY id").fetchall()
    for w in re.findall(r"[a-z]+", t):
        if w in ALIAS_CUADRILLA:
            f = next((x for x in filas if x["especialidad"] == ALIAS_CUADRILLA[w]), None)
            if f:
                return f
        if len(w) < 5 or w in ("cuadrilla", "cuadrillas"):
            continue
        for f in filas:
            if any(len(k) > 4 and k[:5] == w[:5] for k in re.findall(r"[a-z]+", plano(f["nombre"]))):
                return f
    return None


def _nombre_cuadrilla(nombre):
    return (plano(nombre).replace("tabiqueria", "tabiquería").replace("ceramica", "cerámica")
            .replace("electrica", "eléctrica"))


def _ppc_cuadrilla(c, persona_id, t, hoy):
    """«¿Cuál es el PPC de cielos?», «¿PPC por cuadrilla?», «¿qué cuadrilla cumple menos?»: la misma regla de
    `semana.ppc` (compromisos del plan semanal, días cerrados), filtrada por `compromisos.cuadrilla_id`."""
    from . import semana
    p = semana.ppc(c)          # cierra los días como la pantalla Semana
    s_ = p["semana"]
    lunes, sabado = semana.semana(c)
    reloj = ahora(c)

    def cerrado(fecha):
        return fecha < hoy or (fecha == hoy and reloj[11:16] >= semana.HORA_CIERRE)
    por = {}
    for f in c.execute("SELECT * FROM compromisos WHERE fecha BETWEEN ? AND ? ORDER BY fecha, tarea_id", (lunes, sabado)):
        if f["origen"] in semana.DEL_PLAN and f["estado"] in semana.CONTADAS and cerrado(f["fecha"]):
            x = por.setdefault(f["cuadrilla_id"], {"si": 0, "n": 0, "no": []})
            x["n"] += 1
            if f["estado"] == "cumplida":
                x["si"] += 1
            else:
                x["no"].append(f)
    nombres = {f["id"]: _nombre_cuadrilla(f["nombre"]) for f in c.execute("SELECT id, nombre FROM cuadrillas")}
    obra_txt = (f"PPC de la obra: {s_['cumplidas']} de {s_['comprometidas']} ({s_['ppc']} %)." if s_.get("comprometidas")
                else "La obra todavía no tiene días cerrados esta semana.")

    def pct(x):
        return semana.redondear(100 * x["si"] / x["n"]) if x["n"] else None
    cu = _cuadrilla_nombrada(c, t)
    if cu and not re.search(r"\b(por|cada|que|cual|cuales) cuadrillas?\b|\bcuadrillas\b", t):
        x = por.get(cu["id"])
        nombre = nombres.get(cu["id"], cu["nombre"].lower())
        if not x:
            return f"La cuadrilla de {nombre} todavía no tiene compromisos cerrados esta semana. " + obra_txt
        linea = (f"PPC de la cuadrilla de {nombre} esta semana: {x['si']} de {x['n']} compromisos cumplidos "
                 f"({pct(x)} %).")
        if x["no"]:
            linea += " No se cumpli" + ("eron" if len(x["no"]) != 1 else "ó") + ": " + "; ".join(
                f"{avisos.descripcion(c, f['tarea_id'])} ({f['tarea_id']}, {textos.nombre_dia(f['fecha'])}, "
                f"{NOMBRE_CAUSA.get(f['causa'] or '', f['causa'] or 'sin causa')})" for f in x["no"][:4]) + "."
        return linea + " " + obra_txt
    if not por:
        return "Todavía no hay días cerrados esta semana: no hay PPC por cuadrilla. " + obra_txt
    orden = sorted(por.items(), key=lambda kv: (pct(kv[1]), -kv[1]["n"], nombres.get(kv[0], kv[0])))
    cabeza = ""
    if re.search(r"\b(menos|peor|mas baj[oa]|mas atrasad[oa])\b", t):
        minimo = pct(orden[0][1])
        peores = [nombres.get(k, k) for k, v in orden if pct(v) == minimo]
        cabeza = (f"La que menos cumple: {peores[0]}, con {orden[0][1]['si']} de {orden[0][1]['n']} ({minimo} %). "
                  if len(peores) == 1 else f"Las que menos cumplen, con {minimo} %: {textos.unir(peores)}. ")
    elif re.search(r"\b(mas|mejor)\b", t):
        maximo = pct(orden[-1][1])
        mejores = [nombres.get(k, k) for k, v in orden if pct(v) == maximo]
        cabeza = f"Con {maximo} %: {textos.unir(mejores)}. "
    partes = [f"{nombres.get(k, k)} {v['si']} de {v['n']} ({pct(v)} %)" for k, v in orden]
    return cabeza + "PPC por cuadrilla esta semana, en los días cerrados: " + "; ".join(partes) + ". " + obra_txt


def _codigos_en_palabras(c, texto):
    """R8c: al capataz, a bodega y al subcontrato no les llega un código suelto («T-032 de 0,35 jornada»): el que va
    entre paréntesis se quita (como herramientas.sin_codigos) y el que queda suelto se cambia por su lugar y partida."""
    from .herramientas import _CODIGOS_ENTRE_PARENTESIS
    texto = _CODIGOS_ENTRE_PARENTESIS.sub("", texto)

    def nombre(m):
        codigo = m.group(0)
        try:
            if codigo.startswith("TR-"):
                return _reserva_sin_codigo(c, codigo) or codigo
            if c.execute("SELECT 1 FROM tareas WHERE id=?", (codigo,)).fetchone():
                return avisos.descripcion(c, codigo)
        except Exception:
            pass
        return codigo
    return re.sub(r"\b(?:TR|T)-\d+\b", nombre, texto)


def _con_codigos(c, persona_id):
    """Al capataz, a bodega y al subcontrato se les nombra el lugar, sin códigos (herramientas.SIN_CODIGOS)."""
    from .herramientas import SIN_CODIGOS
    p = _persona(c, persona_id)
    return not (p and p["rol"] in SIN_CODIGOS)


def _reserva_sin_codigo(c, reserva_id):
    """«el cielo del pasillo del piso 4», sin el «(TR-05)» que trae avisos.reserva_descripcion."""
    return re.sub(r"\s*\((?:T|TR)-\d+\)\s*$", "", avisos.reserva_descripcion(c, reserva_id))


def _linea_estado(c, x, hoy, con_codigo=True):
    """«el cielo del dormitorio 302, mañana miércoles: no parte (su tarea previa no está lista), reserva aceptada: el
    cielo del pasillo del piso 4 (T-017, reserva TR-05)». Lugar y partida primero; los códigos al final y solo si
    con_codigo (al capataz se le nombra el lugar)."""
    from .lista import _motivo as motivo_lista
    desc = avisos.descripcion(c, x["id"])
    if x["fecha_inicio"] == hoy:
        cuando = "hoy"
    elif x["fecha_inicio"] < hoy:
        cuando = f"desde el {textos.nombre_dia(x['fecha_inicio'])}"
    else:
        cuando = textos.cuando(x["fecha_inicio"], hoy)
    est = x["estado"]
    legible = {"bloqueada": "no parte", "liberada": "liberada, parte" if x["fecha_inicio"] > hoy else "liberada",
               "cumplida": "cumplida", "en_ejecucion": "en ejecución", "en_riesgo": "en riesgo",
               "verificando": "por confirmar", "pendiente": "todavía sin revisar (la reviso a las 18:00 del día anterior)",
               "no_cumplida": "no cumplida", "desviada": "reemplazada por su reserva"}.get(est, est.replace("_", " "))
    motivo = motivo_lista(c, x).replace("; ", ", ") if est in ("bloqueada", "en_riesgo", "verificando") else ""
    motivo = re.sub(r"(?:,\s*)?\breserva (?:T|TR)-\d+\b(?: (?:aceptada|propuesta|por decidir))?", "", motivo).strip(" ,")
    reserva, codigos = "", x["id"]
    if est in ("bloqueada", "en_riesgo", "verificando", "desviada"):
        pr = c.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id=?", (x["id"],)).fetchone()
        if pr and pr["reserva_id"] and pr["estado"] != "rechazada":
            reserva = (f", reserva {'aceptada' if pr['estado'] == 'aceptada' else 'por decidir'}: "
                       f"{_reserva_sin_codigo(c, pr['reserva_id'])}")
            codigos += f", reserva {pr['reserva_id']}"
    if motivo and not reserva:          # un solo paréntesis al final: «(falta material, sin reserva; T-004)»
        return f"{desc}, {cuando}: {legible} ({motivo}" + (f"; {codigos})" if con_codigo else ")")
    return (f"{desc}, {cuando}: {legible}" + (f" ({motivo})" if motivo else "") + reserva
            + (f" ({codigos})" if con_codigo else ""))


MATERIAL_PALABRA = re.compile(r"\b(pasta|yeso|plancha\w*|latex|torn\w*|adhesivo|montante\w*|perfil\w*|conduit|caja\w*|pvc|"
                              r"fitting|material\w*|sacos?|bodega|stock|pedidos?|kardex)\b")
OFICIO = r"(cielos?|tabiques?|tabiqueria|pintura|primera mano|segunda mano|ceramica|sanitari[ao]|electric[ao]|artefactos?)"
LUGAR = re.compile(r"^(y )?(que pasa|que pasara|que hay|que onda|como esta|como estan|como va|como van|como anda|como andan|"
                   r"novedades|que sabes|en que esta|en que estan|y que)\b( con| de| del| en)?|"
                   r"^(y )?(que hago|que hacemos|que se hace|que hacemos ahora) con\b|"
                   r"^(y )?(el|la|los|las) " + OFICIO + r"( del? (dormitorio |bano |estar |pasillo )?\d{3})?$|"
                   r"^(y )?(el|la|lo del?) \d{3}$")


def _estado_lugar(c, persona_id, t, hoy):
    """«¿Qué pasa con el 302?», «¿cómo está el 302?», «¿y la cerámica?», «¿qué pasa con el cielo del 302?»: las tareas
    de hoy y de mañana de ese lugar u oficio, con su estado y lo que falta (en presente: las próximas primero)."""
    from . import agenda
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    tareas = _buscar_tareas(c, re.sub(r"\b(hoy|manana)\b", " ", t), hoy)
    if not tareas:
        return None
    proximas = [x for x in tareas if x["fecha_inicio"] <= manana and (x["fecha_fin"] or x["fecha_inicio"]) >= hoy]
    if not proximas:
        futuras = sorted([x for x in tareas if x["fecha_inicio"] > manana], key=lambda x: (x["fecha_inicio"], x["id"]))
        proximas = futuras[:3] or sorted(tareas, key=lambda x: (x["fecha_inicio"], x["id"]), reverse=True)[:3]
    proximas.sort(key=lambda x: (x["fecha_inicio"] < hoy, x["fecha_inicio"],
                                 x["estado"] not in ("bloqueada", "en_riesgo", "verificando"), x["id"]))
    malas = [x for x in proximas if x["estado"] not in ("liberada", "cumplida", "en_ejecucion")]
    buenas = [x for x in proximas if x not in malas]
    cod = _con_codigos(c, persona_id)
    lineas = [_linea_estado(c, x, hoy, cod) for x in malas[:5]]
    if len(malas) > 5:
        lineas.append(f"y {len(malas) - 5} más con algo pendiente" + (f" ({', '.join(x['id'] for x in malas[5:])})" if cod
                      else ": " + textos.unir([avisos.descripcion(c, x["id"]) for x in malas[5:]])))
    if len(buenas) <= 3:
        lineas += [_linea_estado(c, x, hoy, cod) for x in buenas]
    else:
        lineas.append(f"{len(buenas)} más sin problemas" + (f" ({', '.join(x['id'] for x in buenas)})" if cod
                      else ": " + textos.unir([avisos.descripcion(c, x["id"]) for x in buenas])))
    texto = "; ".join(lineas) + "."
    return texto[:1].upper() + texto[1:]


def _pendientes(c, persona_id, hoy):
    """«¿Qué necesitas de mí?», «¿hay algo pendiente?»: lo que espera una decisión o una respuesta de esa persona."""
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    try:
        from .herramientas import ESPERANDO_SQL
    except ImportError:
        ESPERANDO_SQL = "r.estado='abierta'"
    partes = []
    mias = c.execute(f"""SELECT r.* FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE r.responsable_id=?
                         AND {ESPERANDO_SQL} AND t.fecha_inicio>=? ORDER BY t.fecha_inicio, r.tarea_id""",
                     (persona_id, hoy)).fetchall()
    if mias:
        partes.append("tu respuesta sobre " + textos.unir([f"{avisos.descripcion(c, r['tarea_id'])} ({r['tarea_id']})"
                                                           for r in mias[:3]]))
    if rol == "jefe_terreno":
        esc = c.execute("""SELECT DISTINCT r.tarea_id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                           WHERE r.estado='escalada' AND t.fecha_inicio>=? ORDER BY t.fecha_inicio, r.tarea_id""",
                        (hoy,)).fetchall()
        if esc:
            partes.append(f"decidir {len(esc)} escalada{_n(len(esc))}: " + textos.unir(
                [f"{avisos.descripcion(c, r[0])} ({r[0]})" for r in esc[:4]]) + (f" y {len(esc) - 4} más" if len(esc) > 4 else ""))
        try:
            cps = c.execute("""SELECT * FROM cambios_programa WHERE estado='propuesto' AND decide_rol='jefe_terreno'
                               ORDER BY id""").fetchall()
        except Exception:
            cps = []
        if cps:
            partes.append(f"aprobar o rechazar {len(cps)} cambio{_n(len(cps))} al programa: " + ", ".join(
                f"{x['id']} ({x['tarea_id']})" for x in cps[:4]))
    if rol == "capataz":
        pend = c.execute("""SELECT pr.* FROM propuestas_reserva pr JOIN tareas t ON t.id=pr.tarea_id
                            JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE pr.estado='propuesta' AND cu.capataz_id=?""",
                         (persona_id,)).fetchone()
        if pend and pend["reserva_id"]:
            partes.append(f"decidir la reserva {pend['reserva_id']} para {avisos.descripcion(c, pend['tarea_id'])}: "
                          "«Acepto la reserva» o «Prefiero esperar»")
    abierta = _pendiente(c, persona_id)
    if abierta and not mias:
        partes.append(f"tu respuesta a «{_corto(abierta['texto'])}»")
    if not partes:
        texto = "No tengo nada pendiente contigo ahora."
        if rol in ("jefe_terreno", "jefe_obra"):
            texto += " " + _mi_plan(c, persona_id, "lista de impacto", hoy)
        return texto
    otros = ""
    if rol == "jefe_terreno":
        res = c.execute("SELECT count(*) FROM propuestas_reserva WHERE estado='propuesta' AND reserva_id IS NOT NULL").fetchone()[0]
        if res:
            otros = f" Además hay {res} reserva{_n(res)} por decidir de los capataces (las deciden ellos)."
    return "Lo que espera de ti: " + "; ".join(partes) + "." + otros


def _material_dia(c, persona_id, t, hoy):
    """«¿Hay material para mañana?»: todos los materiales de las tareas de ese día, con lo que se usa y lo que hay."""
    from . import stock
    from .motor import necesita
    fecha, cuando = _fecha_objetivo(c, t, hoy)
    req, usa = defaultdict(float), defaultdict(list)
    for x in c.execute("SELECT * FROM tareas WHERE fecha_inicio=? AND estado NOT IN ('desviada','cumplida')", (fecha,)):
        for rm in c.execute("SELECT * FROM receta_material WHERE partida_id=?", (x["partida_id"],)):
            req[rm["material_id"]] += necesita(x["cantidad"], rm["cantidad_por_unidad"])
            usa[rm["material_id"]].append(x["id"])
    if not req:
        return f"{cuando} el plan no saca material de bodega."
    partes, cortos = [], []
    for mid, n in sorted(req.items()):
        m = c.execute("SELECT * FROM materiales WHERE id=?", (mid,)).fetchone()
        if not m:
            continue
        hay = stock.disponible(c, mid)[0]
        nombre = avisos.material_corto(m["nombre"])
        llega = c.execute("""SELECT id, cantidad, fecha_llegada, hora_llegada FROM pedidos WHERE material_id=?
                             AND estado='confirmado' AND (fecha_llegada<? OR (fecha_llegada=? AND
                             COALESCE(hora_llegada,'99:99')<='07:30')) ORDER BY fecha_llegada""", (mid, fecha, fecha)).fetchall()
        extra = sum(x["cantidad"] for x in llega)
        linea = f"{nombre}: se usan {textos.numero(n)} y hay {textos.numero(hay)}"
        if llega:
            x = llega[0]
            linea += (f", más {textos.numero(extra)} que llegan" + (f" a las {x['hora_llegada']}" if x["hora_llegada"] else "")
                      + f" ({', '.join(y['id'] for y in llega)})")
        partes.append(linea)
        if hay + extra < n:
            cortos.append(f"{nombre} ({', '.join(sorted(set(usa[mid])))})")
    texto = f"{cuando} el plan usa: " + "; ".join(partes) + "."
    if cortos:
        texto += " No alcanza: " + textos.unir(cortos) + "."
    else:
        texto += " Con eso alcanza para todo."
    bloq = c.execute("""SELECT DISTINCT r.tarea_id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE r.tipo='material'
                        AND r.estado NOT IN ('liberada','vencida') AND t.fecha_inicio=?""", (fecha,)).fetchall()
    if bloq:
        texto += " Con restricción de material: " + textos.unir([f"{avisos.descripcion(c, b[0])} ({b[0]})" for b in bloq]) + "."
    return texto


def _plan_semanal(c):
    """«¿Cuál es el plan semanal?»: los compromisos de la semana por día (los de semana.ppc)."""
    from . import semana
    p = semana.ppc(c)
    dias = [d for d in p["por_dia"] if d["comprometidas"]]
    if not dias:
        return "Esta semana no hay compromisos cargados en el plan semanal."
    total = sum(d["comprometidas"] for d in dias)
    filas = []
    for d in dias:
        if d["cumplidas"] + d["no_cumplidas"]:
            filas.append(f"{textos.nombre_dia(d['fecha'])}: {d['comprometidas']} ({d['cumplidas']} cumplida{_n(d['cumplidas'])}"
                         + (f", {d['no_cumplidas']} no" if d["no_cumplidas"] else "") + ")")
        else:
            filas.append(f"{textos.nombre_dia(d['fecha'])}: {d['comprometidas']} por cerrar")
    s_ = p["semana"]
    return (f"Plan semanal: {total} compromisos. Por día: " + "; ".join(filas) + "."
            + (f" PPC de la semana hasta ahora: {s_['cumplidas']} de {s_['comprometidas']} ({s_['ppc']} %)."
               if s_.get("comprometidas") else ""))


def _en_riesgo(c, persona_id, t, hoy):
    """«¿Qué tareas están en riesgo?», «¿cuántas tareas en riesgo hay?»: las que esperan una respuesta, con su motivo."""
    from . import agenda
    hasta = agenda.dia_habil(hoy, 5).strftime("%Y-%m-%d")
    filas = c.execute("SELECT * FROM tareas WHERE fecha_inicio>? AND fecha_inicio<=? AND estado IN ('en_riesgo','bloqueada') "
                      "ORDER BY fecha_inicio, id", (hoy, hasta)).fetchall()
    riesgo = [x for x in filas if x["estado"] == "en_riesgo"]
    bloq = [x for x in filas if x["estado"] == "bloqueada"]
    if not filas:
        return "No hay tareas en riesgo ni bloqueadas en los próximos días."
    partes = []
    cod = _con_codigos(c, persona_id)
    if riesgo:
        def linea(x):          # lugar y partida primero; el código al final (R8c)
            from .lista import _motivo as motivo_lista
            m = motivo_lista(c, x).replace("; ", ", ")
            return (f"{avisos.descripcion(c, x['id'])}, {textos.cuando(x['fecha_inicio'], hoy)}" + (f": {m}" if m else "")
                    + (f" ({x['id']})" if cod else ""))
        partes.append(f"En riesgo hay {len(riesgo)}: " + "; ".join(linea(x) for x in riesgo[:6])
                      + (f" y {len(riesgo) - 6} más" if len(riesgo) > 6 else "") + ".")
    else:
        partes.append("En riesgo no hay ninguna.")
    if bloq:
        partes.append(f"Bloqueadas: {len(bloq)} ({', '.join(x['id'] for x in bloq)}).")
    partes.append("En riesgo es que algo espera respuesta y su plazo no ha vencido.")
    return " ".join(partes)


def _liberadas(c, persona_id, t, hoy):
    """«¿Cuántas tareas se liberaron?», «¿cuántas se liberaron por WhatsApp?»: las mismas cifras y etiquetas de la
    pantalla Semana y de cifras.json (HH destrabadas y restricciones liberadas, §21.7), nunca una cifra nueva."""
    partes = [_metricas(c, persona_id, "destrabadas", hoy).split(" Fórmula:")[0]]
    lib = c.execute("SELECT count(*) FROM restricciones WHERE estado='liberada'").fetchone()[0]
    if lib:
        try:
            rr = _restricciones(c, persona_id, "cuantas restricciones se liberaron", hoy)
        except Exception:
            rr = None
        if rr:
            partes.append(rr)
    return " ".join(partes)


def _otra_opcion(c, persona_id, t, hoy):
    """«¿No hay otra opción?» del jefe de terreno: la siguiente reserva que pasa la receta para la tarea en juego."""
    from . import reserva
    objetivo = None
    if _ids_en(t) or re.search(r"\b[1-9]\d{2}\b", t):
        for x in _buscar_tareas(c, t, hoy, solo_bloqueadas=True):
            objetivo = x["id"]
            break
    if not objetivo:          # la tarea del último mensaje que se le mandó (la conversación en curso)
        m = c.execute("""SELECT m.tarea_id FROM mensajes m JOIN tareas t ON t.id=m.tarea_id WHERE m.persona_id=?
                         AND m.direccion='saliente' AND t.estado IN ('bloqueada','en_riesgo') AND t.fecha_inicio>?
                         ORDER BY m.rowid DESC LIMIT 1""", (persona_id, hoy)).fetchone()
        objetivo = m[0] if m else None
    if not objetivo:
        try:
            from .lista import lineas_de_impacto
            lineas = lineas_de_impacto(c)
        except Exception:
            lineas = []
        objetivo = lineas[0]["tareas"][0] if lineas and lineas[0].get("tareas") else None
    if not objetivo:
        return "No hay tareas bloqueadas en los próximos días: no hace falta otra opción."
    es_jt = persona_id == _jt_id(c)
    desc = avisos.descripcion(c, objetivo)
    tiene = avisos.segun(desc, "tiene", "tienen")
    pr = c.execute("SELECT * FROM propuestas_reserva WHERE tarea_id=?", (objetivo,)).fetchone()
    try:
        e = reserva.embudo(c, objetivo)
        pasan = [x for x in e["candidatas"] if x["pasa"] and (not pr or x["id"] != pr["reserva_id"])]
    except Exception:
        pasan = []
    if pr and pr["reserva_id"] and pr["estado"] != "rechazada":
        actual = (f"Para {desc} ({objetivo}) la reserva es {avisos.reserva_descripcion(c, pr['reserva_id'])}"
                  + (" (aceptada)." if pr["estado"] == "aceptada" else " (por decidir)."))
    else:
        actual = f"{desc[:1].upper() + desc[1:]} ({objetivo}) no {tiene} reserva."
    if pasan:
        o = pasan[0]
        return (actual + f" Otra que pasa la receta: {o['descripcion']} ({o['id']})."
                + (f" Si la prefieres, escríbeme «cambia la reserva de {objetivo} por {o['id']}». También puedes "
                   f"reprogramar la tarea, por ejemplo «mueve {objetivo} al viernes»." if es_jt else
                   " Cambiarla lo decide el jefe de terreno."))
    return (actual + " No hay otra candidata de esa cuadrilla que pase la receta."
            + (f" Puedes reprogramar la tarea («mueve {objetivo} al viernes»)." if es_jt else
               " Lo decide el jefe de terreno."))


def _cambiar_reserva(c, persona_id, texto, t, hoy):
    """«cambia la reserva del cielo del 302 por TR-06» (§23.5): solo el jefe de terreno; la anterior queda sin efecto."""
    from . import cambios, reserva
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    m = re.search(r"\b(por|a|con)\s+((tr|t)\s?-?\s?\d{2,3})\b", t)
    nueva = _ids_en(m.group(2))[0] if m else None
    resto = t[:m.start()] if m else t
    tarea = None
    for i in _ids_en(resto):
        f = c.execute("SELECT tarea_id FROM propuestas_reserva WHERE tarea_id=? OR reserva_id=?", (i, i)).fetchone()
        if f:
            tarea = f[0]
            break
        if i.startswith("T-") and c.execute("SELECT 1 FROM tareas WHERE id=?", (i,)).fetchone():
            tarea = i
            break
    if not tarea:
        for x in _buscar_tareas(c, re.sub(r"\breservas?\b", " ", resto), hoy):
            if c.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id=?", (x["id"],)).fetchone():
                tarea = x["id"]
                break
    if rol != "jefe_terreno":
        if rol == "capataz":
            r = _dialogo_reserva(c, persona_id, "otra", hoy)
            return r or ("La reserva la decides con un botón cuando te la propongo; cambiar una ya aceptada lo hace el "
                         "jefe de terreno. Si no te sirve, dime «Prefiero esperar» y le aviso.")
        jt = _jt_id(c)
        if jt:
            notificar(jt, f"{avisos.Quien(c, persona_id)} pidió: «{texto.strip()[:200]}». Cambiar una reserva es "
                          "decisión tuya.", clave=f"solicitud_reserva:{persona_id}:{ahora(c)}:"
                                               f"{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return "Cambiar una reserva lo decide el jefe de terreno; le dejé tu pedido. No cambié nada."
    if not tarea:
        filas = c.execute("SELECT tarea_id, reserva_id FROM propuestas_reserva WHERE estado IN ('propuesta','aceptada') "
                          "AND reserva_id IS NOT NULL ORDER BY tarea_id").fetchall()
        if not filas:
            return "No hay reservas propuestas ni aceptadas para cambiar ahora."
        return ("¿De qué tarea? Hay reserva para " + textos.unir([f"{avisos.descripcion(c, f[0])} ({f[0]}, {f[1]})"
                                                                for f in filas]) +
                f". Escríbeme, por ejemplo, «cambia la reserva de {filas[0][0]} por TR-06».")
    if not nueva:
        pr = c.execute("SELECT * FROM propuestas_reserva WHERE tarea_id=?", (tarea,)).fetchone()
        try:
            e = reserva.embudo(c, tarea)
            pasan = [x for x in e["candidatas"] if x["pasa"] and (not pr or x["id"] != pr["reserva_id"])]
        except Exception:
            pasan = []
        if not pasan:
            return (f"Para {avisos.descripcion(c, tarea)} ({tarea}) no hay otra candidata que pase la receta. Puedes "
                    f"reprogramar la tarea («mueve {tarea} al viernes») o dejar la reserva que está.")
        return (f"Para {avisos.descripcion(c, tarea)} ({tarea}) pasan la receta: " + "; ".join(
            f"{x['descripcion']} ({x['id']})" for x in pasan[:3]) + f". Escríbeme «cambia la reserva de {tarea} por "
            f"{pasan[0]['id']}»: dejo sin efecto la anterior y le aviso al capataz.")
    try:
        r = cambios.cambiar_reserva(c, tarea, nueva, persona_id)
    except (PermissionError, ValueError) as e:
        return str(e)
    return r.get("texto_jt") or "Listo: cambié la reserva y le avisé al capataz."


def _como_cambiar_reserva(c, persona_id, t, hoy):
    if persona_id != _jt_id(c):
        return ("Una reserva ya aceptada la puede cambiar el jefe de terreno. Si eres capataz y la que te propuse no te "
                "sirve, pregúntame «¿hay otra?» o dime «Prefiero esperar».")
    return ("Escríbeme «cambia la reserva del cielo del 302 por TR-06» (la tarea y el código de la nueva): reviso que la "
            "nueva pase la receta, dejo sin efecto la anterior, le aviso al capataz y queda en el paquete de cambios. "
            "Si no sabes cuál, pregúntame «¿qué otra reserva hay para el cielo del 302?».")


def _intencion_modelo(c, persona_id, texto, t, hoy):
    """§23.6: con el modelo encendido, una pregunta que las reglas no reconocen se clasifica en una intención cerrada
    (`ia/intencion.clasificar`) y la respuesta la arma el código con los textos oficiales. Con IA_APAGADA, None."""
    if os.environ.get("IA_APAGADA") == "1":
        return None
    try:
        from ia import intencion
    except Exception:
        return None
    persona = _persona(c, persona_id)
    try:
        r = intencion.clasificar(texto, persona["rol"] if persona else None)
    except Exception:
        return None
    if not r:
        return None
    clave = r.get("intencion") if isinstance(r, dict) else r
    if not clave:
        return None
    try:
        return _por_intencion(c, persona_id, str(clave), r if isinstance(r, dict) else {}, t, hoy)
    except Exception:
        return None


def _por_intencion(c, persona_id, clave, extra, t, hoy):
    """La respuesta oficial de cada intención del contrato de IA-VIVO (16:02): dueno, cuando_actua, hasta_donde,
    como_se_corrige, que_necesita, estado, que_parte_manana, ppc, reservas, stock, sin_respuesta, last_planner,
    datos_fuentes, identidad_ia y fuera_de_tema. El modelo nunca redacta ni da cifras: solo elige la clave; la tarea
    viene del código y el recinto solo si está en el texto."""
    clave = plano(str(clave)).replace(" ", "_").replace("-", "_")
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    lugar = " ".join(plano(str(extra.get(k))) for k in ("tarea", "recinto") if extra.get(k))
    tt = (t + " " + lugar).strip()
    fijas = {"dueno": P20_DUENO, "cuando_actua": P20_CUANDO, "hasta_donde": P20_HASTA, "como_se_corrige": P20_CORRIGE,
             "que_necesita": P20_NECESITA}
    if clave in fijas:
        return fijas[clave]
    if clave == "identidad_ia":
        return EXCEL if re.search(r"\bexcel|planilla", t) else SOY_IA
    if clave == "datos_fuentes":
        return _de_donde(c, persona_id, t)
    if clave == "last_planner":
        if "restriccion" in t:
            return QUE_ES_RESTRICCION
        if re.search(r"lookahead|make[ -]?ready|intermedio", t):
            return LOOKAHEAD
        return LP_RELACION
    if clave == "estado":
        if extra.get("tarea") and _buscar_tareas(c, plano(str(extra["tarea"])), hoy, solo_bloqueadas=True):
            return _por_que(c, persona_id, plano(str(extra["tarea"])), hoy)
        if lugar or _buscar_tareas(c, t, hoy):
            return _estado_lugar(c, persona_id, lugar or t, hoy)
        # R9: «¿qué queda bloqueado para mañana?» con el modelo encendido llegaba aquí sin lugar y terminaba en «No entendí»
        if re.search(r"\bmanana\b", t):
            return (_mi_plan(c, persona_id, "manana", hoy) if rol == "capataz" else
                    _que_no_parte(c, persona_id, "que no parte manana", hoy))
        return _mi_plan(c, persona_id if rol in AUTORIZADOS or rol == "capataz" else (_jt_id(c) or persona_id), t, hoy)
    if clave == "que_parte_manana":
        if rol in ("jefe_terreno", "jefe_obra"):
            if re.search(r"\bde mi\b|pendiente", t):
                return _pendientes(c, persona_id, hoy)
            if re.search(r"priorid|urgente|importante|grave|primero", t):
                return _mi_plan(c, persona_id, "lista de impacto", hoy)
            return _que_parte(c, persona_id, t if re.search(r"\b(hoy|manana)\b", t) else t + " manana", hoy)
        return _mi_plan(c, persona_id, t if re.search(r"\b(hoy|manana)\b", t) else t + " manana", hoy)
    if clave == "ppc":
        if _cuadrilla_nombrada(c, t) or re.search(r"cuadrilla", t):
            return _ppc_cuadrilla(c, persona_id, t, hoy)
        if re.search(r"\b(hh|horas?|proteg\w*|destrab\w*)\b", t):
            return _metricas(c, persona_id, t, hoy)
        return _ppc(c)
    if clave == "reservas":
        return _por_que_reserva(c, persona_id, tt, hoy)
    if clave == "stock":
        return _stock(c, t, hoy)
    if clave == "sin_respuesta":
        return _sin_respuesta(c, persona_id)
    if clave == "privacidad":          # IA-VIVO 16:22: clave nueva del contrato
        return DATOS_TXT + (DATOS_GOOGLE if re.search(r"\b(google|gemini)\b", t) else "")
    if clave in ("competencia", "usuarios_ganan", "negocio"):
        return _negocio_por_intencion(clave, t, rol)
    if clave == "fuera_de_tema":       # IA-VIVO 16:26: «dime un chiste», «quién gana el clásico»
        return FUERA_DE_TEMA
    return None


def _negocio_por_intencion(clave, t, rol):
    """IA-VIVO R9 (pedido del COORDINADOR): la paráfrasis de negocio que las reglas de agente/negocio.py no reconocen
    llega clasificada; responde el texto oficial de negocio.py. Si nombra algo de la obra («¿cuánto cuesta el yeso
    cartón?»), no es negocio: None."""
    from . import negocio
    n = negocio.plano(t)
    if not n or negocio.OBRA.search(n):
        return None
    directa = negocio.responder(t, rol)
    if directa:
        return directa
    if clave == "competencia":
        return negocio.OTRAS_HERRAMIENTAS
    if clave == "usuarios_ganan":
        roles = [r for r, patron in negocio.ROL_NOMBRADO if patron.search(n)]
        return negocio._gana(roles[0]) if len(roles) == 1 else negocio.usuarios()
    if re.search(r"\b(paga\w*|pago|financ\w*|compra\w*)\b", n):
        return negocio.QUIEN_PAGA
    if re.search(r"\b(client\w*|vend\w*|venta\w*|contrato\w*|valid\w*|factur\w*|prototipo|de verdad|en serio|"
                 r"obras? reales?|usandol[oa]|lo usan?|probando)\b", n):
        return negocio.CLIENTES
    if re.search(r"\b(ahorr\w*|retorno|roi)\b", n):
        return negocio.ahorro()
    if re.search(r"\b(cuest\w*|cost\w*|cobr\w*|preci\w*|vale|valor|plata|lucas?|caro|barato|gratis|suscrip\w*)\b", n):
        return negocio.PRECIO
    return negocio.MODELO


# ---------------------------------------------------------------- ronda 9 (CONSULTAS): verificación R8
# jefe_terreno #3, en_vivo_adversarial #4 y escenario_vivo #4: por reglas, sin depender del modelo, y nunca «Eso no lo sé»
AUDIO_TXT = ("Sí: me puedes escribir, mandar un audio o una foto. El modelo solo entiende lo que dices; lo que cambia "
             "algo te lo leo de vuelta para que lo confirmes con un botón.")
R9_AUDIO = re.compile(r"\b(audios?|notas? de voz|mensajes? de voz|por voz|con (la )?voz|grabaciones?)\b")
R9_AUDIO_PUEDE = re.compile(r"\b(funciona\w*|sirve\w*|puedo|puede|podemos|se puede|acept\w*|entiend\w*|escuch\w*|"
                            r"recib(e|es|en)|pesca\w*|cacha\w*|lees|leer|vale|valen|hablarte|hablar|dictar\w*|grabar\w*|"
                            r"mandar\w*|enviar\w*|con audio|por audio|por voz|tambien)\b")
R9_AUDIO_ESTE = re.compile(r"\b(recibiste|llego|llegaron|escuchaste|oiste|entendiste|mi audio|el audio que|ese audio|"
                           r"este audio|el ultimo audio)\b")
R9_SIN_RESPUESTA = re.compile(r"\bsi (\w+ ){0,4}no (me |te |le |les |nos )?(responde|contesta|responden|contestan|respondo|"
                              r"contesto|respondemos|contestamos|ha respondido|ha contestado|han respondido|dice nada|"
                              r"pesca|pescan|lee|leen|aparece|aparecen)\b|\bsi nadie (me |te |le |les )?(responde|contesta|"
                              r"dice nada|pesca|lee)\b")
R9_BLOQUEO = re.compile(r"\b(bloquead\w*|trabad\w*|parad[oa]s?|complicad\w*|frenad\w*|atascad\w*|atorad\w*|"
                        r"queda\w* (fuera|afuera)|no (puede|pueden|podra|podran|va a poder|van a poder) (partir|empezar|"
                        r"arrancar|salir))\b")
R9_CONSEJO = re.compile(r"\b(me )?(recomiendas|recomendai|recomiendai|sugieres|aconsejas|propones|proponis)\b|"
                        r"\bque (deberia|debiera|tendria que|debo) (hacer|decidir)\b|\bque (decido|elijo|hago yo)\b|"
                        r"\bque harias\b|\bque haria(s)? (tu|usted)\b|"
                        r"\bcual es tu (consejo|recomendacion|propuesta)\b|\bque me conviene\b|"
                        r"^(y )?(ahora |entonces )?que (hago|hacemos)( ahora| entonces| jefe| po| aqui| con todo esto)?$|"
                        r"^(y )?(tu )?que (opinas|dices|piensas)( tu)?$")
R9_MENSAJES = re.compile(r"\bcuant[oa]s (mensajes|whatsapps?|wsp|avisos|recordatorios|preguntas)\b.*\b(mandado|mandaste|"
                         r"enviado|enviaste|escrito|escribiste|hecho|hiciste|mandas|envias|mandai|llevas|van|hay|salieron|"
                         r"mando|envio)\b|\bcuant[oa]s (mensajes|whatsapps?|wsp)\W*$")


def _consejo(c, persona_id, t, hoy, rol):
    """«¿Qué me recomiendas?», «¿qué harías tú?», «¿qué hago?»: lo que espera de esa persona y mi propuesta, y decide
    ella. Para el capataz, su plan y la reserva propuesta."""
    cod = _con_codigos(c, persona_id)
    if rol == "capataz":
        plan = _mi_plan(c, persona_id, t, hoy) or ""
        pend = c.execute("""SELECT pr.* FROM propuestas_reserva pr JOIN tareas ta ON ta.id=pr.tarea_id
                            JOIN cuadrillas cu ON cu.id=ta.cuadrilla_id WHERE cu.capataz_id=? AND pr.estado='propuesta'
                            AND pr.reserva_id IS NOT NULL AND ta.fecha_inicio>=? ORDER BY ta.fecha_inicio""",
                         (persona_id, hoy)).fetchone()
        if pend and _reserva_sin_codigo(c, pend["reserva_id"]) not in plan:
            plan += (f" Mi propuesta: acepta la reserva, {_reserva_sin_codigo(c, pend['reserva_id'])}, para que tu cuadrilla "
                     f"no pierda el día si {avisos.descripcion(c, pend['tarea_id'])} no parte. Lo decides tú: «Acepto la "
                     "reserva» o «Prefiero esperar».")
        elif "decides" not in plan:
            plan += " Lo decides tú."
        return plan
    if rol not in ("jefe_terreno", "jefe_obra", "oficina_tecnica"):
        return _pendientes(c, persona_id, hoy) + " Lo decides tú."
    from .lista import lineas_de_impacto
    lineas = lineas_de_impacto(c)
    base = _pendientes(c, persona_id, hoy) if rol == "jefe_terreno" else _mi_plan(c, persona_id, "lista de impacto", hoy)
    if not lineas:
        return base + " No tengo propuestas abiertas. Lo decides tú."
    propuestas, sin = [], None
    for l in lineas:
        d = avisos.descripcion(c, l["tarea_id"])
        if l["reserva"]:
            pr = c.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id=? AND reserva_id=?",
                           (l["tarea_id"], l["reserva"])).fetchone()
            if pr and pr["estado"] == "aceptada":
                continue
            de = ("del " + d[3:]) if d.startswith("el ") else ("de " + d)
            propuestas.append(f"la reserva {de}" + (f" ({l['reserva']}: {_reserva_sin_codigo(c, l['reserva'])})" if cod else
                                                   f" ({_reserva_sin_codigo(c, l['reserva'])})"))
        elif sin is None:
            quien = (l["responsable"] or "quien lo resuelve").lower()
            sin = (d + (f" ({', '.join(l['tareas'])})" if cod else "") + f" no tiene reserva: si {quien} no lo "
                   f"resuelve ({_plazo_linea(c, l, hoy)}), sale del plan de mañana")
        if len(propuestas) >= 2 and sin:
            break
    texto = re.sub(r" Además hay \d+ reservas? por decidir[^.]*\.", "", base) if propuestas else base
    if propuestas:
        texto += " Te propongo aceptar " + textos.unir(propuestas[:2]) + "; la acepta el capataz con un botón."
    if sin:
        texto += " " + sin[:1].upper() + sin[1:] + "."
    return texto + " Lo decides tú: yo no cambio el programa."


def _mensajes_mandados(c, persona_id, t, hoy):
    """«¿Cuántos mensajes mandaste?»: lo cuenta la base de la obra, no el modelo."""
    desde, cuando = hoy, "Hoy"
    if re.search(r"\bsemana\b", t):
        from datetime import date, timedelta
        d = date.fromisoformat(hoy)
        desde, cuando = (d - timedelta(days=d.weekday())).isoformat(), "Esta semana"
    total, personas = c.execute("SELECT count(*), count(DISTINCT persona_id) FROM mensajes WHERE direccion='saliente' AND "
                                "fecha_hora>=?", (desde,)).fetchone()
    a_ti = c.execute("SELECT count(*) FROM mensajes WHERE direccion='saliente' AND fecha_hora>=? AND persona_id=?",
                     (desde, persona_id)).fetchone()[0]
    recibidos = c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND fecha_hora>=?", (desde,)).fetchone()[0]
    return (f"{cuando} mandé {total} mensaje{_n(total)} a {personas} persona{_n(personas)} (a ti, {a_ti}) y recibí "
            f"{recibidos} mensaje{_n(recibidos)}. Cada uno queda en la base de la obra con su hora, y el de una tarea, "
            "también en su bitácora.")


def _r9(c, persona_id, texto, t, hoy, rol, limpio):
    pregunta = "?" in texto or "¿" in texto
    obra_puntual = re.search(r"\b([1-9]\d{2}|t-?\d+|tr-?\d+)\b", t)
    # audio / nota de voz / voz: lo mismo que «¿puedo mandarte un audio?»
    if R9_AUDIO.search(t) and R9_AUDIO_PUEDE.search(t) and not R9_AUDIO_ESTE.search(t) and (pregunta or re.match(
            r"^(puedo|se puede|funciona|sirve|aceptas|entiendes|escuchas|recibes)\b", limpio)):
        return AUDIO_TXT
    if re.search(r"\b(me escuchas|me puedes escuchar|te puedo hablar|puedo hablarte|si te hablo|me oyes)\b", t):
        return AUDIO_TXT
    if re.search(r"\b(llego|llegaron|recibiste|escuchaste|te llego|oiste|entendiste) (mi |el |los |mis )?(audios?|nota de voz|"
                 r"mensaje de voz)\b", t):
        return ("Cada audio que me llega lo transcribo y te respondo al tiro, con lo que entendí. Si no te respondí, "
                "mándamelo de nuevo o escríbelo.")
    # «¿por qué no responde el bodeguero?»: quién falta y cuándo escalo; el porqué no lo sé
    if re.search(r"\bpor que no (me |te |le |nos )?(responde|contesta|responden|contestan|ha respondido|ha contestado)\b", t):
        return (_sin_respuesta(c, persona_id) + " El porqué no lo sé: a las 18:30 recuerdo una sola vez y a las 19:00 "
                + ("te lo escalo." if persona_id == _jt_id(c) else "lo escalo al jefe de terreno."))
    # «¿y si el capataz no contesta?», «¿qué pasa si alguien no responde?»: §20 «¿Cuándo actúa?», por reglas
    if R9_SIN_RESPUESTA.search(t) and not SUB_NO_VIENE.search(t) and not re.search(r"\bpor que\b", t):
        if re.search(r"\bno (respondo|contesto|respondemos|contestamos)\b", t):
            return ("Si no respondes, a las 18:30 te lo recuerdo una sola vez; a las 19:00 lo ve el jefe de terreno, en un "
                    "solo mensaje con todo lo que sigue sin respuesta, y a las 19:30 la tarea va en el corte, con su reserva si la "
                    "tiene. Decide él. El modelo nunca decide cuándo escribir: lo decide una regla.")
        if rol == "jefe_terreno" or persona_id == _jt_id(c):
            return ("Si alguien no responde, a las 18:30 le recuerdo una sola vez; a las 19:00 te mando en un solo mensaje "
                    "todo lo que sigue sin respuesta, y a las 19:30 va en el corte, con su reserva si la tiene. Un «no» o un "
                    "«no sé» te lo escalo al tiro. Ahí decides tú. El modelo nunca decide cuándo escribir: lo decide una regla.")
        return ("Si alguien no responde, a las 18:30 le recuerdo una sola vez; a las 19:00 lo ve el jefe de terreno, en un "
                "solo mensaje con todo lo que sigue sin respuesta, y a las 19:30 va en el corte, con su reserva si la tiene. "
                "Decide él. El modelo nunca decide cuándo escribir: lo decide una regla.")
    # «¿qué queda bloqueado para mañana?», «qué está complicado para mañana», «¿qué está trabado?»
    if R9_BLOQUEO.search(t) and not re.search(r"\bpor que\b|\bporque\b", t) and not obra_puntual and not re.search(
            r"\b(reserva|stock|pedido|material)\b", t):
        if re.search(r"\bmanana\b", t):
            if rol == "capataz":
                return _mi_plan(c, persona_id, "manana", hoy)
            return _que_no_parte(c, persona_id, "que no parte manana", hoy)
        if re.search(r"\b(que|cual\w*|cuant\w*|hay|algo)\b", t):
            return _mi_plan(c, persona_id if rol in AUTORIZADOS or rol == "capataz" else (_jt_id(c) or persona_id), t, hoy)
    # un pedido de consejo: lo que espera de él, mi propuesta y «tú decides»
    if R9_CONSEJO.search(limpio) and not obra_puntual and not re.search(r"\bcon (el|la|los|las) \w+", t):
        return _consejo(c, persona_id, t, hoy, rol)
    if R9_MENSAJES.search(t):
        return _mensajes_mandados(c, persona_id, t, hoy)
    return None


def _r8(c, persona_id, texto, t, hoy):
    """Lo que la verificación R7 encontró sin respuesta o con otra respuesta, y ESPEC §23. Devuelve la respuesta o None."""
    persona = _persona(c, persona_id)
    rol = persona["rol"] if persona else None
    limpio = t.strip(" ?!.¿¡")
    pregunta = "?" in texto or "¿" in texto
    r = _privacidad(t)          # R8c: privacidad antes que pedidos, presentación o «Eso no lo sé»
    if r:
        return r
    r = _r9(c, persona_id, texto, t, hoy, rol, limpio)
    if r:
        return r
    # §23.5: el jefe de terreno cambia una reserva por WhatsApp
    if re.match(r"^(cambia|cambiar|cambiale|reemplaza|usa|prefiero|elige|elijo|quiero)\b.*\breservas?\b", limpio) \
            and not pregunta and not re.search(r"\bcomo\b", t) and (rol in ("jefe_terreno", "jefe_obra") or re.search(
                r"\b(otra|cambi\w*)\b", t)):
        return _cambiar_reserva(c, persona_id, texto, t, hoy)
    if re.match(r"^(cambia|cambiar|reemplaza)\b.*\btr-?\s?\d{2}\b.*\bpor\b", limpio) and not pregunta:
        return _cambiar_reserva(c, persona_id, texto, t, hoy)
    if re.search(r"\bcomo (cambio|se cambia|cambiar|puedo cambiar|cambiamos) (la |una |esa )?reserva\b|"
                 r"\bse puede cambiar (la |una )?reserva\b|\bpuedo cambiar (la |una )?reserva\b", t):
        return _como_cambiar_reserva(c, persona_id, t, hoy)
    if re.search(r"\b(que|cual) otra reserva\b|\botras? reservas? (para|hay)\b", t) and rol != "capataz":
        return _otra_opcion(c, persona_id, t, hoy)
    r = _r8_agente(c, persona_id, t, limpio, rol)
    if r:
        return r
    # «cómo es la wea, me explicai de nuevo» (IA-VIVO 16:26): no es un insulto, pide que le vuelva a explicar
    if re.search(r"\b(me )?(explica\w*|explicai|explicas)\b.*\b(de nuevo|otra vez|denuevo)\b|"
                 r"\bcomo es (la wea|la cosa|la cuestion|la custion|la volada|esto|esta wea)\b", t):
        return _quien_soy(c, persona_id)
    # MOTOR-A 16:29: «¿cada cuánto lees la base de datos?» es la carga semanal (§19), no el horario de los mensajes
    if re.search(r"\bcada cuanto\b.*\b(base|bases|datos|programa|bodega|erp|stock|info|informacion|archivos?|kardex|"
                 r"actualiz\w*|carga\w*)\b|\bcon que frecuencia\b.*\b(base|bases|datos|actualiz\w*|carga\w*)\b|"
                 r"\bcada cuanto (se )?(actualiz|carg)\w*\b", t):
        return CADA_CUANTO
    # sin modelo también: la privacidad de los datos y lo que no es de la obra (IA-VIVO 16:26, claves del contrato)
    if re.search(r"\bse filtra\w*\b|\bfiltra\w* (mis |los )?datos\b|\bprivacidad\b|\bque tan seguro\b|\bes seguro (esto|esta)\b|"
                 r"\bquien (puede )?ve[r]? (lo que|mis|los mensajes|las conversaciones)\b|\bvenden? (mis |los )?datos\b|"
                 r"\bmis datos se\b|\bdatos se los venden\b", t):
        return DATOS_TXT
    if re.search(r"\b(chistes?|poemas?|cantame|horoscopo|el clasico|quien gana|quien gano)\b", t) and not VERBO_TU.search(t):
        return FUERA_DE_TEMA
    # «gracias crack», «buena jefe», «ok maestro»: es social, no una pregunta que no entendí
    if re.match(r"^(gracias|muchas gracias|mil gracias|grax|vale|ok|okey|dale|perfecto|bacan|buena|buenisimo|excelente|"
                r"genial|joya|filete|impeque)( (crack|jefe|maestro|maquina|compadre|hermano|bro|amigo|socio|loco|capo|"
                r"po|nomas|cancha lista|campeon|master|mano|viejo|pana|te pasaste))+$", limpio):
        return _social(c, persona_id, "gracias", "gracias")
    # «¿a qué hora llegamos mañana?»: la hora de inicio de la jornada (config.TINI) y lo que tiene esa persona
    if re.search(r"\ba que hora\b.*\b(llego|llegamos|tengo que llegar|tenemos que llegar|hay que llegar|entramos|entro|"
                 r"empezamos|empiezo|partimos|parto|comenzamos|comienzo|arrancamos|arranco)\b", t) or re.search(
            r"\ba que hora (empieza|parte|comienza|arranca) (la )?(jornada|pega|faena)\b", t):
        import config
        plan = _mi_plan(c, persona_id, "hoy" if re.search(r"\bhoy\b", t) else "manana", hoy)
        return f"La jornada parte a las {config.TINI}. " + (plan or "")
    if rol == "capataz" and (re.search(r"\bque pasa si (la )?(acepto|tomo|aceptamos|tomamos)\b|\bsi (la )?(acepto|tomo)\b|"
                                       r"\b(deberia|me conviene|conviene) (aceptar|tomar)\w*\b", t) or (pregunta and re.match(
                                           r"^(y )?(la )?(acepto|tomo|aceptamos|tomamos)( la reserva)?$", limpio))) \
            and not re.search(r"\bno (la )?(acepto|tomo)\b", t):
        pr = c.execute("""SELECT pr.* FROM propuestas_reserva pr JOIN tareas ta ON ta.id=pr.tarea_id
                          JOIN cuadrillas cu ON cu.id=ta.cuadrilla_id WHERE cu.capataz_id=? AND pr.reserva_id IS NOT NULL
                          ORDER BY pr.estado!='propuesta', ta.fecha_inicio DESC LIMIT 1""", (persona_id,)).fetchone()
        if pr:
            ta = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (pr["tarea_id"],)).fetchone()
            cuando = textos.cuando(ta[0], hoy) if ta and ta[0] > hoy else "ese día"
            desc_r = avisos.reserva_descripcion(c, pr["reserva_id"])
            return (f"Si la aceptas, {cuando} tu cuadrilla hace {desc_r} en vez de {avisos.descripcion(c, pr['tarea_id'])} "
                    f"({pr['tarea_id']}), que no puede partir: no pierdes el día. Te llega en el plan de las 07:00 y queda "
                    "en el registro de la semana, en el paquete de cambios para MS Project y en la bitácora de la tarea.")
        return SI_ACEPTA
    if re.search(r"\bque pasa (cuando|si) (el capataz |la cuadrilla |alguien )?(acepta|aceptan|se acepta)\b", t):
        return SI_ACEPTA
    r = _r8_p20(c, persona_id, t, limpio, rol, hoy)
    if r:
        return r
    nombrado = bool(_ids_en(t) or re.search(r"\b[1-9]\d{2}\b", t))
    # palabras de estado del producto (listo, liberada, en riesgo, make-ready)
    if re.search(r"\bmake[ -]?ready\b|\banalisis de restricciones\b", t):
        return LOOKAHEAD
    if not nombrado and re.search(r"\b(que|cuales|cuantas|cuantos|hay) (tareas |cosas )?(esta|estan|quedan|quedaron|hay)? ?"
                                  r"(listo|lista|listas|listos|liberad[oa]s?)\b", t) and not re.search(
            r"\bse liberaron\b|\blista corta\b|\b(esta|estan) (terminad|listo|lista)\w* (el|la|los|las)\b", t):
        return _que_parte(c, persona_id, t if re.search(r"\b(hoy|manana|lunes|martes|miercoles|jueves|viernes|sabado)\b", t)
                          else t + " manana", hoy)
    if not nombrado and re.search(r"\b(que|cuales|cuantas|cuantos|hay) (tareas )?(estan |hay |quedan )?en riesgo\b|"
                                  r"\btareas en riesgo\b", t) and not re.search(r"\bhh\b|\bhoras\b", t):
        return _en_riesgo(c, persona_id, t, hoy)
    if re.search(r"\bcuant[ao]s (tareas |restricciones )?se (liberaron|libero|destrabaron)\b|\bse liberaron por whatsapp\b|"
                 r"\bliberad[ao]s por (whatsapp|respuesta)\b", t):
        return _liberadas(c, persona_id, t, hoy)
    if re.search(r"\bplan semanal\b|\bplan de (la|esta) semana\b|\bcompromisos de (la|esta) semana\b", t) and not re.search(
            r"\b(que es|que significa)\b", t) and "ppc" not in t and not re.search(r"\b(cumpl|reserva)\w*", t):
        return _plan_semanal(c)
    # PPC por cuadrilla (nunca el de la obra como si fuera el de la cuadrilla)
    if re.search(r"\bppc\b", t) and (_cuadrilla_nombrada(c, t) or re.search(r"\b(por|cada|que|cual) cuadrilla\b|"
                                                                          r"\bcuadrillas\b|\bsubcontrat\w*\b", t)) \
            and not _ids_en(t) and not re.search(r"\breservas?\b", t):
        return _ppc_cuadrilla(c, persona_id, t, hoy)
    if re.search(r"\b(que|cual|cuales) cuadrillas? (cumple|cumplen|cumplio|va|van|anda|andan)\b|\bcuadrilla (que )?"
                 r"(cumple|cumplio) (menos|mas)\b", t):
        return _ppc_cuadrilla(c, persona_id, t, hoy)
    # estado por lugar u oficio
    if LUGAR.search(limpio) and not _ids_en(t) and not MATERIAL_PALABRA.search(t) and not re.search(
            r"\b(por que|paso|reserva|ppc|registro|imagen|foto|puertas?|ventanas?|subcontrat\w*|carpinter\w*|"
            r"cuadrilla|mi|mis|semana|obra)\b", t) and (re.search(r"\b[1-9]\d{2}\b", t) or re.search(r"\b" + OFICIO, t)):
        r = _estado_lugar(c, persona_id, t, hoy)
        if r:
            return r
    # preguntas naturales del jefe de terreno
    if re.search(r"\b(cual es|cuales son) (la |las )?prioridad\w*\b|\blo mas (urgente|importante|grave|critico)\b|"
                 r"\bproblema mas (grave|urgente|importante)\b|\bque (es|hay) (lo )?(mas )?urgente\b|"
                 r"\bque (hago|atiendo|veo|reviso) primero\b|\bpor donde (parto|empiezo|partimos|empezamos)\b", t):
        if rol in ("jefe_terreno", "jefe_obra"):
            return _mi_plan(c, persona_id, "lista de impacto", hoy)
        if rol == "capataz":
            return _mi_plan(c, persona_id, "manana" if ahora(c)[11:16] >= "12:00" else "hoy", hoy)
    if re.search(r"\bque (necesitas|quieres|esperas) de mi\b|\b(hay|tengo|tenemos) algo pendiente\b|\bque (me|nos) "
                 r"(queda|falta) (pendiente|por hacer|por decidir)\b|\bque tengo (pendiente|que decidir|que responder)\b|"
                 r"\bque (tengo|debo) (que )?(aprobar|decidir)\b|^(y )?(algo )?pendiente$|\bme falta algo\b", limpio):
        return _pendientes(c, persona_id, hoy)
    if rol != "capataz" and re.search(r"\bno hay otra (opcion|alternativa|salida|cosa)\b|\bno se puede hacer otra cosa\b|"
                                      r"\b(hay|que) otra (opcion|alternativa|salida)\b|\bplan b\b", t):
        return _otra_opcion(c, persona_id, t, hoy)
    if re.search(r"\bhay (el )?material (para|pa) (manana|hoy|el \w+)\b|\b(alcanza|falta) (el )?material (para|pa)\b|"
                 r"\bmaterial (para|pa) (manana|hoy)\b", t) and not _ids_en(t):
        return _material_dia(c, persona_id, t, hoy)
    if re.search(r"^(y )?que pasa (manana|el (lunes|martes|miercoles|jueves|viernes|sabado)|pasado manana)$|"
                 r"^(y )?(el|para el) (lunes|martes|miercoles|jueves|viernes|sabado)( que| que hay| que pasa)?$|"
                 r"\bque (hay|pasa|parte|toca) el (lunes|martes|miercoles|jueves|viernes|sabado)\b", limpio):
        if rol == "capataz":
            return _mi_plan(c, persona_id, t, hoy)
        return _que_parte(c, persona_id, t, hoy)
    if rol == "capataz" and re.search(r"\bvamos o no( vamos)?\b|\b(partimos|parte|salimos|se parte) o no\b|"
                                      r"\b(partimos|vamos) manana\b", t):
        return _mi_plan(c, persona_id, "manana" if ahora(c)[11:16] >= "12:00" or "manana" in t else "hoy", hoy)
    if re.search(r"\b(que es|que significa|que quiere decir) pasar (la )?receta\b|\bpasa(r)? la receta\b.*\bque es\b|"
                 r"\bque es eso de (la )?receta\b", t):
        return PASAR_RECETA
    return None


# R8 (barrido de IA-VIVO): «hola buenas tardes, consulta, mañana a qué hora…?» y el audio largo que cuenta algo y termina
# en una pregunta. El saludo no se come la pregunta y se contesta la pregunta, no lo que se contó antes.
PREFIJO_CORTESIA = re.compile(r"^\s*(?:[¡!¿]*\s*(?:hola|holi|buenas tardes|buenas noches|buenos d[ií]as|buen d[ií]a|buenas|"
                              r"wenas?|saludos|oye|disculpa|disculpe|perd[oó]n|una consulta|consulta|una pregunta|"
                              r"pregunta|consultita|qu[eé] tal(?=\s*[,.!])|al[oó]|hey|eh|mira|jefe(?! de)|jefa(?! de)|"
                              r"compadre|compa|oiga|don)\b[\s,.:;!¡]*)+",
                              re.I)
_NOTA_FOCO = contextvars.ContextVar("nota_foco", default="")
NOTA_RELATO = ("Lo que me contaste antes de la pregunta no lo anoté: si es un avance o un problema, mándamelo en un "
               "mensaje aparte y lo registro.")


def _foco(texto):
    """(texto a contestar, nota). Saca el saludo de adelante si lo que sigue es una pregunta, y de un relato largo que
    termina en «¿…?» se queda con la última pregunta (y avisa que lo contado no quedó anotado)."""
    original = re.sub(r"\b(por q|porq|pq|xq|x q)\b", "por qué", texto or "", flags=re.I)
    # MOTOR-A 16:29: «¿qué queda fuera mañana?» es «¿qué no parte mañana?»
    original = re.sub(r"\bqu[eé] (queda|quedan|se queda|se quedan) (fuera|afuera|colgad[oa]s?|botad[oa]s?|parad[oa]s?)\b",
                      "qué no parte", original, flags=re.I)
    original = re.sub(r"\bqu[eé] (se cae|se caen|se nos cae|se nos caen|no sale|no salen|no va|no van)\b", "qué no parte",
                      original, flags=re.I)
    m = PREFIJO_CORTESIA.match(original)
    if m and m.end() < len(original):
        resto = original[m.end():].strip()
        if len(resto) >= 4 and es_consulta(resto) and not es_social(resto.strip("¿?¡!. ")):
            original = resto
    i = original.rfind("¿")
    if i > 0 and original.rstrip().endswith("?"):
        antes, pregunta = original[:i], original[i:]
        if len(re.findall(r"\w+", antes)) >= 12 and len(re.findall(r"\w+", pregunta)) >= 3 and not ORDEN.search(
                plano(antes)):
            return pregunta, NOTA_RELATO
    return original, ""


def responder(c, persona_id, texto):
    texto, nota = _foco(texto)
    marca = _NOTA_FOCO.set(nota)
    try:
        return _responder_cadena(c, persona_id, texto)
    finally:
        _NOTA_FOCO.reset(marca)


def _responder_cadena(c, persona_id, texto):
    hoy = fecha_hoy(c)
    t = plano(texto)
    try:          # MOTOR-C R8 (negocio_competencia): competencia, qué gana cada rol, precio, modelo, clientes, ahorro
        from . import negocio
        persona = _persona(c, persona_id)
        rn = negocio.responder(texto, persona["rol"] if persona else None)
    except Exception:
        rn = None
    if rn:
        return _enviar(c, persona_id, rn)
    try:
        r8 = _r8(c, persona_id, texto, t, hoy)
    except Exception:          # una consulta nueva nunca deja a la persona sin respuesta
        if os.environ.get("CONSULTAS_DEPURAR"):
            raise
        r8 = None
    if r8:
        return _enviar(c, persona_id, r8)
    try:
        r6 = _r6(c, persona_id, texto, t, hoy)
    except Exception:          # una consulta nueva nunca deja a la persona sin respuesta
        if os.environ.get("CONSULTAS_DEPURAR"):
            raise
        r6 = None
    if r6:
        return _enviar(c, persona_id, r6)
    try:
        r5 = _r5(c, persona_id, texto, t, hoy)
    except Exception:          # una consulta nueva nunca deja a la persona sin respuesta
        r5 = None
    if r5:
        return _enviar(c, persona_id, r5)
    nueva = None
    if not re.search(r"quien decidio|tu o el modelo", t):          # noqa: R8 va antes, en responder
        try:
            nueva = _nuevas(c, persona_id, texto, t, hoy)
        except Exception:          # una consulta nueva nunca deja a la persona sin respuesta
            nueva = None
    if nueva:
        return _enviar(c, persona_id, nueva)
    return _responder(c, persona_id, texto, t, hoy)


def _enviar(c, persona_id, respuesta):
    nombre = avisos._nombre(c, persona_id)
    respuesta = _de(respuesta)
    nota = _NOTA_FOCO.get()
    if nota and nota not in respuesta:
        respuesta = respuesta.rstrip() + " " + nota
    if not _con_codigos(c, persona_id):
        respuesta = _codigos_en_palabras(c, respuesta)
    n = c.execute("SELECT count(*) FROM mensajes").fetchone()[0]
    notificar(persona_id, respuesta if respuesta.startswith(nombre) else f"{nombre}: {respuesta}",
              clave=f"consulta:{ahora(c)}:{n}", con=c)
    return {"accion": "respondida"}


def _responder(c, persona_id, texto, t, hoy):
    if re.search(r"\bregistro\b|\bimagen(es)?\b|\bfotos?\b|\bcaptura", t) and re.search(r"\b[1-9]\d{2}\b", t):
        respuesta = _registro_de_imagen(c, t)
    elif CAMBIO_SISTEMA.search(t) and re.search(r"\b(cambia|cambias|cambiaste|escribe|escribes|toca|tocas|modifica|"
                                               r"actualiza|actualizas|metes|subes|entras|modificas|modificaste|editas|editaste|tocaste)\b", t):
        respuesta = ("No escribo en el ERP ni en el programa oficial. Lo que una persona acepta (una reserva, una "
                     "reprogramación) queda en el plan de Cancha Lista, en el registro de la semana y en un paquete de "
                     "cambios (CSV o XML que abre MS Project). Oficina técnica lo revisa y lo importa. Yo propongo; una "
                     "persona decide.")
    elif (re.search(r"\b(acepta|acepto|aceptamos|toma|tomo|tomamos|aprueba|apruebo)\b.*\breserva\b", t) or
          re.match(r"^(ya,? |si,? |dale,? |ok,? )?(la tomo|la tomamos|la acepto|la aceptamos)\b", t)) and not (
            # verificación R7: una pregunta («¿qué pasa si el capataz no acepta la reserva?») nunca es la orden de aceptar
            "?" in texto or "¿" in texto or re.search(r"\b(que pasa|y si|si (el|la|nadie|no)|quien|cuando|como)\b", t)):
        respuesta = _aceptar_reserva_por_texto(c, persona_id, t, hoy)
        if respuesta is None:
            return {"accion": "reserva"}
    elif re.search(r"\b(cambia|cambiar|mueve|mover|reprograma|reprogramar|adelanta|atrasa)\b.*\b(plan|pintura|tarea|jueves|viernes|lunes|martes|miercoles|sabado|tabique|cielo|ceramica|puerta|ventana)\b", t):
        # ESPEC §8 y §15.12: reprogramar lo decide el jefe de terreno
        jt = c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
        if persona_id == jt:
            respuesta = ("Reprogramar lo decides tú. Escríbeme la orden con la tarea y el día, por ejemplo «mueve el cielo "
                         "del 302 al viernes»: reviso que ese día pase la receta y te mando el cambio para que lo apruebes con "
                         "un botón (también está la pantalla «Cambios al programa»). Al aprobar queda en el plan, en el "
                         "registro de la semana y en el paquete para MS Project, y le aviso a la cuadrilla.")
        else:
            respuesta = "No cambio el plan: reprogramar lo decide el jefe de terreno. Le dejé tu solicitud."
            notificar(jt, f"{avisos.Quien(c, persona_id)} pidió: «{texto.strip()[:200]}». Reprogramar es decisión tuya.",
                      clave=f"solicitud:{persona_id}:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
    elif re.search(r"\bppc\b|porcentaje de (plan|cumplimiento)|como va la semana|cumplimiento de la semana|last planner", t):
        respuesta = _ppc(c)
    elif re.search(r"quien(es)? (no )?(ha|han|me|te)? ?(respondido|contestado|responde|contesta)|quien falta|sin respuesta|"
                   r"quien no ha", t):
        respuesta = _sin_respuesta(c, persona_id)
    elif re.search(r"^(pon|pone|agrega|agregar|necesito|manda|mandame|compra|pide|pedir|consigue|contrata)\b", t):
        respuesta = ("Eso no lo hago yo: no compro ni asigno gente. Lo gestiona bodega o el jefe de terreno. Si me dices qué "
                     "cambió (por ejemplo «llegan 60 sacos el jueves» o «van 3 maestros el jueves»), recalculo lo afectado.")
    elif re.search(r"estado de pago|aprueba.*pago|apruebame.*pago|\bpago\b", t):
        respuesta = "No apruebo estados de pago: eso lo ve oficina técnica. Te anoto que lo pediste."
    elif ORDEN.search(t):
        respuesta = _levantar(c, persona_id, t, hoy)
    elif re.search(r"quien decidio|tu o el modelo|inteligencia artificial|el modelo", t) and "bloque" in t:
        respuesta = QUIEN_DECIDIO
    elif "mintio" in t or "mintieron" in t or "mentira" in t:
        respuesta = _mintio(c, hoy)
    elif QUIEN.search(t):
        respuesta = _quien_soy(c, persona_id)
    elif HORARIO.search(t):
        respuesta = _por_que_me_escribes(c, persona_id) if "por que" in t else HORAS
    elif re.search(r"por que (bloqueaste|esta bloquead|bloqueo|no parte|no va|esta en riesgo)", t):
        futuras = [x for x in _buscar_tareas(c, t, hoy) if x["fecha_inicio"] > hoy]
        if _buscar_tareas(c, t, hoy, solo_bloqueadas=True):
            respuesta = _por_que(c, persona_id, t, hoy)
        elif futuras:
            respuesta = _estado_de(c, futuras[0], hoy)
        else:
            respuesta = _por_que_general(c, persona_id, t, hoy)
    elif re.search(r"que tareas (de manana )?no (pueden|parten|van)", t):
        respuesta = _manana(c, hoy)
    elif MI_PLAN.search(t):
        respuesta = _mi_plan(c, persona_id, t, hoy)
    elif re.search(r"\b(cuant[oa]s?|hay|queda|quedan|stock)\b", t) and re.search(
            r"pasta|yeso|plancha|latex|pintura|torn|adhesivo|ceramic|montante|perfil|conduit|caja|pvc|fitting|puerta|ventana|"
            r"artefact|sanitari|\bwc\b|lavamanos|inodoro|excusado|material|saco|bodega", t) and not re.search(r"(esta|estan|quedo) (terminad|list)", t):
        respuesta = _stock(c, t, hoy)
    elif re.search(r"(esta|estan|quedo) (terminad|list)", t):
        respuesta = _terminado(c, persona_id, t, hoy)
    elif re.search(r"^(por que|porque)\b", t):
        respuesta = _por_que_general(c, persona_id, t, hoy)
    elif es_social(texto):
        respuesta = _social(c, persona_id, texto, t)
    else:
        pendiente = _pendiente(c, persona_id)
        sigo = f" Sigo esperando tu respuesta a: «{_corto(pendiente['texto'])}»" if pendiente else ""
        if not pendiente:          # una pregunta sin botones (p. ej. la del andamio) también es una pregunta pendiente
            try:
                from .herramientas import ESPERANDO_SQL
                r = c.execute(f"""SELECT r.tarea_id FROM restricciones r WHERE r.responsable_id=? AND {ESPERANDO_SQL}
                                   ORDER BY r.actualizada DESC LIMIT 1""", (persona_id,)).fetchone()
            except Exception:
                r = None
            if r:
                sigo = (f" Sigo esperando tu respuesta sobre {avisos.descripcion(c, r[0])} ({r[0]}).")
        p = _persona(c, persona_id)
        red = None
        if not (p and p["rol"] in AUTORIZADOS and ORDEN_JT.search(t)):
            try:          # §23.6: el modelo solo clasifica en una intención cerrada; la respuesta es un texto oficial
                red = _intencion_modelo(c, persona_id, texto, t, hoy)
            except Exception:
                red = None
        if red:
            respuesta = red + sigo
        elif p and p["rol"] in AUTORIZADOS and ORDEN_JT.search(t):
            respuesta = ("No lo tomé como una orden que pueda ejecutar sin equivocarme. Para reprogramar escríbeme la tarea "
                         "y el día, por ejemplo «mueve el cielo del 302 al viernes»; para una reserva, «Aceptar» o «Prefiero esperar» en Reservas; para levantar un bloqueo, "
                         "escríbeme la tarea, por ejemplo «libera el cielo del dormitorio 302»." + sigo)
        elif (SOBRE_EL_AGENTE.search(t) or VERBO_TU.search(t) or re.search(r"\b\w{2,}(aste|iste)\b", t)) and not re.search(
                r"\b(tarea|cuadrilla|cielo|tabique|pintura|ceramica|puerta|ventana|material|pedido|bodega|recinto|"
                r"\d{3}|t-?\d+)\b", t):
            # §21.6: una pregunta sobre el agente nunca recibe «Eso no lo sé»; se ofrecen las cinco preguntas
            respuesta = SOBRE_MI + sigo
        elif _obra_no_reconocida(t):
            respuesta = "No entendí bien esa pregunta de la obra. " + SUGERENCIAS + sigo
        elif "?" not in texto and "¿" not in texto:
            respuesta = ("No te entendí." + sigo if sigo else
                         "No te entendí, y no tengo una pregunta pendiente contigo. " + SUGERENCIAS)
        else:
            respuesta = FUERA_DE_TEMA + sigo
    # ESPEC §17.8: la misma consulta repetida siempre recibe respuesta. La clave lleva el número del último mensaje
    # (el entrante ya está guardado), no la hora ni hash(), que cambia entre procesos.
    return _enviar(c, persona_id, respuesta)


ORDEN_JT = re.compile(r"^(reprograma|mueve|cambia|acepta|aprueba|rechaza|pon|agrega|saca|quita|manda|asigna|adelanta|"
                      r"atrasa|cancela|suspende|que (tabiqueria|pintura|cielos|ceramica)|dile|avisale)\b")
