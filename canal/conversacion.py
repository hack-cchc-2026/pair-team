"""Interpreta lo que contesta una persona a una pregunta del agente.

Primero reglas simples, que no fallan ni tardan; el modelo solo entra cuando ninguna regla sirve (ia.llamar).
El resultado nunca libera nada por sí mismo: el código decide con los datos.

    {"intencion": "confirma|niega|parcial|ambigua|fuera_de_tema", "fecha": "AAAA-MM-DD"|None,
     "cantidad": número|None, "boton": texto|None, "relativa": True si la fecha es «mañana»/«hoy»}
"""
import re
import unicodedata
from datetime import datetime, timedelta

DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
NUMEROS = {"cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
           "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19,
           "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
           "noventa": 90, "cien": 100}
POSITIVOS_BOTON = {"cerrado", "quedo en estructura", "si", "sí", "confirmo", "vienen"}
NEGATIVOS = [r"\bno hay\b", r"\bnada\b", r"\bno (van|vamos|vienen|llegan|llega|viene|alcanza|alcanzamos|podemos|puedo|tenemos|queda|quedo)\b",
             r"\bno\b.*\b(pedido|pedimos|compramos|compro)\b", r"\brechaz", r"\bimposible\b", r"^no\b", r"\bno se (puede|pudo)\b",
             r"^(👎|❌)", r"\bno (esta|estan|quedo|quedaron) (listo|lista|listos|listas|terminad)", r"\btodavia no\b",
             r"\baun no\b", r"\bfalta(n)? (terminar|cerrar|placa)"]
POSITIVOS = [r"^(si|sí|claro|ok|dale|listo|perfecto|ya)\b", r"^(sip|sipo|si po|yapo|ya po|altiro|al tiro|partiendo|vamo)\b",
             r"\bsi\b", r"\bconfirm", r"\bvienen\b", r"\bquedo (lista|listo|cerrad)",
             r"\bestan? (listo|lista|confirmad)", r"\bcompletos?\b", r"\bllegan?\b", r"\baprob", r"\bcerrad[oa]\b",
             r"\bconsegui\b", r"^(👍|✅|👌)", r"\btengo\b", r"\bvamos\b", r"\bpuedo\b", r"\bva a llegar\b",
             r"\bconfirmado\b", r"\b(van|vienen|vamos) todos\b", r"\bterminamos\b", r"\bfirmad[oa]s?\b",
             r"\b(todo|esta|estan|quedo|quedaron|ya) (listo|lista|listos|listas|terminad[oa]s?|cerrad[oa]s?)\b",
             r"^todo (ok|bien|listo)\b"]
AMBIGUOS = [r"\bveo\b", r"\bveremos\b", r"\bquiz", r"\bdepende\b", r"\bno se\b", r"\bnose\b", r"\btal vez\b", r"\bintento\b",
            r"\bpuede ser\b", r"\bde repente\b"]


