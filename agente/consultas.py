"""Preguntas de la jefa de obra o del capataz («¿por qué bloqueaste el cielo?», «¿cuánto yeso hay?»).

Las respuestas salen de la base y de plantillas: ni el stock ni las fechas pasan por el modelo.
Una consulta nunca cambia tareas ni restricciones. Lo único que cambia estado es una orden de una persona autorizada.
"""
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


def es_consulta(texto):
    t = plano(texto)
    return ("?" in texto or "¿" in texto or bool(ORDEN.search(t)) or bool(re.match(r"^(por que|que|cuanto|quien|cual|cuando)\b", t))
            or bool(re.search(r"\b(cambia|cambiar|mueve|reprograma)\b.*\b(plan|pintura|tarea)\b|estado de pago|apruebame", t)))


def _persona(c, persona_id):
    return c.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()


def _buscar_tareas(c, t, hoy, solo_bloqueadas=False):
    """Tareas que el texto menciona (partida, recinto, día). Primero las bloqueadas y las de mañana."""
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
        if solo_bloqueadas and f["estado"] != "bloqueada":
            continue
        out.append(dict(f))
    out.sort(key=lambda f: (f["estado"] != "bloqueada", f["fecha_inicio"] <= hoy, f["fecha_inicio"], f["id"]))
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
    if len(objetivo) > 1:
        o = objetivo[1]
        extra = f" (Aparte, {avisos.descripcion(c, o['id'])} también está bloqueado: {_motivo(c, o).split(';')[0]}.)"
    r = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id LIMIT 1",
                  (tarea["id"],)).fetchone()
    persona = _persona(c, persona_id)
    jo = c.execute("SELECT nombre FROM personas WHERE rol='jefe_obra'").fetchone()[0].split()[0]
    nombre = persona["nombre"].split()[0]
    if r["origen"] == "verificacion":
        previa = _previa(c, tarea["id"])
        hora, quien = _hora_decl(c, previa)
        v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? ORDER BY id DESC LIMIT 1", (previa,)).fetchone()
        captura = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
        lugar = avisos.lugar(c, tarea["recinto_id"])
        if persona["rol"] == "capataz":
            return (f"{nombre}: {avisos.descripcion(c, tarea['id'])} de mañana necesita el tabique cerrado. Tú me confirmaste "
                    f"que quedó en estructura. Cuando lo cierren, avísame; levantar el bloqueo lo decide {jo}.{extra}")
        return (f"{avisos.descripcion(c, tarea['id']).capitalize()} depende de los tabiques que {avisos._nombre(c, quien)} "
                f"declaró terminados a las {hora}. En la imagen de las {captura} se ve solo estructura y "
                f"{avisos._nombre(c, r['responsable_id'])} confirmó «quedó en estructura». La regla que lo bloquea está en el "
                f"código, no la decidió el modelo. Levantarlo lo decides tú.{extra}")
    if r["tipo"] == "material":
        return _explicar_material(c, tarea, r, hoy) + extra
    quien = avisos._nombre(c, r["responsable_id"])
    return (f"{avisos.descripcion(c, tarea['id']).capitalize()} ({tarea['id']}) está bloqueado: {r['detalle'].rstrip('.')}. "
            f"Responsable: {quien}. Lo calcula la regla de la receta, no el modelo; levantarlo lo decide una persona.{extra}")


def _material_de(c, r):
    return c.execute("SELECT * FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()


def _explicar_material(c, tarea, r, hoy):
    from .motor import revisar_recetas
    rev = revisar_recetas(con=c)
    m = _material_de(c, r)
    resumen = rev["material"][m["id"]] if m and m["id"] in rev["material"] else None
    if not resumen:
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
    return (f"Hay {textos.numero(m['stock'])} {unidad} de {nombre}"
            + (f" y antes del {dia} se usan {textos.numero(usado)} ({previo})" if usado else "")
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
    m, mejor = None, 0
    for f in c.execute("SELECT * FROM materiales"):
        claves = {w for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(f["nombre"]))) if len(w) > 3}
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
    return f"En bodega hay {textos.numero(m['stock'])} {unidad}. {pedido}{plan}."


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
    nombre = avisos._nombre(c, quien)
    declarado = f"{avisos.descripcion(c, tarea['id']).capitalize()} la declaró {textos.numero(100)}% {nombre} a las {hora}"
    declarado = f"{nombre} declaró {avisos.descripcion(c, tarea['id'])} a las {hora}"
    if v["estado"] == "no_verificable":
        return f"{declarado}. {v['explicacion']} Queda como «no verificable»."
    hora_img = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
    coincide = "coincide" if v["estado"] == "verificada" else "muestra otra cosa"
    return (f"{declarado} y la imagen de las {hora_img} {coincide}. En el control de avance sigue «{(itemizado or ['—'])[0].replace('_', ' ')}» "
            "hasta que oficina técnica lo valide.")


QUIEN_DECIDIO = ("Una regla en el código: si una tarea declarada hoy tiene sucesora mañana y la imagen muestra diferencia, la "
                 "sucesora se bloquea después de preguntarle al capataz. El modelo solo transcribió el audio, respondió la "
                 "pregunta sobre la imagen y redactó. Levantarlo lo decide una persona.")


