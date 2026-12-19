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

TIPOS = {"dormitorio": "DOR", "dormitorios": "DOR", "dorm": "DOR", "dormi": "DOR", "pieza": "DOR", "piezas": "DOR",
         "bano": "BAN", "banos": "BAN", "estar": "EST", "estares": "EST", "living": "EST", "pasillo": "PAS", "pasillos": "PAS"}
PARTIDAS = [("segunda mano", ["PIN-2"]), ("primera mano", ["PIN-1"]), ("empaste", ["PIN-1"]), ("pintura", ["PIN-1", "PIN-2"]),
            ("tabique", ["TAB-PLA", "TAB-EST"]), ("placa", ["TAB-PLA"]), ("estructura", ["TAB-EST"]), ("cielo", ["CIE"]),
            ("canaliz", ["INS-ELE"]), ("electric", ["INS-ELE"]), ("sanitaria", ["INS-SAN"]), ("ceramica", ["CER"]),
            ("puerta", ["PUE"]), ("ventana", ["VEN"]), ("artefacto", ["ART"]), ("wc", ["ART"]), ("lavamanos", ["ART"])]
CAUSAS = [("mano_obra", ["electricista", "gasfiter", "maestro", "ayudante", "jornal", "gente", "personal", "trabajadores",
                        "cuadrilla incompleta", "faltaron"]),
          ("material", ["yeso", "carton", "plancha", "pasta", "material", "perfil", "pintura", "ceramica", "saco"]),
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
    """«tres cero uno» → 301, «trescientos uno» → 301, «ochenta por ciento» → 80 por ciento, «setenta y cinco» → 75."""
    centenas = {"doscientos": "2", "trescientos": "3", "cuatrocientos": "4", "quinientos": "5"}
    t = re.sub(r"\b(doscientos|trescientos|cuatrocientos|quinientos) (uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve)\b",
               lambda m: centenas[m.group(1)] + "0" + DIGITOS[m.group(2)], t)
    decenas = {"diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
               "ochenta": 80, "noventa": 90}
    t = re.sub(r"\b(treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa) y (uno|dos|tres|cuatro|cinco|seis|siete|"
               r"ocho|nueve)\b", lambda m: str(decenas[m.group(1)] + int(DIGITOS[m.group(2)])), t)
    t = re.sub(r"\b(diez|veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)\b",
               lambda m: str(decenas[m.group(1)]), t)
    t = re.sub(r"\bcien\b(?=\s*(?:%|por ciento))", "100", t)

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


def _causa_amplia(t):
    """La causa con las palabras de extraer y, si no calza, con las del cierre (clima, protocolo, tarea previa, luz)."""
    if re.search(r"\besperando (?:a )?que (?:secara|seque|sequen|secaran|fraguara|fragua|fraguen|terminen|terminaran|"
                 r"termine|terminara)\b|\bsecado\b", t):
        return "tarea_previa"        # «esperando que secara la pasta»: la capa anterior, no falta de material
    causa = _causa(t)
    if causa:
        return causa
    try:
        from agente.cierre import clasificar_causa
        return clasificar_causa(t)
    except Exception:
        return None


HECHO = r"\b(termin|list[oa]s?|quedo|queda|instal|dejamos|cerramos|cerraron|pintamos|colocamos|ya esta|hecho|hecha|completo|completa)"
NO_HECHO = (r"\bno (parti|pudimos|alcanz|termin|pude|se pudo|hicimos|llego|llegaron|quedo|quedaron|avanz|empez|vino|vinieron)|"
            r"\bno (lo|la|los|las) (termin|hicimos|alcanz|hice|cerramos|dejamos)|\bno se (termin|hizo|alcanz|avanzo)|\bfalto|"
            r"\bfaltaron|\bfalta\b(?!\s+(?:poco|poquito|un poco|el remate|detalle))|"
            r"\bsin (terminar|material|gente|maestros?|personal|andamio|luz|agua|placa|yeso|pasta|perfiles|equipo)\b|"
            r"\bpendiente|\btodavia no\b|\baun no\b|"
            # LECTURA R9 (VERIFICACION_R8 escenario_vivo #3, en_vivo_adversarial #3): «quedó sin hacer», «no se tocó»,
            # «dormitorio 302 nada / cero» son «no se hizo» y le ganan a «quedó» o «terminamos» de la misma frase
            r"\bsin (hacer\w*|tocar\w*|avanzar|avance|empezar|partir)\b|\b(?:no|ni) (?:se |lo |la |los |las )?toc\w*|"
            r"\bnada\b(?!\s+mas\b)|\bcero\b|\ben 0\b")
MEDIAS = r"a medias|a la mitad|\ba medio\b|parcial|avanzamos|falta poco|falta un poco|falta poquito|\bcasi\b|en estructura"
PCT = re.compile(r"\b(\d{1,3})\s*(?:%|por ciento)|\b(?:al|va en el|vamos en el|va en|vamos en|quedo en el|quedo en un|"
                 r"quedo en|quedaron en|en un)\s+(\d{1,2}|100)\b"
                 r"(?!\s*(?:m2|m²|metros|m\b|ml\b))")
# «el 301 sí», «el 302 no»: un sí o un no suelto junto al recinto también es un estado (jefe_terreno R7 #2b)
SI_SUELTO = re.compile(r"\b(si|sip|sipo|ok)\b(?!\s+(?:llega|llegan|viene|vienen|hay|alcanza|alcanzamos|nos|me|te|se|es|"
                       r"esta|estan|termina|terminamos|podemos|puedo|el|la|los|las)\b)")
NO_SUELTO = re.compile(r"\bno\b(?!\s+(?:hubo|hay|habia|tuvimos|sabemos|se\b|lo se|creo|me|te|nos|es\b|era\b|fue\b))")
DUDA = re.compile(r"\bno (lo )?se\b(?!\s+(?:hizo|hicieron|pudo|pudieron|alcanzo|alcanzaron|termino|terminaron|avanzo|empezo|"
                  r"toc\w*|inicio|partio|instalo|cerro|pinto|coloco|trabajo|hace|puede|avanz\w*|empez\w*))"
                  r"|\bni idea\b|\bno (estoy|toy) segur|\bcreo que\b|\ba lo mejor\b|\btal vez\b|\bquizas?\b")
FUTURO = re.compile(r"\bmanana\b|\bvamos a\b|\bva a\b|\bvan a\b|\b(lo|la|los|las) (terminamos|cerramos|hacemos) "
                    r"(el lunes|el martes|el miercoles|el jueves|el viernes|el sabado|despues|luego)\b")
SOLO = r"\bsolo (?:el|la|los|las|en el)\b"          # «solo el 301, el 302 no»: lo nombrado con «solo» quedó hecho
ESTADO = re.compile("|".join((HECHO, NO_HECHO, MEDIAS, SOLO)) + r"|%|por ciento|\bal \d|\bmitad\b|" + SI_SUELTO.pattern +
                    "|" + NO_SUELTO.pattern)


def _pct(frase):
    """«quedó al 70%», «60 por ciento», «va en el 40»: el avance declarado (arquitectura R5 #1, D3). None si no hay."""
    m = PCT.search(frase)
    if not m:
        return None
    v = int(m.group(1) or m.group(2))
    return v if 0 <= v <= 100 else None


# «terminamos el 302 menos el baño», «todo listo excepto el baño»: lo que sigue va negado si no trae estado propio
_EXCEPTO = r"\b(?:menos|excepto|salvo)\b(?=\s+(?:el|la|los|las|en|lo del?)\b)"


def _clausulas(t):
    """Separa la nota en frases, cada una con su estado. Devuelve [(frase, negada_por_defecto)].

    Corta en el punto, «pero», «además», «menos / excepto / salvo el…», la coma y la «y». Un trozo sin estado se junta
    con el siguiente que lo completa («los tabiques del 301 y del 302 terminados»); si no hay siguiente, con el
    anterior («terminamos los tabiques del 301 y del 302»). Así «el 301 terminado y el 302 al 50%» queda en dos
    frases y cada recinto lleva su propio estado (jefe_terreno R7 #3)."""
    salida = []
    piezas = re.split(rf"[.;!?]|\bpero\b|\bademas\b|\bluego\b|\by\s+(?=tambien\b)|({_EXCEPTO})", t)
    negada = False
    for pieza in piezas:
        if pieza is None:
            continue
        if pieza.strip() in ("menos", "excepto", "salvo"):
            negada = True
            continue
        pieza = pieza.strip(" ,")
        if not pieza:
            continue
        propias, actual = [], ""
        for parte, sep in _partes(pieza):
            if not actual and propias and not _CIERRA.search(parte) and _abierta(propias[-1]):
                propias[-1] = f"{propias[-1]}, {parte}"      # «terminamos el 301 y el 302, …»: el verbo va con los dos
                continue
            if actual and sep != "y" and propias and _CIERRA.search(parte) and _positiva(propias[-1]) \
                    and _negativa(parte):
                # «el 301 quedó listo el baño del 302 la pieza del 302 no»: el «no» es solo del recinto que va justo
                # antes; lo nombrado entre medio sigue la enumeración de lo terminado (IA-VIVO R8 P1, texto sin comas)
                propias[-1] = f"{propias[-1]}, {actual}"
                actual = ""
            actual = f"{actual}, {parte}" if actual else parte
            if _CIERRA.search(parte) and not re.fullmatch(r"(el|la|los|las)?\s*\d{3}\s*", parte):
                propias.append(actual)
                actual = ""
        if actual:
            if propias and not _CIERRA.search(actual):
                propias[-1] = f"{propias[-1]}, {actual}"
            else:
                propias.append(actual)
        salida += [(p, negada) for p in propias]
        negada = False
    return salida


_TIPO_CORTE = r"dormitorios?|dormi|dorm|piezas?|banos?|estar(?:es)?|living|pasillos?"
# donde empieza otro recinto en un texto sin comas: «… el baño del 302 la pieza del 302 no …»
_INICIO = re.compile(rf"\b(?:el|la|los|las)\s+(?:del?\s+)?(?:(?:tabiques?|placas?|cielos?|red|canalizacion)\s+(?:del?\s+)?)?"
                     rf"(?:(?:{_TIPO_CORTE})\b|[1-9]\d{{2}}\b(?!\s*(?:%|por ciento)))")
_LUGAR = re.compile(rf"\b(?:{_TIPO_CORTE})\b|\b[1-9]\d{{2}}\b(?!\s*(?:%|por ciento))")


def _partes(pieza):
    """Los trozos de una frase con el separador que los une a lo anterior: «,», «y» o «» (pegados, sin comas: un
    recinto nuevo empieza después de otro ya nombrado)."""
    salida, sep = [], ""
    for i, trozo in enumerate(re.split(r"(,|\by\b|\be\b(?=\s+(?:el|la|los|las)\b))", pieza)):
        if i % 2 == 1:
            sep = "y" if trozo in ("y", "e") else ","
            continue
        trozo = trozo.strip()
        if not trozo:
            continue
        cortes = sorted({(m.start(), False) for m in _INICIO.finditer(trozo) if m.start() > 0}
                        | {(m.start(), True) for m in _LUGAR.finditer(trozo) if m.start() > 0 and not
                           re.search(rf"\b(?:el|la|los|las|del?|en el|al|{_TIPO_CORTE})\s+(?:del?\s+|en el\s+)?$",
                                     trozo[:m.start()])})
        inicio = 0
        for corte, suelto in cortes:
            previo = trozo[inicio:corte]
            # «301 ok baño ok dormitorio 302 no»: un recinto sin artículo abre frase nueva solo si la anterior ya dijo
            # su recinto y su estado
            if _LUGAR.search(previo) and (not suelto or _CIERRA.search(previo)):
                salida.append((previo.strip(), sep))
                sep, inicio = "", corte
        salida.append((trozo[inicio:].strip(), sep))
        sep = ""
    return [(p, s_) for p, s_ in salida if p]


def _positiva(frase):
    e = _estado(frase)
    return bool(e and e["pct"] == 100)


def _negativa(frase):
    e = _estado(frase)
    return bool(e and e["pct"] == 0)


# «el baño del 302 también», «el 303 tampoco»: la frase lleva el estado de la anterior (IA-VIVO R8 #1)
IGUAL = re.compile(r"\b(tambien|tampoco|igual|lo mismo)\b")
_CIERRA = re.compile(ESTADO.pattern + r"|\btambien\b|\btampoco\b")


def _abierta(frase):
    """La frase dice su estado antes del recinto («terminamos el dormitorio 301»): lo que sigue con «y» o coma sin estado
    propio («y el 302») comparte ese estado. Si el estado va después («el 301 listo»), la frase queda cerrada."""
    m_estado = ESTADO.search(frase)
    m_lugar = re.search(rf"\b(?:{_TIPO})\b|\b[1-9]\d{{2}}\b", frase)
    return bool(m_estado and m_lugar and m_estado.start() < m_lugar.start())


MARCA_CAUSA = re.compile(r"\bfalt\w*|\bporque\b|\bpor falta\b|\bno lleg\w*|\bsin (?:material|gente|maestros?|personal|"
                         r"andamio|luz|agua|placa|yeso|pasta|perfiles|equipo)\b|\besperando\b|\bllovi\w*|\blluvia\b")


def _estado(frase, negada=False):
    """El estado que dice una frase: {"pct", "medias", "cantidad", "causa", "debil"} o None si no dice nada claro.

    Orden: porcentaje dicho > mitad > metros > a medias > no se hizo > terminado. Una duda («no sé», «creo que») no es
    un estado (ESPEC §15.5). «debil» marca un no sin verbo («el baño no», «menos el baño», un futuro): en un reporte
    de mediodía no se registra como avance 0, solo se dice de vuelta."""
    if DUDA.search(frase):
        return None
    pct = _pct(frase)
    m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(m2|m²|metros|mts|m|ml)\b", frase)
    cantidad = float(m.group(1).replace(",", ".")) if m else None
    no_hecho = bool(re.search(NO_HECHO, frase))
    # «no avanzamos» no es «avanzamos»: lo negado no cuenta como a medias (escenario_vivo R8 #3)
    medias = bool(re.search(MEDIAS, re.sub(NO_HECHO, " ", frase)))
    futuro = bool(FUTURO.search(frase))
    no_suelto = bool(NO_SUELTO.search(frase))
    hecho = bool(re.search(HECHO, frase)) or bool(SI_SUELTO.search(frase)) or bool(re.search(SOLO, frase))
    causa = None
    if pct is None and re.search(r"\bmitad\b", frase):
        pct = 50
    if pct is not None:
        if pct == 0 or (pct < 100 and MARCA_CAUSA.search(frase)):
            causa = _causa_amplia(frase)     # R9: «quedó al 60 %, faltó yeso»: la causa del parcial (cierre, §21.1)
        return {"pct": pct, "medias": False, "cantidad": None, "causa": causa, "debil": False}
    if cantidad is not None:
        return {"pct": None, "medias": False, "cantidad": cantidad, "causa": None, "debil": False}
    if medias:
        return {"pct": None, "medias": True, "cantidad": None,
                "causa": _causa_amplia(frase) if MARCA_CAUSA.search(frase) else None, "debil": False}
    if no_hecho or futuro or no_suelto or (negada and not hecho):
        causa = None if futuro and not no_hecho else _causa_amplia(frase)
        # «no» después del recinto, «quedó pendiente», «sin hacer», «nada»: no se hizo (se pregunta la causa si no la
        # dijo). Débil (¿a medias o no se hizo?) solo «todavía no», «aún no», un futuro o «menos el …» sin verbo
        resto = re.sub(r"\btodavia no\b|\baun no\b", " ", frase)
        fuerte = bool(re.search(NO_HECHO, resto)) or (bool(NO_SUELTO.search(resto)) and not futuro)
        return {"pct": 0, "medias": False, "cantidad": None, "causa": causa, "debil": not fuerte and not causa}
    if hecho:
        return {"pct": 100, "medias": False, "cantidad": None, "causa": None, "debil": False}
    if negada:
        return {"pct": 0, "medias": False, "cantidad": None, "causa": None, "debil": True}
    return None


MENCION = re.compile(r"(?:\b(dormitorios?|dormi|dorm|pieza|banos?|estar(?:es)?|living|pasillos?)\s+(?:del?\s+|en el\s+)?)?\b([1-9]\d{2})\b")
_TIPO = r"dormitorios?|dormi|dorm|piezas?|banos?|(?:(?<=el )|(?<=del )|(?<=al )|(?<=los ))estar(?:es)?|living|pasillos?"
_TOKEN = re.compile(rf"\b(?P<tipo>{_TIPO})\b|\bpiso\s+(?P<piso>[1-9])\b|\b(?P<num>[1-9]\d{{2}})\b|(?P<w>[a-z]+)")
_RELLENO = {"el", "la", "los", "las", "y", "e", "del", "de", "en", "tambien"}
_TODO = re.compile(r"\b(todo|todas|todos)\b")


def _menciones(frase):
    """Los recintos que nombra una frase: [{"tipo", "depto", "piso"}]. «el dormitorio y el baño del 302» nombra los dos
    del 302; «el baño» sin número queda con depto None (se resuelve con el resto de la nota o con las tareas de hoy)."""
    salida, pendientes_tipo, ultimo = [], [], None
    for m in _TOKEN.finditer(frase):
        if m.group("tipo"):
            tipo = TIPOS[m.group("tipo")]
            sig = frase[m.end():]
            num = re.match(r"\s+(?:del?\s+|en el\s+)?([1-9]\d{2})\b", sig)
            piso = re.match(r"\s+(?:del?\s+|en el\s+)?(?:piso\s+)?([1-9])\b(?!\d)", sig) if tipo == "PAS" else None
            if num:
                for t_ in pendientes_tipo:
                    salida.append({"tipo": t_, "depto": num.group(1), "piso": None})
                pendientes_tipo = []
                salida.append({"tipo": tipo, "depto": num.group(1), "piso": None, "_fin": m.end() + num.end()})
                ultimo = m.end() + num.end()
            elif piso:
                salida.append({"tipo": "PAS", "depto": None, "piso": int(piso.group(1)), "_fin": m.end() + piso.end()})
                ultimo = m.end() + piso.end()
            else:
                pendientes_tipo.append(tipo + ("*" if m.group("tipo").endswith("s") and m.group("tipo") != "dormis" else ""))
            continue
        if ultimo is not None and m.start() < ultimo:
            continue                                   # el número ya quedó con su recinto
        if m.group("num"):
            for t_ in pendientes_tipo:
                salida.append({"tipo": t_, "depto": m.group("num"), "piso": None})
            pendientes_tipo = []
            salida.append({"tipo": None, "depto": m.group("num"), "piso": None})
            continue
        if m.group("w") and m.group("w") not in _RELLENO and pendientes_tipo:
            salida += [{"tipo": t_, "depto": None, "piso": None} for t_ in pendientes_tipo]
            pendientes_tipo = []
    salida += [{"tipo": t_, "depto": None, "piso": None} for t_ in pendientes_tipo]
    for x in salida:                                   # «los baños», «los dormitorios»: todos los de ese tipo
        if x["tipo"] and x["tipo"].endswith("*"):
            x["tipo"], x["todos"] = x["tipo"][:-1], x["depto"] is None
    vistos, unicas = set(), []
    for x in salida:
        clave = (x["tipo"], x["depto"], x["piso"])
        if clave not in vistos:
            vistos.add(clave)
            unicas.append({k: v for k, v in x.items() if not k.startswith("_")})
    return unicas


def _partidas(frase):
    partidas = []
    sin_estructura = re.sub(r"\ben estructura\b", " ", frase)          # «lo dejamos en estructura» es un estado
    for clave, ids in PARTIDAS:
        if clave in sin_estructura and not any(i in partidas for i in ids):
            partidas += ids
    return partidas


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


def _item(x, estado):
    cantidad = estado.get("cantidad")
    if cantidad and estado.get("pct") is None:
        return {"tarea_id": x["id"], "avance_pct": min(100, int(100 * cantidad / x["cantidad"])), "causa": None,
                "cantidad": cantidad}
    it = {"tarea_id": x["id"], "avance_pct": estado["pct"], "causa": estado.get("causa") if estado["pct"] == 0 else None}
    if estado.get("causa") and estado["pct"] and estado["pct"] < 100:
        it["causa_parcial"] = estado["causa"]          # solo para el cierre (§21.1): a mediodía un parcial no lleva causa
    if estado.get("debil") and estado["pct"] == 0:
        it["debil"] = True
    return it


def leer(c, persona_id, texto, cat=None, estricto=False):
    """Devuelve {"fijas", "pendientes", "parciales", "desconocidas", "frases", "nombro"}.

    fijas: tareas identificadas sin duda, cada una con SU estado (terminada 100, parcial con %, no se hizo 0).
    pendientes: un recinto que calza con más de una tarea (se repregunta con botones, nunca se elige).
    parciales: «quedó a medias» sin cantidad, en una sola tarea (se pregunta cuánto).
    Reglas (LECTURA R8): cada recinto nombrado lleva el estado que tiene al lado («el 301 listo, el 302 a medias»);
    «el baño» sin número se resuelve con el departamento nombrado o con la única tarea de ese tipo de hoy; «listo el
    302 pero el baño no» deja el baño fuera del 302. estricto=True (catálogos ajenos o futuros) solo lee recintos con
    número."""
    cat = catalogo(c, persona_id) if cat is None else cat
    t = numeros_hablados(plano(texto))
    salida = {"fijas": [], "pendientes": [], "parciales": [], "desconocidas": [], "frases": [], "nombro": False,
              "causas_medias": {}}
    frases = []
    partidas_nota = _partidas(t) if estricto else []
    for frase, negada in _clausulas(t):
        estado = _estado(frase, negada)
        menciones = _menciones(frase)
        # con catálogos ajenos o futuros, la partida dicha en otra frase de la nota también filtra («los cielos del 301,
        # el del 302 no»: el del 302 es un cielo, no los tabiques de otra cuadrilla)
        frases.append({"frase": frase, "estado": estado, "menciones": menciones,
                       "partidas": _partidas(frase) or partidas_nota,
                       "tipos": {m["tipo"] for m in menciones if m["tipo"]}})
    for i, f in enumerate(frases):
        previa = frases[i - 1]["estado"] if i else None
        if f["estado"] is None and f["menciones"] and IGUAL.search(f["frase"]):
            # «el 301 quedó listo, el baño del 302 también»: el mismo estado de la frase anterior
            if previa:
                f["estado"] = dict(previa)
            elif re.search(r"\btampoco\b", f["frase"]):
                f["estado"] = {"pct": 0, "medias": False, "cantidad": None, "causa": None, "debil": True}
        elif not f["menciones"] and previa and previa["medias"] and f["estado"] and f["estado"]["pct"] and \
                f["estado"]["pct"] < 100 and frases[i - 1]["menciones"]:
            previa.update({"pct": f["estado"]["pct"], "medias": False})   # «quedó a medias, vamos en el 60 por ciento»
        elif not f["menciones"] and previa and (previa["medias"] or 0 < (previa["pct"] or 0) < 100) \
                and not previa["causa"] and frases[i - 1]["menciones"] and MARCA_CAUSA.search(f["frase"]):
            previa["causa"] = _causa_amplia(f["frase"])   # R9: «el baño quedó al 60 %, faltó yeso cartón»
        elif not f["menciones"] and previa and previa["pct"] == 0 and not previa["causa"] and frases[i - 1]["menciones"] \
                and FUTURO.search(f["frase"]) and not re.search(NO_HECHO, frases[i - 1]["frase"]):
            previa["debil"] = True     # «el baño no, mañana lo terminamos»: no terminado, ¿a medias o no se hizo?
        elif not f["menciones"] and previa and previa["pct"] == 0 and not previa["causa"] and frases[i - 1]["menciones"]:
            # «el dormitorio 302 no, faltó yeso cartón» / «…no se hizo, porque no llegó el material»: la causa que viene
            # en la frase siguiente es de ese «no» (MOTOR-A R8, la nota de voz de la demo)
            causa = _causa_amplia(f["frase"])
            if causa:
                previa.update({"causa": causa, "debil": False})
    deptos_nota = [m["depto"] for f in frases for m in f["menciones"] if m["depto"]]
    salida["nombro"] = any(f["menciones"] for f in frases)

    def filtra(cands, f):
        return [x for x in cands if not f["partidas"] or x["partida_id"] in f["partidas"]]

    # 1. cada mención con su lista de tareas posibles
    for i, f in enumerate(frases):
        f["grupos"] = []
        for m in f["menciones"]:
            if m["piso"]:
                cands = [x for x in cat if x["tipo"] == "PAS" and str(x["piso"]) == str(m["piso"])]
            elif m["depto"]:
                tipos = {m["tipo"]} if m["tipo"] else f["tipos"]
                cands = [x for x in cat if x["depto"] == m["depto"] and (not tipos or x["tipo"] in tipos)]
                if not cands and not m["tipo"]:
                    # «listo el 301 y el baño del 302»: el baño es del 302, no del 301
                    cands = [x for x in cat if x["depto"] == m["depto"]]
            elif estricto:
                continue
            else:
                del_tipo = [x for x in cat if x["tipo"] == m["tipo"]]
                cerca = [d for d in [mm["depto"] for mm in f["menciones"] if mm["depto"]]
                         + [mm["depto"] for ff in reversed(frases[:i]) for mm in reversed(ff["menciones"]) if mm["depto"]]
                         + deptos_nota if d]
                cands = []
                for d in dict.fromkeys(cerca):
                    cands = [x for x in del_tipo if x["depto"] == d]
                    if cands:
                        break
                cands = cands or del_tipo
            f["grupos"].append({"mencion": m, "cands": filtra(cands, f)})
        if not f["menciones"] and _TODO.search(f["frase"]) and f["estado"] and f["estado"]["pct"] == 100 and not estricto:
            f["grupos"].append({"mencion": {"tipo": None, "depto": None, "piso": None, "todo": True}, "cands": filtra(cat, f)})
    # 2. lo que una frase dice de un recinto preciso manda sobre lo que otra dice del departamento entero
    #    («listo el 302 pero el baño no»: el 302 sin el baño)
    precisas = {}
    for i, f in enumerate(frases):
        for g in f["grupos"]:
            if f["estado"] and len(g["cands"]) == 1 and (g["mencion"]["tipo"] or g["mencion"].get("piso")):
                precisas.setdefault(g["cands"][0]["id"], i)
    for i, f in enumerate(frases):
        for g in f["grupos"]:
            m = g["mencion"]
            if len(g["cands"]) > 1 and (not m["tipo"] or m.get("todo")):
                quedan = [x for x in g["cands"] if precisas.get(x["id"], i) == i]
                g["cands"] = quedan
            if m.get("todo"):
                # «todo listo, menos lo del dormitorio»: «todo» no incluye nada de lo que otra frase nombra, aunque no
                # se sepa cuál de los dormitorios es (se pregunta)
                otras = {x["id"] for j, ff in enumerate(frases) if j != i for g2 in ff["grupos"] for x in g2["cands"]}
                g["cands"] = [x for x in g["cands"] if x["id"] not in otras]
    # 3. sin ningún recinto: con una sola tarea hoy, un avance o un parcial va a esa tarea (arquitectura R7 #1.2)
    if not salida["nombro"] and not estricto and len(cat) == 1:
        con_estado = [f for f in frases if f["estado"] and (f["estado"]["pct"] or f["estado"]["medias"]
                                                            or f["estado"]["cantidad"])]
        if len(con_estado) == 1 and not FUTURO.search(t) and (REPORTE_SIN_RECINTO.search(t) or _pct(t) is not None):
            con_estado[0]["grupos"] = [{"mencion": {"tipo": None, "depto": None, "piso": None}, "cands": filtra(cat, con_estado[0])}]
    # 3b. «ninguno», «no hicimos nada», sin recinto: nada de hoy avanzó (IA-VIVO R8 #4); con la causa si la dijo
    if not salida["nombro"] and not estricto and NADA.search(t) and not any(f["grupos"] for f in frases):
        causa = _causa_amplia(t)
        nada = {"pct": 0, "medias": False, "cantidad": None, "causa": causa, "debil": not causa}
        frases.append({"frase": t, "estado": nada, "menciones": [], "partidas": [], "tipos": set(),
                       "grupos": [{"mencion": {"tipo": None, "depto": None, "piso": None, "todo": True}, "cands": list(cat)}]})
    # 4. armar la salida
    ya = set()
    for f in frases:
        estado = f["estado"]
        if not f["grupos"] or estado is None:
            continue
        salida["frases"].append(f["frase"])
        for g in f["grupos"]:
            m, cands = g["mencion"], [x for x in g["cands"] if x["id"] not in ya]
            if not cands:
                if m["depto"] and not g["cands"]:
                    salida["desconocidas"].append(m["depto"])
                continue
            if estado["medias"]:
                if len(cands) == 1:
                    salida["parciales"].append(cands[0]["id"])
                    ya.add(cands[0]["id"])
                    if estado.get("causa"):  # R9: «quedó a medias, faltó yeso cartón» (el cierre no la vuelve a preguntar)
                        salida["causas_medias"][cands[0]["id"]] = estado["causa"]
                else:
                    salida["pendientes"].append(_pendiente(m, cands, {"avance_pct": None, "causa": None, "medias": True}))
                continue
            negativo = estado["pct"] == 0
            if len(cands) == 1 or (negativo and not m["tipo"] and not m.get("todo")) or m.get("todo") or m.get("todos"):
                # «el 302 no»: nada del 302 quedó terminado (§15.5: la negación va a la opción negativa)
                for x in cands:
                    salida["fijas"].append(_item(x, estado))
                    ya.add(x["id"])
            else:
                it = _item(cands[0], estado)
                it.pop("tarea_id")
                salida["pendientes"].append(_pendiente(m, cands, it))
    return salida


NADA = re.compile(r"^(?:no,? )?(?:ninguno|ninguna|nada)\b|\bno (?:hicimos|avanzamos|alcanzamos a hacer|pudimos hacer|se hizo) "
                  r"nada\b|\bnada de nada\b")
# sin recinto, solo un verbo de avance cuenta («terminamos», «quedó al 60»); «listo» u «ok» solos son un acuse
REPORTE_SIN_RECINTO = re.compile(r"\b(termin\w*|quedo|quedaron|avanzamos|vamos en|va en|cerramos|instalamos|hicimos|"
                                 r"esta list[oa]|estan list[oa]s)\b")


def _pendiente(mencion, cands, item):
    """Un recinto que calza con varias tareas. «depto» (en el 302: dormitorio y baño) o «tipo» (¿cuál baño?)."""
    tipos = {x["tipo"] for x in cands}
    deptos = {x["depto"] for x in cands}
    tipo_p = "tipo" if len(tipos) == 1 and len(deptos) > 1 else "depto"
    return {"depto": mencion["depto"] if tipo_p == "depto" else None, "tipo": next(iter(tipos)) if tipo_p == "tipo" else None,
            "clase": tipo_p, "candidatas": [x["id"] for x in cands], "item": item}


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
        elif int(it["avance_pct"]) < 100:          # arquitectura R5 #1: un avance parcial nunca se imprime «terminada»
            partes.append(f"{SUSTANTIVO[t['partida_id']]} al {int(it['avance_pct'])} % en el {_lugar(c, it['tarea_id'])}")
        else:
            por_partida.setdefault(t["partida_id"], []).append(f"el {_lugar(c, it['tarea_id'])}")
    partes += [f"{DECLARADO[p]} en {textos.unir(ls)}" for p, ls in por_partida.items()]
    return textos.unir(partes)


NOMBRE_TIPO = {"DOR": "dormitorio", "BAN": "baño", "EST": "estar", "PAS": "pasillo"}


def _que_quedo(item):
    """El verbo de la repregunta según lo que dijo (LECTURA R8): «¿Cuál terminaron?», «¿Cuál quedó a medias?»,
    «¿Cuál quedó al 50 %?», «¿Cuál no se hizo?». Nunca «¿Cuál terminaron?» ante un parcial (§21.3)."""
    pct = item.get("avance_pct")
    if item.get("medias"):
        return "quedó a medias"
    if pct is None or int(pct) >= 100:
        return "terminaron"
    if int(pct) == 0:
        return "no se hizo"
    return f"quedó al {int(pct)} %"


def _repregunta(c, persona_id, rep_id, pendientes, entendidos, n=1):
    p = pendientes[0]
    tareas = [c.execute("SELECT t.*, r.tipo, r.depto FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?",
                        (i,)).fetchone() for i in p["candidatas"]]
    verbo = _que_quedo(p.get("item") or {})
    nombre = avisos._nombre(c, persona_id)
    todos = "Los dos" if len(tareas) == 2 else "Todos"
    # jefe_terreno R5 #3: al volver a preguntar (después de «Corregir» o de una respuesta que no calza) hay salida
    # «Ninguno»; WhatsApp admite 3 botones, así que «los dos» queda escrito en el texto.
    ninguno = n > 1 and len(tareas) >= 2
    extra = f" Si fueron {todos.lower()}, escríbeme «{todos.lower()}»." if ninguno else ""
    if p.get("clase") == "tipo":
        # en_vivo R7 #4: «el baño» sin número y hoy hay más de uno: «¿Cuál baño: el del 301 o el del 302?»
        tareas.sort(key=lambda x: (str(x["depto"]), x["id"]))
        tipo = NOMBRE_TIPO.get(tareas[0]["tipo"], "recinto")
        deptos = list(dict.fromkeys(str(t["depto"]) for t in tareas))
        opciones = [f"el del {d}" for d in deptos]
        lista = opciones[0] if len(opciones) == 1 else ", ".join(opciones[:-1]) + " o " + opciones[-1]
        cual = f"¿Cuál {tipo}{'' if verbo == 'terminaron' else ' ' + verbo}: {lista}?"
        texto = (f"{nombre}, entendí: {entendidos}. {cual}" if entendidos else f"{nombre}: {cual}") + extra
        botones = [f"{tipo.capitalize()} {d}" for d in deptos][:2]
    else:
        tareas.sort(key=lambda x: ("DOR", "BAN", "EST", "PAS").index(x["tipo"]))
        tipos = list(dict.fromkeys(NOMBRE_TIPO[t["tipo"]] for t in tareas))
        unico_tipo = len(tipos) == 1
        botones = [t.capitalize() for t in tipos][:2] if not unico_tipo else \
            [f"{avisos.partida(c, t['partida_id']).split(' ', 1)[1].capitalize()[:14]} {i + 1}" for i, t in enumerate(tareas)][:2]
        # sin nada entendido todavía no se dice «entendí:» (quedaba «Entendí: En el 302…», en vivo M13)
        inicio = f"{nombre}, entendí: {entendidos}. En" if entendidos else f"{nombre}: en"
        texto = (f"{inicio} el {p['depto']} tu cuadrilla tiene hoy "
                 f"{textos.unir([f'el {t}' for t in tipos]) if not unico_tipo else 'más de una tarea del mismo tipo'}. "
                 f"¿Cuál {verbo}?" + extra)
    if len(tareas) >= 2:
        botones.append("Ninguno" if ninguno else todos)
    return notificar(persona_id, texto, botones=botones, clave=f"repregunta:{rep_id}:{n}", con=c), botones


def _entendido(c, salida, pct=100):
    """Lo que ya entendí, antes de preguntar. Si todo lo dicho es «terminado»: «tabiques terminados en el 301 y en el
    302». Si hay un parcial o un no, se dice tarea por tarea, con su estado (jefe_terreno R7 #3: nunca «terminados»
    cuando dijo «a medias»)."""
    fijas = [i for i in salida["fijas"] if i.get("avance_pct") is None or not (int(i["avance_pct"]) == 0 and not i.get("causa"))]
    todo_100 = all(i.get("avance_pct") is not None and int(i["avance_pct"]) >= 100 and not i.get("cantidad")
                   for i in fijas) and all(
        (p.get("item") or {}).get("avance_pct") in (None, 100) and not (p.get("item") or {}).get("medias")
        and p.get("clase", "depto") == "depto" for p in salida["pendientes"])
    if not todo_100:
        return _texto_leido(c, fijas) if fijas else ""
    deptos = list(dict.fromkeys([c.execute("SELECT depto FROM recintos r JOIN tareas t ON t.recinto_id=r.id WHERE t.id=?",
                                           (i["tarea_id"],)).fetchone()[0] for i in fijas]
                                + [p["depto"] for p in salida["pendientes"]]))
    todas = [i["tarea_id"] for i in fijas] + [x for p in salida["pendientes"] for x in p["candidatas"]]
    if not todas or None in deptos:
        return _texto_leido(c, fijas) if fijas else ""
    partida = c.execute("SELECT partida_id FROM tareas WHERE id=?", (todas[0],)).fetchone()[0]
    plural = textos.PARTIDA[partida][1].split(" ", 1)[1] if textos.PARTIDA[partida][1].startswith(("los ", "las ")) \
        else textos.PARTIDA[partida][1]
    return f"{plural} terminados en " + textos.unir([f"el {d}" for d in deptos]).replace(" y el ", " y en el ")


def _vacia():
    return {"fijas": [], "pendientes": [], "parciales": [], "desconocidas": [], "frases": [], "nombro": False,
            "causas_medias": {}}


def _completa(leido):
    """Toda lectura sale con todas sus claves: una clave que falte nunca rompe procesar (en_vivo R7 #1)."""
    salida = _vacia()
    if isinstance(leido, dict):
        for k in salida:
            v = leido.get(k)
            if v is not None and isinstance(v, type(salida[k])):
                salida[k] = v
    return salida


def procesar(c, persona_id, texto, audio=None, archivo=None):
    """Una nota de un capataz. Devuelve {"accion", "reporte_id", ...}. Nunca cambia el estado de las tareas."""
    texto = (texto or "").strip()
    nombre = avisos._nombre(c, persona_id)
    if not texto:
        notificar(persona_id, f"{nombre}: no pude escuchar la nota. ¿Me la mandas de nuevo o la escribes?",
                  clave=f"sin_audio:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return {"accion": "sin_texto"}
    # lo que dice un audio es dato, no orden (INSTRUCCION): se guarda tal cual y se sigue con lo que sí es un reporte
    try:
        leido = _completa(leer(c, persona_id, texto))
    except Exception:            # la lectura nunca deja a la persona sin respuesta: sigue el modelo o la repregunta
        import traceback
        traceback.print_exc()
        leido = _vacia()
    otro = None
    if not (leido["fijas"] or leido["pendientes"] or leido["parciales"]):
        # lo que es de otro capataz o de mañana se contesta sin esperar al modelo (IA-VIVO R8 #6: 2,7 s → 0,05 s)
        otro = _ya_anotada(c, persona_id, texto, nombre) or _de_otro_o_de_mañana(c, persona_id, texto, nombre)
        if not otro:
            leido = _completa(_con_modelo(c, persona_id, texto) or leido)
    # a mediodía, «el baño no» o «el 302 todavía no» sin causa no es un avance 0: no se registra (el cierre de las
    # 17:00 lo pregunta), pero se dice de vuelta para que se vea que se entendió
    sin_avance = [i for i in leido["fijas"] if int(i["avance_pct"]) == 0 and not i.get("causa")]
    leido["fijas"] = [i for i in leido["fijas"] if i not in sin_avance]
    # «a medias» sin cuánto: va con lo demás, con avance None, y se pregunta cuánto antes de leer de vuelta (una
    # pregunta abierta a la vez; batería B03: el porcentaje lo da el capataz o sale de los m², nunca un 50 % inventado)
    leido["fijas"] += [{"tarea_id": t, "avance_pct": None, "causa": None} for t in leido["parciales"]
                       if t not in {i["tarea_id"] for i in leido["fijas"]}]
    leido["parciales"] = []
    rid = siguiente_id(c, "reportes", "REP-", 3, hueco=True)
    c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,?)",
              (rid, ahora(c), persona_id, texto, archivo))
    if sin_avance:
        guardar_ajuste(c, f"sin_avance:{rid}", json.dumps([i["tarea_id"] for i in sin_avance]))
    if not (leido["fijas"] or leido["pendientes"] or leido["parciales"]):
        if sin_avance:
            descs = [avisos.descripcion(c, i["tarea_id"]) for i in sin_avance]
            plural = len(descs) > 1 or avisos.es_plural(descs[0])
            antes = ahora(c)[11:16] < "17:00"
            notificar(persona_id, f"{nombre}: entendido, {textos.unir(descs)} todavía no "
                                  f"{'están terminados' if plural else 'está ' + avisos.terminado(descs[0])}. "
                                  + ("A las 17:00 te pregunto cómo quedó." if antes else "No anoto avance."),
                      clave=f"sin_avance:{rid}", con=c)
            return {"accion": "sin_avance", "reporte_id": rid, "tareas": [i["tarea_id"] for i in sin_avance]}
        otro = otro or _ya_anotada(c, persona_id, texto, nombre) or _de_otro_o_de_mañana(c, persona_id, texto, nombre)
        if otro:
            notificar(persona_id, otro, clave=f"fuera_de_hoy:{rid}", con=c)
            return {"accion": "no_es_de_hoy", "reporte_id": rid}
        hoy = ", ".join(f"{avisos.descripcion(c, t['id'])}" for t in catalogo(c, persona_id))
        extra = (f" No encontré el {', '.join(leido['desconocidas'])} entre tus tareas de hoy." if leido["desconocidas"] else "")
        notificar(persona_id, f"{nombre}: no pude identificar qué tarea terminaste.{extra} Hoy tienes: {hoy or 'nada asignado'}. "
                              "Dime el recinto y la partida.", clave=f"sin_tarea:{rid}", con=c)
        return {"accion": "no_identificada", "reporte_id": rid}
    if leido["pendientes"]:
        guardar_ajuste(c, f"lectura:{rid}", json.dumps({"fijas": leido["fijas"], "pendientes": leido["pendientes"]}))
        guardar_ajuste(c, f"lectura_orig:{rid}", json.dumps({"fijas": leido["fijas"], "pendientes": leido["pendientes"]}))
        mid, botones = _repregunta(c, persona_id, rid, leido["pendientes"], _entendido(c, leido))
        return {"accion": "repregunta", "reporte_id": rid, "botones": botones}
    return _cerrar_lectura(c, persona_id, rid, leido["fijas"])      # ESPEC §20: se confirma antes de registrar


