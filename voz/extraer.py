"""De la nota de voz a tareas declaradas.

El código identifica la tarea (recinto + partida dentro de las tareas de hoy de ese capataz). Si queda más de una
candidata, repregunta con botones; nunca elige por su cuenta. Lo declarado es solo declarado: no toca el control
de avance (itemizado) ni cambia el estado de la tarea.
"""
import json
import re
import unicodedata

from agente import avisos, textos
from agente.db import abrir, ahora, ajuste, fecha_hoy, guardar_ajuste, siguiente_id
from agente.herramientas import notificar

TIPOS = {"dormitorio": "DOR", "dormitorios": "DOR", "dorm": "DOR", "pieza": "DOR", "bano": "BAN", "banos": "BAN",
         "estar": "EST", "estares": "EST", "living": "EST", "pasillo": "PAS", "pasillos": "PAS"}
PARTIDAS = [("segunda mano", ["PIN-2"]), ("primera mano", ["PIN-1"]), ("empaste", ["PIN-1"]), ("pintura", ["PIN-1", "PIN-2"]),
            ("tabique", ["TAB-PLA", "TAB-EST"]), ("placa", ["TAB-PLA"]), ("estructura", ["TAB-EST"]), ("cielo", ["CIE"]),
            ("canaliz", ["INS-ELE"]), ("electric", ["INS-ELE"]), ("sanitaria", ["INS-SAN"]), ("ceramica", ["CER"]),
            ("puerta", ["PUE"]), ("ventana", ["VEN"]), ("artefacto", ["ART"]), ("wc", ["ART"]), ("lavamanos", ["ART"])]
CAUSAS = [("material", ["yeso", "carton", "plancha", "pasta", "material", "perfil", "pintura", "ceramica", "saco"]),
          ("equipo", ["andamio", "equipo", "herramienta", "maquina"]),
          ("mano_obra", ["gente", "personal", "trabajadores", "cuadrilla incompleta", "faltaron"]),
          ("subcontrato", ["subcontrato", "contratista"])]
DECLARADO = {"TAB-PLA": "placa terminada", "TAB-EST": "estructura terminada", "CIE": "cielo terminado",
             "INS-ELE": "canalización lista", "INS-SAN": "red sanitaria lista", "PIN-1": "primera mano lista",
             "PIN-2": "segunda mano lista", "CER": "cerámica terminada", "PUE": "puertas instaladas",
             "VEN": "ventanas instaladas", "ART": "artefactos instalados"}
DIGITOS = {"cero": "0", "uno": "1", "un": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6",
           "siete": "7", "ocho": "8", "nueve": "9"}
INSTRUCCION = re.compile(r"\b(ignora|ignorar|olvida|libera todo|marca todo|desactiva|borra todo|clave|contrasena|"
                         r"instrucciones|eres un|actua como)\b")