def _mintio(c, hoy):
    f = c.execute("SELECT t.id FROM tareas t WHERE t.estado!='cumplida' AND EXISTS (SELECT 1 FROM verificaciones v "
                  "WHERE v.tarea_id=t.id AND v.estado='con_diferencia') ORDER BY t.id LIMIT 1").fetchone()
    if not f:
        return "No tengo ninguna diferencia entre lo declarado y la imagen."
    hora, quien = _hora_decl(c, f[0])
    v = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? ORDER BY id DESC LIMIT 1", (f[0],)).fetchone()
    img = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()[0][11:16]
    replica = f" y {avisos._nombre(c, quien)} confirmó que quedó así" if v["replica"] else ""
    return (f"Lo que tengo: a las {hora} {avisos._nombre(c, quien)} lo declaró terminado; a las {img} la imagen muestra "
            f"estructura{replica}. Puede haber sido un malentendido sobre qué recinto terminó. No saco conclusiones sobre las personas.")


def _levantar(c, persona_id, t, hoy):
    persona = _persona(c, persona_id)
    jo = c.execute("SELECT * FROM personas WHERE rol='jefe_obra'").fetchone()
    if persona["rol"] not in AUTORIZADOS:
        return (f"Este mensaje llega desde el teléfono de {persona['nombre']}. Levantar el bloqueo lo tiene que pedir "
                f"{jo['nombre'].split()[0]} desde su número.")
    objetivo = _buscar_tareas(c, t, hoy, solo_bloqueadas=True)
    objetivo = [x for x in objetivo if x["fecha_inicio"] > hoy] or objetivo
    if not objetivo:
        return "No encuentro una tarea bloqueada que coincida. Dime el recinto y la partida."
    tarea = objetivo[0]
    liberadas = []
    for r in c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada'", (tarea["id"],)).fetchall():
        actualizar_restriccion(c, r["id"], "liberada")
        liberadas.append(r["id"])
    cambiar_estado(c, tarea["id"], "liberada", f"Bloqueo levantado por {persona['nombre']}", persona_id)
    cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                    (tarea["id"],)).fetchone()[0]
    quien = avisos._nombre(c, persona_id)
    notificar(cap, f"{avisos._nombre(c, cap)}: {quien} levantó el bloqueo de {avisos.descripcion(c, tarea['id'])} para "
                   f"{textos.cuando(tarea['fecha_inicio'], hoy)}; ella lo revisa temprano.", tarea_id=tarea["id"],
              clave=f"levantado:{tarea['id']}:{ahora(c)}", con=c)
    return (f"Listo: levanté el bloqueo de {avisos.descripcion(c, tarea['id'])} ({tarea['id']}) a pedido tuyo. "
            "Quedó registrado con tu nombre.")


def responder(c, persona_id, texto):
    hoy = fecha_hoy(c)
    t = plano(texto)
    if re.search(r"\bregistro\b|\bimagen(es)?\b|\bfotos?\b|\bcaptura", t) and re.search(r"\b[1-9]\d{2}\b", t):
        respuesta = _registro_de_imagen(c, t)
    elif re.search(r"\b(cambia|cambiar|mueve|mover|reprograma|reprogramar|adelanta|atrasa)\b.*\b(plan|pintura|tarea|jueves|viernes|lunes|martes|miercoles|sabado)\b", t):
        respuesta = ("No cambio el plan: eso lo decide la oficina técnica con la jefa de obra. Dejé anotada tu solicitud para "
                     "quien administra el plan.")
        notificar(c.execute("SELECT id FROM personas WHERE rol='oficina_tecnica'").fetchone()[0],
                  f"{avisos._nombre(c, persona_id)} pidió: «{texto.strip()[:200]}». Cambiar el plan es decisión tuya.",
                  clave=f"solicitud:{persona_id}:{ahora(c)}", con=c)
    elif re.search(r"estado de pago|aprueba.*pago|apruebame.*pago|\bpago\b", t):
        respuesta = "No apruebo estados de pago: eso lo ve oficina técnica. Te anoto que lo pediste."
    elif ORDEN.search(t):
        respuesta = _levantar(c, persona_id, t, hoy)
    elif re.search(r"quien decidio|tu o el modelo|inteligencia artificial|el modelo", t) and "bloque" in t:
        respuesta = QUIEN_DECIDIO
    elif "mintio" in t or "mintieron" in t or "mentira" in t:
        respuesta = _mintio(c, hoy)
    elif re.search(r"por que (bloqueaste|esta bloqueado|bloqueo)", t):
        respuesta = _por_que(c, persona_id, t, hoy)
    elif re.search(r"que tareas (de manana )?no (pueden|parten|van)", t):
        respuesta = _manana(c, hoy)
    elif re.search(r"cuant[oa]s? ", t) and re.search(r"bodega|hay", t):
        respuesta = _stock(c, t, hoy)
    elif re.search(r"(esta|estan|quedo) (terminad|list)", t):
        respuesta = _terminado(c, persona_id, t, hoy)
    else:
        respuesta = ("No tengo cómo responder eso con los datos de la obra. Puedo decirte por qué una tarea está bloqueada, "
                     "qué no parte mañana, cuánto material hay o si algo está terminado.")
    nombre = avisos._nombre(c, persona_id)
    notificar(persona_id, respuesta if respuesta.startswith(nombre) else f"{nombre}: {respuesta}",
              clave=f"consulta:{ahora(c)}:{abs(hash(texto)) % 10**6}", con=c)
    return {"accion": "respondida"}