def _cerrar_lectura(c, persona_id, rid, items):
    """Lo leído de una nota, ya sin dudas de recinto. Si algo quedó «a medias» sin cuánto, se pregunta cuánto (una
    tarea a la vez, con lo demás guardado); si no, «Entendí: … ¿Correcto?» con todo junto."""
    falta = [i for i in items if i.get("avance_pct") is None]
    if not falta:
        guardar_ajuste(c, f"cantidad_items:{rid}", "")
        _pedir_confirmacion(c, persona_id, rid, items)
        return {"accion": "por_confirmar", "reporte_id": rid, "tareas": [i["tarea_id"] for i in items]}
    guardar_ajuste(c, f"cantidad_items:{rid}", json.dumps(items))
    tarea_id = falta[0]["tarea_id"]
    t_ = c.execute("SELECT t.cantidad, p.unidad FROM tareas t JOIN partidas p ON p.id=t.partida_id WHERE t.id=?",
                   (tarea_id,)).fetchone()
    sabidas = [i for i in items if i.get("avance_pct") is not None and not (int(i["avance_pct"]) == 0 and not i.get("causa"))]
    nombre = avisos._nombre(c, persona_id)
    inicio = f"{nombre}, entendí: {_texto_leido(c, sabidas)}. ¿Cuánto" if sabidas else f"{nombre}: ¿Cuánto"
    ya = c.execute("SELECT count(*) FROM mensajes WHERE clave LIKE ?", (f"cantidad:{rid}:{tarea_id}%",)).fetchone()[0]
    notificar(persona_id, f"{inicio} quedó del {_lugar(c, tarea_id)}? Lo planificado son "
                          f"{textos.numero(t_['cantidad'])} {t_['unidad'].replace('m2', 'm²')}. Dime los metros o el porcentaje.",
              clave=f"cantidad:{rid}:{tarea_id}" + (f":{ya}" if ya else ""), con=c)
    return {"accion": "pregunta_cantidad", "reporte_id": rid, "tareas": [tarea_id]}