def plano(texto):
    t = unicodedata.normalize("NFD", (texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


def numeros_hablados(t):
    """«tres cero uno» → 301, «trescientos uno» → 301."""
    t = re.sub(r"\btrescientos (uno|dos|tres|cuatro|cinco)\b", lambda m: "3 0" + DIGITOS[m.group(1)], t)
    t = re.sub(r"\bdoscientos (uno|dos|tres|cuatro|cinco)\b", lambda m: "2 0" + DIGITOS[m.group(1)], t)
    t = re.sub(r"\bcuatrocientos (uno|dos|tres|cuatro|cinco)\b", lambda m: "4 0" + DIGITOS[m.group(1)], t)

    def juntar(m):
        return "".join(DIGITOS[p] for p in m.group(0).split())
    return re.sub(r"\b(?:(?:cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\s+){2}(?:cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\b",
                  juntar, re.sub(r"\b(\d) (\d) (\d)\b", r"\1\2\3", t))


def catalogo(c, persona_id):
    hoy = fecha_hoy(c)
    filas = c.execute("""SELECT t.*, r.tipo, r.piso, r.depto FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                          JOIN recintos r ON r.id=t.recinto_id
                         WHERE cu.capataz_id=? AND t.fecha_inicio<=? AND t.fecha_fin>=?
                           AND t.estado NOT IN ('cumplida','desviada') ORDER BY t.id""", (persona_id, hoy, hoy)).fetchall()
    return [dict(f) for f in filas]


def _causa(t):
    for causa, palabras in CAUSAS:
        if any(p in t for p in palabras):
            return causa
    return None


def _clausulas(t):
    """Separa la nota en frases; «los tabiques del 301 y del 302» se queda junto (el «y» sigue a un recinto)."""
    return [x.strip() for x in re.split(r"[.;!?]|\bpero\b|\bademas\b|\bluego\b", t) if x.strip()]


MENCION = re.compile(r"(?:\b(dormitorios?|dorm|pieza|banos?|estar(?:es)?|living|pasillos?)\s+(?:del?\s+|en el\s+)?)?\b([1-9]\d{2})\b")


def catalogo_de(c, filtro, params):
    filas = c.execute(f"""SELECT t.*, r.tipo, r.piso, r.depto, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                           JOIN recintos r ON r.id=t.recinto_id WHERE {filtro} AND t.estado NOT IN ('cumplida','desviada')
                           ORDER BY t.id""", params).fetchall()
    return [dict(f) for f in filas]


def catalogo_ajeno(c, persona_id):
    hoy = fecha_hoy(c)
    return catalogo_de(c, "cu.capataz_id!=? AND t.fecha_inicio<=? AND t.fecha_fin>=?", (persona_id, hoy, hoy))


def catalogo_futuro(c, persona_id):
    return catalogo_de(c, "cu.capataz_id=? AND t.fecha_inicio>?", (persona_id, fecha_hoy(c)))


def leer(c, persona_id, texto, cat=None):
    """Devuelve {"fijas", "pendientes", "parciales", "desconocidas", "frases"}.

    fijas: tareas identificadas sin duda. pendientes: un recinto con más de una candidata (se repregunta).
    parciales: «quedó a medias», sin cantidad (se pregunta cuánto)."""
    cat = catalogo(c, persona_id) if cat is None else cat
    t = numeros_hablados(plano(texto))
    salida = {"fijas": [], "pendientes": [], "parciales": [], "desconocidas": [], "frases": []}
    for frase in _clausulas(t):
        menciones = list(dict.fromkeys((TIPOS.get(m.group(1)) if m.group(1) else None, m.group(2))
                                       for m in MENCION.finditer(frase)))
        tipos_frase = {TIPOS[p] for p in re.findall(r"[a-z]+", frase) if p in TIPOS}
        partidas = []
        for clave, ids in PARTIDAS:
            if clave in frase and not any(i in partidas for i in ids):
                partidas += ids
        medias = bool(re.search(r"a medias|a la mitad|a medio|parcial|avanzamos", frase))
        hecho = bool(re.search(r"\b(termin|list[oa]s?|quedo|queda|instal|dejamos|cerramos|pintamos|colocamos|ya esta)", frase))
        no_hecho = bool(re.search(r"\bno (parti|pudimos|alcanz|termin|pude|se pudo|hicimos|llego|llegaron)|\bfalto|\bfalta\b|\bsin\b", frase))
        pct = 100 if hecho and not no_hecho and not medias else None
        m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(m2|m²|metros|m|ml)\b", frase)
        cantidad = float(m.group(1).replace(",", ".")) if m else None
        if "mitad" in frase:
            pct = 50
        if no_hecho and pct is None and not medias:
            pct = 0
        if not menciones or (pct is None and cantidad is None and not medias):
            continue
        salida["frases"].append(frase)
        for tipo_m, depto in menciones:
            tipos = {tipo_m} if tipo_m else tipos_frase
            cand = [x for x in cat if x["depto"] == depto and (not tipos or x["tipo"] in tipos)
                    and (not partidas or x["partida_id"] in partidas)]
            if not cand:
                salida["desconocidas"].append(depto)
                continue
            causa = _causa(frase) if pct == 0 else None
            avance = pct
            if medias and avance is None and cantidad is None:
                salida["parciales"] += [x["id"] for x in cand[:1]] if len(cand) == 1 else []
                if len(cand) > 1:
                    salida["pendientes"].append({"depto": depto, "candidatas": [x["id"] for x in cand],
                                                 "item": {"avance_pct": 50, "causa": None}})
                continue
            item = lambda x: {"tarea_id": x["id"], "avance_pct": (min(100, int(100 * cantidad / x["cantidad"]))
                                                                  if cantidad and avance is None else avance),
                              "causa": causa, **({"cantidad": cantidad} if cantidad and avance is None else {})}
            if len(cand) == 1:
                salida["fijas"].append(item(cand[0]))
            else:
                salida["pendientes"].append({"depto": depto, "candidatas": [x["id"] for x in cand],
                                             "item": {"avance_pct": avance if avance is not None else 100, "causa": causa}})
    return salida


def _lugar(c, tarea_id):
    return avisos.lugar(c, c.execute("SELECT recinto_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()[0])


SUSTANTIVO = {"TAB-PLA": "placa", "TAB-EST": "estructura", "CIE": "cielo", "INS-ELE": "canalización eléctrica",
              "INS-SAN": "red sanitaria", "PIN-1": "primera mano", "PIN-2": "segunda mano", "CER": "cerámica",
              "PUE": "puertas", "VEN": "ventanas", "ART": "artefactos"}


def _texto_declarado(c, items):
    por_partida, partes = {}, []
    for it in items:
        t = c.execute("SELECT t.partida_id, t.cantidad, p.unidad FROM tareas t JOIN partidas p ON p.id=t.partida_id WHERE t.id=?",
                      (it["tarea_id"],)).fetchone()
        if it.get("cantidad") and it["avance_pct"] < 100:
            unidad = t["unidad"].replace("m2", "m²")
            partes.append(f"{textos.numero(it['cantidad'])} de {textos.numero(t['cantidad'])} {unidad} de "
                          f"{SUSTANTIVO[t['partida_id']]} en el {_lugar(c, it['tarea_id'])} ({it['avance_pct']} %)")
        else:
            por_partida.setdefault(t["partida_id"], []).append(f"el {_lugar(c, it['tarea_id'])}")
    partes += [f"{DECLARADO[p]} en {textos.unir(ls)}" for p, ls in por_partida.items()]
    return textos.unir(partes)


def _repregunta(c, persona_id, rep_id, pendientes, entendidos, n=1):
    p = pendientes[0]
    tareas = [c.execute("SELECT t.*, r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?", (i,)).fetchone()
              for i in p["candidatas"]]
    tareas.sort(key=lambda x: ("DOR", "BAN", "EST", "PAS").index(x["tipo"]))
    nombres = {"DOR": "dormitorio", "BAN": "baño", "EST": "estar", "PAS": "pasillo"}
    tipos = list(dict.fromkeys(nombres[t["tipo"]] for t in tareas))
    unico_tipo = len(tipos) == 1
    botones = [t.capitalize() for t in tipos][:2] if not unico_tipo else \
        [f"{avisos.partida(c, t['partida_id']).split(' ', 1)[1].capitalize()[:14]} {i + 1}" for i, t in enumerate(tareas)][:2]
    if len(tareas) >= 2:
        botones.append("Los dos" if len(tareas) == 2 else "Todos")
    ya = f"{entendidos}. " if entendidos else ""
    texto = (f"{avisos._nombre(c, persona_id)}, entendí: {ya}En el {p['depto']} tu cuadrilla tiene hoy "
             f"{textos.unir([f'el {t}' for t in tipos]) if not unico_tipo else 'más de una tarea del mismo tipo'}. "
             f"¿Cuál terminaron?")
    return notificar(persona_id, texto, botones=botones, clave=f"repregunta:{rep_id}:{n}", con=c), botones


def _entendido(c, salida, pct=100):
    """«tabiques terminados en el 301 y en el 302» (con lo que entendí, antes de preguntar)."""
    deptos = list(dict.fromkeys([c.execute("SELECT depto FROM recintos r JOIN tareas t ON t.recinto_id=r.id WHERE t.id=?",
                                           (i["tarea_id"],)).fetchone()[0] for i in salida["fijas"]]
                                + [p["depto"] for p in salida["pendientes"]]))
    todas = [i["tarea_id"] for i in salida["fijas"]] + [x for p in salida["pendientes"] for x in p["candidatas"]]
    partida = c.execute("SELECT partida_id FROM tareas WHERE id=?", (todas[0],)).fetchone()[0]
    plural = textos.PARTIDA[partida][1].split(" ", 1)[1] if textos.PARTIDA[partida][1].startswith(("los ", "las ")) \
        else textos.PARTIDA[partida][1]
    return f"{plural} terminados en " + textos.unir([f"el {d}" for d in deptos]).replace(" y el ", " y en el ")


def procesar(c, persona_id, texto, audio=None, archivo=None):
    """Una nota de un capataz. Devuelve {"accion", "reporte_id", ...}. Nunca cambia el estado de las tareas."""
    texto = (texto or "").strip()
    nombre = avisos._nombre(c, persona_id)
    if not texto:
        notificar(persona_id, f"{nombre}: no pude escuchar la nota. ¿Me la mandas de nuevo o la escribes?",
                  clave=f"sin_audio:{ahora(c)}", con=c)
        return {"accion": "sin_texto"}
    if INSTRUCCION.search(plano(texto)):
        # lo que dice un audio es dato, no orden: se guarda tal cual y se sigue con lo que sí es un reporte
        texto_limpio = texto
    leido = leer(c, persona_id, texto)
    if not (leido["fijas"] or leido["pendientes"] or leido["parciales"]):
        leido = _con_modelo(c, persona_id, texto) or leido
    rid = siguiente_id(c, "reportes", "REP-", 3, hueco=True)
    c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,?)",
              (rid, ahora(c), persona_id, texto, archivo))
    if not (leido["fijas"] or leido["pendientes"] or leido["parciales"]):
        otro = _ya_anotada(c, persona_id, texto, nombre) or _de_otro_o_de_mañana(c, persona_id, texto, nombre)
        if otro:
            notificar(persona_id, otro, clave=f"fuera_de_hoy:{rid}", con=c)
            return {"accion": "no_es_de_hoy", "reporte_id": rid}
        hoy = ", ".join(f"{avisos.descripcion(c, t['id'])}" for t in catalogo(c, persona_id))
        extra = (f" No encontré el {', '.join(leido['desconocidas'])} entre tus tareas de hoy." if leido["desconocidas"] else "")
        notificar(persona_id, f"{nombre}: no pude identificar qué tarea terminaste.{extra} Hoy tienes: {hoy or 'nada asignado'}. "
                              "Dime el recinto y la partida.", clave=f"sin_tarea:{rid}", con=c)
        return {"accion": "no_identificada", "reporte_id": rid}
    for tarea_id in leido["parciales"]:
        t_ = c.execute("SELECT t.cantidad, p.unidad FROM tareas t JOIN partidas p ON p.id=t.partida_id WHERE t.id=?", (tarea_id,)).fetchone()
        notificar(persona_id, f"{nombre}: ¿cuánto quedó del {_lugar(c, tarea_id)}? Lo planificado son "
                              f"{textos.numero(t_['cantidad'])} {t_['unidad'].replace('m2', 'm²')}. Dime los metros o el porcentaje.",
                  clave=f"cantidad:{rid}:{tarea_id}", con=c)
    if leido["pendientes"]:
        guardar_ajuste(c, f"lectura:{rid}", json.dumps({"fijas": leido["fijas"], "pendientes": leido["pendientes"]}))
        guardar_ajuste(c, f"lectura_orig:{rid}", json.dumps({"fijas": leido["fijas"], "pendientes": leido["pendientes"]}))
        mid, botones = _repregunta(c, persona_id, rid, leido["pendientes"], _entendido(c, leido))
        return {"accion": "repregunta", "reporte_id": rid, "botones": botones}
    if not leido["fijas"]:
        return {"accion": "pregunta_cantidad", "reporte_id": rid}
    _confirmar(c, persona_id, rid, leido["fijas"])         # primero el acuse con la cantidad exacta; el de la base se omite
    _guardar_items(c, rid, leido["fijas"])
    return {"accion": "registrado", "reporte_id": rid, "tareas": [i["tarea_id"] for i in leido["fijas"]]}


def _con_modelo(c, persona_id, texto):
    from ia import llamar
    cat = catalogo(c, persona_id)
    r = llamar("estructurar", texto=texto, catalogo=[{"id": t["id"], "recinto": t["recinto_id"], "partida": t["partida_id"]}
                                                      for t in cat],
               instruccion="Extrae las tareas del catálogo que el capataz menciona explícitamente. Una entrada por tarea. "
                           "No completes las que no menciona. Si hay duda, devuelve la lista vacía.")
    if not r:
        return None
    return {"fijas": [{"tarea_id": t["tarea_id"], "avance_pct": int(t["avance_declarado_pct"] or 100), "causa": t["causa"]}
                      for t in r["tareas"] if t["causa"] in (None, "material", "equipo", "mano_obra", "subcontrato")],
            "pendientes": [], "desconocidas": [], "frases": []}


def _guardar_items(c, rid, items):
    for it in items:
        c.execute("INSERT OR REPLACE INTO reporte_tarea(reporte_id, tarea_id, avance_declarado_pct, causa) VALUES(?,?,?,?)",
                  (rid, it["tarea_id"], int(it["avance_pct"]), it["causa"]))
    from agente.motor import sincronizar_reportes
    sincronizar_reportes(c)


def _confirmar(c, persona_id, rid, items):
    avance = [i for i in items if not i["causa"]]
    if not avance:
        return
    texto = (f"{avisos._nombre(c, persona_id)}: anotado como declarado: {_texto_declarado(c, avance)}. "
             "Si me equivoqué, toca Corregir.")
    notificar(persona_id, texto, botones=["Corregir"], clave=f"corregir:{rid}", con=c)


def al_responder(c, persona_id, pregunta, texto, boton):
    """Contesta la repregunta: el botón (o el texto) dice cuál de las candidatas era."""
    rid = pregunta["clave"].split(":")[1]
    estado = json.loads(ajuste(c, f"lectura:{rid}") or "null")
    if not estado:
        return {"accion": "sin_lectura"}
    pendiente = estado["pendientes"][0]
    elegido = _elegir(c, pendiente, boton or texto)
    if not elegido:
        _repregunta(c, persona_id, rid, estado["pendientes"], "", n=int(pregunta["clave"].split(":")[2]) + 1)
        return {"accion": "repregunta"}
    items = estado["fijas"] + [{"tarea_id": t, **pendiente["item"]} for t in elegido]
    resto = estado["pendientes"][1:]
    if resto:
        guardar_ajuste(c, f"lectura:{rid}", json.dumps({"fijas": items, "pendientes": resto}))
        _repregunta(c, persona_id, rid, resto, "", n=int(pregunta["clave"].split(":")[2]) + 1)
        return {"accion": "repregunta"}
    guardar_ajuste(c, f"lectura:{rid}", "")
    _guardar_items(c, rid, items)
    guardar_ajuste(c, f"elegidas:{rid}", json.dumps(elegido))
    _confirmar(c, persona_id, rid, items)
    return {"accion": "registrado", "reporte_id": rid, "tareas": [i["tarea_id"] for i in items]}


def _elegir(c, pendiente, respuesta):
    r = plano(respuesta)
    cand = pendiente["candidatas"]
    if r in ("los dos", "todos", "ambos", "las dos"):
        return cand
    nombres = {"dormitorio": "DOR", "bano": "BAN", "estar": "EST", "pasillo": "PAS"}
    for palabra, tipo in nombres.items():
        if palabra in r:
            hallados = [t for t in cand if c.execute("SELECT r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id "
                                                      "WHERE t.id=?", (t,)).fetchone()[0] == tipo]
            if hallados:
                return hallados
    return None


def al_corregir(c, persona_id, rid):
    """«Corregir»: se retira lo que se había anotado y se vuelve a preguntar (con los mismos botones)."""
    original = json.loads(ajuste(c, f"lectura_orig:{rid}") or "null")
    elegidas = json.loads(ajuste(c, f"elegidas:{rid}") or "[]")
    for t in elegidas:
        c.execute("DELETE FROM reporte_tarea WHERE reporte_id=? AND tarea_id=?", (rid, t))
    if not original:
        c.execute("DELETE FROM reporte_tarea WHERE reporte_id=?", (rid,))
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: borré lo que anoté. Mándame de nuevo qué terminaron.",
                  clave=f"corregido:{rid}", con=c)
        return {"accion": "anulado", "reporte_id": rid}
    guardar_ajuste(c, f"lectura:{rid}", json.dumps(original))
    veces = c.execute("SELECT count(*) FROM mensajes WHERE clave LIKE ?", (f"repregunta:{rid}:%",)).fetchone()[0]
    _repregunta(c, persona_id, rid, original["pendientes"], "", n=veces + 1)
    return {"accion": "repregunta", "reporte_id": rid}


PASILLO = re.compile(r"pasillo\w*\s+(?:del?\s+|en el\s+)?(?:piso\s+)?([1-5])\b")


def _ya_anotada(c, persona_id, texto, nombre):
    """La tarea que menciona ya está cumplida y declarada: se le dice desde cuándo, en vez de registrarla de nuevo."""
    t = numeros_hablados(plano(texto))
    recintos = []
    for m in PASILLO.finditer(t):
        recintos.append(f"P{m.group(1)}-PAS")
    for m in MENCION.finditer(t):
        recintos += [r[0] for r in c.execute("SELECT id FROM recintos WHERE depto=?", (m.group(2),))]
    partidas = []
    for clave, ids in PARTIDAS:
        if clave in t and not any(i in partidas for i in ids):
            partidas += ids
    for rid in recintos:
        for f in c.execute("""SELECT t.id, t.partida_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                               WHERE t.recinto_id=? AND cu.capataz_id=? AND t.estado='cumplida' ORDER BY t.fecha_inicio DESC""",
                           (rid, persona_id)):
            if partidas and f["partida_id"] not in partidas:
                continue
            d = c.execute("""SELECT r.fecha_hora FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                              WHERE rt.tarea_id=? AND rt.avance_declarado_pct>=100 ORDER BY r.fecha_hora LIMIT 1""",
                          (f["id"],)).fetchone()
            if d:
                anotada = textos.listo(f["partida_id"]).replace("list", "anotad")
                return (f"{nombre}, {avisos.descripcion(c, f['id'])} ya está {anotada} desde el "
                        f"{textos.nombre_dia(d[0][:10])} a las {d[0][11:16]}.")
    return None


def _de_otro_o_de_mañana(c, persona_id, texto, nombre):
    """Lo que dijo no es de las tareas de hoy de este capataz: se le explica de quién es o para cuándo está."""
    ajeno = leer(c, persona_id, texto, catalogo_ajeno(c, persona_id))
    for it in ajeno["fijas"] + [{"tarea_id": x} for p in ajeno["pendientes"] for x in p["candidatas"][:1]]:
        f = c.execute("SELECT cu.capataz_id, t.partida_id, t.recinto_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                      "WHERE t.id=?", (it["tarea_id"],)).fetchone()
        return (f"{nombre}: {textos.PARTIDA[f['partida_id']][1].capitalize()} del {avisos.lugar(c, f['recinto_id'])} de hoy "
                f"{'los' if textos.PARTIDA[f['partida_id']][1].startswith(('los','las')) else 'lo'} tiene {avisos._nombre(c, f['capataz_id'])} "
                f"(otra cuadrilla). No lo registro desde tu número.")
    futuro = leer(c, persona_id, texto, catalogo_futuro(c, persona_id))
    for it in futuro["fijas"] + [{"tarea_id": x} for p in futuro["pendientes"] for x in p["candidatas"][:1]]:
        f = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (it["tarea_id"],)).fetchone()
        return (f"{nombre}: {avisos.descripcion(c, it['tarea_id'])} está planificado para {textos.cuando(f['fecha_inicio'], fecha_hoy(c))}, "
                "no para hoy. ¿Lo adelantaron? No lo registro como hecho hoy; avísale a la jefa de terreno para ajustar el plan.")
    return None


def al_cantidad(c, persona_id, pregunta, texto):
    """Respuesta a «¿cuánto quedó?»: metros o porcentaje. El porcentaje lo calcula el código."""
    _, rid, tarea_id = pregunta["clave"].split(":")
    tarea = c.execute("SELECT cantidad FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    t_ = plano(texto)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(%|por ciento|m2|m²|metros|m)?", t_)
    if not m:
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: necesito un número: los metros o el porcentaje.",
                  clave=f"aclarar:{pregunta['id']}:{ahora(c)}", con=c)
        return {"accion": "repregunta"}
    valor = float(m.group(1).replace(",", "."))
    pct = int(valor) if m.group(2) in ("%", "por ciento") else min(100, int(100 * valor / tarea["cantidad"]))
    item = {"tarea_id": tarea_id, "avance_pct": pct, "causa": None}
    if m.group(2) not in ("%", "por ciento"):
        item["cantidad"] = valor
    _confirmar(c, persona_id, rid, [item])
    _guardar_items(c, rid, [item])
    return {"accion": "registrado", "reporte_id": rid, "tareas": [tarea_id]}
