"""Interpretación local para el vocabulario de la semana de ensayo."""
import re
import unicodedata

from .plan import Declaracion, del_dia


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.replace("trescientos uno", "301").replace("trescientos dos", "302")


PISTAS = {
    "tabique_yeso_carton": r"tabiqu|placa|perfiler|estructura|montante",
    "artefactos": r"artefact|lavamanos|wc|sanitario",
    "pintura": r"pintur|pintamos|primera mano|segunda mano|mano de pintura",
    "ceramica": r"ceramic|baldosa", "ventanas": r"ventana", "puertas": r"puerta",
    "instalaciones": r"tuberia|ducto|instalaciones",
}


def restriccion(texto):
    if not re.search(r"falt|agot|se acabo|\bsin\b|no (?:llego|tenemos|hay|queda)|escasez|atraso", texto):
        return None, None
    if re.search(r"no (?:nos )?falt|sin (?:problema|falta|atraso)", texto):
        return None, None
    if "subcontrat" in texto:
        return "subcontrato", None
    if re.search("personal|mano de obra|trabajador|cuadrilla|maestro|gente", texto):
        return "mano_de_obra", None
    if re.search("equipo|herramienta|taladro|maquina|grua|andamio", texto):
        return "equipos", None
    for patron, material in [(r"yeso[ -]?carton|volcanita|planchas|placa", "Yeso cartón"),
                             ("tornillo", "Tornillos"), ("pintura", "Pintura"),
                             ("cemento", "Cemento"), ("perfil", "Perfiles"),
                             ("ceramica", "Cerámica"), ("material", "Material por precisar")]:
        if re.search(patron, texto):
            return "materiales", material
    return None, None


def interpretar(entrada):
    texto = normalizar(entrada.texto)
    causa, material = restriccion(texto)
    opciones = del_dia(entrada.dia, entrada.capataz)
    if entrada.tarea_id:
        opciones = [t for t in opciones if t["id"] == entrada.tarea_id]
    numeros = set(re.findall(r"\b[1-5]0[12]\b", texto))
    if numeros:
        opciones = [t for t in opciones if t["recinto"].split("-")[1] in numeros]
    partidas = [p for p, patron in PISTAS.items() if re.search(patron, texto)]
    if partidas and not (causa and not re.search(r"termin|instal|coloc|list[oa]|monta",texto)):
        opciones = [t for t in opciones if t["partida"] in partidas]
    if len(opciones) != 1 or len(numeros)>1:
        raise ValueError("Confirma el departamento, la partida y el capataz asignado. Envía una tarea por nota.")
    tarea = opciones[0]
    estado = None
    if re.search(r"no (?:se |los |lo |las |la |hemos |pudimos )*(?:inici|empeza|empezo|hicimos|hizo|arranca)|sin iniciar|sin empezar|no se avanzo",texto):
        estado = "no_iniciado"
    elif re.search(r"no (?:se |lo |los |hemos |pudimos )*(?:termin|quedo|instal|mont|complet|coloc|esta listo)|sin terminar|a medias|incomplet|pendiente|\d+\s*%", texto):
        estado = "incompleto"
    elif re.search("solo (?:la )?estructura|solo (?:los )?perfil|sin placa|solo montante", texto):
        estado = "solo_estructura"
    elif "primera mano" in texto:
        estado = "primera_mano"
    elif "segunda mano" in texto:
        estado = "segunda_mano"
    elif re.search(r"\b(terminamos|termine|termino|terminad[oa]s?|completamos|complet[oa]s?|instalad[oa]s?|instalamos|colocad[oa]s?|colocamos|montamos|list[oa]s?|finalizad[oa]s?)\b|a la vista|avanzamos todo", texto):
        estado = tarea["meta"]
    if estado and estado not in tarea["estados"] and estado not in ("incompleto","no_iniciado"):
        raise ValueError("El estado indicado corresponde a otra partida. Revisa la tarea.")
    if not estado and not causa:
        raise ValueError("Indica qué terminaste o qué recurso faltó. Por ejemplo, «Terminamos los tabiques del 302».")
    return Declaracion(tarea_id=tarea["id"], declarado=estado, causa=causa, material=material)