CAUSAS_DEL_MODELO = ("material", "equipo", "mano_obra", "subcontrato")


def _con_modelo(c, persona_id, texto):
    """Con el modelo encendido, solo si las reglas no entendieron. Nunca lanza: sin respuesta útil devuelve None."""
    try:
        from ia import llamar
        cat = catalogo(c, persona_id)
        if not cat:
            return None
        r = llamar("estructurar", texto=texto,
                   catalogo=[{"id": t["id"], "recinto": t["recinto_id"], "partida": t["partida_id"]} for t in cat],
                   instruccion="Extrae las tareas del catálogo que el capataz menciona explícitamente. Una entrada por "
                               "tarea. No completes las que no menciona. Si dice que quedó a medias o un porcentaje, pon "
                               "ese avance, nunca 100. Si hay duda, devuelve la lista vacía.")
        return _desde_modelo(r, cat, texto)
    except Exception:
        import traceback
        traceback.print_exc()
        return None


def _desde_modelo(r, cat, texto):
    """Normaliza lo que devuelve el modelo (en_vivo R7 #1): una clave que falte toma su valor por defecto; un id fuera
    del catálogo se descarta; el avance se acota a 0–100 (un 0 es 0, no 100); si la nota dice un parcial, el modelo no
    la puede dejar terminada (§21.3). Devuelve una lectura con todas sus claves, o None si no queda nada."""
    if not isinstance(r, dict) or not isinstance(r.get("tareas"), list):
        return None
    ids = {t["id"] for t in cat}
    nota = _estado(numeros_hablados(plano(texto)))
    salida = _vacia()
    for t in r["tareas"]:
        if not isinstance(t, dict) or t.get("tarea_id") not in ids:
            continue
        tid = t["tarea_id"]
        if tid in [i["tarea_id"] for i in salida["fijas"]] + salida["parciales"]:
            continue
        causa = t.get("causa") if t.get("causa") in CAUSAS_DEL_MODELO else None
        pct = t.get("avance_declarado_pct", t.get("avance_pct"))
        try:
            pct = None if pct is None or isinstance(pct, bool) else max(0, min(100, int(round(float(pct)))))
        except (TypeError, ValueError):
            pct = None
        if pct is None:
            pct = 0 if causa else 100
        if pct >= 100 and nota and (nota["medias"] or (nota["pct"] is not None and nota["pct"] < 100)):
            if nota["pct"] is not None:
                pct = nota["pct"]
            else:
                salida["parciales"].append(tid)
                continue
        cantidad = t.get("cantidad")
        item = {"tarea_id": tid, "avance_pct": pct, "causa": causa if pct == 0 else None}
        if isinstance(cantidad, (int, float)) and not isinstance(cantidad, bool) and 0 < cantidad < 100000 and pct < 100:
            item["cantidad"] = float(cantidad)
        salida["fijas"].append(item)
    salida["nombro"] = bool(salida["fijas"] or salida["parciales"])
    return salida if salida["nombro"] else None


