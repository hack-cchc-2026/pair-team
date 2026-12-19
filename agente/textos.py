"""Lenguaje de la obra. Los mensajes salen de plantillas en código; el modelo solo puede redactar el «por qué»."""
from datetime import datetime

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
PARTIDA = {
    "TAB-EST": ("la estructura del tabique", "la estructura de los tabiques"),
    "TAB-PLA": ("el tabique", "los tabiques"),
    "INS-ELE": ("la canalización eléctrica", "la canalización eléctrica"),
    "INS-SAN": ("la red sanitaria", "la red sanitaria"),
    "CIE": ("el cielo", "los cielos"),
    "PIN-1": ("la primera mano", "la primera mano"),
    "PIN-2": ("la segunda mano", "la segunda mano"),
    "CER": ("la cerámica", "la cerámica"),
    "PUE": ("las puertas", "las puertas"),
    "VEN": ("las ventanas", "las ventanas"),
    "ART": ("los artefactos", "los artefactos"),
}


FEMENINAS = {"TAB-EST", "INS-ELE", "INS-SAN", "PIN-1", "PIN-2", "CER"}
PLURALES = {"PUE", "VEN", "ART"}


def listo(partida_id):
    """«lista», «listo», «listas», «listos» según la partida."""
    base = "list" + ("a" if partida_id in FEMENINAS or partida_id in PLURALES else "o")
    return base + ("s" if partida_id in PLURALES else "")


def nombre_dia(fecha):
    return DIAS[datetime.strptime(fecha, "%Y-%m-%d").weekday()]


def cuando(fecha, hoy):
    """«mañana miércoles», «el jueves»."""
    dia = nombre_dia(fecha)
    delta = (datetime.strptime(fecha, "%Y-%m-%d") - datetime.strptime(hoy, "%Y-%m-%d")).days
    return f"mañana {dia}" if delta == 1 else f"el {dia}"


def para(fecha, hoy):
    dia = nombre_dia(fecha)
    delta = (datetime.strptime(fecha, "%Y-%m-%d") - datetime.strptime(hoy, "%Y-%m-%d")).days
    return f"mañana {dia}" if delta == 1 else f"el {dia}"


def lugar(recinto):
    """Nombre corto de un recinto (fila de recintos): «dormitorio 302», «pasillo del piso 4»."""
    tipo = recinto["tipo"]
    if tipo == "PAS":
        return f"pasillo del piso {recinto['piso']}"
    return {"EST": "estar", "DOR": "dormitorio", "BAN": "baño"}[tipo] + f" {recinto['depto']}"


def unir(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def numero(valor):
    return str(int(valor)) if float(valor).is_integer() else str(valor).replace(".", ",")


def contar(n, singular, plural):
    """«1 capataz», «2 capataces»."""
    return f"{n} {singular if n == 1 else plural}"