def _plano(texto):
    t = unicodedata.normalize("NFD", (texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


def _cantidad(t):
    m = re.search(r"\b(\d+(?:[.,]\d+)?)\b", t)
    if m:
        return float(m.group(1).replace(",", "."))
    for palabra in re.findall(r"[a-z]+", t):
        if palabra in NUMEROS and palabra not in ("un", "una", "uno", "cero"):
            return float(NUMEROS[palabra])
    return None


def _fecha(t, hoy):
    base = datetime.strptime(hoy, "%Y-%m-%d")
    for nombre, n in DIAS.items():
        if re.search(rf"\b{nombre}\b", t):
            return (base + timedelta(days=(n - base.weekday()) % 7)).strftime("%Y-%m-%d"), False
    if re.search(r"\bpasado\s+manana\b", t):
        return (base + timedelta(days=2)).strftime("%Y-%m-%d"), True          # no es «mañana» (R6 STOCK)
    if re.search(r"\bmanana\b", t):
        return (base + timedelta(days=1)).strftime("%Y-%m-%d"), True
    if re.search(r"\bhoy\b", t):
        return hoy, True
    return None, False


_NUM = r"(\d{1,3}|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)"
_HORA_PALABRA = r"(una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)"
HORA = [
    re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(?:hrs?|horas|h|am|pm)?\b"),                                   # 10:00, 9.30
    re.compile(r"\b(?:a las?|tipo|como a las|antes de las|despues de las|pasado las|cerca de las|para las)\s+"
               r"(\d{1,2})(?:\s*(?:hrs?|horas|h|am|pm))?\b(?!\s*(?:sacos?|planchas?|cajas?|tinetas?|tiras?|m2|metros|unidades))"),
    re.compile(r"\b(\d{1,2})\s*(?:hrs|horas|am|pm)\b"),                                                    # 10 hrs, 10 am
    re.compile(rf"\b(?:a las?|tipo|como a las|antes de las|despues de las|cerca de las|para las)\s+{_HORA_PALABRA}\b"),
]
NO_SABE = [r"^no se\b(?! (puede|pudo|hizo|alcanz|termin|consigu))", r"\bno (lo )?se (si|cuando|cuanto|cuantos|todavia|aun)\b",
           r"\bni idea\b", r"\bno tengo (idea|como saber|claro)\b", r"\bno sabria\b", r"\bno se sabe\b", r"\bnose\b",
           r"\bno estoy seguro\b", r"\bno te se decir\b", r"\bno se decirte\b", r"\bno se,", r"^no se$",
           r"\b(consulto|averiguo|pregunto|reviso|veo|chequeo) y te (aviso|confirmo|digo|cuento)\b", r"\bestoy viendo\b",
           r"\btodavia no (me )?(dicen|confirman|responden|contestan|saben|sabemos|se sabe)\b",
           r"\bno me (han )?(dicho|confirmado|respondido|contestado)\b", r"\bsin respuesta (del|de la|de)\b",
           # R7 (§15.5): «no sabemos aún», «todavía no sé», «aún no sé», «no tengo confirmación» son duda, no un «no»
           r"\bno (lo )?sabemos\b", r"\b(aun|todavia) no (lo )?(se|sabemos|sabria|sabriamos)\b",
           r"\bno (lo )?se (aun|todavia)\b", r"\bno tengo (la |una |ninguna )?confirmaci", r"\bno tenemos (la )?confirmaci",
           r"\bsin confirmaci", r"\b(aun|todavia) no (me |nos )?confirm"]
_DIA = r"(lunes|martes|miercoles|jueves|viernes|sabado|domingo)"
PARCIAL = r"\b(menos|salvo|excepto|solo|solamente|uno solo|nada mas|pero falta|faltaria)\b"
# un futuro o una evasiva no es un «sí» (ESPEC §15.5)
AMBIGUOS += [r"\blo vemos\b", r"\bvemos\b", r"\bveamos\b", r"\bdespues te (digo|aviso|confirmo)\b", r"\bmas rato\b"]
# una duda tampoco («creo que sí», «supongo», «me parece»): se repregunta con botones (ESPEC §15.5 y §17.8)
DUDAS = [r"\bcreo\b", r"\bcreemos\b", r"\bsupongo\b", r"\bsuponemos\b", r"\b(me )?parece\b", r"\bpuede que\b",
         r"\bno estoy seguro\b", r"\bno estoy segura\b", r"\bcapaz que\b", r"\bojala\b", r"\bprobablemente\b",
         r"\bigual (si|no)\b", r"\bquizas?\b", r"\btal vez\b", r"\ba lo mejor\b", r"\bdeberia\b", r"\bse supone\b"]
AMBIGUOS += DUDAS[:12]
# R8 (IA-VIVO P2): «si dios quiere», «dios mediante», «espero que sí»: una esperanza no es una confirmación
_ESPERANZA = [r"\bsi dios quiere\b", r"\bdios mediante\b", r"\bprimero dios\b", r"\bespero que (si|sea)\b",
              r"\bsi todo sale bien\b", r"\bsi no pasa nada\b", r"\bsi no llueve\b", r"\bojala que si\b"]
DUDAS += _ESPERANZA
AMBIGUOS += _ESPERANZA
# «llegamos a las 10»: viene, a esa hora (la hora se avisa aparte)
_LLEGA_A_LA_HORA = r"\b(llegamos|llegaremos|llego|llegan|llegaran|estamos ahi|estaremos ahi|vamos|venimos|vengo|vienen)\b"


def es_duda(texto):
    """True si el texto es una duda o un «no sé» («creo que sí», «supongo», «no sé», «tal vez»)."""
    t = _plano(texto)
    return any(re.search(p, t) for p in DUDAS) or any(re.search(p, t) for p in NO_SABE)


_UNIDADES = {"uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9}
_VEINTI = {"veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
           "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_DECENAS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}


TIPEOS = [(r"\b(a que|que|a q|q) ora\b", r"\1 hora"), (r"\bsierre\b", "cierre"), (r"\bsierra la\b", "cierra la"),
          (r"\bq\b", "que"), (r"\bqe\b", "que"), (r"\bxq\b", "por que"), (r"\baora\b", "ahora"),
          (r"\bmañan\b|\bmanan\b", "manana"), (r"\bkiero\b", "quiero"), (r"\bkien\b", "quien")]


def corregir_tipeo(t):
    """Faltas comunes en texto plano («a que ora es el sierre» → «a que hora es el cierre»). Solo para clasificar."""
    for patron, por in TIPEOS:
        t = re.sub(patron, por, t)
    return t


def numeros_en_palabras(t):
    """«hay veinte» → «hay 20», «treinta y cuatro sacos» → «34 sacos», «ciento veinte» → «120» (ESPEC §17.8: los números
    en palabras los resuelven las reglas antes que el modelo). Respeta «los dos» y «un», que no son cantidades."""
    t = re.sub(r"\b(" + "|".join(_DECENAS) + r") y (" + "|".join(_UNIDADES) + r")\b",
               lambda m: str(_DECENAS[m.group(1)] + _UNIDADES[m.group(2)]), t)
    t = re.sub(r"\bciento (\d+)\b", lambda m: str(100 + int(m.group(1))), t)
    t = re.sub(r"\b(" + "|".join(_VEINTI) + r")\b", lambda m: str(_VEINTI[m.group(1)]), t)
    simples = {k: v for k, v in NUMEROS.items() if v >= 2}
    t = re.sub(r"(?<!\blos )(?<!\blas )\b(" + "|".join(sorted(simples, key=len, reverse=True)) + r")\b",
               lambda m: str(simples[m.group(1)]), t)
    t = re.sub(r"\bciento (\d+)\b", lambda m: str(100 + int(m.group(1))), t)
    return t


def _hora(t):
    """«llega mañana a las 10» → ("10:00", texto sin la hora). La hora no se confunde con una cantidad."""
    for i, patron in enumerate(HORA):
        m = patron.search(t)
        if not m:
            continue
        if i == 3:
            h, mi = NUMEROS[m.group(1)], 0
        else:
            h = int(m.group(1))
            mi = int(m.group(2)) if i == 0 and m.group(2) else 0
        if h > 23 or mi > 59:
            continue
        if re.search(r"\bpm\b|\btarde\b", t) and h < 12:
            h += 12
        elif 1 <= h <= 6 and not re.search(r"\bam\b|\bmadrugada\b", t):
            h += 12                                       # «a las 3» en una obra es de tarde
        return f"{h:02d}:{mi:02d}", (t[:m.start()] + " " + t[m.end():]).strip()
    return None, t


def _por_dia(t, hoy):
    """«van 3 el jueves y 3 el viernes» → {"2026-12-17": 3, "2026-12-18": 3}. También «jueves 3, viernes 2»."""
    base = datetime.strptime(hoy, "%Y-%m-%d")
    dias = list(re.finditer(rf"\b{_DIA}\b", t))
    if not dias:
        return {}

    def num(trozo, ultimo):
        ns = re.findall(rf"\b{_NUM}\b", trozo)
        if not ns:
            return None
        n = ns[-1] if ultimo else ns[0]
        return int(n) if n.isdigit() else NUMEROS[n]

    def fecha(nombre):
        return (base + timedelta(days=(DIAS[nombre] - base.weekday()) % 7)).strftime("%Y-%m-%d")

    antes, despues, inicio = {}, {}, 0
    for i, m in enumerate(dias):
        fin = dias[i + 1].start() if i + 1 < len(dias) else len(t)
        n_antes = num(t[inicio:m.start()], ultimo=True)
        n_despues = num(t[m.end():fin], ultimo=False)
        if n_antes is not None:
            antes[fecha(m.group(1))] = n_antes
        if n_despues is not None:
            despues[fecha(m.group(1))] = n_despues
        inicio = m.end()
    elegido = antes if len(antes) >= len(despues) else despues
    return elegido if len(dias) >= 2 and len(elegido) >= 2 else {}        # un solo día lo lee la regla de siempre


def interpretar_respuesta(texto, boton=None, hoy=None, esperado=None):
    """`esperado` es la cantidad que habría que cubrir (si se conoce): sirve para distinguir parcial de confirma.

    Intenciones: confirma, niega, no_sabe («no sé»: escala al tiro igual que un no, pero no dice que no hay), parcial,
    ambigua, fuera_de_tema. Además: fecha, hora («a las 10»), cantidad y por_dia («3 el jueves y 3 el viernes»)."""
    hoy = hoy or datetime.now().strftime("%Y-%m-%d")
    salida = {"intencion": "fuera_de_tema", "fecha": None, "cantidad": None, "boton": boton, "relativa": False,
              "hora": None, "por_dia": {}}
    t = _plano(boton or texto)
    # «sí, pero solo en la tarde»: el «solo» es de la hora, no de cuántos van (R7 bloqueante 9)
    t = re.sub(r"\b(solo|solamente) (?=(en la|por la|a la|de la) (tarde|manana)\b|a las\b|desde las\b|despues de las\b)", "", t)
    if boton:
        p = _plano(boton)
        if p in ("cerrado", "quedo en estructura", "si", "dormitorio", "bano", "los dos"):
            salida["intencion"] = "confirma"
            return salida
        if p in ("no todavia", "no", "ya esta cerrado"):
            salida["intencion"] = "niega"
            return salida
        if not re.search(r"\b(no se|si|no|confirm|vienen|llegan?|hay|aprobad|todos|sale|terminamos)\b", p):
            return salida
        # botones de una repregunta («Sí, vienen», «No hay», «No sé»): se leen con las mismas reglas del texto
    if not t:
        return salida
    hora, t = _hora(t)
    t = numeros_en_palabras(t)
    salida["hora"] = hora
    por_dia = _por_dia(t, hoy)
    cantidad = _cantidad(t)
    fecha, relativa = _fecha(t, hoy)
    if not por_dia and cantidad is not None:
        # «el jueves y el viernes vamos los 3»: una misma cantidad para dos o más días nombrados
        nombrados = sorted({_fecha(nombre, hoy)[0] for nombre in DIAS if re.search(rf"\b{nombre}\b", t)})
        if len(nombrados) > 1:
            por_dia = {f: cantidad for f in nombrados}
    if re.search(r"\b(los dos dias|ambos dias|todos los dias|cada dia)\b", t) and cantidad is not None:
        salida["todos_los_dias"] = True                      # «los dos días vamos los 3»: vale para toda la tarea
    if por_dia:
        fecha = min(por_dia)
        cantidad = por_dia[fecha]
        relativa = False
    salida.update(cantidad=cantidad, fecha=fecha, relativa=relativa, por_dia=por_dia)
    if any(re.search(p, t) for p in NO_SABE):
        salida["intencion"] = "no_sabe"
    elif any(re.search(p, t) for p in NEGATIVOS):
        salida["intencion"] = "niega"
    elif any(re.search(p, t) for p in AMBIGUOS):
        salida["intencion"] = "ambigua"
    elif por_dia:
        salida["intencion"] = "parcial" if esperado is not None and min(por_dia.values()) < esperado else "confirma"
    elif cantidad is not None and re.search(r"\b(sacos?|planchas?|unidades?|trabajadores|personas|gente|m2|metros|llegan|"
                                            r"vienen|vamos|van|cajas?|tinetas?|tiras?|maestros?)\b", t):
        salida["intencion"] = "parcial" if esperado is None or cantidad < esperado else "confirma"
    elif cantidad is not None and re.fullmatch(r"(los|las|son|unos|unas|van|hay|llegan|vienen)?\s*\d+(?:[.,]\d+)?", t):
        salida["intencion"] = "parcial" if esperado is None or cantidad < esperado else "confirma"   # «34» a «¿cuántos?»
    elif hora and re.search(_LLEGA_A_LA_HORA, t) and not re.search(r"\bno\b", t):
        salida["intencion"] = "confirma"          # «llegamos a las 10»: vienen, a esa hora
    elif any(re.search(p, t) for p in POSITIVOS):
        # «vamos todos menos uno», «sí, pero solo uno»: no es un sí completo (ESPEC §15.5)
        salida["intencion"] = "parcial" if re.search(PARCIAL, t) else "confirma"
    elif fecha:
        salida["intencion"] = "ambigua"
    else:
        salida["intencion"] = "fuera_de_tema"
    return salida