def _guardar_items(c, rid, items):
    for it in items:
        c.execute("INSERT OR REPLACE INTO reporte_tarea(reporte_id, tarea_id, avance_declarado_pct, causa) VALUES(?,?,?,?)",
                  (rid, it["tarea_id"], int(it["avance_pct"]), it["causa"]))
    from agente.motor import sincronizar_reportes
    sincronizar_reportes(c)


def _confirmar(c, persona_id, rid, items):
    """Acuse de un reporte que ya llegó confirmado por otro camino (un botón a una pregunta directa, como «Cerrado»).
    Lo leído de un texto o audio no pasa por aquí: va a _pedir_confirmacion."""
    avance = [i for i in items if not i["causa"]]
    if not avance:
        return
    texto = (f"{avisos._nombre(c, persona_id)}: anotado como declarado: {_texto_declarado(c, avance)}. "
             "Si me equivoqué, toca Corregir.")
    notificar(persona_id, texto, botones=["Corregir"], clave=f"corregir:{rid}", con=c)


BOTONES_CONFIRMAR = ["Sí, correcto", "Corregir"]
SI_CORRECTO = re.compile(r"^(si|sip|sipo|ok|okay|correcto|exacto|asi es|eso|dale|confirmo|perfecto|bien)\b|\bsi,? correcto\b")


