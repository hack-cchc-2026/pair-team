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
           "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
           "noventa": 90, "cien": 100}
POSITIVOS_BOTON = {"cerrado", "quedo en estructura", "si", "sí", "confirmo", "vienen"}
NEGATIVOS = [r"\bno hay\b", r"\bnada\b", r"\bno (vienen|llegan|llega|viene|alcanza|alcanzamos|podemos|puedo|tenemos|queda|quedo)\b",
             r"\bno\b.*\b(pedido|pedimos|compramos|compro)\b", r"\brechaz", r"\bimposible\b", r"^no\b", r"\bno se (puede|pudo)\b"]
POSITIVOS = [r"^(si|sí|claro|ok|dale|listo|perfecto|ya)\b", r"\bsi\b", r"\bconfirm", r"\bvienen\b", r"\bquedo (lista|listo|cerrad)",
             r"\bestan? (listo|lista|confirmad)", r"\bcompletos?\b", r"\bllegan?\b", r"\baprob", r"\bcerrad[oa]\b",
             r"\bgracias\b", r"\bconsegui\b", r"\btengo\b", r"\bvamos\b", r"\bpuedo\b", r"\bva a llegar\b",
             r"\bconfirmado\b"]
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
    if re.search(r"\bmanana\b", t):
        return (base + timedelta(days=1)).strftime("%Y-%m-%d"), True
    if re.search(r"\bhoy\b", t):
        return hoy, True
    return None, False


def interpretar_respuesta(texto, boton=None, hoy=None, esperado=None):
    """`esperado` es la cantidad que habría que cubrir (si se conoce): sirve para distinguir parcial de confirma."""
    hoy = hoy or datetime.now().strftime("%Y-%m-%d")
    salida = {"intencion": "fuera_de_tema", "fecha": None, "cantidad": None, "boton": boton, "relativa": False}
    t = _plano(boton or texto)
    if boton:
        p = _plano(boton)
        if p in ("cerrado", "quedo en estructura", "si", "dormitorio", "bano", "los dos"):
            salida["intencion"] = "confirma"
        elif p in ("no todavia", "no", "ya esta cerrado"):
            salida["intencion"] = "niega"
        return salida
    if not t:
        return salida
    cantidad = _cantidad(t)
    fecha, relativa = _fecha(t, hoy)
    salida.update(cantidad=cantidad, fecha=fecha, relativa=relativa)
    if any(re.search(p, t) for p in NEGATIVOS):
        salida["intencion"] = "niega"
    elif any(re.search(p, t) for p in AMBIGUOS):
        salida["intencion"] = "ambigua"
    elif cantidad is not None and re.search(r"\b(sacos?|planchas?|unidades?|trabajadores|personas|gente|m2|metros|llegan|vienen|vamos)\b", t):
        salida["intencion"] = "parcial" if esperado is None or cantidad < esperado else "confirma"
    elif any(re.search(p, t) for p in POSITIVOS):
        salida["intencion"] = "confirma"
    elif fecha:
        salida["intencion"] = "ambigua"
    else:
        salida["intencion"] = "fuera_de_tema"
    return salida