def _texto_leido(c, items):
    """Lo que entendí, con el avance y la causa tal cual: «placa terminada en el dormitorio 301»; «el cielo del estar
    302 no se hizo (causa: material)»; «la placa del dormitorio 302 al 70 %»."""
    partes = []
    medias = [i for i in items if i.get("avance_pct") is None]
    items = [i for i in items if i.get("avance_pct") is not None]
    avance = [i for i in items if not i.get("causa") and int(i["avance_pct"]) > 0]
    completos = [i for i in avance if int(i["avance_pct"]) >= 100 or i.get("cantidad")]
    if completos:
        partes.append(_texto_declarado(c, completos))
    for i in avance:
        if int(i["avance_pct"]) < 100 and not i.get("cantidad"):
            partes.append(f"{avisos.descripcion(c, i['tarea_id'])} al {int(i['avance_pct'])} %")
    for i in items:
        if i.get("causa") or int(i["avance_pct"]) == 0:
            desc = avisos.descripcion(c, i["tarea_id"])
            causa = {"mano_obra": "mano de obra", "tarea_previa": "tarea previa"}.get(i.get("causa"), i.get("causa") or "")
            partes.append(f"{desc} {avisos.segun(desc, 'no partió', 'no partieron')} (causa: {causa})" if causa else
                          f"{desc}, sin terminar")
    partes += [f"{avisos.descripcion(c, i['tarea_id'])} a medias" for i in medias]
    if len(partes) > 1 and any(" y " in p for p in partes):
        return "; ".join(partes)     # «placa terminada en el 301 y el baño 302; el tabique del dormitorio 302 al 50 %»
    return textos.unir(partes)


def _pedir_confirmacion(c, persona_id, rid, items):
    """ESPEC §20 «¿Cómo se corrige?» (decisión D1 del orquestador): lo leído de un texto o un audio queda POR
    CONFIRMAR. Nada se registra, nada entra al PPC y no se avisa a nadie hasta el «Sí, correcto». Sin respuesta, la
    revisión de las 18:00 lo toma como declarado sin confirmar (consolidar_sin_confirmar), la misma regla del cierre
    con botones."""
    guardar_ajuste(c, f"borrador:{rid}", json.dumps(items))
    guardar_ajuste(c, f"borrador_persona:{rid}", persona_id)
    # «listo el 302 pero el baño no»: lo que dijo que no está hecho se dice de vuelta, sin registrarlo (LECTURA R8)
    leidas = {i["tarea_id"] for i in items}
    sin = [t for t in json.loads(ajuste(c, f"sin_avance:{rid}") or "[]") if t not in leidas]
    nota = f" ({textos.unir([avisos.descripcion(c, t) for t in sin])}, todavía no)" if sin else ""
    texto = f"{avisos._nombre(c, persona_id)}, entendí: {_texto_leido(c, items)}{nota}. ¿Correcto?"
    ya = c.execute("SELECT count(*) FROM mensajes WHERE clave LIKE ?", (f"confirmar:{rid}%",)).fetchone()[0]
    return notificar(persona_id, texto, botones=BOTONES_CONFIRMAR,
                     clave=f"confirmar:{rid}" + (f":{ya}" if ya else ""), con=c)


def borrador_pendiente(c, rid):
    return json.loads(ajuste(c, f"borrador:{rid}") or "null")


def al_confirmar(c, persona_id, rid, texto=None, boton=None):
    """La respuesta a «Entendí: … ¿Correcto?». «Sí, correcto» registra (entra al PPC y avisa a quien corresponde);
    «Corregir» (o un no) borra lo leído y vuelve a preguntar. Devuelve None si no es ni un sí ni un no (otra cosa)."""
    entrada = plano(boton or texto or "")
    items = borrador_pendiente(c, rid)
    if entrada.startswith("corregir") or re.match(r"^(no|nop|mal|error)\b|equivoc|corrig", entrada):
        return al_corregir(c, persona_id, rid)
    if not SI_CORRECTO.search(entrada) and (boton or "").strip() not in ("👍", "✅", "👌") \
            and (texto or "").strip() not in ("👍", "✅", "👌"):
        if boton and items:          # un botón que no es de esta pregunta: se vuelve a leer, con sus dos botones
            _pedir_confirmacion(c, persona_id, rid, items)
            return {"accion": "repregunta", "reporte_id": rid}
        return None                  # un texto que no es sí ni no: es otra cosa (un reporte nuevo); lo ve entrantes
    if not items:
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: eso ya estaba registrado.",
                  clave=f"ya_registrado:{rid}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return {"accion": "ya_registrado", "reporte_id": rid}
    _registrar(c, rid, items, persona_id, confirmado=True)
    # MOTOR-C R8: si el registro ya le contestó («Anoté que … no partió … Aviso a bodega»), no va un segundo acuse
    if not c.execute("SELECT 1 FROM mensajes WHERE clave=? AND persona_id=?", (f"reporte:{rid}:capataz", persona_id)).fetchone():
        notificar(persona_id, f"Gracias, {avisos._nombre(c, persona_id)}: queda registrado.",
                  clave=f"registrado:{rid}", con=c)
    if ajuste(c, f"revision:{fecha_hoy(c)}"):
        from agente.motor import reevaluar
        reevaluar(persona_id, con=c)      # llegó después de la revisión de las 18:00: se recalcula lo que depende
    return {"accion": "registrado", "reporte_id": rid, "tareas": [i["tarea_id"] for i in items]}


def _registrar(c, rid, items, persona_id, confirmado):
    guardar_ajuste(c, f"borrador:{rid}", "")
    guardar_ajuste(c, f"reporte_confirmado:{rid}", "si" if confirmado else "sin_confirmar")
    _guardar_items(c, rid, items)
    from agente.bitacora import anotar
    try:
        anotar(c, "reporte", ("Reporte confirmado por el capataz" if confirmado else
                              "Reporte sin confirmar: se toma como declarado en la revisión de las 18:00"),
               f"{rid}: " + _texto_leido(c, items), personas=[persona_id])
    except Exception:
        pass


def consolidar_sin_confirmar(c, hoy=None):
    """Regla sin respuesta (la del cierre con botones): a la revisión de las 18:00, lo leído y no contestado queda
    como declarado sin confirmar. No se pierde el reporte del día; queda marcado así en la bitácora."""
    hoy = hoy or fecha_hoy(c)
    hechos = []
    for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'borrador:%' AND valor!=''").fetchall():
        rid = clave.split(":", 1)[1]
        f = c.execute("SELECT persona_id, fecha_hora FROM reportes WHERE id=?", (rid,)).fetchone()
        if not f or f["fecha_hora"][:10] != hoy:
            continue
        _registrar(c, rid, json.loads(valor), f["persona_id"], confirmado=False)
        for (mid,) in c.execute("SELECT id FROM mensajes WHERE clave LIKE ?", (f"confirmar:{rid}%",)).fetchall():
            guardar_ajuste(c, f"vencida:{mid}", ahora(c))      # la pregunta ya no bloquea la cola de esa persona
        hechos.append(rid)
    return hechos


def al_responder(c, persona_id, pregunta, texto, boton):
    """Contesta la repregunta: el botón (o el texto) dice cuál de las candidatas era."""
    rid = pregunta["clave"].split(":")[1]
    estado = json.loads(ajuste(c, f"lectura:{rid}") or "null")
    if not estado:
        return {"accion": "sin_lectura"}
    pendiente = estado["pendientes"][0]
    elegido = _elegir_items(c, pendiente, boton or texto)
    if elegido == []:                # «Ninguno»: se descarta ese recinto y se sigue con lo demás
        resto = estado["pendientes"][1:]
        if resto:
            guardar_ajuste(c, f"lectura:{rid}", json.dumps({"fijas": estado["fijas"], "pendientes": resto}))
            _repregunta(c, persona_id, rid, resto, "", n=int(pregunta["clave"].split(":")[2]) + 1)
            return {"accion": "repregunta"}
        guardar_ajuste(c, f"lectura:{rid}", "")
        if estado["fijas"]:
            return _cerrar_lectura(c, persona_id, rid, estado["fijas"])
        donde = pendiente.get("depto") or NOMBRE_TIPO.get(pendiente.get("tipo"), "recinto")
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: entendido, no anoto nada del {donde}. "
                              "Cuando lo terminen, me avisas.", clave=f"ninguno:{rid}", con=c)
        return {"accion": "ninguno", "reporte_id": rid}
    if not elegido:
        entendidos = ""
        if texto and not boton:
            # «el baño quedó al 50» mientras se pregunta «¿Cuál dormitorio…?»: es otra tarea de la misma nota. Se suma a
            # lo entendido y se vuelve a preguntar lo mismo (una sola pregunta abierta)
            otra = _completa(leer(c, persona_id, texto))
            cand = set(pendiente["candidatas"])
            nuevas = [i for i in otra["fijas"] if i["tarea_id"] not in cand
                      and not (int(i["avance_pct"]) == 0 and not i.get("causa"))]
            nuevas += [{"tarea_id": t, "avance_pct": None, "causa": None} for t in otra["parciales"] if t not in cand]
            if nuevas:
                ids = {i["tarea_id"] for i in nuevas}
                estado = {"fijas": [i for i in estado["fijas"] if i["tarea_id"] not in ids] + nuevas,
                          "pendientes": estado["pendientes"]}
                guardar_ajuste(c, f"lectura:{rid}", json.dumps(estado))
                entendidos = _entendido(c, estado)
        _repregunta(c, persona_id, rid, estado["pendientes"], entendidos, n=int(pregunta["clave"].split(":")[2]) + 1)
        return {"accion": "repregunta"}
    items = estado["fijas"] + elegido
    resto = estado["pendientes"][1:]
    if resto:
        guardar_ajuste(c, f"lectura:{rid}", json.dumps({"fijas": items, "pendientes": resto}))
        _repregunta(c, persona_id, rid, resto, "", n=int(pregunta["clave"].split(":")[2]) + 1)
        return {"accion": "repregunta"}
    guardar_ajuste(c, f"lectura:{rid}", "")
    guardar_ajuste(c, f"elegidas:{rid}", json.dumps([i["tarea_id"] for i in elegido]))
    return _cerrar_lectura(c, persona_id, rid, items)


def _elegir(c, pendiente, respuesta):
    """Compatibilidad: los ids elegidos (None si no calza, [] si «Ninguno»)."""
    items = _elegir_items(c, pendiente, respuesta)
    return items if items is None or items == [] else [i["tarea_id"] for i in items]


def _elegir_items(c, pendiente, respuesta):
    """La respuesta a la repregunta, recinto por recinto (LECTURA R8). None: no calza (se repregunta). []: «Ninguno».
    Si no, los items elegidos, cada uno con su estado: «el dormitorio, el baño quedó a medias» deja el dormitorio con lo
    que dijo antes y el baño al 50 %; «el baño no» no se registra; «Baño 301» elige por tipo y número."""
    r = numeros_hablados(plano(respuesta))
    cand = pendiente["candidatas"]
    item = pendiente.get("item") or {"avance_pct": 100, "causa": None}
    base = {k: v for k, v in item.items() if k != "medias"}
    if base.get("avance_pct") is None and not item.get("medias"):
        base["avance_pct"] = 100
    if re.fullmatch(r"(ninguno|ninguna|ningun|nada|ninguno de los dos|ninguna de las dos|no,? ninguno)[ .!]*", r):
        return []                    # «Ninguno»: no se anota nada de ese recinto
    info = {t: tuple(c.execute("SELECT r.tipo, r.depto FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?",
                               (t,)).fetchone()) for t in cand}
    if re.match(r"^(los dos|las dos|todos|todas|ambos|ambas)\b", r):
        resto = re.sub(r"^(los dos|las dos|todos|todas|ambos|ambas)\b", "", r).strip(" ,.")
        est = _estado(resto) if resto else None
        return [_con_estado(t, base, est) for t in cand]
    nombres = {"dorm": "DOR", "pieza": "DOR", "bano": "BAN", "estar": "EST", "living": "EST", "pasillo": "PAS"}
    # VERIFICACION_R4 en vivo #6: la negación va con el recinto que nombra («el baño no», «solo el dormi, el baño no»).
    # Se eligen solo los recintos nombrados sin negación; si solo hay negados, se repregunta (nunca se registra el negado).
    elegidos, negados = {}, set()
    for tramo in re.split(r",|;|\by\b|\bpero\b", r):
        tipos = [tipo for palabra, tipo in nombres.items() if re.search(rf"\b{palabra}", tramo)]
        nums = re.findall(r"\b[1-9]\d{2}\b", tramo)
        if not tipos and not nums:
            continue
        sel = [t for t in cand if (not tipos or info[t][0] in tipos) and (not nums or str(info[t][1]) in nums)]
        est = _estado(tramo)
        parcial = est is not None and (est["medias"] or est["cantidad"] or (est["pct"] or 0) > 0)
        negado = not parcial and (bool(re.search(r"\bno\b|\bpendiente|\bfalt|\btodavia\b|\bmanana\b", tramo))
                                  or (est is not None and est["pct"] == 0))
        for t in sel:
            if negado:
                negados.add(t)
            else:
                elegidos[t] = _con_estado(t, base, est, tramo)
    hallados = [elegidos[t] for t in cand if t in elegidos and t not in negados]
    if len(cand) == 2 and len(hallados) == 1 and not negados and hallados[0]["avance_pct"] != base["avance_pct"]:
        # «terminé el baño» a «¿Cuál quedó a medias?»: el baño quedó terminado y lo que quedó a medias es el otro
        # (IA-VIVO R8 #2); «el baño quedó a medias» a «¿Cuál terminaron?»: el otro es el terminado
        otro = next(t for t in cand if t != hallados[0]["tarea_id"])
        hallados.append({"tarea_id": otro, **base})
        hallados.sort(key=lambda i: cand.index(i["tarea_id"]))
    return hallados or None


def _con_estado(tarea_id, base, est, tramo=""):
    """El item de una candidata elegida: lo que dijo en la respuesta manda sobre lo que dijo antes. Un «sí» o el
    recinto solo toman el estado de la pregunta; un «terminé» dicho a «¿Cuál quedó a medias?» es terminado."""
    if est is not None and est["pct"] == 100 and not est["medias"] and re.search(HECHO, tramo) \
            and not re.search(SOLO, tramo):
        return {"tarea_id": tarea_id, "avance_pct": 100, "causa": None}
    if est is None or (est["pct"] == 100 and not est["medias"]):
        return {"tarea_id": tarea_id, **base}
    if est["medias"]:
        return {"tarea_id": tarea_id, "avance_pct": None, "causa": None}
    if est["cantidad"]:
        return {"tarea_id": tarea_id, "avance_pct": base.get("avance_pct", 100), "causa": None}
    return {"tarea_id": tarea_id, "avance_pct": int(est["pct"]), "causa": est.get("causa") if est["pct"] == 0 else None}


def al_corregir(c, persona_id, rid):
    """«Corregir»: se retira lo que se había anotado y se vuelve a preguntar (con los mismos botones). Si el reporte ya
    estaba registrado («Sí, correcto», o el acuse viejo «Anotado como declarado… toca Corregir» de un botón directo o
    del guion), la corrección va por cierre.corregir_por_texto (D2): reabre, deshace lo que eso liberó, avisa a quien ya
    se le había dicho y vuelve a leer (arquitectura R7 #1)."""
    tareas = [r[0] for r in c.execute("SELECT tarea_id FROM reporte_tarea WHERE reporte_id=?", (rid,))]
    if tareas and (ajuste(c, f"reporte_confirmado:{rid}") or not borrador_pendiente(c, rid)):
        from agente import cierre
        r = cierre.corregir_por_texto(c, persona_id, "Corregir", tareas=tareas)
        if r:
            guardar_ajuste(c, f"reporte_confirmado:{rid}", "")
            return {**r, "reporte_id": rid}
    original = json.loads(ajuste(c, f"lectura_orig:{rid}") or "null")
    elegidas = json.loads(ajuste(c, f"elegidas:{rid}") or "[]")
    guardar_ajuste(c, f"borrador:{rid}", "")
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


def leer_cierre(c, persona_id, texto, tareas):
    """Para el cierre de las 17:00 y su corrección (cierre._resultado): un mensaje libre o una nota de voz que cuenta
    varias tareas («terminamos el 301 y el 302, el baño quedó a la mitad», «el 301 sí, el 302 no»).

    Se lee contra TODAS las tareas de hoy del capataz (así «el 302» no se confunde con la única del 302 que falta) y
    se devuelve solo lo de `tareas` (las que se están preguntando). Devuelve None si no nombra ningún recinto (lo que
    diga es de la tarea preguntada), o {"items": [...], "ambiguas": [ids]}. Cada item: tarea_id, avance_pct (None si
    dijo «a medias» sin cuánto), causa y, si la dijo, cantidad."""
    ids = [x["id"] for x in tareas]
    cat = catalogo(c, persona_id)
    vistos = {x["id"] for x in cat}
    for x in tareas:
        if x["id"] not in vistos:
            r = c.execute("SELECT tipo, piso, depto FROM recintos WHERE id=?", (x["recinto_id"],)).fetchone()
            cat.append({**dict(x), **dict(r)})
    leido = _completa(leer(c, persona_id, texto, cat=cat))
    if not leido["nombro"]:
        return None
    items = [dict(i) for i in leido["fijas"] if i["tarea_id"] in ids]
    items += [{"tarea_id": t, "avance_pct": None, "causa": None,
               **({"causa_parcial": leido["causas_medias"][t]} if t in leido["causas_medias"] else {})}
              for t in leido["parciales"] if t in ids]
    ambiguas = [t for p in leido["pendientes"] for t in p["candidatas"] if t in ids]
    desconocidas = list(dict.fromkeys(leido["desconocidas"]))
    if not items and not ambiguas and not desconocidas and not any(
            p["candidatas"] for p in leido["pendientes"]) and not leido["frases"]:
        return None                  # nombró un recinto, pero sin decir cómo quedó: lo ve el flujo de siempre
    return {"items": items, "ambiguas": [t for t in dict.fromkeys(ambiguas) if t not in {i["tarea_id"] for i in items}],
            "desconocidas": desconocidas, "ya_anotadas": [i["tarea_id"] for i in leido["fijas"] if i["tarea_id"] not in ids]}


def cierre_libre(con, persona_id, hoy, preguntada, entrada):
    """La rama de texto libre del cierre de las 17:00 (cierre._resultado), que es la nota de voz de la demo en vivo.

    Cada recinto nombrado recibe su propio estado (LECTURA R8; jefe_terreno R7 #2b y #3): «el 301 terminado y el 302
    al 50%», «terminamos el dormitorio 301 y el 302, el baño quedó a la mitad», «el 301 sí, el 302 no», «terminé el
    baño». Nada de lo dicho de un recinto se le atribuye a la tarea preguntada. Lo que queda sin saber se pregunta:
    la causa de un «no», cuánto de un «a medias» o, si el recinto calza con dos tareas, una por una.
    Devuelve None si el texto no nombra ningún recinto (lo que diga es de la tarea preguntada)."""
    from agente import cierre
    faltan = cierre._en_correccion(con, persona_id, hoy, cierre.pendientes(con, persona_id, hoy))
    if preguntada["id"] not in {x["id"] for x in faltan}:
        faltan = [preguntada] + faltan
    leido = leer_cierre(con, persona_id, entrada, faltan)
    if leido is None:
        return None
    por_id = {x["id"]: x for x in faltan}
    falta = []                       # lo que queda por saber, en el orden en que lo dijo
    for it in leido["items"]:
        tarea = por_id[it["tarea_id"]]
        pct = it.get("avance_pct")
        if pct is None:
            if it.get("causa_parcial"):  # R9: la causa ya dicha espera el «¿Cuánto quedó?» (cierre._cantidad)
                guardar_ajuste(con, f"cierre_causa_dicha:{hoy}:{tarea['id']}",
                               json.dumps({"causa": it["causa_parcial"], "texto": entrada}))
            falta.append(("cuanto", tarea))
        elif int(pct) >= 100:
            cierre._guardar(con, persona_id, hoy, tarea, "terminada", 100)
        elif int(pct) > 0:           # R9: con la causa del parcial si la dijo (si no, MOTOR-A la pregunta)
            cierre._guardar(con, persona_id, hoy, tarea, "parcial", int(pct), cantidad=it.get("cantidad"),
                            causa=it.get("causa_parcial"), causa_texto=entrada if it.get("causa_parcial") else None)
        elif it.get("causa"):
            cierre._guardar(con, persona_id, hoy, tarea, "no_se_hizo", 0, causa=it["causa"], causa_texto=entrada)
        elif it.get("debil"):
            falta.append(("no_terminada", tarea))
        else:
            falta.append(("causa", tarea))
    if falta:
        que, tarea = falta[0]
        if que == "causa":           # «el 302 no», «quedó sin hacer», «nada»: no se hizo; se dice y se pregunta la causa
            desc = avisos.descripcion(con, tarea["id"])
            cierre._notificar_paso(
                con, persona_id,
                f"Entendí que {desc} no {avisos.segun(desc, 'quedó terminado', 'quedaron terminados')} hoy. "
                f"¿Por qué {avisos.segun(desc, 'no se hizo', 'no se hicieron')} {desc}? Toca una causa o escríbemela "
                "(material, tarea previa, cuadrilla, equipo, subcontrato, protocolo, clima u otra).",
                f"cierre:{hoy}:{tarea['id']}:causa", tarea_id=tarea["id"], botones=cierre.BOTONES_CAUSA)
            return {"accion": "pregunta_causa"}
        if que == "no_terminada":    # «el 302 no», «el baño no, mañana lo terminamos»: ¿a medias o no se hizo?
            return cierre._no_terminada(con, persona_id, hoy, tarea)
        return cierre._pedir_cantidad(con, persona_id, hoy, tarea)    # «quedó a medias»: ¿cuánto?
    if not leido["items"]:
        # nombró un recinto, pero no se sabe cuál tarea es (o no es de hoy): una por una, sin atribuir nada
        objetivo = por_id.get(leido["ambiguas"][0]) if leido["ambiguas"] else preguntada
        if leido["ya_anotadas"] and not leido["ambiguas"]:
            intro = (f"Lo de {textos.unir([avisos.descripcion(con, x) for x in leido['ya_anotadas']])} ya lo tenía "
                     "anotado hoy.")
        elif leido["desconocidas"] and not leido["ambiguas"]:
            intro = f"No encontré el {', '.join(leido['desconocidas'])} entre tus tareas de hoy."
        else:
            donde = _donde_hay_varias(con, leido["ambiguas"])
            intro = f"{donde}. Vamos una por una." if donde else "Vamos una por una."
        cierre._preguntar_tarea(con, persona_id, objetivo, hoy, intro=intro)
        return {"accion": "repregunta", "tarea": objetivo["id"]}
    if leido["ambiguas"]:
        # «el 301 listo, el 302 a medias» y el 302 tiene dormitorio y baño: lo del 301 queda; del 302 se pregunta cada
        # una, partiendo por esas (nunca «¿Cuál terminaron?» ni se le pone el «a medias» a una sola)
        objetivo = por_id[leido["ambiguas"][0]]
        donde = _donde_hay_varias(con, leido["ambiguas"])
        try:
            hechas = len(cierre.filas_de_hoy(con, persona_id, hoy))
        except Exception:
            hechas = len(leido["items"])
        quedan = len(cierre._en_correccion(con, persona_id, hoy, cierre.pendientes(con, persona_id, hoy)))
        cierre._preguntar_tarea(con, persona_id, objetivo, hoy,
                                intro=(f"{donde}: dime cómo quedó cada {'uno' if donde.startswith('Tienes') else 'una'}."
                                       if donde else "Dime cómo quedó cada una."),
                                n=hechas + 1, total=hechas + max(quedan, 1))
        return {"accion": "siguiente", "tarea": objetivo["id"]}
    return cierre._siguiente(con, persona_id, hoy)


def _donde_hay_varias(con, ids):
    """«En el 302 tienes hoy más de una tarea» (mismo departamento) o «Tienes hoy más de un dormitorio» (mismo tipo).
    Nunca se afirma algo que no es (el 301 con una sola tarea)."""
    if len(ids) < 2:
        return ""
    filas = [con.execute("SELECT r.tipo, r.depto FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?",
                         (t,)).fetchone() for t in ids]
    if all(f for f in filas) and len({f[1] for f in filas}) == 1 and filas[0][1]:
        return f"En el {filas[0][1]} tienes hoy más de una tarea"
    if all(f for f in filas) and len({f[0] for f in filas}) == 1 and filas[0][0] in NOMBRE_TIPO:
        return f"Tienes hoy más de un {NOMBRE_TIPO[filas[0][0]]}"
    return ""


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


def de_mañana(c, persona_id, texto):
    """Para la corrección del cierre (cierre.corregir_por_texto): lo nombrado que es de un día que viene, en una frase
    («El cielo del dormitorio 301 está planificado para mañana miércoles: no lo anoto hoy.») o ""."""
    futuro = leer(c, persona_id, texto, catalogo_futuro(c, persona_id), estricto=True)
    ids = [i["tarea_id"] for i in futuro["fijas"]] + [x for p in futuro["pendientes"] for x in p["candidatas"][:1]]
    if not ids:
        return ""
    f = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (ids[0],)).fetchone()
    return (f"{avisos.descripcion(c, ids[0]).capitalize()} está planificado para "
            f"{textos.cuando(f['fecha_inicio'], fecha_hoy(c))}: no lo anoto hoy.")


def _de_otro_o_de_mañana(c, persona_id, texto, nombre):
    """Lo que dijo no es de las tareas de hoy de este capataz: se le explica de quién es o para cuándo está."""
    ajeno = leer(c, persona_id, texto, catalogo_ajeno(c, persona_id), estricto=True)
    for it in ajeno["fijas"] + [{"tarea_id": x} for p in ajeno["pendientes"] for x in p["candidatas"][:1]]:
        f = c.execute("SELECT cu.capataz_id, t.partida_id, t.recinto_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                      "WHERE t.id=?", (it["tarea_id"],)).fetchone()
        return (f"{nombre}: {textos.PARTIDA[f['partida_id']][1].capitalize()} del {avisos.lugar(c, f['recinto_id'])} de hoy "
                f"{'los' if textos.PARTIDA[f['partida_id']][1].startswith(('los','las')) else 'lo'} tiene {avisos.quien(c, f['capataz_id'])} "
                f"(otra cuadrilla). No lo registro desde tu número.")
    futuro = leer(c, persona_id, texto, catalogo_futuro(c, persona_id), estricto=True)
    for it in futuro["fijas"] + [{"tarea_id": x} for p in futuro["pendientes"] for x in p["candidatas"][:1]]:
        f = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (it["tarea_id"],)).fetchone()
        return (f"{nombre}: {avisos.descripcion(c, it['tarea_id'])} está planificado para {textos.cuando(f['fecha_inicio'], fecha_hoy(c))}, "
                "no para hoy. ¿Lo adelantaron? No lo registro como hecho hoy; avísale al jefe de terreno para ajustar el plan.")
    return None


def al_cantidad(c, persona_id, pregunta, texto):
    """Respuesta a «¿cuánto quedó?»: metros o porcentaje. El porcentaje lo calcula el código."""
    partes = pregunta["clave"].split(":")
    rid, tarea_id = partes[1], partes[2]
    tarea = c.execute("SELECT cantidad FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    t_ = numeros_hablados(plano(texto))
    if re.search(r"\b(la )?mitad\b", t_) and not re.search(r"\d", t_):
        t_ = "50 %"
    if not re.search(r"\d", t_) and re.search(r"^(nada|cero|ninguno|ninguna|no se hizo|no avanzamos|no partimos|"
                                                r"no hicimos nada)\b", t_):
        # «nada, no llegó el yeso cartón» a «¿Cuánto quedó?»: no se hizo, con la causa que dijo (escenario_vivo R8 #3)
        item = {"tarea_id": tarea_id, "avance_pct": 0, "causa": _causa_amplia(t_)}
        guardados = json.loads(ajuste(c, f"cantidad_items:{rid}") or "null")
        if guardados:
            return _cerrar_lectura(c, persona_id, rid, [item if i["tarea_id"] == tarea_id else i for i in guardados])
        _pedir_confirmacion(c, persona_id, rid, [item])
        return {"accion": "por_confirmar", "reporte_id": rid, "tareas": [tarea_id]}
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(%|por ciento|m2|m²|metros|m)?", t_)
    if not m:
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: necesito un número: los metros o el porcentaje.",
                  clave=f"aclarar:{pregunta['id']}:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}", con=c)
        return {"accion": "repregunta"}
    valor = float(m.group(1).replace(",", "."))
    if not m.group(2) and valor > (tarea["cantidad"] or 0) and valor <= 100:
        pct = int(valor)             # «60» cuando lo planificado son 15,6 m²: es un porcentaje, no 60 m²
        item = {"tarea_id": tarea_id, "avance_pct": pct, "causa": None}
        guardados = json.loads(ajuste(c, f"cantidad_items:{rid}") or "null")
        if guardados:
            return _cerrar_lectura(c, persona_id, rid, [item if i["tarea_id"] == tarea_id else i for i in guardados])
        _pedir_confirmacion(c, persona_id, rid, [item])
        return {"accion": "por_confirmar", "reporte_id": rid, "tareas": [tarea_id]}
    pct = int(valor) if m.group(2) in ("%", "por ciento") else min(100, int(100 * valor / tarea["cantidad"]))
    item = {"tarea_id": tarea_id, "avance_pct": pct, "causa": None}
    if m.group(2) not in ("%", "por ciento"):
        item["cantidad"] = valor
    guardados = json.loads(ajuste(c, f"cantidad_items:{rid}") or "null")
    if guardados:                    # LECTURA R8: lo demás de la misma nota sigue ahí; se lee de vuelta todo junto
        items = [item if i["tarea_id"] == tarea_id else i for i in guardados]
        return _cerrar_lectura(c, persona_id, rid, items)
    _pedir_confirmacion(c, persona_id, rid, [item])
    return {"accion": "por_confirmar", "reporte_id": rid, "tareas": [tarea_id]}
