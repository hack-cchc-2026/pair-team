"""Configuración, panel del agente, proyección de Android y mando de la demo, solo en este computador (127.0.0.1).

    python -m agente.servidor            # vista en http://127.0.0.1:8770 · simulador en /simulador

Rutas:
    GET  / y /obra            configuración de la obra
    GET  /panel               seguimiento del agente
    GET  /simulador           mapa del agente con tres pantallas Android por Wi-Fi
    GET  /estado.json         contrato de MOTOR (agente.lista.estado_para_la_vista), tal cual
    GET  /vista.json?h=…      todo lo que dibujan las pantallas; si la huella no cambió responde {"sin_cambios": true}
    GET  /escenarios.json     la batería de escenarios en vivo, lista para el inyector
    GET  /descargas/cambios_programa.csv | .xml   paquete de cambios aceptados (CSV y XML de MS Project)
    POST /api/{accion}        mando de la demo; exige la cabecera «x-cancha: 1»

La vista solo LEE la base (PRAGMA query_only). Lo que escribe pasa por agente.demo o por las funciones del motor,
igual que un mensaje de WhatsApp real. Nada de esto se expone a internet: el webhook de WhatsApp es otra aplicación.
"""
import csv
import importlib
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import db, demo

RAIZ = Path(__file__).resolve().parents[1]
WEB = RAIZ / "web"
PAGINA = WEB / "cancha.html"
SIMULADOR = WEB / "celulares.html"
ESCENARIOS = RAIZ / "pruebas" / "escenarios_en_vivo" / "escenarios.json"
FORMATO = "%Y-%m-%d %H:%M"
VIVAS = ("abierta", "en_seguimiento", "escalada")   # «vencida» (pasó el día) y «liberada» no están vivas
CANDADO = threading.RLock()          # lecturas y acciones de este proceso no se cruzan (Windows no borra un archivo abierto)
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost", "::1", "testserver"} | {
    h.strip().lower() for h in os.environ.get("HOSTS_VISTA", "").split(",") if h.strip()}   # p. ej. otro nombre del equipo

# ---------------------------------------------------------------- vocabulario de la vista
VARIABLES = [  # (clave, etiqueta, tipo de restricción en la base)
    ("tarea_previa", "Tarea previa", "tarea_previa"),
    ("material", "Material", "material"),
    ("cuadrilla", "Cuadrilla", "mano_obra"),
    ("equipo", "Equipo", "equipo"),
    ("subcontrato", "Subcontrato", "subcontrato"),
    ("protocolo", "Protocolo", "protocolo"),
]
TIPO_A_VARIABLE = {t: v for v, _, t in VARIABLES}
ETIQUETA_VARIABLE = {v: e for v, e, _ in VARIABLES}

RECETA_VARIABLES = {  # ESPEC §3: fórmula, fuente, responsable y tiempo de reacción
    "tarea_previa": {"formula": "Toda predecesora p de T está terminada según el cierre de jornada confirmado. En el plan, esa secuencia deja el frente libre; en una reserva se revisa además que el recinto esté libre ese día.",
                     "fuente": "Cierre de jornada del capataz + dependencias del programa", "responsable": "Capataz de la tarea previa",
                     "reaccion": "Mismo día (se resuelve en el cierre de las 17:00)", "koskela": "Trabajos previos y espacio"},
    "material": {"formula": "stock_disponible(m, D) ≥ requerido(T, m); requerido = ⌈cantidad(T) × consumo_unitario(m)⌉; disponible = bodega + llegadas confirmadas antes de D 07:30 − lo asignado antes en la semana, en orden de fecha.",
                 "fuente": "Receta: APU del presupuesto · Stock: carga semanal de bodega (kárdex) + llegadas y conteos por WhatsApp · Llegadas: órdenes de compra", "responsable": "Bodeguero (y quien gestiona la compra)",
                 "reaccion": "En bodega: mismo día · Por llegar: 1 a 3 días hábiles", "koskela": "Materiales"},
    "cuadrilla": {"formula": "Personas confirmadas para D ≥ dotación mínima de la partida.",
                  "fuente": "Confirmación del capataz en el cierre (y asistencia, si existe)", "responsable": "Capataz de la cuadrilla",
                  "reaccion": "Mismo día", "koskela": "Mano de obra"},
    "equipo": {"formula": "Cada equipo requerido (andamio, elevador, herramienta mayor) está disponible en D y no asignado a otra tarea.",
               "fuente": "Pañol o bodega · contrato de arriendo", "responsable": "Bodeguero o pañol (jefe de terreno si es propio)",
               "reaccion": "Propio: mismo día · Arrendado: 1 a 2 días", "koskela": "Equipos"},
    "subcontrato": {"formula": "Si T la ejecuta un subcontrato, su contacto confirmó gente para D.",
                    "fuente": "Confirmación del contacto del subcontrato", "responsable": "Contacto del subcontrato",
                    "reaccion": "1 día (confirma la tarde anterior)", "koskela": "Mano de obra"},
    "protocolo": {"formula": "Los protocolos o liberaciones que exige la partida están aprobados antes de D 08:00.",
                  "fuente": "Oficina técnica: planilla semanal de protocolos + lo que confirma por WhatsApp", "responsable": "Oficina técnica",
                  "reaccion": "1 día", "koskela": "Información y diseño"},
}

ROL_POR_ID = {
    "PER-JO": "Jefe de obra", "PER-OT": "Oficina técnica", "PER-JT": "Jefe de terreno", "PER-BOD": "Bodeguero",
    "PER-CAP-TAB": "Capataz de tabiquería", "PER-CAP-CIE": "Capataz de cielos", "PER-CAP-PIN": "Capataz de pintura",
    "PER-CAP-SAN": "Capataz sanitario", "PER-CAP-ELE": "Capataz eléctrico", "PER-CAP-CER": "Capataz de cerámica",
    "PER-CAP-CAR": "Capataz de carpintería", "PER-SUB-TAB": "Subcontrato de tabiquería", "PER-SUB-PIN": "Subcontrato de pintura",
    "PER-SUB-SAN": "Subcontrato sanitario", "PER-SUB-ELE": "Subcontrato eléctrico", "PER-SUB-CER": "Subcontrato de cerámica",
    "PER-SUB-CAR": "Subcontrato de carpintería (puertas y ventanas)",
}
ROL_GENERICO = {"jefe_obra": "Jefe de obra", "oficina_tecnica": "Oficina técnica", "jefe_terreno": "Jefe de terreno",
                "bodega": "Bodeguero", "capataz": "Capataz", "contacto_subcontrato": "Subcontrato"}
PREFIJOS_DE_ROL = ("Jefe", "Jefa", "Oficina", "Bodeg", "Capataz", "Subcontrato", "Contacto", "Pañol")

AGENDA = [  # ESPEC §4 · (hora, regla, a quién, qué)
    ("07:00", "reloj", "Cada capataz", "Plan del día, con la reserva si hace falta"),
    ("08:30", "reloj", "Capataz sin respuesta", "«¿Partió la cuadrilla?»"),
    ("17:00", "reloj", "Capataces sin reporte", "Cierre de jornada: «¿Qué se hizo hoy?»"),
    ("17:30", "plazo", "—", "Foto del día: base semanal + lo de hoy por WhatsApp"),
    ("17:45", "plazo", "Capataz sin cierre", "Un recordatorio del cierre"),
    ("18:00", "reloj", "Responsables", "Revisión de la tarde: receta de 6 chequeos"),
    ("18:15", "reloj", "Jefe de terreno", "Lista corta ordenada por impacto"),
    ("18:30", "plazo", "Quien no respondió", "Un recordatorio, como máximo"),
    ("19:00", "plazo", "Jefe de terreno", "Escalamiento de lo no respondido"),
    ("19:30", "reloj", "Capataces y jefe de terreno", "Corte: cada capataz sabe si mañana parte"),
    ("20:00", "silencio", "—", "Silencio hasta las 07:00"),
]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
HORAS_JORNADA = 8
CORTE = "19:30"
ESCALAMIENTO = "19:00"          # ESPEC §15.2: un solo mensaje de escalamiento al día

CATEGORIAS = [  # prefijo de la clave del mensaje → (categoría, título, regla, por qué)
    ("revision", "revision", "Revisión de la tarde", "reloj",
     "A las 18:00 (término de la jornada) ya se sabe qué se hizo hoy y todavía queda margen hasta las 07:30 para reaccionar. "
     "Corre la receta de seis chequeos sobre las tareas de mañana y, según su tiempo de reacción, de los días siguientes. "
     "Agrupa por persona: a cada uno le escribe solo lo suyo, primero a quien puede resolver."),
    ("previa", "revision", "Revisión de la tarde", "reloj",
     "La tarea previa de una tarea de mañana no tiene reporte de hoy: se pregunta al capataz, no se bloquea."),
    ("reserva", "reserva", "Propuso tarea de reserva", "evento",
     "La tarea no puede partir: para que la cuadrilla no pierda el día se propone una reserva de la misma cuadrilla que pasa la misma receta. Decide el capataz."),
    ("reservas", "reserva", "Propuso tarea de reserva", "evento",
     "El responsable dijo que no: la cuadrilla recibe su reserva para que no pierda el día. Decide el capataz."),
    ("lista", "lista", "Lista corta al jefe de terreno", "reloj",
     "A las 18:15 el jefe de terreno recibe lo que está en juego ordenado por impacto: vence antes, sin reserva, menor holgura, más sucesoras, más horas-hombre."),
    ("reintento", "reintento", "Recordatorio", "plazo",
     "Sin respuesta a los 30 minutos (a las 18:30 para la revisión de las 18:00): un recordatorio, uno como máximo."),
    ("escalada", "escalada", "Escaló al jefe de terreno", "plazo",
     "Sin respuesta al cierre de las 18:30: se escala a las 19:00, todo en un solo mensaje al jefe de terreno. Un «no» o un «no sé» se escala al tiro."),
    ("replica", "imagen", "Contrastó con la imagen del recinto", "evento",
     "Lo declarado hoy al 100 % tiene una tarea que depende de ello mañana: se contrasta con la imagen del recinto y, ante una diferencia, primero se le pregunta al capataz. Nunca se le acusa."),
    ("diferencia", "imagen", "Diferencia con la imagen del recinto", "evento",
     "El capataz confirmó la diferencia, o venció su derecho a réplica de 30 minutos: la tarea que depende de ella no puede partir."),
    ("reporte", "reporte", "Registró un aviso de terreno", "evento",
     "Un capataz avisó que algo no partió: se registra la causa, se abre la restricción y se avisa a quien la puede resolver."),
    ("corregir", "lectura", "Leyó de vuelta un reporte", "evento",
     "Lo que reporta el capataz se le lee de vuelta para que lo confirme o lo corrija. Queda como declarado, con hora."),
    ("corregido", "lectura", "Corrigió un reporte", "evento", "El capataz corrigió lo declarado: prevalece la corrección humana."),
    ("repregunta", "lectura", "Repreguntó un reporte ambiguo", "evento",
     "El reporte no dice qué recinto o qué partida: se repregunta con botones antes de anotar."),
    ("cantidad", "lectura", "Pidió la cantidad avanzada", "evento", "El avance parcial se anota en cantidad; el porcentaje lo calcula el código."),
    ("sin_tarea", "lectura", "Pidió precisar el reporte", "evento", "No se encontró la tarea reportada: se pide recinto y partida."),
    ("fuera_de_hoy", "lectura", "Aclaró un reporte de otro día", "evento", "El reporte no corresponde a una tarea de hoy."),
    ("sin_audio", "lectura", "Pidió repetir el reporte", "evento", "La nota llegó vacía o no se entendió."),
    ("liberacion", "liberacion", "Avisó que la tarea quedó liberada", "evento",
     "La restricción se resolvió: se avisa al capataz y no se le vuelve a preguntar."),
    ("levantado", "liberacion", "Registró un bloqueo levantado", "evento", "Una persona con atribución levantó el bloqueo; queda en la bitácora."),
    ("acuse", "respuesta", "Registró una respuesta", "evento", "Cada respuesta se registra con hora y se reevalúa solo lo afectado."),
    ("gracias", "respuesta", "Registró una respuesta", "evento", "Cada respuesta se registra con hora y se reevalúa solo lo afectado."),
    ("gracias_promesa", "respuesta", "Registró una promesa de material", "evento",
     "Una promesa de material queda como «solicitado»: no libera nada hasta que llegue o bodega la confirme."),
    ("promesa", "respuesta", "Informó una promesa de material", "evento", "Se calcula cuánto cubriría la promesa si se cumple."),
    ("aclarar", "respuesta", "Repreguntó", "evento", "La respuesta no alcanzaba para decidir: se vuelve a preguntar, sin liberar nada."),
    ("previa_no_lista", "respuesta", "Bloqueó por tarea previa no lista", "evento", "El capataz dijo que la tarea previa no está lista."),
    ("homologacion_respuesta", "respuesta", "Anotó la equivalencia confirmada", "evento",
     "La equivalencia de un código la propone el agente y la confirma oficina técnica, una sola vez: desde ahí el código "
     "se cruza solo en el stock y no se vuelve a preguntar."),
    ("stock_ok", "respuesta", "Anotó el conteo de bodega", "evento",
     "Un conteo físico de bodega manda sobre el stock del ERP por 24 horas: el ERP puede venir con guías atrasadas."),
    ("conteo", "revision", "Pidió un conteo a bodega", "reloj",
     "El stock del ERP no alcanza para estar seguro (descuadre o guía atrasada): se le pide a bodega contar, dentro "
     "del mensaje de las 18:00."),
    ("dia", "respuesta", "Preguntó por el otro día de la tarea", "evento",
     "La tarea dura más de un día: lo confirmado para un día no vale para el siguiente. Se pregunta por ese día, con "
     "botones, y la respuesta se anota solo para ese día."),
    ("asistencia", "revision", "Preguntó cuántos vienen", "reloj",
     "La cuadrilla de mañana se confirma la tarde anterior: si falta el dato de asistencia, se le pregunta al capataz "
     "cuántos van."),
    ("consulta", "consulta", "Respondió una consulta", "evento", "Respondió con los datos de la base, citando la fuente."),
    ("solicitud", "consulta", "Registró una solicitud", "evento", "Lo que cambia el compromiso lo decide una persona: queda como propuesta."),
    ("cierre", "cierre", "Cierre de jornada", "reloj",
     "A las 17:00 cada capataz cuenta qué se hizo hoy: es el dato de entrada del chequeo «tarea previa» de mañana."),
    ("cierre_recordatorio", "cierre", "Recordó el cierre", "plazo",
     "A las 17:45, solo a quien no reportó a las 17:00: un recordatorio, uno como máximo. El cierre es el dato de entrada "
     "del chequeo «tarea previa» de mañana."),
    ("respaldo", "respuesta", "Acusó recibo de un mensaje suelto", "evento",
     "El mensaje no respondía una pregunta abierta: se acusa recibo y se ofrece ayuda, sin cambiar nada del plan."),
    ("reserva_aceptada", "reserva", "Confirmó la reserva aceptada", "evento",
     "Una persona aceptó la reserva: queda en el plan de mañana, en el registro semanal y en el paquete para el programa."),
    ("decision_reserva", "corte", "Corte de las 19:30", "reloj",
     "A las 19:30 cada capataz sabe si mañana parte; si no parte, recibe su reserva para decidirla con un botón."),
    ("plan", "plan", "Plan del día", "reloj", "A las 07:00 cada capataz recibe su plan del día, con la reserva si hace falta."),
    ("corte", "corte", "Corte de las 19:30", "reloj", "A las 19:30 cada capataz sabe si mañana parte; al jefe de terreno solo le llega lo abierto."),
    ("semana", "semana", "PPC de la semana", "reloj", "El viernes a las 17:00: PPC de la semana, causas y horas de cuadrilla protegidas."),
    ("ppc", "semana", "PPC de la semana", "reloj",
     "El viernes a las 17:00: PPC de la semana al jefe de obra y al jefe de terreno, con las causas, las horas de cuadrilla "
     "protegidas por las reservas y las destrabadas por una respuesta."),
    ("partio", "plan", "Preguntó si partió la cuadrilla", "reloj", "08:30: solo si falta la respuesta del plan del día."),
    ("bolsa", "reserva", "Propuso trabajo de la bolsa", "reloj",
     "En el corte de las 19:30, a la cuadrilla con menos de media jornada de carga mañana se le propone trabajo de la "
     "bolsa de reservas, con la misma regla de la reserva. Decide el capataz con un botón."),
    ("bolsa_ok", "reserva", "Anotó el trabajo de la bolsa", "evento",
     "El capataz tomó el trabajo de la bolsa: entra al plan de mañana y al paquete para el programa."),
    ("bolsa_no", "reserva", "Anotó que no toma la bolsa", "evento",
     "El capataz no tomó el trabajo de la bolsa: queda anotado y el jefe de terreno lo ve en el corte."),
    ("bolsa_ya", "respuesta", "Avisó que la propuesta ya estaba decidida", "evento",
     "La propuesta de la bolsa ya se había decidido: no se cambia por un botón tardío."),
    ("llegada", "respuesta", "Avisó una llegada de material", "evento",
     "Llegó material que destraba una tarea: se avisa al capataz; la nueva fecha la decide el jefe de terreno."),
    ("vieja", "respuesta", "Aclaró que esa pregunta ya estaba contestada", "evento",
     "Un botón de una pregunta ya contestada no cambia nada: se le dice al capataz y se le pide escribir si algo cambió."),
    ("ya_anotado", "respuesta", "Acusó recibo de una confirmación repetida", "evento",
     "La confirmación ya estaba anotada: se acusa recibo sin cambiar nada."),
    ("vacio", "lectura", "Pidió repetir un mensaje vacío", "evento", "El mensaje llegó vacío: se pide de nuevo, sin anotar nada."),
    ("frescura", "datos", "Pidió un dato que estaba viejo", "plazo",
     "Las bases (programa, bodega, órdenes de compra y protocolos) llegan una vez por semana; lo de cada día llega por "
     "WhatsApp. A las 17:30 se arma la foto del día; si una carga semanal tiene más de 8 días, se le pide a su "
     "responsable en el mensaje de las 18:00."),
    ("homologacion", "datos", "Pidió confirmar una equivalencia de códigos", "reloj",
     "En la revisión de las 18:00, oficina técnica confirma una sola vez que el código del ERP es el material de la "
     "receta. Mientras no lo confirme, ese stock no se usa."),
    ("stock_sospechoso", "datos", "Pidió un conteo por stock sospechoso", "evento",
     "El stock del sistema no calza con lo que se movió: se pide contar en bodega antes de usar ese número."),
    ("receta", "datos", "Pidió la receta de materiales de una partida", "evento",
     "Sin receta de materiales no se puede revisar el material: la tarea queda «por confirmar» y se le pide a oficina técnica."),
    ("clima", "escalada", "Pasó un aviso de clima al jefe de terreno", "evento",
     "El clima no es una variable de la receta: si un capataz avisa lluvia o viento, se le pasa al jefe de terreno y en el "
     "cierre queda como causa."),
    ("ausencia_jt", "escalada", "Avisó una ausencia al jefe de terreno", "evento",
     "Un capataz avisó que falta gente: se recalcula cuántos van ese día y decide el jefe de terreno."),
    ("ausencia_ok", "respuesta", "Anotó una ausencia", "evento",
     "Un capataz avisó que falta gente: se recalcula cuántos van ese día y decide el jefe de terreno."),
    ("problema", "plan", "Preguntó qué pasó al partir", "evento",
     "El capataz dijo que hay un problema al partir: se pide en una frase para pasárselo al jefe de terreno."),
    ("problema_jt", "escalada", "Avisó un problema al partir", "evento",
     "Un problema al partir se le pasa al jefe de terreno con la causa probable; decide él."),
    ("problema_ok", "respuesta", "Anotó un problema al partir", "evento",
     "Un problema al partir se le pasa al jefe de terreno con la causa probable; decide él."),
    ("retracta_jt", "escalada", "Avisó que una confirmación cambió", "evento",
     "Alguien puso una condición a lo que había confirmado: la tarea vuelve a quedar en riesgo y decide el jefe de terreno."),
    ("retracta_cap", "respuesta", "Avisó al capataz que una confirmación cambió", "evento",
     "Alguien puso una condición a lo que había confirmado: la tarea vuelve a quedar en riesgo hasta aclararlo."),
    ("retracta_ok", "respuesta", "Anotó el cambio de una confirmación", "evento",
     "Alguien puso una condición a lo que había confirmado: la tarea vuelve a quedar en riesgo hasta aclararlo."),
    ("sin_otra", "reserva", "Avisó que no queda otra reserva", "evento",
     "No queda otra tarea de reserva que pase la receta: decide el jefe de terreno."),
    ("sin_otra_jt", "escalada", "Avisó que la cuadrilla puede quedar sin tarea", "evento",
     "El capataz no tomó la reserva y no queda otra que pase la receta: decide el jefe de terreno."),
    ("sin_permiso", "respuesta", "No anotó una reserva ajena", "evento",
     "Una reserva la decide el capataz de esa cuadrilla o el jefe de terreno; nadie más."),
    ("reprogramada", "cambio", "Avisó una tarea reprogramada", "evento",
     "Una persona movió una tarea: se le avisa al capataz y queda en el plan y en el paquete de cambios al programa."),
    ("resuelta_tras_escalar", "liberacion", "Avisó que lo escalado se resolvió", "evento",
     "Si algo que se escaló al jefe de terreno se resuelve después, se le avisa para que no lo siga persiguiendo."),
]
BITACORA_A_CATEGORIA = {"escalamiento": "escalada", "recordatorio": "reintento", "ppc": "semana", "frescura": "datos",
                        "verificacion": "imagen", "imagen": "imagen", "reporte": "reporte", "respuesta": "respuesta",
                        "plan_dia": "plan", "partio": "plan", "recordatorio_cierre": "cierre", "conteo": "respuesta",
                        "reevaluacion": "revision"}


TOKENS_HUMANOS = {"plan_de_manana": "plan de mañana", "registro_last_planner": "registro Last Planner", "bitacora": "bitácora",
                  "cambios_programa": "paquete para el programa"}


def _sin_referencias(texto):
    """Las referencias internas («ESPEC §4») y los nombres de tablas no se muestran al jurado."""
    texto = re.sub(r"\s*\((?:ver )?ESPEC[^)]*\)", "", texto or "").replace("ESPEC ", "").strip()
    for k, v in TOKENS_HUMANOS.items():
        texto = re.sub(rf"\b{k}\b", v, texto)
    return texto


CATEGORIA_DEFECTO = ("mensaje", "Mensaje", "evento", "El agente respondió a lo que entró.")


# ---------------------------------------------------------------- utilidades
def _dt(texto):
    return datetime.strptime(texto[:16], FORMATO)


def _hora(texto):
    return (texto or "")[11:16]


def _fecha_larga(fecha):
    d = datetime.strptime(fecha[:10], "%Y-%m-%d")
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def _dia(fecha):
    return DIAS[datetime.strptime(fecha[:10], "%Y-%m-%d").weekday()]


def _sumar(fecha, dias):
    return (datetime.strptime(fecha, "%Y-%m-%d") + timedelta(days=dias)).strftime("%Y-%m-%d")


def _habil_siguiente(fecha):
    f = _sumar(fecha, 1)
    while datetime.strptime(f, "%Y-%m-%d").weekday() == 6:
        f = _sumar(f, 1)
    return f


def _habil_anterior(fecha):
    f = _sumar(fecha, -1)
    while datetime.strptime(f, "%Y-%m-%d").weekday() == 6:
        f = _sumar(f, -1)
    return f


def _tablas(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}


def _columnas(c, tabla):
    return {r[1] for r in c.execute(f"PRAGMA table_info({tabla})")}


def _filas(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def _ajuste(c, clave, defecto=None):
    try:
        f = c.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
        return f[0] if f else defecto
    except sqlite3.Error:
        return defecto


def _num(v):
    if v is None:
        return "—"
    v = float(v)
    return str(int(v)) if v.is_integer() else f"{v:.1f}".replace(".", ",")


def _motor(modulo, funcion):
    """Una función del motor si existe (MOTOR-A/B la publican en el contrato); si no, None."""
    try:
        m = importlib.import_module(f"agente.{modulo}")
    except Exception:
        return None
    return getattr(m, funcion, None)


@contextmanager
def _lectura():
    """Conexión de solo lectura (query_only): la vista nunca escribe en la base."""
    ruta = db.ruta_db()
    if not ruta.exists():
        raise FileNotFoundError("Falta la base. Reinicia la demo.")
    con = sqlite3.connect(ruta, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        yield con
    finally:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        con.close()


# ---------------------------------------------------------------- personas por rol
class Roles:
    def __init__(self, c):
        self.personas = {p["id"]: p for p in _filas(c, "SELECT * FROM personas")}
        self.etiqueta = {}
        for pid, p in self.personas.items():
            nombre = (p.get("nombre") or "").strip()
            if nombre.startswith(PREFIJOS_DE_ROL):
                self.etiqueta[pid] = nombre
            else:
                self.etiqueta[pid] = ROL_POR_ID.get(pid) or ROL_GENERICO.get(p.get("rol"), "Persona")
        reemplazos = {}
        for pid, p in self.personas.items():
            nombre = (p.get("nombre") or "").strip()
            if nombre and not nombre.startswith(PREFIJOS_DE_ROL):
                reemplazos[nombre] = self.etiqueta[pid]
        completos = sorted(reemplazos, key=len, reverse=True)
        primeros = {}
        for nombre in completos:
            primeros.setdefault(nombre.split()[0], reemplazos[nombre])
        self._completos = [(re.compile(r"\b" + re.escape(n) + r"\b"), reemplazos[n]) for n in completos]
        self._primeros = [(re.compile(r"\b" + re.escape(n) + r"\b"), e) for n, e in primeros.items()]

    def de(self, pid):
        return self.etiqueta.get(pid) or ROL_POR_ID.get(pid) or (pid or "—")

    def limpiar(self, texto):
        """Cambia nombres de personas por su rol (solo para mostrar)."""
        if not texto:
            return texto or ""
        for patron, etiqueta in self._completos + self._primeros:
            def cambio(m, etiqueta=etiqueta):
                antes = texto_actual[max(0, m.start() - 2):m.start()]
                inicio = m.start() == 0 or antes in (". ", "\n", ": ") or texto_actual[max(0, m.start() - 1):m.start()] in ("\n", "«", "(")
                e = etiqueta if inicio else etiqueta[0].lower() + etiqueta[1:]
                return e
            texto_actual = texto
            texto = patron.sub(cambio, texto)
        texto = re.sub(r"\b([Aa]) (jefe|capataz|bodeguero|subcontrato|oficina)\b", lambda m: ("Al" if m[1] == "A" else "al") + " " + m[2], texto)
        texto = re.sub(r"\bde (jefe|capataz|bodeguero|subcontrato)\b", r"del \1", texto)
        # Contracciones (= avisos.de del motor): textos guardados antes de esa regla, como el detalle de una restricción.
        texto = re.sub(r"\bDe el\b", "Del", texto)
        texto = re.sub(r"\bde el\b", "del", texto)
        texto = re.sub(r"\ba el\b", "al", texto)
        return _sin_referencias(texto) if "ESPEC" in texto else texto


# ---------------------------------------------------------------- tareas, plan y datos
def _tareas(c):
    return {t["id"]: t for t in _filas(c, """
        SELECT t.*, cu.empresa_id, cu.capataz_id, cu.nombre AS cuadrilla_nombre, cu.trabajadores, cu.especialidad,
               p.nombre AS partida_nombre, p.unidad, p.rendimiento_dia, p.verificable_imagen, e.tipo AS empresa_tipo,
               e.nombre AS empresa_nombre, r.piso, r.depto, r.tipo AS recinto_tipo
          FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id JOIN partidas p ON p.id=t.partida_id
          JOIN empresas e ON e.id=cu.empresa_id JOIN recintos r ON r.id=t.recinto_id""")}


def _lugar(t):
    tipo = t.get("recinto_tipo")
    if tipo == "PAS":
        return f"pasillo del piso {t.get('piso')}"
    return {"EST": "estar", "DOR": "dormitorio", "BAN": "baño"}.get(tipo, "recinto") + f" {t.get('depto') or ''}".rstrip()


def _desc(c, t):
    try:
        from . import avisos
        d = avisos.descripcion(c, t["id"])
    except Exception:
        d = f"{t.get('partida_nombre', '')} · {_lugar(t)}"
    return d[0].upper() + d[1:] if d else t["id"]


def _dependencias(c):
    previas, sucesoras = defaultdict(list), defaultdict(list)
    for d in c.execute("SELECT * FROM dependencias"):
        previas[d["tarea_id"]].append(d["depende_de"])
        sucesoras[d["depende_de"]].append(d["tarea_id"])
    return previas, sucesoras


def _declaraciones(c, ahora):
    """Última declaración visible de cada tarea: {tarea: {pct, hora, persona, reporte, causa, fecha}}."""
    salida = {}
    for f in c.execute("""SELECT rt.*, r.fecha_hora, r.persona_id, r.transcripcion FROM reporte_tarea rt
                            JOIN reportes r ON r.id=rt.reporte_id WHERE r.fecha_hora<=? ORDER BY r.fecha_hora, r.id""", (ahora,)):
        salida[f["tarea_id"]] = {"pct": f["avance_declarado_pct"], "hora": f["fecha_hora"], "persona": f["persona_id"],
                                 "reporte": f["reporte_id"], "causa": f["causa"], "fecha": f["fecha_hora"][:10],
                                 "texto": f["transcripcion"]}
    return salida


def _verificaciones(c, ahora):
    salida = {}
    for v in c.execute("SELECT * FROM verificaciones WHERE creada<=? ORDER BY creada, id", (ahora,)):
        salida[v["tarea_id"]] = dict(v)
    return salida


def _restricciones(c):
    return _filas(c, "SELECT * FROM restricciones ORDER BY id")


def _flujo_material(c, tareas, desde, hasta):
    """Mismo cálculo que motor.revisar_recetas: se consume en orden de fecha y se reserva según el plan."""
    stock = {m["id"]: m for m in _filas(c, "SELECT * FROM materiales")}
    # STOCK (ronda 5): la base es el stock esperado (`stock.disponible`: carga semanal + recepciones y conteos por
    # WhatsApp). Un pedido que ya llegó queda «recibido» y como recepción: no se suma otra vez como llegada.
    estados_llegada = "('confirmado','recibido')"
    try:
        from .stock import disponible
        for mid, m in stock.items():
            m["stock"] = disponible(c, mid)[0]
        estados_llegada = "('confirmado')"
    except Exception:
        pass
    llegadas = defaultdict(list)
    for p in c.execute(f"SELECT * FROM pedidos WHERE estado IN {estados_llegada}"):
        llegadas[p["material_id"]].append((p["fecha_llegada"], p["cantidad"], p["id"], p["estado"]))
    recetas = defaultdict(list)
    for r in c.execute("SELECT * FROM receta_material"):
        recetas[r["partida_id"]].append((r["material_id"], r["cantidad_por_unidad"]))
    consumido = defaultdict(float)
    salida = {}
    ventana = sorted((t for t in tareas.values() if desde <= t["fecha_inicio"] <= hasta
                      and t["estado"] not in ("en_ejecucion", "cumplida", "desviada")),
                     key=lambda t: (t["fecha_inicio"], t["id"]))
    for t in ventana:
        filas = []
        for material, por_unidad in recetas.get(t["partida_id"], []):
            n = math.ceil(t["cantidad"] * por_unidad - 1e-9)
            llega = [(f, q, i, e) for f, q, i, e in llegadas[material] if f <= t["fecha_inicio"]]
            quedan = stock[material]["stock"] + sum(q for _, q, _, _ in llega) - consumido[material]
            filas.append({"material": material, "nombre": stock[material]["nombre"], "unidad": stock[material]["unidad"],
                          "consumo": por_unidad, "requerido": n, "en_bodega": stock[material]["stock"],
                          "llegadas": [{"pedido": i, "cantidad": q, "fecha": f, "estado": e} for f, q, i, e in llega],
                          "asignado_antes": round(consumido[material], 2), "disponible": round(max(quedan, 0), 2),
                          "alcanza": n <= quedan + 1e-9})
            usado = n if n <= quedan + 1e-9 else max(quedan, 0)
            if usado > 0:
                consumido[material] += usado
        salida[t["id"]] = filas
    return salida


def _es_respuesta_de_homologacion(c, m):
    """Un mensaje del agente puede llevar dos preguntas: la de la restricción y la de un código nuevo del ERP
    (ajustes homologacion_msg:{mensaje} = HOM-xxx). Los botones de ese mensaje son los de la equivalencia
    («Sí, es el mismo» / «No»): esa respuesta no contesta la restricción."""
    clave = m["clave"] or ""
    if not clave.startswith("resp:"):
        return False
    if not c.execute("SELECT 1 FROM ajustes WHERE clave=?", ("homologacion_msg:" + clave[5:],)).fetchone():
        return False
    try:
        from .fuentes import BOTONES_HOMOLOGACION
    except Exception:
        BOTONES_HOMOLOGACION = ["Sí, es el mismo", "No"]
    texto = (m["texto"] or "").lower()
    return bool(m["boton"] and m["boton"] in BOTONES_HOMOLOGACION) or "es el mismo" in texto or "es la misma" in texto


def _ultima_respuesta(c, restriccion_id):
    """La última respuesta a la pregunta de esa restricción (nunca la de una equivalencia que viajó en el mismo mensaje)."""
    for f in c.execute("SELECT * FROM mensajes WHERE restriccion_id=? AND direccion='entrante' ORDER BY id DESC",
                       (restriccion_id,)).fetchall():
        if not _es_respuesta_de_homologacion(c, f):
            return dict(f)
    return None


def _primera_pregunta(c, restriccion_id, responsable_id=None):
    """La primera pregunta al responsable; si no hay, el primer mensaje del agente sobre esa restricción."""
    f = c.execute("SELECT * FROM mensajes WHERE restriccion_id=? AND direccion='saliente' ORDER BY (persona_id=?) DESC, id LIMIT 1",
                  (restriccion_id, responsable_id or "")).fetchone()
    return dict(f) if f else None


def _plazo(t, tipo, hoy):
    """Plazo de una restricción: el corte (19:30) del día hábil anterior al inicio de la tarea (ESPEC §4).

    Si MOTOR publica su propio plazo en la restricción, manda el del motor."""
    dia = _habil_anterior(t["fecha_inicio"])
    if dia < hoy:
        dia = hoy
    return f"{dia} {CORTE}"


def _unidad(unidad, cantidad):
    """«18 sacos», «4 planchas», «1 tineta»; las abreviadas (kg, m2, ml, un) no cambian."""
    u = str(unidad or "")
    try:
        uno = abs(float(cantidad) - 1) < 1e-9
    except (TypeError, ValueError):
        uno = False
    return u if uno or not u or u[-1] not in "aeiou" else u + "s"


def _chequeos(c, t, ctx):
    """Los seis chequeos de una tarea, con valor, fuente y hora de cada variable."""
    hoy, ahora = ctx["hoy"], ctx["ahora"]
    roles = ctx["roles"]
    abiertas = defaultdict(list)
    for r in ctx["restricciones"]:
        if r["tarea_id"] == t["id"]:
            abiertas[TIPO_A_VARIABLE.get(r["tipo"], r["tipo"])].append(r)
    salida = []

    def estado_por_restriccion(var):
        rs = abiertas.get(var, [])
        vivas = [r for r in rs if r["estado"] in VIVAS]
        if vivas:
            r = vivas[-1]
            definitiva = r["estado"] == "escalada" or r["origen"] in ("reporte", "verificacion") or ahora >= f"{hoy} {CORTE}"
            return ("falla" if definitiva else "espera"), r
        if rs:
            return "ok", rs[-1]
        return None, None

    # 1. Tarea previa
    previas = ctx["previas"].get(t["id"], [])
    if not previas:
        estado, valor = "na", "Sin tarea previa en el plan."  # igual que el motor: no aplica
        fuente, hora = "Dependencias del programa", None
    else:
        partes, estado, hora = [], "ok", None
        for pid in previas:
            p = ctx["tareas"].get(pid)
            if not p:
                continue
            decl = ctx["declaraciones"].get(pid)
            verif = ctx["verificaciones"].get(pid)
            txt = f"{pid} ({_desc(c, p).lower()}): "
            if p["estado"] == "cumplida":
                txt += "terminada"
            elif decl and decl["pct"] >= 100:
                txt += f"declarada 100 % a las {_hora(decl['hora'])} por {roles.de(decl['persona']).lower()}"
                hora = decl["hora"]
                if verif:
                    txt += f" · imagen del recinto: {verif['estado'].replace('_', ' ')}"
                    if verif["estado"] == "con_diferencia" and estado == "ok":
                        estado = "espera"
            elif decl:
                txt += f"declarada al {decl['pct']} % a las {_hora(decl['hora'])}"
                hora = decl["hora"]
                estado = "falla" if decl.get("causa") else ("espera" if estado == "ok" else estado)
                if p["estado"] == "bloqueada":
                    txt += " · está bloqueada"
                    estado = "falla"
            elif p["estado"] == "bloqueada":
                txt += "bloqueada"
                estado = "falla"
            elif p["fecha_inicio"] >= t["fecha_inicio"]:
                txt += f"programada {_dia(p['fecha_inicio'])}"
            elif p["fecha_inicio"] > hoy:
                # Previa de un día que todavía no llega: el plan la tiene; se confirma en su cierre (igual que el motor).
                txt += f"programada {_dia(p['fecha_inicio'])}: se confirma en su cierre de jornada"
            else:
                txt += "sin reporte de hoy"
                if estado == "ok":
                    estado = "sin_dato"
            partes.append(txt)
        valor = "; ".join(partes)
        fuente = "Cierre de jornada del capataz + dependencias del programa"
    if t["id"] in ctx["arrastre"] and estado == "ok":
        estado = "espera"
        valor += " · su tarea previa tiene una restricción (arrastre)"
    e2, r = estado_por_restriccion("tarea_previa")
    # Una previa bloqueada es «falla»: la espera de la restricción de arrastre no la tapa (ESPEC §15.3).
    if e2 == "falla" or (e2 == "espera" and estado != "falla"):
        estado = e2
    salida.append(_chequeo("tarea_previa", estado, valor, fuente, hora, r, roles, c))

    # 2. Material
    filas = ctx["material"].get(t["id"])
    if filas is None:
        estado, valor, fuente, hora = "na", "Tarea fuera de la ventana de revisión.", "—", None
    elif not filas:
        estado, valor, fuente, hora = "na", "La receta de la partida no consume material de bodega.", "Receta (APU)", None
    else:
        estado = "ok" if all(f["alcanza"] for f in filas) else "falla"
        partes = []
        des = (ctx.get("desglose") or {}).get("datos", {}).get(t["id"]) or {}
        texto_des = (ctx.get("desglose") or {}).get("texto")
        if des and texto_des:
            # Manda el motor (§17.1): stock esperado comprometido en orden de fecha; una tarea bloqueada retiene lo suyo.
            alcanza_todo = True
            for f in filas:
                d = des.get(f["material"])
                if not d:
                    continue
                alcanza = d["necesita"] <= d["libres"] + 1e-9
                alcanza_todo = alcanza_todo and alcanza
                f.update({"requerido": d["necesita"], "disponible": round(d["libres"], 2), "alcanza": alcanza,
                          "en_bodega": d["stock"], "desglose": texto_des(d),
                          "comprometido_antes": [{"tarea": x["tarea_id"], "fecha": x["fecha"], "cantidad": x["cantidad"],
                                                  "bloqueada": bool(x.get("bloqueada"))} for x in d["antes"] if x["cantidad"] > 1e-9]})
                antes = [x for x in d["antes"] if x["cantidad"] > 1e-9]
                if alcanza and len(antes) > 2:
                    # Alcanza de sobra: el desglose va resumido (el completo queda en «detalle»).
                    llegan = f" + {_num(d['llegan'])} que llegan" if d.get("llegan") else ""
                    cuenta = (f"{_num(d['stock'])} en bodega{llegan} − {_num(sum(x['cantidad'] for x in antes))} para "
                              f"{len(antes)} tareas anteriores = {_num(d['libres'])} para el {_dia(d['fecha'])}")
                else:
                    cuenta = texto_des(d)
                partes.append(f"{f['nombre']}: requiere {_num(d['necesita'])} {_unidad(f['unidad'], d['necesita'])} (= ⌈{_num(t['cantidad'])} × "
                              f"{str(f['consumo']).replace('.', ',')}⌉) · {cuenta}"
                              + ("" if alcanza else f": faltan {_num(d['necesita'] - d['libres'])}"))
            estado = "ok" if alcanza_todo else "falla"
        else:
            for f in filas:
                ll = " + ".join(f"{_num(x['cantidad'])} {x['pedido']} ({x['estado']}, {_dia(x['fecha'])} {x['fecha'][8:10]})" for x in f["llegadas"])
                partes.append(f"{f['nombre']}: requiere {_num(f['requerido'])} {_unidad(f['unidad'], f['requerido'])} (= ⌈{_num(t['cantidad'])} × {str(f['consumo']).replace('.', ',')}⌉) · "
                              f"{_num(f['en_bodega'])} en bodega" + (f" + {ll}" if ll else "")
                              + (f" − {_num(f['asignado_antes'])} comprometidos antes" if f["asignado_antes"] else "")
                              + f" = {_num(f['disponible'])} libres")
        valor = "; ".join(partes)
        fuente = f"Bodega (kárdex) y órdenes de compra · {_carga_txt(ctx['cargas'].get('stock'))}"
        hora = ctx["cargas"].get("stock") or ctx["foto_dia"]
        e2, r = estado_por_restriccion("material")
        if e2 == "espera":
            estado = "espera"
        elif e2 == "falla":
            estado = "falla"
        elif e2 == "ok" and estado == "falla":
            estado = "espera"      # liberada por una persona, pero los datos aún no cuadran: se vigila
    if filas is not None:
        _, r = estado_por_restriccion("material")
    else:
        r = None
    salida.append(_chequeo("material", estado, valor, fuente, hora, r, roles, c, detalle=filas))

    # 3. Cuadrilla
    a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?", (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
    if not a:
        estado, valor = "sin_dato", f"Sin confirmación para el {_dia(t['fecha_inicio'])}: se le pregunta al capataz (dotación mínima {t['trabajadores']})."
    elif a["confirmados"] >= a["requeridos"]:
        estado, valor = "ok", f"{a['confirmados']} de {a['requeridos']} trabajadores confirmados (dotación mínima {a['requeridos']})."
    else:
        estado, valor = "falla", f"{a['confirmados']} de {a['requeridos']} trabajadores confirmados: faltan {a['requeridos'] - a['confirmados']}."
    e2, r = estado_por_restriccion("cuadrilla")
    if e2 in ("espera", "falla"):
        estado = e2
    salida.append(_chequeo("cuadrilla", estado, valor, "Confirmación del capataz en el cierre de jornada", None, r, roles, c))

    # 4. Equipo y 6. Protocolo (según la receta de la partida)
    reqs = _filas(c, "SELECT * FROM receta_requisito WHERE partida_id=?", (t["partida_id"],))
    equipos = [q for q in reqs if q["tipo"] == "equipo"]
    if not equipos:
        estado, valor = "na", "La partida no exige equipo mayor."
    else:
        partes, estado = [], "ok"
        for q in equipos:
            eq = c.execute("SELECT * FROM equipos WHERE id=?", (q["referencia"],)).fetchone()
            d = c.execute("SELECT * FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?", (q["referencia"], t["fecha_inicio"])).fetchone()
            nombre = eq["nombre"] if eq else q["referencia"]
            if not d:
                partes.append(f"{nombre}: sin dato para el {_dia(t['fecha_inicio'])}")
                estado = "sin_dato" if estado == "ok" else estado
            elif d["disponibles"] < 1:
                partes.append(f"{nombre}: 0 disponibles el {_dia(t['fecha_inicio'])}" + (f" ({d['nota']})" if d["nota"] else ""))
                estado = "falla"
            else:
                partes.append(f"{nombre}: {d['disponibles']} disponibles el {_dia(t['fecha_inicio'])}")
        valor = "; ".join(partes)
    e2, r = estado_por_restriccion("equipo")
    if e2 in ("espera", "falla"):
        estado = e2
    salida.append(_chequeo("equipo", estado, valor, "Pañol o bodega · contrato de arriendo", None, r, roles, c))

    # 5. Subcontrato
    if t.get("empresa_tipo") != "subcontrato":
        estado, valor = "na", "La ejecuta la constructora con su gente."
    else:
        cf = c.execute("SELECT * FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?", (t["empresa_id"], t["fecha_inicio"])).fetchone()
        # R9 (CONVERSACION): «sí, pero sin las ventanas» confirma tarea por tarea en ajustes; manda sobre la de empresa y día
        por_tarea = _ajuste(c, f"subcontrato_tarea:{t['id']}:{t['fecha_inicio']}")
        if por_tarea == "confirmado":
            estado, valor = "ok", f"{t['empresa_nombre']}: confirmó esta tarea para el {_dia(t['fecha_inicio'])}."
        elif por_tarea == "no":
            estado, valor = "falla", f"{t['empresa_nombre']}: confirmó solo una parte; esta tarea no viene el {_dia(t['fecha_inicio'])}."
        elif not cf:
            estado, valor = "sin_dato", f"{t['empresa_nombre']}: sin confirmación para el {_dia(t['fecha_inicio'])}."
        elif cf["estado"] == "confirmado":
            estado, valor = "ok", f"{t['empresa_nombre']}: confirmó gente para el {_dia(t['fecha_inicio'])}."
        elif cf["estado"] == "rechazado":
            estado, valor = "falla", f"{t['empresa_nombre']}: avisó que no viene el {_dia(t['fecha_inicio'])}."
        else:
            estado, valor = "falla", f"{t['empresa_nombre']}: sin respuesta para el {_dia(t['fecha_inicio'])}."
    e2, r = estado_por_restriccion("subcontrato")
    if e2 in ("espera", "falla"):
        estado = e2
    salida.append(_chequeo("subcontrato", estado, valor, "Confirmación del contacto del subcontrato", None, r, roles, c))

    protos = [q for q in reqs if q["tipo"] == "protocolo"]
    if not protos:
        estado, valor, hora = "na", "La partida no exige protocolo previo.", None
    else:
        partes, estado, hora = [], "ok", None
        for q in protos:
            p = c.execute("SELECT * FROM protocolos WHERE recinto_id=? AND tipo=?", (t["recinto_id"], q["referencia"])).fetchone()
            nombre = q["referencia"].replace("_", " ")
            if not p:
                partes.append(f"Protocolo de {nombre}: sin registro")
                estado = "sin_dato"
            elif p["estado"] == "aprobado":
                partes.append(f"Protocolo de {nombre} ({p['id']}): aprobado" + (f" el {p['fecha']}" if p["fecha"] else ""))
            else:
                partes.append(f"Protocolo de {nombre} ({p['id']}): {p['estado']}")
                estado = "falla"
        valor = "; ".join(partes)
    e2, r = estado_por_restriccion("protocolo")
    if e2 in ("espera", "falla"):
        estado = e2
    salida.append(_chequeo("protocolo", estado, valor, f"Oficina técnica · planilla de protocolos · {_carga_txt(ctx['cargas'].get('protocolos'))}",
                           (ctx["cargas"].get("protocolos") or ctx["foto_dia"]) if protos else None, r, roles, c))
    return salida


def _chequeo(var, estado, valor, fuente, hora, r, roles, c, detalle=None):
    item = {"variable": var, "etiqueta": ETIQUETA_VARIABLE[var], "estado": estado, "valor": roles.limpiar(valor or ""),
            "fuente": fuente, "hora": hora, "detalle": detalle}
    if r:
        resp = _ultima_respuesta(c, r["id"])
        item["restriccion"] = {"id": r["id"], "estado": r["estado"], "origen": r["origen"], "responsable": roles.de(r["responsable_id"]),
                               "detalle": roles.limpiar(r["detalle"]), "creada": r["creada"], "actualizada": r["actualizada"],
                               "liberada_como": r.get("liberada_como"),
                               "liberada_por": (roles.de(r["liberada_por"]) if r.get("liberada_por") and r["liberada_por"] != "agente"
                                                else ("un dato nuevo" if r.get("liberada_por") == "agente" else None))}
        if resp:
            item["respuesta"] = {"texto": roles.limpiar(resp["texto"]), "hora": resp["fecha_hora"], "de": roles.de(resp["persona_id"])}
            item["fuente"] = f"{fuente} · respuesta por WhatsApp"
            item["hora"] = resp["fecha_hora"]
    return item


def _fichas_segun_motor(chequeos, ev):
    """Las fichas no contradicen la columna: si el motor dejó la tarea bloqueada, la restricción que la frena va en ✗;
    si la tiene en riesgo, lo que falla todavía espera respuesta (⏳); si la liberó, lo levantado va en ✓ y dice quién."""
    if ev == "bloqueada" and not any(ch["estado"] == "falla" for ch in chequeos):
        espera = [ch for ch in chequeos if ch["estado"] == "espera"]
        for ch in ([x for x in espera if x.get("restriccion")] or espera[:1]):
            ch["estado"] = "falla"
    elif ev == "en_riesgo":
        for ch in chequeos:
            if ch["estado"] == "falla":
                ch["estado"] = "espera"
    elif ev == "liberada":
        for ch in chequeos:
            rr = ch.get("restriccion") or {}
            if ch["estado"] in ("falla", "espera") and rr.get("estado") == "liberada":
                ch["estado"] = "ok"
                quien = rr.get("liberada_por") or ""
                if quien and quien != "un dato nuevo":
                    q = quien[0].lower() + quien[1:]
                    art = "la" if q.split()[0] in ("oficina",) else "el"
                    como = "levantado por orden de" if rr.get("liberada_como") == "orden" else "liberado por la respuesta de"
                    ch["valor"] = re.sub(r"\bde el\b", "del", f"{ch['valor']} · {como} {art} {q}")
                elif quien:
                    ch["valor"] = f"{ch['valor']} · liberado por un dato nuevo"
    return chequeos


MOTOR_A_VISTA = {"liberada": "liberada", "en_riesgo": "en_riesgo", "bloqueada": "bloqueada", "verificando": "por_confirmar",
                 "pendiente": "por_confirmar"}   # CONTRATO_VISTA §3, el mismo mapa de lista.tablero


def _estado_vista(t, chequeos, revisada, por_confirmar=(), es_manana=True):
    """La columna sale del estado del motor (el mismo de la Lista corta y de los WhatsApp), también para los días
    siguientes; los chequeos son las fichas. Una liberada que el motor tiene «por confirmar» va a por confirmar."""
    estados = [ch["estado"] for ch in chequeos]
    if t["estado"] in ("cumplida",):
        return "liberada"
    if t["estado"] in MOTOR_A_VISTA:
        v = MOTOR_A_VISTA[t["estado"]]
        if v == "liberada" and t["id"] in por_confirmar:
            v = "por_confirmar"
        return v
    # Respaldo (estado que el motor no publica): por las fichas.
    if "falla" in estados:
        return "bloqueada"
    if "espera" in estados:
        return "en_riesgo"
    if t["estado"] == "verificando" or "sin_dato" in estados:
        return "por_confirmar"
    if t["estado"] == "bloqueada":
        return "bloqueada"
    if not revisada:
        return "por_confirmar"
    return "liberada"


# ---------------------------------------------------------------- reservas e impacto
def _horas_hombre(trabajadores, jornadas):
    """ESPEC §17.6, la única fórmula de horas-hombre del producto: trabajadores × 8 h × min(1, jornadas)."""
    try:
        from .reserva import horas_hombre
        return horas_hombre(trabajadores, jornadas)
    except Exception:
        return round((trabajadores or 0) * HORAS_JORNADA * min(1.0, max(jornadas or 0, 0)), 1)


def _jornadas(t):
    return (t.get("cantidad") or 0) / (t.get("rendimiento_dia") or 1)


def _hh(t, c=None):
    """Horas-hombre del día de una tarea: trabajadores × 8 h × min(1, cantidad ÷ rendimiento diario). Con conexión, la
    lee de `semana.hh_tarea` (ESPEC §17.6, la misma función de Reservas, Semana, la lista del motor y cifras.json)."""
    if c is not None and t.get("id"):
        try:
            from .semana import hh_tarea
            return hh_tarea(c, t["id"])
        except Exception:
            pass
    return _horas_hombre(t.get("trabajadores") or 0, _jornadas(t))


def _hh_linea(ts, c=None):
    """Una línea de la lista corta es el día de una cuadrilla: la suma de sus tareas, como mucho una jornada completa
    (igual que `lista.horas_hombre` del motor)."""
    if not ts:
        return 0.0
    trab = max((t.get("trabajadores") or 0) for t in ts)
    return round(min(sum(_hh(t, c) for t in ts), trab * HORAS_JORNADA), 1)


def _hh_protegidas(c, ctx, tarea_id, reserva_id):
    """Horas que una reserva protege: trabajadores × 8 h × min(1, jornadas de la tarea frenada, jornadas de la reserva).
    Es la misma cuenta de `reserva` (hh_protegidas del embudo) y de `semana.hh_protegidas`."""
    t = ctx["tareas"].get(tarea_id)
    if not t or not reserva_id:
        return 0.0
    r = ctx["tareas"].get(reserva_id)
    if r:
        jr = _jornadas(r)
    else:
        f = c.execute("""SELECT tr.cantidad, p.rendimiento_dia FROM tareas_reserva tr JOIN partidas p ON p.id=tr.partida_id
                         WHERE tr.id=?""", (reserva_id,)).fetchone()
        jr = (f["cantidad"] / (f["rendimiento_dia"] or 1)) if f else 0
    return _horas_hombre(t.get("trabajadores") or 0, min(_jornadas(t), jr))


CLAVES_CRITERIO = ["plazo", "reserva", "holgura", "sucesoras", "hh", "tarea"]


def _sugerencia(c, tarea_id):
    f_sug = _motor("cambios", "sugerir_fecha")
    if not f_sug:
        return None
    try:
        fecha_s, descartes = f_sug(c, tarea_id)
    except Exception:
        return None
    if fecha_s:
        return {"fecha": fecha_s, "dia": _dia(fecha_s), "descartes": list(descartes or [])}
    # Ningún día pasa la receta: no se ofrece un botón con una fecha que no pasa; se dice por qué.
    f_txt = _motor("cambios", "texto_sin_fecha")
    if not f_txt:
        return None
    try:
        texto = f_txt(list(descartes or []))
    except Exception:
        return None
    # El ejemplo del motor habla siempre del pedido: se dice el dato que de verdad falta (verificación R4, menor 11).
    d = " ".join(descartes or []).lower()
    falta = ("la aprobación del protocolo" if "protocolo" in d else "la llegada del pedido" if "no alcanza" in d
             else "la confirmación de la cuadrilla" if "asistencia" in d else "la confirmación del equipo" if "andamio" in d or "equipo" in d
             else "la confirmación del subcontrato" if "subcontrato" in d else None)
    if falta:
        texto = texto.replace("(por ejemplo, la llegada del pedido)", f"({falta})")
    return {"fecha": None, "dia": None, "descartes": list(descartes or []), "sin_fecha": texto}


def _lista_enviada(c, ctx):
    """El mensaje de la lista corta que ya salió hoy, línea por línea (posición y tareas). Sirve para mostrar, junto al
    orden vivo del motor, qué decía el WhatsApp que tiene el jefe de terreno en la mano."""
    m = c.execute("""SELECT texto, fecha_hora FROM mensajes WHERE direccion='saliente' AND clave LIKE 'lista:%'
                     AND substr(fecha_hora,1,10)=? AND fecha_hora<=? ORDER BY fecha_hora DESC, id DESC LIMIT 1""",
                  (ctx["hoy"], ctx["ahora"])).fetchone()
    if not m:
        return None
    lineas, mas = [], 0
    for fila in (m["texto"] or "").splitlines():
        x = re.match(r"\s*(\d+)\.\s.*?\((T-\d+(?:,\s*T-\d+)*)\)", fila)
        if x:
            lineas.append({"posicion": int(x.group(1)), "tareas": sorted(re.findall(r"T-\d+", x.group(2)))})
        y = re.match(r"\s*Y (\d+) más", fila)
        if y:
            mas = int(y.group(1))
    return {"hora": m["fecha_hora"][11:16], "lineas": lineas, "mas": mas}


def _lista_extras(c, ctx):
    """Lo que el mensaje de las 18:15 agrega después de las líneas (lista.lista_priorizada del motor): en riesgo por
    arrastre, por confirmar con el capataz y lo que ya se puede reprogramar. Misma regla que el mensaje: una tarea que
    ya va en una línea no se repite."""
    try:
        from . import lista as lst
    except Exception:
        return None
    lp = lst.lista_priorizada(con=c)
    lineas = lst.lineas_de_impacto(c)
    tope = getattr(lst, "MAX_LINEAS", 8)
    en_lineas = {t for l in lineas for t in l["tareas"]}   # todas las líneas, igual que el mensaje (ui_ux M2)
    arrastre = [t for t in lp.get("en_riesgo_por_arrastre") or [] if t not in en_lineas]
    confirmar = [t for t in lp.get("por_confirmar") or [] if t not in en_lineas and t not in arrastre]

    def fila(tid):
        t = ctx["tareas"].get(tid)
        return {"tarea": tid, "descripcion": _desc(c, t) if t else tid, "dia": _dia(t["fecha_inicio"]) if t else ""}
    return {"arrastre": [fila(t) for t in arrastre], "por_confirmar": [fila(t) for t in confirmar],
            "reprogramables": [{"tarea": r["tarea_id"], "descripcion": r["descripcion"], "material": r.get("material"),
                                "origen": r.get("origen"), "hora": r.get("hora")} for r in lp.get("reprogramables") or []],
            "mas": max(len(lineas) - tope, 0)}


def _lista_corta(c, ctx, tablero, contrato=None):
    """Orden de impacto (ESPEC §7). Manda el motor: `lista.lineas_de_impacto`, la misma función que arma el mensaje de
    las 18:15. La vista no reordena ni recalcula; solo agrega datos de contexto. El cálculo propio queda de respaldo."""
    lineas = (contrato or {}).get("lista_corta")
    if not isinstance(lineas, list):
        return _lista_propia(c, ctx, tablero)
    nombres = list((contrato or {}).get("criterios_impacto") or [])
    enviada = _lista_enviada(c, ctx)
    por_id = {r["id"]: r for r in ctx["restricciones"]}
    roles = ctx["roles"]
    items = []
    for l in lineas:
        ids = list(l.get("tareas") or [l.get("tarea_id")])
        t0 = ctx["tareas"].get(l.get("tarea_id") or ids[0]) or {}
        rs = [por_id[r] for r in (l.get("restricciones") or []) if r in por_id]
        nombre = l.get("criterio") or ""
        indice = nombres.index(nombre) + 1 if nombre in nombres else None
        detalle = (l.get("criterio_detalle") or "").strip().replace("vence venció", "su plazo ya venció")
        criterio = {"clave": CLAVES_CRITERIO[indice - 1] if indice else "unica", "nombre": nombre or "Única línea",
                    "frase": (detalle[0].upper() + detalle[1:] + ("" if detalle.endswith(".") else ".")) if detalle else "Es lo único abierto.",
                    "indice": indice, "frente_a": "la anterior" if "la anterior" in detalle else "la siguiente"}
        reserva = l.get("reserva") if l.get("con_reserva") else None
        en_mensaje = None
        if enviada:
            pos = next((x["posicion"] for x in enviada["lineas"] if x["tareas"] == sorted(ids)), None)
            if pos:
                en_mensaje = {"posicion": pos, "hora": enviada["hora"], "igual": pos == l.get("posicion")}
            else:
                fuera = bool(enviada["mas"]) and (l.get("posicion") or 0) > len(enviada["lineas"])
                en_mensaje = {"posicion": None, "hora": enviada["hora"], "fuera_del_tope": fuera}
        items.append({
            "fuente": "motor", "posicion": l.get("posicion"), "tarea": ids[0], "tareas": ids,
            "titulo": roles.limpiar(l.get("titulo") or ""), "descripcion": roles.limpiar(l.get("descripcion") or ""),
            "fecha": l.get("fecha"), "dia": _dia(l["fecha"]) if l.get("fecha") else "",
            "tramo": l.get("tramo"), "plazo": l.get("plazo"), "plazo_texto": l.get("vence"), "escala_texto": l.get("escala_texto"),
            "reserva": reserva, "reservas": [x for x in (l.get("reservas") or {}).values() if x],
            "holgura": l.get("holgura"), "sucesoras": l.get("sucesoras"),
            "hh": _hh_linea([ctx["tareas"][x] for x in ids if x in ctx["tareas"]], c) if any(x in ctx["tareas"] for x in ids) else l.get("hh_en_riesgo"),
            "variable": l.get("variable"), "variables": [l.get("variable_nombre") or l.get("variable") or ""],
            "motivo": l.get("motivo"),
            "responsables": [roles.de(l["responsable_id"]) if l.get("responsable_id") else (l.get("responsable") or "")] if (l.get("responsable_id") or l.get("responsable")) else [],
            "estados": sorted({r["estado"] for r in rs}), "detalles": sorted({roles.limpiar(r["detalle"]) for r in rs}),
            "restricciones": list(l.get("restricciones") or []), "estado_vista": l.get("estado_vista"),
            "cuadrilla": t0.get("cuadrilla_nombre"), "capataz": roles.de(t0["capataz_id"]) if t0.get("capataz_id") else None,
            "trabajadores": t0.get("trabajadores"),
            "aceptada": bool(reserva) and all(ctx["reservas_aceptadas"].get(t) for t in ids),
            "sugerencia": _sugerencia(c, ids[0]) if len(ids) == 1 else None,
            "criterio": criterio, "en_mensaje": en_mensaje,
        })
    return items


def _lista_propia(c, ctx, tablero):
    """Respaldo: el mismo orden lexicográfico calculado por la vista (solo si el motor no publica `lista_corta`)."""
    hoy = ctx["hoy"]
    por_tarea = defaultdict(list)
    for r in ctx["restricciones"]:
        if r["estado"] in VIVAS:
            por_tarea[r["tarea_id"]].append(r)
    # La unidad es el día de una cuadrilla: tres tareas del mismo subcontrato el mismo día son una sola línea.
    grupos = defaultdict(list)
    for tid, rs in por_tarea.items():
        t = ctx["tareas"].get(tid)
        if not t or t["fecha_inicio"] <= hoy:
            continue
        grupos[(t["cuadrilla_id"], t["fecha_inicio"])].append((t, rs))
    items = []
    for (cuadrilla, fecha), miembros in grupos.items():
        miembros.sort(key=lambda x: x[0]["id"])
        ts = [m[0] for m in miembros]
        rs = [r for m in miembros for r in m[1]]
        t0 = ts[0]
        plazo = min(r.get("plazo") or _plazo(t0, r["tipo"], hoy) for r in rs)
        reservas = [ctx["propuestas"].get(t["id"]) for t in ts if ctx["propuestas"].get(t["id"])]
        descripcion = _desc(c, t0) if len(ts) == 1 else f"{len(ts)} tareas de {t0['cuadrilla_nombre'].lower()}: " + ", ".join(_desc(c, t).lower() for t in ts)
        sugerencia = None
        f_sug = _motor("cambios", "sugerir_fecha")
        if f_sug and len(ts) == 1:
            try:
                fecha_s, descartes = f_sug(c, t0["id"])
                if fecha_s:
                    sugerencia = {"fecha": fecha_s, "dia": _dia(fecha_s), "descartes": list(descartes or [])}
            except Exception:
                sugerencia = None
        items.append({"sugerencia": sugerencia, "aceptada": all(ctx["reservas_aceptadas"].get(t["id"]) for t in ts),
                      "tarea": t0["id"], "tareas": [t["id"] for t in ts], "descripcion": descripcion, "fecha": fecha, "dia": _dia(fecha),
                      "plazo": plazo, "reserva": ", ".join(reservas) if reservas and len(reservas) == len(ts) else None,
                      "reservas": reservas, "holgura": min(t["holgura_dias"] for t in ts), "sucesoras": sum(t["sucesoras"] for t in ts),
                      "hh": _hh_linea(ts, c), "trabajadores": t0.get("trabajadores"),
                      "cuadrilla": t0["cuadrilla_nombre"], "capataz": ctx["roles"].de(t0["capataz_id"]),
                      "variables": sorted({ETIQUETA_VARIABLE.get(TIPO_A_VARIABLE.get(r["tipo"], r["tipo"]), r["tipo"]) for r in rs}),
                      "estados": sorted({r["estado"] for r in rs}),
                      "responsables": sorted({ctx["roles"].de(r["responsable_id"]) for r in rs}),
                      "detalles": sorted({ctx["roles"].limpiar(r["detalle"]) for r in rs}),
                      "restricciones": [r["id"] for r in rs],
                      "estado_vista": max((tablero.get(t["id"], {}).get("estado_vista") or "" for t in ts),
                                          key=lambda e: {"bloqueada": 3, "en_riesgo": 2, "por_confirmar": 1}.get(e, 0))})

    def clave(i):
        return (i["plazo"], 0 if not i["reserva"] else 1, i["holgura"], -i["sucesoras"], -i["hh"], i["tarea"])
    items.sort(key=clave)
    nombres = [("plazo", "Vence antes"), ("reserva", "Sin reserva antes que con reserva"), ("holgura", "Menor holgura"),
               ("sucesoras", "Más sucesoras afectadas"), ("hh", "Más horas-hombre en riesgo"), ("tarea", "Código de la tarea")]

    def valor(i, k):
        if k == "plazo":
            return _texto_plazo(i["plazo"], hoy)
        if k == "reserva":
            return f"con reserva {i['reserva']}" if i["reserva"] else "sin reserva"
        if k == "holgura":
            return f"holgura {i['holgura']} d"
        if k == "sucesoras":
            return f"{i['sucesoras']} sucesoras"
        if k == "hh":
            return f"{i['hh']} HH"
        return i["tarea"]
    for n, i in enumerate(items):
        i["posicion"] = n + 1
        i["plazo_texto"] = _texto_plazo(i["plazo"], hoy)
        otro = items[n - 1] if n > 0 else (items[1] if len(items) > 1 else None)
        if otro is None:
            i["criterio"] = {"clave": "unica", "nombre": "Única línea", "frase": "Es lo único abierto."}
            continue
        ka, kb = clave(i), clave(otro)
        for idx, (k, nombre) in enumerate(nombres):
            if ka[idx] != kb[idx]:
                if n == 0:
                    frase = f"Va primero: {valor(i, k)} frente a {valor(otro, k)} de la siguiente."
                else:
                    frase = f"Va después de {otro['tarea']}: {valor(i, k)} frente a {valor(otro, k)}."
                i["criterio"] = {"clave": k, "nombre": nombre, "frase": frase, "indice": idx + 1}
                break
    return items


def _texto_plazo(plazo, hoy):
    f = plazo[:10]
    if f < hoy:
        return f"{_dia(f)} {int(f[8:10])}, {plazo[11:16]}"
    if f == hoy:
        return f"hoy {plazo[11:16]}"
    if f == _sumar(hoy, 1):
        return f"mañana {plazo[11:16]}"
    return f"{_dia(f)} {plazo[11:16]}"


def _reservas(c, ctx):
    """Embudo de la reserva por tarea frenada (ESPEC §6): candidatas → filtros duros → orden lexicográfico."""
    from . import motor
    hoy = ctx["hoy"]
    salida = []
    frenadas = sorted({r["tarea_id"] for r in ctx["restricciones"] if r["estado"] in VIVAS})
    if not frenadas:
        return salida
    stock = {m["id"]: m["stock"] for m in c.execute("SELECT id, stock FROM materiales")}
    llegadas = motor._llegadas(c)
    recetas = motor._recetas(c)
    recetas_req = defaultdict(list)
    for r in c.execute("SELECT * FROM receta_requisito"):
        recetas_req[r["partida_id"]].append((r["tipo"], r["referencia"]))
    consumos = defaultdict(list)
    for tid, filas in ctx["material"].items():
        t = ctx["tareas"][tid]
        for f in filas:
            usado = f["requerido"] if f["alcanza"] else f["disponible"]
            if usado > 0:
                consumos[f["material"]].append((t["fecha_inicio"], usado))
    usadas = defaultdict(set)
    for tid, rid in ctx["propuestas"].items():
        usadas[rid].add(tid)
    ocupados = defaultdict(set)
    for t in ctx["tareas"].values():
        if t["estado"] not in ("cumplida",):
            d = t["fecha_inicio"]
            while d <= t["fecha_fin"]:
                ocupados[(t["recinto_id"], d)].add(t["id"])
                d = _sumar(d, 1)
    recintos = {r["id"]: dict(r) for r in c.execute("SELECT * FROM recintos")}
    for tid in frenadas:
        t = ctx["tareas"].get(tid)
        if not t or t["fecha_inicio"] <= hoy:
            continue
        fecha = t["fecha_inicio"]
        candidatas = []
        for o in ctx["tareas"].values():
            if (o["cuadrilla_id"] == t["cuadrilla_id"] and o["id"] != tid and fecha < o["fecha_inicio"] <= _sumar(fecha, 14)
                    and o["estado"] in ("pendiente", "liberada")):
                candidatas.append({"id": o["id"], "grupo": "plan", "recinto_id": o["recinto_id"], "partida_id": o["partida_id"],
                                   "cuadrilla_id": o["cuadrilla_id"], "cantidad": o["cantidad"], "sucesoras": o["sucesoras"],
                                   "holgura": o["holgura_dias"], "fecha_plan": o["fecha_inicio"]})
        for r in c.execute("SELECT * FROM tareas_reserva WHERE cuadrilla_id=? ORDER BY id", (t["cuadrilla_id"],)):
            candidatas.append({"id": r["id"], "grupo": "bolsa", "recinto_id": r["recinto_id"], "partida_id": r["partida_id"],
                               "cuadrilla_id": r["cuadrilla_id"], "cantidad": r["cantidad"], "sucesoras": 0, "holgura": 99,
                               "fecha_plan": None})
        rend = {p["id"]: p for p in _filas(c, "SELECT id, nombre, rendimiento_dia FROM partidas")}
        pasan, descartadas = [], []
        for k in candidatas:
            motivo = None
            otras = ocupados.get((k["recinto_id"], fecha), set()) - {tid, k["id"]}
            if k["id"] in usadas and tid not in usadas[k["id"]]:
                motivo = ("ya_asignada", f"Ya está propuesta para {', '.join(sorted(usadas[k['id']]))}.")
            elif not motor._reserva_pasa(c, k, fecha, consumos, stock, llegadas, recetas, recetas_req):
                motivo = ("solidez", "No pasa la receta de seis chequeos para ese día (material, cuadrilla, equipo, subcontrato o protocolo).")
            elif otras:
                motivo = ("espacio", f"Recinto ocupado ese día por {', '.join(sorted(otras))}.")
            elif k["grupo"] == "plan" and any(
                    ctx["tareas"].get(p, {}).get("estado") != "cumplida" and not ((ctx["declaraciones"].get(p) or {}).get("pct", 0) >= 100)
                    for p in ctx["previas"].get(k["id"], [])):
                motivo = ("secuencia", "Su tarea previa no está terminada.")
            else:
                r = rend.get(k["partida_id"], {}).get("rendimiento_dia") or 1
                if k["cantidad"] / r < 0.5:
                    motivo = ("tamano", f"Menos de media jornada ({_num(k['cantidad'] / r)} jornadas).")
            r = rend.get(k["partida_id"], {}).get("rendimiento_dia") or 1
            rec = recintos.get(k["recinto_id"], {})
            k["descripcion"] = f"{rend.get(k['partida_id'], {}).get('nombre', k['partida_id'])} · {_lugar({'recinto_tipo': rec.get('tipo'), 'piso': rec.get('piso'), 'depto': rec.get('depto')})}"
            k["jornadas"] = round(k["cantidad"] / r, 2)
            k["pisos"] = abs((rec.get("piso") or 0) - (t.get("piso") or 0))
            k["mismo_depto"] = bool(rec.get("depto") and rec.get("depto") == t.get("depto"))
            if motivo:
                k["descarte"] = {"filtro": motivo[0], "motivo": motivo[1]}
                descartadas.append(k)
            else:
                pasan.append(k)

        def orden(k):
            return (0 if k["grupo"] == "plan" else 1, -k["sucesoras"], k["holgura"], k["pisos"], 0 if k["mismo_depto"] else 1,
                    abs(1 - k["jornadas"]), k["id"])
        pasan.sort(key=orden)
        for n, k in enumerate(pasan):
            k["posicion"] = n + 1
            k["razon"] = _razon_reserva(k, pasan[n + 1] if n + 1 < len(pasan) else None)
        salida.append({"tarea": tid, "descripcion": _desc(c, t), "fecha": fecha, "dia": _dia(fecha), "cuadrilla": t["cuadrilla_nombre"],
                       "capataz": ctx["roles"].de(t["capataz_id"]), "propuesta": ctx["propuestas"].get(tid),
                       "candidatas": len(candidatas), "descartadas": descartadas, "orden": pasan,
                       "por_filtro": dict(Counter(k["descarte"]["filtro"] for k in descartadas)),
                       "fuente": "vista"})
    return salida


def _razon_reserva(k, siguiente):
    if siguiente is None:
        return "Única candidata que pasa los filtros." if k["posicion"] == 1 else "Última del orden."
    pares = [("grupo", "es de tu plan (adelantar no altera la secuencia)" if k["grupo"] == "plan" else "es de la bolsa de reservas"),
             ("sucesoras", f"destraba {k['sucesoras']} tareas"), ("holgura", f"holgura {k['holgura']} d"),
             ("pisos", f"está a {k['pisos']} pisos"), ("mismo_depto", "mismo departamento" if k["mismo_depto"] else "otro departamento"),
             ("jornadas", f"llena {k['jornadas']} jornadas"), ("id", f"código {k['id']}")]
    for campo, frase in pares:
        if k.get(campo) != siguiente.get(campo):
            return f"Antes que {siguiente['id']} porque {frase}."
    return "Empate resuelto por código."


# ---------------------------------------------------------------- línea de tiempo del agente
def _juntar_titulos(titulos):
    """«Reserva aceptada: T-035 cubre T-020» + «Reserva aceptada: TR-05 cubre T-017» →
    «Reservas aceptadas: T-035 cubre T-020 · TR-05 cubre T-017». Si no comparten el comienzo, se unen con « · »."""
    titulos = list(dict.fromkeys(t for t in titulos if t))
    if len(titulos) <= 1:
        return titulos[0] if titulos else ""
    cabezas = {t.split(": ", 1)[0] for t in titulos}
    if len(cabezas) == 1 and all(": " in t for t in titulos):
        cabeza = cabezas.pop()
        plural = {"Reserva aceptada": "Reservas aceptadas", "Reserva rechazada": "Reservas rechazadas"}.get(cabeza, cabeza)
        return f"{plural}: " + " · ".join(t.split(": ", 1)[1] for t in titulos)
    return " · ".join(titulos)


def _juntar_detalles(detalles):
    """«Decidió A. Se refleja en: X.» + «Decidió B. Se refleja en: X.» → «Decidió A · Decidió B. Se refleja en: X.»"""
    detalles = list(dict.fromkeys(d for d in detalles if d))
    if len(detalles) <= 1:
        return detalles[0] if detalles else ""
    partes = [d.split(". ", 1) for d in detalles]
    if all(len(x) == 2 for x in partes) and len({x[1] for x in partes}) == 1:
        return " · ".join(x[0] for x in partes) + ". " + partes[0][1]
    return " ".join(detalles)


def _categoria(clave):
    clave = clave or ""
    pref = clave.split(":", 1)[0]
    mejor = None
    for p, cat, titulo, regla, porque in CATEGORIAS:
        if pref == p:
            return cat, titulo, regla, porque
        if clave.startswith(p) and (mejor is None or len(p) > len(mejor[0])):
            mejor = (p, cat, titulo, regla, porque)
    if mejor:
        return mejor[1:]
    return CATEGORIA_DEFECTO


def _linea_de_tiempo(c, ctx):
    roles = ctx["roles"]
    mensajes = _filas(c, "SELECT * FROM mensajes WHERE fecha_hora<=? ORDER BY fecha_hora, id", (ctx["ahora"],))
    eventos = _filas(c, "SELECT * FROM eventos_tarea WHERE fecha_hora<=? ORDER BY fecha_hora, id", (ctx["ahora"],))
    restr = [r for r in ctx["restricciones"] if r["creada"] <= ctx["ahora"]]
    grupos = {}
    orden = []

    def grupo(hora, cat, titulo, regla, porque, tras=False):
        # «tras»: lo que salió en el minuto de la revisión pero después de una respuesta (reevaluación por evento). Va en
        # su propio paso, para que la tarjeta de la revisión no cambie después de los hechos (verificación R4, menor 7).
        k = (hora, cat + "|tras") if tras else (hora, cat)
        if k not in grupos:
            grupos[k] = {"id": f"{hora}|{k[1]}", "momento": hora, "fecha": hora[:10], "hora": hora[11:16], "categoria": cat,
                         "titulo": titulo, "regla": regla, "porque": porque, "mensajes": [], "entradas": [], "cambios": [],
                         "restricciones": []}
            if tras and cat == "reserva":
                grupos[k].update(tras=True, regla="evento")
            elif tras:
                grupos[k].update(tras=True, titulo="Reevaluó lo afectado por una respuesta", regla="evento",
                                 porque=("Cada respuesta se registra con hora y se reevalúa solo lo afectado, en milisegundos. "
                                         "Si una tarea de mañana queda con una duda nueva, se pregunta en el acto."))
            orden.append(k)
        return grupos[k]

    minutos_revision = {v[:16] for k, v in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'revision:%'") if v}
    entro = set()                      # minutos de revisión en que ya entró una respuesta
    res_antes, res_tras = set(), set()  # restricciones nombradas por mensajes antes / después de esa respuesta
    for m in mensajes:
        if m["direccion"] == "entrante" and m["fecha_hora"][:16] in minutos_revision:
            entro.add(m["fecha_hora"][:16])
        if m["direccion"] == "saliente" and m.get("restriccion_id") and m["fecha_hora"][:16] in minutos_revision:
            (res_tras if m["fecha_hora"][:16] in entro else res_antes).add(m["restriccion_id"])
    res_tras -= res_antes
    entro = set()
    for m in mensajes:
        if m["direccion"] == "entrante" and m["fecha_hora"][:16] in minutos_revision:
            entro.add(m["fecha_hora"][:16])
        if m["direccion"] == "entrante":
            g = grupo(m["fecha_hora"], "entrada", "Recibió un mensaje", "evento",
                      "Todo lo que entra por WhatsApp se registra con hora, se interpreta y se reevalúa solo lo afectado, en milisegundos.")
            g["entradas"].append({"de": roles.de(m["persona_id"]), "persona_id": m["persona_id"],
                                  "texto": roles.limpiar(m["texto"]), "boton": m.get("boton")})
            continue
        cat, titulo, regla, porque = _categoria(m.get("clave"))
        g = grupo(m["fecha_hora"], cat, titulo, regla, porque,
                  tras=cat in ("revision", "reserva") and m["fecha_hora"][:16] in entro)
        g["mensajes"].append({"a": roles.de(m["persona_id"]), "persona_id": m["persona_id"], "texto": roles.limpiar(m["texto"]),
                              "botones": json.loads(m.get("botones") or "[]"), "canal": m.get("canal"), "clave": m.get("clave")})
    for e in eventos:
        g = grupos.get((e["fecha_hora"], "revision"))
        for k in ([] if g else orden):
            if k[0] == e["fecha_hora"] and k[1] != "entrada":
                g = grupos[k]
                break
        if g is None:
            g = grupo(e["fecha_hora"], "estado", "Cambió el estado de tareas", "evento", "Cada cambio de estado queda en la bitácora con su motivo y su actor.")
        g["cambios"].append({"tarea": e["tarea_id"], "de": e["estado_anterior"], "a": e["estado_nuevo"],
                             "motivo": roles.limpiar(e["motivo"]), "actor": "agente" if e["actor"] == "agente" else roles.de(e["actor"])})
    for r in restr:
        g = None
        if r["id"] in res_tras and r["creada"][:16] in minutos_revision:
            g = grupo(r["creada"], "revision", "", "evento", "", tras=True)
        for k in ([] if g else orden):
            if k[0] == r["creada"] and k[1] != "entrada":
                g = grupos[k]
                break
        if g is None:
            g = grupo(r["creada"], "revision", "Encontró restricciones", "evento", "")
        g["restricciones"].append({"id": r["id"], "tarea": r["tarea_id"], "variable": ETIQUETA_VARIABLE.get(TIPO_A_VARIABLE.get(r["tipo"], r["tipo"]), r["tipo"]),
                                   "detalle": roles.limpiar(r["detalle"]), "responsable": roles.de(r["responsable_id"]), "estado": r["estado"]})
    # La revisión de la tarde y la lista corta tienen su hora en ajustes aunque no hayan escrito nada.
    for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'revision:%' OR clave LIKE 'lista:%'"):
        if valor and valor <= ctx["ahora"]:
            cat = "revision" if clave.startswith("revision") else "lista"
            info = next(x for x in CATEGORIAS if x[0] == cat)
            grupo(valor[:16], cat, info[2], info[3], info[4])
    # La bitácora del agente (MOTOR-A, tabla acciones_agente) pone el título y el porqué de cada acción.
    if "acciones_agente" in _tablas(c):
        for a in _filas(c, "SELECT * FROM acciones_agente WHERE fecha_hora<=? ORDER BY fecha_hora, id", (ctx["ahora"],)):
            cat = BITACORA_A_CATEGORIA.get(a["tipo"], a["tipo"])
            momento = a["fecha_hora"][:16]
            g = grupos.get((momento, cat))
            if g is None:
                info = next((x for x in CATEGORIAS if x[1] == cat), None)
                g = grupo(momento, cat, a["titulo"], info[3] if info else "evento", "")
            # Varias acciones del mismo tipo en el mismo minuto (dos reservas aceptadas a las 19:32) van juntas.
            g.setdefault("_bitacora", []).append((_sin_referencias(roles.limpiar(a["titulo"])),
                                                  _sin_referencias(roles.limpiar(a.get("detalle") or ""))))
            g["titulo"] = _juntar_titulos([t for t, _ in g["_bitacora"]])
            g["detalle_bitacora"] = _juntar_detalles([d for _, d in g["_bitacora"]])
            if a.get("por_que"):
                g["porque"] = _sin_referencias(roles.limpiar(a["por_que"]))
    # Liberadas por WhatsApp (MOTOR-A, columnas liberada_por / liberada_en / liberada_como): quién contestó, qué dijo y
    # qué tareas quedaron libres. «18:22 Subcontrato de carpintería respondió «Sí, vienen» → liberadas T-011, T-012 y T-013».
    por_resp = defaultdict(list)
    for r in ctx["restricciones"]:
        if (r["estado"] == "liberada" and r.get("liberada_como") == "respuesta" and r.get("liberada_en")
                and r["liberada_en"] <= ctx["ahora"]):
            por_resp[(r["liberada_en"][:16], r.get("liberada_por"))].append(r)
    # Una tarea cuenta como liberada solo si la regla del motor la da por liberada (semana.liberadas_por_respuesta: no
    # volvió a bloquearse y no le queda otra restricción abierta). Si le queda otra, se dice que todavía espera.
    try:
        from .semana import liberadas_por_respuesta
        libres = {x["tarea_id"] for x in liberadas_por_respuesta(c, None, ctx["ahora"])}
    except Exception:
        libres = None

    def _y(ts):
        return ts[0] if len(ts) == 1 else ", ".join(ts[:-1]) + " y " + ts[-1]

    for (momento, quien), rs in sorted(por_resp.items(), key=lambda x: (x[0][0], str(x[0][1]))):
        tareas = sorted({r["tarea_id"] for r in rs})
        si = [t for t in tareas if libres is None or t in libres]
        espera = [t for t in tareas if t not in si]
        dijo = c.execute("""SELECT boton, texto FROM mensajes WHERE direccion='entrante' AND persona_id=? AND fecha_hora<=?
                            ORDER BY fecha_hora DESC, id DESC LIMIT 1""", (quien, momento)).fetchone() if quien else None
        frase = ((dijo["boton"] or dijo["texto"] or "").strip() if dijo else "")
        frase = (frase[:60] + "…") if len(frase) > 60 else frase
        g = grupo(momento, "liberacion", "", "evento", "")
        titulo = f"{roles.de(quien)} respondió" + (f" «{frase}»" if frase else "")
        if si:
            titulo += f" → liberada{'s' if len(si) != 1 else ''} {_y(si)}"
        if espera:
            titulo += (f"; {'también ' if si else ''}" if si else " → ") + (
                f"resuelta la restricción de {_y(espera)}, que todavía "
                f"{'espera' if len(espera) == 1 else 'esperan'} otra cosa")
        g["titulo"] = titulo
        g["porque"] = ("Se liberó con la respuesta de quien podía resolverla, con su hora. Se le avisa al capataz que su "
                       "tarea parte y no se le vuelve a preguntar."
                       + (" Si a la tarea le queda otra restricción abierta, no parte: el agente dice qué falta."
                          if espera else ""))
        g["liberadas_por_respuesta"] = si
        g["resueltas_sin_liberar"] = espera
        if espera and not si and not g["mensajes"]:
            g["detalle_bitacora"] = ("La restricción queda resuelta, con quién y a qué hora. La tarea no se anuncia como "
                                     "liberada: le queda otra restricción abierta, y el capataz sabe cuál.")
    # Una «revisión» fuera de la hora de la revisión es una reevaluación disparada por una respuesta (evento, no reloj).
    horas_revision = {v[:16] for k, v in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'revision:%'") if v}
    for k in orden:
        if k[1] == "revision" and k[0] not in horas_revision and horas_revision:
            g = grupos[k]
            g["regla"] = "evento"
            if (k[0], "entrada") in grupos:
                g["titulo"] = "Reevaluó lo afectado por una respuesta"
                g["porque"] = ("Cada respuesta se registra con hora y se reevalúa solo lo afectado, en milisegundos. "
                               "Si una tarea de mañana queda con una duda nueva, se pregunta en el acto, sin esperar otra ronda.")
            else:
                # Sin respuesta en ese minuto, lo que disparó la reevaluación fue un dato (stock, programa): se dice así.
                g["titulo"] = "Reevaluó lo afectado por un dato nuevo"
                g["porque"] = ("Cuando cambia un dato (stock, una llegada, el programa) se reevalúa solo lo afectado, "
                               "en milisegundos. Si una tarea de mañana queda con una duda nueva, se pregunta en el acto.")
    # Un «no» escala al tiro: si la escalada cae en el mismo minuto que una respuesta, la regla es de evento, no de plazo.
    for k in orden:
        if k[1] in ("escalada", "reserva") and (k[0], "entrada") in grupos:
            grupos[k]["regla"] = "evento"
    salida = []
    for k in sorted(orden, key=lambda k: (k[0], 0 if k[1] == "entrada" else 2 if k[1].endswith("|tras") else 1)):
        g = grupos[k]
        personas = sorted({m["a"] for m in g["mensajes"]})
        if g["categoria"] == "lectura" and g["titulo"] == "Leyó de vuelta un reporte" and len(g["mensajes"]) > 1:
            g["titulo"] = f"Leyó de vuelta {len(g['mensajes'])} reportes"
        partes = []
        det = g.get("detalle_bitacora")
        titulo_con_conteo = str(g.get("titulo") or "").startswith("Revisé")
        if g["categoria"] == "revision" and det and det.startswith("Escribí a"):
            # Las cifras de una tarjeta salen de una sola fuente: los mensajes de este paso (los mismos de la etiqueta
            # «N mensajes»). La propuesta de reserva del mismo minuto tiene su propio paso y se nombra aparte.
            det = None
        if g.get("tras") and g["restricciones"]:
            por_var = Counter(r["variable"] for r in g["restricciones"])
            n_r = len(g["restricciones"])
            partes.append(f"{n_r} restricci{'ones' if n_r != 1 else 'ón'} nueva{'s' if n_r != 1 else ''} ("
                          + ", ".join(f"{v.lower()} {n}" for v, n in por_var.most_common()) + ")")
        if g["categoria"] == "revision" and not g.get("tras"):
            revisadas = ctx.get("revisadas_por_hora", {}).get(g["momento"])
            if revisadas and not det and not titulo_con_conteo:
                partes.append(f"Revisé {revisadas} tareas")
            if titulo_con_conteo:
                partes.append("Tareas de mañana y del resto de la semana: la revisión mira más allá de mañana según el "
                              "tiempo de reacción de cada variable")
            if g["restricciones"]:
                por_var = Counter(r["variable"] for r in g["restricciones"])
                partes.append(f"{len(g['restricciones'])} restricciones (" + ", ".join(f"{v.lower()} {n}" for v, n in por_var.most_common()) + ")")
            if not titulo_con_conteo:
                final = {}
                for ch in g["cambios"]:
                    final[ch["tarea"]] = ch["a"]
                riesgo = sum(1 for e in final.values() if e in ("en_riesgo", "bloqueada", "verificando", "pendiente"))
                if riesgo:
                    partes.append(f"{riesgo} tarea{'s' if riesgo != 1 else ''} en riesgo, bloqueada{'s' if riesgo != 1 else ''} "
                                  "o por confirmar")
        if det:
            partes.append(det)
        elif g["mensajes"]:
            n_preg = sum(1 for m in g["mensajes"] if "?" in m["texto"])
            quienes = personas if len(personas) <= 7 else personas[:6] + [f"{len(personas) - 6} más"]
            texto_quienes = quienes[0] if len(quienes) == 1 else ", ".join(quienes[:-1]) + " y " + quienes[-1]
            n_m = len(g["mensajes"])
            n_p = len(personas)
            partes.append(f"Escribí a {n_p} persona{'s' if n_p != 1 else ''} ({n_m} mensaje{'s' if n_m != 1 else ''}"
                          + (f", {n_preg} con pregunta" if n_preg else "") + f"): {texto_quienes}"
                          if n_p > 1 else
                          f"Escribí {n_m} mensaje{'s' if n_m != 1 else ''}"
                          + (f" ({n_preg} con pregunta)" if n_preg else "") + f" a {texto_quienes}")
            if g["categoria"] == "revision":
                res = [m for x in orden if x[0] == k[0] and x[1] == ("reserva|tras" if g.get("tras") else "reserva")
                       for m in grupos[x]["mensajes"]]
                if res:
                    a_quien = sorted({m["a"] for m in res})
                    partes.append(f"además, {len(res)} propuesta{'s' if len(res) != 1 else ''} de reserva "
                                  f"({', '.join(a_quien)}) en su propio paso")
        if g["entradas"]:
            partes.append(" · ".join(f"{e['de']}: «{e['texto'][:90]}»" for e in g["entradas"][:2]))
        if g["cambios"] and g["categoria"] != "revision":
            partes.append(f"{len(g['cambios'])} cambio{'s' if len(g['cambios']) != 1 else ''} de estado")
        g["resumen"] = " · ".join(partes) or g["titulo"]
        g["personas"] = personas
        g.pop("_bitacora", None)
        salida.append(g)
    return salida


# ---------------------------------------------------------------- persecución
def _persecucion(c, ctx):
    import config
    roles, hoy, ahora = ctx["roles"], ctx["hoy"], ctx["ahora"]
    reintento = getattr(config, "REINTENTO_MIN", 30)
    salida = []
    # Una pregunta agrupada (tres tareas del mismo subcontrato el mismo día) queda anotada con una sola restricción:
    # las hermanas (mismo tipo, mismo responsable, mismo día) comparten pregunta, respuesta y recordatorios.
    # En material, la pregunta es por el material de la semana (una sola para todas las tareas que lo usan).
    def llave(r, t):
        return (r["tipo"], r["responsable_id"], (r["detalle"] or "").split(":")[0] if r["tipo"] == "material" else t["fecha_inicio"])
    hermanas = defaultdict(list)
    for r in ctx["restricciones"]:
        t = ctx["tareas"].get(r["tarea_id"])
        if t:
            hermanas[llave(r, t)].append(r["id"])

    def del_grupo(r, t, fn):
        valor = fn(r["id"])
        if valor:
            return valor
        for otra in hermanas[llave(r, t)]:
            if otra != r["id"]:
                valor = fn(otra)
                if valor:
                    return valor
        return None

    def contar_recordatorios(rid):
        return c.execute("SELECT count(*) FROM mensajes WHERE restriccion_id=? AND clave LIKE 'reintento:%'", (rid,)).fetchone()[0]
    # Plazo y próximo toque: los del motor (agente.agenda), los mismos que usan la lista de las 18:15 y los recordatorios.
    try:
        from . import agenda as ag
    except Exception:
        ag = None
    ACCION_TOQUE = {"recordatorio": "Recordatorio (uno, como máximo)", "escalamiento": "Escala al jefe de terreno",
                    "corte": "Corte de las 19:30: se decide si parte o va la reserva", "plan_07": "Plan del día de las 07:00"}
    for r in ctx["restricciones"]:
        t = ctx["tareas"].get(r["tarea_id"])
        if not t:
            continue
        pregunta = del_grupo(r, t, lambda rid: _primera_pregunta(c, rid, r["responsable_id"]))
        respuesta = del_grupo(r, t, lambda rid: _ultima_respuesta(c, rid))
        if r["origen"] == "verificacion" and (not pregunta or pregunta["persona_id"] != r["responsable_id"]):
            # Diferencia con la foto: la pregunta al capataz fue por su tarea (la previa), y su respuesta es la réplica.
            previas = ctx["previas"].get(r["tarea_id"], [])
            if previas and r["responsable_id"]:
                m = c.execute(f"""SELECT * FROM mensajes WHERE direccion='saliente' AND persona_id=? AND clave LIKE 'replica:%'
                                  AND tarea_id IN ({','.join('?' * len(previas))}) AND fecha_hora<=? ORDER BY id DESC LIMIT 1""",
                              (r["responsable_id"], *previas, ahora)).fetchone()
                if m:
                    pregunta = dict(m)
                    x = c.execute("SELECT * FROM mensajes WHERE direccion='entrante' AND clave=? ORDER BY id DESC LIMIT 1",
                                  ("resp:" + m["id"],)).fetchone()
                    respuesta = dict(x) if x else respuesta
        recordatorios = del_grupo(r, t, contar_recordatorios) or 0
        plazo = toque = None
        if ag is not None:
            try:
                p = ag.plazo(c, r, t["fecha_inicio"])
                plazo = p.strftime(FORMATO) if p else None
                x = ag.proximo_toque(c, r, _dt(ahora))
                toque = ((x[0].strftime(FORMATO), ACCION_TOQUE.get(x[1], str(x[1]).replace("_", " ").capitalize())) if x
                         else (None, "Cerrada" if r["estado"] == "liberada" else "Sin más toques"))
            except Exception:
                plazo = toque = None
        plazo = plazo or r.get("plazo") or _plazo(t, r["tipo"], hoy)
        estado = r["estado"]
        if estado == "abierta" and pregunta and (pregunta.get("fecha_hora") or "") <= ahora:
            estado = "en_seguimiento"   # §17.3: «abierta» es solo lo recién detectado que todavía no se pregunta
        # Llegó el día de la tarea y la restricción sigue viva: no se resolvió a tiempo (la misma regla de cifras.json).
        paso_el_dia = (estado in VIVAS and t["fecha_inicio"] <= hoy) or estado == "vencida"
        if paso_el_dia:
            estado = "vencida"
            toque = None
        if toque is not None and respuesta and toque[1] in (ACCION_TOQUE["recordatorio"], ACCION_TOQUE["escalamiento"]):
            # El recordatorio y el escalamiento por silencio son para quien no respondió (rondas no los manda si ya
            # contestó): lo que sigue es el corte del día anterior a la tarea, o el plan de las 07:00.
            corte = f"{_habil_anterior(t['fecha_inicio'])} {CORTE}"
            proximo = ((corte, ACCION_TOQUE["corte"]) if corte > ahora
                       else (f"{t['fecha_inicio']} 07:00", ACCION_TOQUE["plan_07"]) if f"{t['fecha_inicio']} 07:00" > ahora
                       else (None, "Sin más toques"))
        elif toque is not None:
            proximo = toque
        elif estado == "vencida":
            proximo = (None, "No se resolvió a tiempo: llegó el día de la tarea sin solución")
        elif estado == "abierta" or (estado == "en_seguimiento" and not respuesta):
            # Respaldo con la agenda de §15.2: un recordatorio a los 30 minutos (18:30 para la revisión de las 18:00),
            # un solo escalamiento a las 19:00 y el corte de las 19:30. Lo creado después de las 18:30 va al corte.
            dia = r["creada"][:10]
            recordatorio = (_dt(r["creada"]) + timedelta(minutes=reintento)).strftime(FORMATO)
            escala_19, corte = f"{dia} {ESCALAMIENTO}", f"{dia} {CORTE}"
            if recordatorios == 0 and ahora < recordatorio and recordatorio < escala_19:
                proximo = (recordatorio, "Recordatorio (uno, como máximo)")
            elif r["creada"] < f"{dia} 18:30" and ahora < escala_19:
                proximo = (escala_19, "Escala al jefe de terreno (19:00, un solo mensaje)")
            elif ahora < corte:
                proximo = (corte, "Corte de las 19:30: se decide si parte o va la reserva")
            else:
                proximo = (f"{_habil_siguiente(dia)} 07:00", "Plan del día de las 07:00")
        elif estado == "en_seguimiento":
            proximo = (f"{_habil_siguiente(hoy)} 07:00" if ahora >= f"{hoy} {CORTE}" else f"{hoy} {CORTE}",
                       "Revisa de nuevo en el corte" if ahora < f"{hoy} {CORTE}" else "Revisa de nuevo a las 07:00")
        elif estado == "escalada":
            proximo = (f"{hoy} {CORTE}", "Corte: el capataz sabe si parte y su reserva") if ahora < f"{hoy} {CORTE}" else (
                f"{_habil_siguiente(hoy)} 07:00", "Plan del día con la reserva")
        else:
            proximo = (None, "Cerrada")
        if toque is None and proximo[0] and (proximo[0][11:16] >= "20:00" or proximo[0][11:16] < "07:00"):
            proximo = (f"{_habil_siguiente(proximo[0][:10]) if proximo[0][11:16] >= '20:00' else proximo[0][:10]} 07:00",
                       proximo[1] + " (de noche no escribe)")
        salida.append({"id": r["id"], "tarea": r["tarea_id"], "descripcion": _desc(c, t), "dia": _dia(t["fecha_inicio"]),
                       "fecha": t["fecha_inicio"], "variable": ETIQUETA_VARIABLE.get(TIPO_A_VARIABLE.get(r["tipo"], r["tipo"]), r["tipo"]),
                       "detalle": roles.limpiar(r["detalle"]), "origen": r["origen"], "responsable": roles.de(r["responsable_id"]),
                       "responsable_id": r["responsable_id"], "estado": estado,
                       "pregunta": roles.limpiar(pregunta["texto"]) if pregunta else None, "pregunta_hora": pregunta["fecha_hora"] if pregunta else None,
                       "pregunta_a": (roles.de(pregunta["persona_id"]) if pregunta and pregunta.get("persona_id") != r["responsable_id"] else None),
                       "respuesta": roles.limpiar(respuesta["texto"]) if respuesta else None, "respuesta_hora": respuesta["fecha_hora"] if respuesta else None,
                       "recordatorios": recordatorios, "plazo": plazo,
                       "plazo_texto": (f"llegó su día ({_dia(t['fecha_inicio'])} {t['fecha_inicio'][8:10]})" if paso_el_dia
                                       else _texto_plazo(plazo, hoy)),
                       "vencido": ahora > plazo and estado in VIVAS,
                       "liberada_por": roles.de(r["liberada_por"]) if r.get("liberada_por") and r["liberada_por"] != "agente" else (
                           "Un dato nuevo" if r.get("liberada_por") == "agente" else None),
                       "liberada_en": r.get("liberada_en"), "liberada_como": r.get("liberada_como"),
                       "proximo": proximo[0], "proximo_texto": (_texto_plazo(proximo[0], hoy) if proximo[0] else "—"), "proximo_que": proximo[1],
                       "creada": r["creada"], "actualizada": r["actualizada"], "reserva": ctx["propuestas"].get(r["tarea_id"])})
    orden_estado = {"escalada": 0, "abierta": 1, "en_seguimiento": 2, "liberada": 3, "vencida": 4}
    salida.sort(key=lambda x: (orden_estado.get(x["estado"], 9), x["plazo"], x["tarea"]))
    return salida


# ---------------------------------------------------------------- cierre del día y semana
def _cumplida(t, decl, verif, fecha):
    if t["estado"] == "cumplida":
        return True
    d = decl.get(t["id"])
    if d and d["pct"] >= 100 and d["fecha"] >= fecha:
        v = verif.get(t["id"])
        return not (v and v["estado"] == "con_diferencia" and (v.get("replica") or "") not in ("Ya está cerrado", "Ya está hecho"))
    return False


def _causa_de(c, ctx, t):
    tipos = [r["tipo"] for r in ctx["restricciones"] if r["tarea_id"] == t["id"]]
    d = ctx["declaraciones"].get(t["id"])
    if d and d.get("causa"):
        tipos.insert(0, d["causa"])
    v = ctx["verificaciones"].get(t["id"])
    if not tipos and v and v["estado"] == "con_diferencia":
        tipos.append("tarea_previa")
    if not tipos:
        return None
    return TIPO_A_VARIABLE.get(tipos[0], tipos[0] if tipos[0] in ("clima", "otra") else "otra")


def _semana(c, ctx):
    hoy, ahora = ctx["hoy"], ctx["ahora"]
    inicio = c.execute("SELECT semana_inicio FROM obra").fetchone()[0]
    dias = [_sumar(inicio, i) for i in range(6)]
    filas, pareto = [], Counter()
    total_p = total_c = 0
    compromisos = []
    for d in dias:
        plan = [t for t in ctx["tareas"].values() if t["fecha_inicio"] == d]
        cerrado = d < hoy or (d == hoy and ahora >= f"{hoy} 17:00")
        hechas = [t for t in plan if _cumplida(t, ctx["declaraciones"], ctx["verificaciones"], d)] if cerrado else []
        causas = Counter()
        if cerrado:
            for t in plan:
                if t not in hechas:
                    causa = _causa_de(c, ctx, t) or "otra"
                    causas[causa] += 1
                    pareto[causa] += 1
            total_p += len(plan)
            total_c += len(hechas)
        filas.append({"fecha": d, "dia": _dia(d), "planificadas": len(plan), "cumplidas": len(hechas) if cerrado else None,
                      "ppc": round(100 * len(hechas) / len(plan)) if (cerrado and plan) else None, "cerrado": cerrado,
                      "causas": dict(causas), "futuro": d > hoy})
        for t in plan:
            compromisos.append({"tarea": t["id"], "descripcion": _desc(c, t), "dia": _dia(d), "fecha": d, "cuadrilla": t["cuadrilla_nombre"],
                                "estado": t["estado"], "cumplida": (_cumplida(t, ctx["declaraciones"], ctx["verificaciones"], d) if cerrado else None),
                                "causa": (_causa_de(c, ctx, t) if cerrado else None)})
    orden = ["tarea_previa", "material", "cuadrilla", "equipo", "subcontrato", "protocolo", "clima", "otra"]
    etiquetas = {**ETIQUETA_VARIABLE, "clima": "Clima", "otra": "Otra"}
    total_causas = sum(pareto.values()) or 1
    acumulado = 0
    par = []
    for k, n in sorted(((k, pareto.get(k, 0)) for k in orden), key=lambda x: (-x[1], orden.index(x[0]))):
        acumulado += n
        par.append({"causa": k, "etiqueta": etiquetas[k], "n": n, "pct": round(100 * n / total_causas), "acumulado": round(100 * acumulado / total_causas)})
    # Misma definición que el motor (lista.dias_cuadrilla_protegidos): restricciones que encontró el agente antes de que la
    # cuadrilla llegara, en la revisión de la tarde o con la foto del recinto. Se cuentan restricciones y tareas por separado.
    previas_rs = [r for r in ctx["restricciones"] if r["origen"] in ("revision_plan", "verificacion")]
    anticipadas = Counter(TIPO_A_VARIABLE.get(r["tipo"], r["tipo"]) for r in previas_rs)
    try:
        from .lista import dias_cuadrilla_protegidos
        prot = dias_cuadrilla_protegidos(c)
    except Exception:
        prot = {}
    detalle_ant = {"restricciones": len(previas_rs), "tareas": len({r["tarea_id"] for r in previas_rs}),
                   "revision": sum(1 for r in previas_rs if r["origen"] == "revision_plan"),
                   "foto": sum(1 for r in previas_rs if r["origen"] == "verificacion"),
                   "tareas_protegidas": prot.get("tareas_protegidas"), "dias_cuadrilla": prot.get("dias_cuadrilla")}
    return {"inicio": inicio, "dias": filas, "ppc_semana": round(100 * total_c / total_p) if total_p else None,
            "planificadas": total_p, "cumplidas": total_c, "pareto": par, "compromisos": compromisos,
            "anticipadas": {etiquetas.get(k, k): n for k, n in anticipadas.items()}, "anticipadas_detalle": detalle_ant,
            "restricciones_semana": _restricciones_semana(c, ctx, inicio),
            "fuente": "vista"}


def _restricciones_semana(c, ctx, inicio):
    """Las restricciones de la semana con la misma regla que `cifras.json → restricciones_semana.situacion_final`
    (agente/ensayo.py): cada restricción detectada desde el inicio de la semana queda en una sola situación a esta hora.
    Además, de dónde salió cada una (revisión de las 18:00, imagen del recinto o reporte del capataz) y su variable."""
    ahora = ctx["ahora"]
    con_reserva = {r[0] for r in c.execute("SELECT tarea_id FROM propuestas_reserva WHERE estado!='rechazada' AND propuesta<=?",
                                           (ahora,))} if "propuestas_reserva" in _tablas(c) else set()
    filas = [r for r in ctx["restricciones"] if inicio <= (r["creada"] or "")[:10] and (r["creada"] or "") <= ahora]
    situacion = Counter()
    for r in filas:
        t = ctx["tareas"].get(r["tarea_id"]) or {}
        if r["estado"] == "liberada":
            como = r.get("liberada_como")
            if como is None:
                como = "respuesta" if c.execute("SELECT 1 FROM mensajes WHERE direccion='entrante' AND fecha_hora=? LIMIT 1",
                                                (r["actualizada"],)).fetchone() else "dato"
            situacion[f"liberada_por_{como}"] += 1
        elif r["estado"] == "vencida" or (t.get("fecha_inicio") or "9999") <= ahora[:10]:
            situacion["vencida_con_reserva" if r["tarea_id"] in con_reserva else "vencida"] += 1
        elif r["tarea_id"] in con_reserva:
            situacion["con_reserva"] += 1
        elif r["estado"] == "escalada":
            situacion["escalada"] += 1
        else:
            situacion["en_seguimiento"] += 1
    origen = Counter(r["origen"] for r in filas)
    return {"total": len(filas), "desde": inicio,
            "por_origen": {"revision": origen.get("revision_plan", 0), "imagen": origen.get("verificacion", 0),
                           "reporte": origen.get("reporte", 0),
                           "otro": sum(n for k, n in origen.items() if k not in ("revision_plan", "verificacion", "reporte"))},
            "por_variable": dict(Counter(TIPO_A_VARIABLE.get(r["tipo"], r["tipo"]) for r in filas)),
            "situacion": dict(situacion), "liberadas_por_respuesta": situacion.get("liberada_por_respuesta", 0),
            "tareas": len({r["tarea_id"] for r in filas})}


def _cierre(c, ctx):
    hoy, ahora, roles = ctx["hoy"], ctx["ahora"], ctx["roles"]
    reportes = _filas(c, "SELECT * FROM reportes WHERE substr(fecha_hora,1,10)=? AND fecha_hora<=? ORDER BY fecha_hora, id", (hoy, ahora))
    salida = []
    for rep in reportes:
        items = []
        for it in _filas(c, "SELECT * FROM reporte_tarea WHERE reporte_id=?", (rep["id"],)):
            t = ctx["tareas"].get(it["tarea_id"])
            v = ctx["verificaciones"].get(it["tarea_id"])
            items.append({"tarea": it["tarea_id"], "descripcion": _desc(c, t) if t else it["tarea_id"], "pct": it["avance_declarado_pct"],
                          "causa": ETIQUETA_VARIABLE.get(TIPO_A_VARIABLE.get(it["causa"], it["causa"]), it["causa"]) if it["causa"] else None,
                          "foto": (v["estado"] if v else None), "replica": (v.get("replica") if v else None)})
        rid = rep["id"]
        # Lectura de vuelta (MOTOR-A, R6 D1): sale con la clave confirmar:{rid} (o confirmar:{rid}:{n}); las claves
        # viejas corregir:/corregido: quedan para los reportes que llegan confirmados por un botón directo.
        leido = bool(c.execute("SELECT 1 FROM mensajes WHERE clave=? OR clave LIKE ? OR clave=? OR clave=?",
                               (f"confirmar:{rid}", f"confirmar:{rid}:%", f"corregir:{rid}", f"corregido:{rid}")).fetchone())
        aj = {k: v for k, v in c.execute("SELECT clave, valor FROM ajustes WHERE clave IN (?, ?)",
                                         (f"borrador:{rid}", f"reporte_confirmado:{rid}"))}
        confirmacion = aj.get(f"reporte_confirmado:{rid}") or None          # 'si' | 'sin_confirmar' | None
        por_confirmar = bool(aj.get(f"borrador:{rid}")) and confirmacion is None
        salida.append({"id": rid, "hora": _hora(rep["fecha_hora"]), "de": roles.de(rep["persona_id"]), "persona_id": rep["persona_id"],
                       "texto": roles.limpiar(rep["transcripcion"]), "items": items, "leido_de_vuelta": leido,
                       "por_confirmar": por_confirmar, "confirmacion": confirmacion})
    hoy_tareas = [t for t in ctx["tareas"].values() if t["fecha_inicio"] <= hoy <= t["fecha_fin"]]
    por_capataz = defaultdict(list)
    for t in hoy_tareas:
        por_capataz[t["capataz_id"]].append(t)
    # El cierre también llega con botones (tabla cierre_tarea, el registro del PPC): eso cuenta como cierre del capataz.
    cierres = {}
    if "cierre_tarea" in _tablas(c):
        for f in c.execute("SELECT * FROM cierre_tarea WHERE fecha=? AND (hora IS NULL OR hora<=?)", (hoy, ahora)):
            cierres[f["tarea_id"]] = dict(f)
    # R8 (§21.1): el cierre de las 17:00 (botones, texto o audio) queda en cierre_borrador hasta el «Sí, correcto»; no
    # está en cierre_tarea ni en reporte_tarea, así que no cuenta. La vista lo muestra «por confirmar», igual que a las 12:35.
    borr = {}
    if "cierre_borrador" in _tablas(c):
        for f in c.execute("SELECT * FROM cierre_borrador WHERE fecha=? AND hora<=?", (hoy, ahora)):
            borr[f["tarea_id"]] = dict(f)
    capataces = []
    pendientes = {x["id"] for x in salida if x["por_confirmar"]}
    for cap, ts in sorted(por_capataz.items(), key=lambda x: roles.de(x[0])):
        # §21.1: un reporte leído de vuelta que espera su «Sí, correcto» todavía no cuenta como reporte hecho.
        reporto = [r for r in reportes if r["persona_id"] == cap and r["id"] not in pendientes]
        espera = [r for r in reportes if r["persona_id"] == cap and r["id"] in pendientes]
        en_borrador = [borr[t["id"]] for t in ts if t["id"] in borr]
        por_botones = [cierres[t["id"]] for t in ts if t["id"] in cierres and t["id"] not in borr]
        horas = [r["fecha_hora"] for r in reporto] + [x["hora"] for x in por_botones if x.get("hora")]
        horas_espera = [r["fecha_hora"] for r in espera] + [x["hora"] for x in en_borrador if x.get("hora")]

        def declarada(t):
            if t["id"] in borr:
                return None                   # lo por confirmar manda y no cuenta
            d = ctx["declaraciones"].get(t["id"]) or {}
            if d.get("fecha") == hoy:
                return d.get("pct")
            x = cierres.get(t["id"])
            return x.get("avance_pct") if x else None
        capataces.append({"persona_id": cap, "rol": roles.de(cap), "tareas": [{"tarea": t["id"], "descripcion": _desc(c, t),
                          "declarada": declarada(t),
                          "por_confirmar": t["id"] in borr, "pct_por_confirmar": (borr.get(t["id"]) or {}).get("avance_pct"),
                          "estado": t["estado"], "foto": (ctx["verificaciones"].get(t["id"]) or {}).get("estado"),
                          "replica": roles.limpiar((ctx["verificaciones"].get(t["id"]) or {}).get("replica") or "") or None} for t in ts],
                          "reporto": bool((reporto or por_botones) and not en_borrador), "hora": _hora(max(horas)) if horas else None,
                          "por_botones": bool(por_botones and not reporto),
                          "por_confirmar": bool(espera or en_borrador),
                          "hora_por_confirmar": _hora(max(horas_espera)) if horas_espera else None})
        # el cierre por confirmar también aparece en «Reportes de hoy», con lo que escribió el capataz
        if en_borrador and not espera:
            hora_b = max(x["hora"] for x in en_borrador)
            m = c.execute("SELECT texto, boton FROM mensajes WHERE persona_id=? AND direccion='entrante' AND fecha_hora<=? "
                          "ORDER BY rowid DESC LIMIT 1", (cap, hora_b)).fetchone()
            texto = m["texto"] if m and not m["boton"] else None
            items = []
            for x in sorted(en_borrador, key=lambda x: x["tarea_id"]):
                t = ctx["tareas"].get(x["tarea_id"])
                items.append({"tarea": x["tarea_id"], "descripcion": _desc(c, t) if t else x["tarea_id"], "pct": x["avance_pct"],
                              "causa": ETIQUETA_VARIABLE.get(TIPO_A_VARIABLE.get(x["causa"], x["causa"]), x["causa"]) if x["causa"] else None,
                              "foto": None, "replica": None})
            salida.append({"id": f"cierre:{hoy}:{cap}", "hora": _hora(hora_b), "de": roles.de(cap), "persona_id": cap,
                           "texto": roles.limpiar(texto) if texto else None,   # con botones no hay cita: no se inventa una
                           "items": items, "leido_de_vuelta": True, "por_confirmar": True, "confirmacion": None,
                           "borrador": True})
    difs = []
    # Hora de la imagen del recinto (la toma), además de la hora en que se revisó: el mensaje al capataz dice
    # «la imagen de las 17:15» y la vista tiene que decir lo mismo.
    tomas = {}
    for tabla in _tablas(c):
        if tabla.startswith("capturas") and {"id", "fecha_hora"} <= set(_columnas(c, tabla)):
            tomas.update({r[0]: r[1] for r in c.execute(f"SELECT id, fecha_hora FROM {tabla}")})
    for tid, v in ctx["verificaciones"].items():
        if v["creada"][:10] != hoy:
            continue
        t = ctx["tareas"].get(tid)
        difs.append({"tarea": tid, "descripcion": _desc(c, t) if t else tid, "estado": v["estado"], "fuente": v.get("fuente"),
                     "explicacion": roles.limpiar(v.get("explicacion") or ""), "replica": v.get("replica"), "replica_hora": _hora(v.get("replica_hora") or ""),
                     "hora": _hora(v["creada"]), "hora_imagen": _hora(tomas.get(v.get("captura_id")) or "") or None})
    salida.sort(key=lambda r: r["hora"] or "")
    return {"fecha": hoy, "reportes": salida, "capataces": capataces, "verificaciones": difs,
            "cerrado": ahora >= f"{hoy} 17:00"}


# ---------------------------------------------------------------- cambios al programa
def _cambios(c, ctx):
    tablas = _tablas(c)
    salida = {"existe": "cambios_programa" in tablas, "filas": [], "propuestas": []}
    if salida["existe"]:
        cols = _columnas(c, "cambios_programa")
        orden = "id" if "id" in cols else "rowid"
        for f in _filas(c, f"SELECT * FROM cambios_programa ORDER BY {orden}"):
            for k in ("aprobado_por", "quien", "actor", "aprobo"):
                if k in f and f[k]:
                    f[k + "_rol"] = ctx["roles"].de(f[k])
            for k in ("motivo",):
                if k in f and f[k]:
                    f[k] = ctx["roles"].limpiar(f[k])
            salida["filas"].append(f)
    for tid, rid in ctx["propuestas"].items():
        t = ctx["tareas"].get(tid)
        if t:
            salida["propuestas"].append({"tipo": "reserva", "tarea": tid, "descripcion": _desc(c, t), "reserva": rid,
                                         "decide": "Capataz (el jefe de terreno puede cambiarla)", "dia": _dia(t["fecha_inicio"])})
    return salida


def _exportar_cambios(formato):
    f = _motor("cambios", "exportar_cambios")
    if f:
        r = f(None, formato)
        return ("\ufeff" if r.get("bom") else "") + r["contenido"]
    with _lectura() as c:
        filas = _filas(c, "SELECT * FROM cambios_programa") if "cambios_programa" in _tablas(c) else []
    if formato == "csv":
        buf = io.StringIO()
        cols = list(filas[0].keys()) if filas else ["tarea_id", "campo", "valor_anterior", "valor_nuevo", "motivo", "aprobado_por", "hora"]
        w = csv.DictWriter(buf, fieldnames=cols, delimiter=";")
        w.writeheader()
        for f in filas:
            w.writerow(f)
        return "\ufeff" + buf.getvalue()
    tareas = []
    for n, f in enumerate(filas, 1):
        tid = f.get("tarea_id") or f.get("tarea") or ""
        nuevo = f.get("valor_nuevo") or ""
        campo = (f.get("campo") or "").lower()
        extra = ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(nuevo)) and "inicio" in campo:
            extra = f"<Start>{nuevo}T08:00:00</Start>"
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(nuevo)) and "fin" in campo:
            extra = f"<Finish>{nuevo}T18:00:00</Finish>"
        tareas.append(f"    <Task><UID>{n}</UID><Name>{xml_escape(str(tid))}</Name>{extra}"
                      f"<Notes>{xml_escape(str(f.get('motivo') or ''))}</Notes></Task>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Project xmlns="http://schemas.microsoft.com/project">\n'
            "  <Name>Cancha Lista - cambios aceptados</Name>\n  <Tasks>\n" + "\n".join(tareas) + "\n  </Tasks>\n</Project>\n")


# ---------------------------------------------------------------- datos y receta
def _fuentes(c, ctx):
    hoy, ahora = ctx["hoy"], ctx["ahora"]
    tablas = _tablas(c)
    if "fuentes" in tablas:
        try:
            filas = _filas(c, "SELECT * FROM fuentes")
            if filas:
                return {"filas": filas, "origen": "motor"}
        except sqlite3.Error:
            pass
    inicio = c.execute("SELECT semana_inicio FROM obra").fetchone()[0]
    viernes = _sumar(inicio, -3)
    cargas = ctx["cargas"]
    capataces_sin = [x["rol"] for x in ctx.get("cierre", {}).get("capataces", []) if not x["reporto"]]
    ult_rep = c.execute("SELECT max(fecha_hora) FROM reportes WHERE fecha_hora<=?", (ahora,)).fetchone()[0]
    ult_conf = c.execute("SELECT max(fecha_hora) FROM mensajes WHERE direccion='entrante' AND persona_id LIKE 'PER-SUB-%' AND fecha_hora<=?", (ahora,)).fetchone()[0]

    def semaforo(hora, max_horas):
        if not hora:
            return "gris"
        edad = (_dt(ahora) - _dt(hora)).total_seconds() / 3600
        return "verde" if edad <= max_horas else ("ambar" if edad <= 2 * max_horas else "rojo")
    filas = [
        {"fuente": "Programa (MS Project, Primavera o Excel)", "cuando": "Carga semanal el viernes y cada vez que planificación sube una versión",
         "ultima": f"{viernes} 17:00", "semaforo": semaforo(f"{viernes} 17:00", 24 * 8), "si_no_llega": "Usa la versión vigente y avisa a oficina técnica",
         "nivel": "1 · archivo", "registros": c.execute("SELECT count(*) FROM tareas").fetchone()[0], "unidad": "tareas"},
        {"fuente": "Receta (APU del presupuesto)", "cuando": "Una vez al partir y cuando cambia el presupuesto", "ultima": f"{inicio} 08:00",
         "semaforo": "verde", "si_no_llega": "—", "nivel": "1 · archivo",
         "registros": c.execute("SELECT count(*) FROM receta_material").fetchone()[0] + c.execute("SELECT count(*) FROM receta_requisito").fetchone()[0], "unidad": "líneas de receta"},
        {"fuente": "Stock de bodega y órdenes de compra", "cuando": CUANDO_SEMANAL["stock"],
         "ultima": cargas.get("stock"), "semaforo": semaforo(cargas.get("stock"), 24 * 8),
         "si_no_llega": "Si la carga tiene más de 8 días, se la pide al bodeguero en el mensaje de las 18:00", "nivel": "1 · archivo semanal",
         "registros": c.execute("SELECT count(*) FROM materiales").fetchone()[0] + c.execute("SELECT count(*) FROM pedidos").fetchone()[0], "unidad": "materiales y OC"},
        {"fuente": "Protocolos (oficina técnica)", "cuando": CUANDO_SEMANAL["protocolos"], "ultima": cargas.get("protocolos"),
         "semaforo": semaforo(cargas.get("protocolos"), 24 * 8),
         "si_no_llega": "Si la planilla tiene más de 8 días, se la pide a oficina técnica en el mensaje de las 18:00", "nivel": "1 · archivo semanal", "registros": c.execute("SELECT count(*) FROM protocolos").fetchone()[0], "unidad": "protocolos"},
        {"fuente": "Avance (cierre de jornada)", "cuando": "Cierre de jornada, 17:00 a 17:45", "ultima": ult_rep,
         "semaforo": ("ambar" if (capataces_sin and ahora >= f"{hoy} 17:45") else semaforo(ult_rep, 26)),
         "si_no_llega": "La tarea previa queda «por confirmar» y se pregunta al capataz en la revisión", "nivel": "0 · WhatsApp",
         "registros": c.execute("SELECT count(*) FROM reportes WHERE fecha_hora<=?", (ahora,)).fetchone()[0], "unidad": "reportes",
         "nota": ("Sin cierre: " + ", ".join(capataces_sin)) if capataces_sin else ""},
        {"fuente": "Cuadrilla (confirmación del capataz)", "cuando": "En el cierre y otra vez a las 07:00", "ultima": ult_rep,
         "semaforo": semaforo(ult_rep, 26), "si_no_llega": "Pregunta", "nivel": "0 · WhatsApp",
         "registros": c.execute("SELECT count(*) FROM asistencia_cuadrilla").fetchone()[0], "unidad": "confirmaciones"},
        {"fuente": "Subcontrato (confirmación del contacto)", "cuando": "Se pregunta en la revisión de las 18:00", "ultima": ult_conf,
         "semaforo": semaforo(ult_conf, 26) if ult_conf else "gris", "si_no_llega": "Escala", "nivel": "0 · WhatsApp",
         "registros": c.execute("SELECT count(*) FROM confirmacion_subcontrato").fetchone()[0], "unidad": "confirmaciones"},
    ]
    return {"filas": filas, "origen": "vista"}


# ESPEC §19: las bases llegan UNA VEZ POR SEMANA; lo que cambia en la semana llega por WhatsApp.
FUENTES_SEMANALES = ("programa", "stock", "ordenes_compra", "protocolos")
CUANDO_SEMANAL = {
    "stock": "Carga semanal (kárdex y órdenes abiertas); en la semana, llegadas y conteos por WhatsApp.",
    "ordenes_compra": "Carga semanal (kárdex y órdenes abiertas); en la semana, llegadas y conteos por WhatsApp.",
    "protocolos": "Planilla semanal; la oficina técnica confirma por WhatsApp.",
}
DIAS_CARGA_VIGENTE = 8


def _cargas(c, ahora):
    """Última carga de cada base semanal (tabla `cargas` del motor), hasta el reloj de la obra."""
    salida = {}
    try:
        for f in FUENTES_SEMANALES:
            r = c.execute("SELECT max(cargado_en) FROM cargas WHERE fuente=? AND cargado_en<=?", (f, ahora)).fetchone()
            if r and r[0]:
                salida[f] = r[0][:16]
    except sqlite3.Error:
        pass
    return salida


def _carga_txt(momento):
    """«carga semanal del martes 15, 17:30»."""
    if not momento:
        return "carga semanal"
    return f"carga semanal del {_dia(momento)} {int(momento[8:10])}, {momento[11:16]}"


def _fuentes_con_whatsapp(c, ctx, m):
    """Las fuentes que llegan por WhatsApp (subcontratos, cuadrillas, avance) se actualizan con cada respuesta: su
    «última carga» es la respuesta más reciente de quien la da, no solo la carga del archivo."""
    if not isinstance(m, dict) or not isinstance(m.get("frescura"), list):
        return m
    ahora = ctx["ahora"]

    def ultimo(sql, args=()):
        try:
            return c.execute(sql, (*args, ahora)).fetchone()[0]
        except sqlite3.Error:
            return None
    por_fuente = {
        "subcontratos": ultimo("""SELECT max(m.fecha_hora) FROM mensajes m JOIN personas p ON p.id=m.persona_id
                                  WHERE m.direccion='entrante' AND p.rol='contacto_subcontrato' AND m.fecha_hora<=?"""),
        # Solo las respuestas a preguntas de asistencia (cuántos van, el otro día de la tarea, el cierre), no un
        # «Acepto la reserva».
        "cuadrillas": ultimo("""SELECT max(e.fecha_hora) FROM mensajes e JOIN mensajes q ON e.clave = 'resp:' || q.id
                                WHERE e.direccion='entrante' AND (q.clave LIKE 'asistencia:%' OR q.clave LIKE '%:mano_obra:%'
                                      OR q.clave LIKE 'dia:%' OR q.clave LIKE 'cierre%') AND e.fecha_hora<=?"""),
        "avance": ultimo("SELECT max(fecha_hora) FROM reportes WHERE fecha_hora<=?"),
    }
    filas = []
    for f in m["frescura"]:
        f = dict(f)
        if f.get("fuente") in CUANDO_SEMANAL:          # §19: carga semanal; al día si tiene 8 días o menos
            f["cuando_se_lee"] = CUANDO_SEMANAL[f["fuente"]]
            if f.get("ultima"):
                edad = _dt(ahora) - _dt(f["ultima"])
                f["estado"] = "al_dia" if edad <= timedelta(days=DIAS_CARGA_VIGENTE) else "atrasada"
                f["regla"] = f"vigente si la carga tiene {DIAS_CARGA_VIGENTE} días o menos"
        nueva = por_fuente.get(f.get("fuente"))
        if nueva and nueva > (f.get("ultima") or ""):
            f["ultima"] = nueva
            f["estado"] = "al_dia"
            f["edad"] = "última respuesta por WhatsApp"
        filas.append(f)
    return {**m, "frescura": filas}


def _recetas(c):
    partidas = _filas(c, "SELECT * FROM partidas ORDER BY orden")
    salida = []
    for p in partidas:
        mats = _filas(c, """SELECT rm.*, m.nombre, m.unidad FROM receta_material rm JOIN materiales m ON m.id=rm.material_id
                             WHERE rm.partida_id=?""", (p["id"],))
        reqs = _filas(c, "SELECT * FROM receta_requisito WHERE partida_id=?", (p["id"],))
        cu = c.execute("""SELECT cu.*, e.tipo AS empresa_tipo, e.nombre AS empresa FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id
                           WHERE cu.especialidad=?""", (p["especialidad"],)).fetchone()
        equipos = []
        for q in reqs:
            if q["tipo"] == "equipo":
                eq = c.execute("SELECT nombre FROM equipos WHERE id=?", (q["referencia"],)).fetchone()
                equipos.append(eq[0] if eq else q["referencia"])
        salida.append({"id": p["id"], "nombre": p["nombre"], "unidad": p["unidad"], "especialidad": p["especialidad"],
                       "rendimiento_dia": p["rendimiento_dia"], "eett": p["eett"],
                       "materiales": [{"material": m["material_id"], "nombre": m["nombre"], "unidad": m["unidad"], "consumo": m["cantidad_por_unidad"]} for m in mats],
                       "equipos": equipos, "protocolos": [q["referencia"].replace("_", " ") for q in reqs if q["tipo"] == "protocolo"],
                       "cuadrilla": cu["nombre"] if cu else None, "dotacion": cu["trabajadores"] if cu else None,
                       "subcontrato": (cu["empresa"] if cu and cu["empresa_tipo"] == "subcontrato" else None),
                       "imagen": p.get("verificable_imagen")})
    return salida


# ---------------------------------------------------------------- composición
def componer(c):
    """Todo lo que dibujan las pantallas. Cada sección se calcula aparte: si una falla, las demás siguen."""
    errores = []

    def seccion(nombre, fn, defecto):
        try:
            return fn()
        except Exception as exc:  # la vista nunca se cae porque falte una clave o una tabla
            errores.append({"seccion": nombre, "error": f"{type(exc).__name__}: {exc}"})
            return defecto

    ahora = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
    hoy = ahora[:10]
    manana = _habil_siguiente(hoy)
    obra = dict(c.execute("SELECT * FROM obra").fetchone())
    roles = Roles(c)
    tareas = _tareas(c)
    previas, sucesoras = _dependencias(c)
    revision = _ajuste(c, f"revision:{hoy}")
    # ESPEC §19: las bases llegan una vez por semana; a las 17:30 se arma la «foto del día» (base semanal + WhatsApp).
    foto_dia = f"{hoy} 17:30" if ahora >= f"{hoy} 17:30" else f"{_habil_anterior(hoy)} 17:30"
    ctx = {"ahora": ahora, "hoy": hoy, "manana": manana, "roles": roles, "tareas": tareas, "previas": previas, "sucesoras": sucesoras,
           "declaraciones": _declaraciones(c, ahora), "verificaciones": _verificaciones(c, ahora), "restricciones": _restricciones(c),
           "foto_dia": foto_dia, "cargas": _cargas(c, ahora)}
    ctx["propuestas"] = seccion("propuestas", lambda: {r["tarea_id"]: r["reserva_id"] for r in c.execute("SELECT * FROM propuestas_reserva")}, {})

    def propuestas_vigentes():
        # El paquete de cambios (MOTOR-B) manda: «Ver otra» o «No, gracias» cambian la reserva vigente.
        if "cambios_programa" not in _tablas(c):
            return {}
        vig, aceptadas = {}, {}
        for r in c.execute("""SELECT tarea_reemplazada, tarea_id, estado FROM cambios_programa
                              WHERE origen='reserva' AND tarea_reemplazada IS NOT NULL ORDER BY id"""):
            if r["estado"] in ("propuesto", "aceptado"):
                vig[r["tarea_reemplazada"]] = r["tarea_id"]
                if r["estado"] == "aceptado":
                    aceptadas[r["tarea_reemplazada"]] = r["tarea_id"]
            elif vig.get(r["tarea_reemplazada"]) == r["tarea_id"]:
                vig.pop(r["tarea_reemplazada"])
        ctx["reservas_aceptadas"] = aceptadas
        return vig
    vigentes = seccion("propuestas_vigentes", propuestas_vigentes, {})
    if vigentes or ctx.get("reservas_aceptadas") is not None:
        rechazadas = set()
        if "cambios_programa" in _tablas(c):
            rechazadas = {r[0] for r in c.execute("SELECT tarea_reemplazada FROM cambios_programa WHERE origen='reserva' AND estado='rechazado'")}
        ctx["propuestas"] = {**{k: v for k, v in ctx["propuestas"].items() if k not in rechazadas}, **vigentes}
    ctx.setdefault("reservas_aceptadas", {})
    fin_semana = _sumar(obra["semana_inicio"], 5)
    hasta = max(fin_semana, _sumar(manana, 5))
    ctx["material"] = seccion("material", lambda: _flujo_material(c, tareas, manana, hasta), {})

    def desglose_material():
        # ESPEC §17.1: la regla de asignación es la del motor (revisar_recetas, que no escribe nada). La vista muestra su
        # desglose: «26 en bodega − 8 para T-018 (mié) − 18 para T-020 (mié, hoy bloqueada) = 0 para el jueves».
        from .motor import revisar_recetas, desglose_texto
        r = revisar_recetas(desde=manana, hasta=hasta, con=c)
        return {"datos": r.get("desglose") or {}, "texto": desglose_texto}
    ctx["desglose"] = seccion("desglose_material", desglose_material, {"datos": {}, "texto": None})

    def arrastre():
        from .lista import lista_priorizada
        lp = lista_priorizada(con=c)
        ctx["por_confirmar"] = set(lp.get("por_confirmar") or [])
        return set(lp.get("en_riesgo_por_arrastre", []))
    ctx["arrastre"] = seccion("arrastre", arrastre, set())
    ctx.setdefault("por_confirmar", set())

    contrato = seccion("contrato", lambda: _contrato(c), {})

    def tablero():
        salida = {}
        for t in sorted(tareas.values(), key=lambda t: (t["fecha_inicio"], t["id"])):
            if not (manana <= t["fecha_inicio"] <= _sumar(manana, 5)) or t["estado"] in ("cumplida",):
                continue
            ch = _chequeos(c, t, ctx)
            ev = _estado_vista(t, ch, bool(revision), ctx["por_confirmar"], t["fecha_inicio"] == manana)
            ch = _fichas_segun_motor(ch, ev)
            ultimo = c.execute("SELECT * FROM eventos_tarea WHERE tarea_id=? AND fecha_hora<=? ORDER BY fecha_hora DESC, id DESC LIMIT 1",
                               (t["id"], ahora)).fetchone()
            salida[t["id"]] = {"id": t["id"], "descripcion": _desc(c, t), "fecha": t["fecha_inicio"], "dia": _dia(t["fecha_inicio"]),
                               "es_manana": t["fecha_inicio"] == manana, "partida": t["partida_nombre"], "partida_id": t["partida_id"],
                               "recinto": t["recinto_id"], "lugar": _lugar(t), "cuadrilla": t["cuadrilla_nombre"], "capataz": roles.de(t["capataz_id"]),
                               "empresa": t["empresa_nombre"], "cantidad": t["cantidad"], "unidad": t["unidad"],
                               "jornadas": round(t["cantidad"] / (t["rendimiento_dia"] or 1), 2), "trabajadores": t["trabajadores"],
                               "holgura": t["holgura_dias"], "sucesoras": t["sucesoras"], "hh": _hh(t, c), "estado": t["estado"],
                               "estado_vista": ev, "chequeos": ch, "reserva": ctx["propuestas"].get(t["id"]),
                               "arrastre": t["id"] in ctx["arrastre"], "previas": previas.get(t["id"], []),
                               # Para el control «Reprogramar» de Cambios: el día que sugiere el motor (cambios.sugerir_fecha).
                               "sugerencia": _sugerencia(c, t["id"]) if ev in ("bloqueada", "en_riesgo") else None,
                               "ultimo_evento": ({"hora": ultimo["fecha_hora"], "motivo": roles.limpiar(ultimo["motivo"]),
                                                  "actor": "agente" if ultimo["actor"] == "agente" else roles.de(ultimo["actor"])} if ultimo else None)}
        # Lo que manda el motor, si lo publica (contrato): estado de la tarea para la vista.
        for tid, ev in (contrato.get("estados_vista") or {}).items():
            if tid in salida and ev in ("liberada", "en_riesgo", "bloqueada", "por_confirmar"):
                salida[tid]["estado_vista"] = ev
        return salida
    tab = seccion("tablero", tablero, {})
    revisadas = {}
    if revision:
        revisadas[revision[:16]] = len([t for t in tareas.values() if manana <= t["fecha_inicio"] <= fin_semana
                                        and t["estado"] not in ("en_ejecucion", "cumplida", "desviada")])
    ctx["revisadas_por_hora"] = revisadas
    ctx["cierre"] = seccion("cierre", lambda: _cierre(c, ctx), {})
    vista = {
        "ok": True, "ahora": ahora, "hoy": hoy, "manana": manana, "hora": ahora[11:16], "fecha_larga": _fecha_larga(hoy),
        "manana_larga": _fecha_larga(manana), "dia": _dia(hoy), "obra": {"nombre": obra.get("nombre"), "pisos": obra.get("pisos"), "etapa": obra.get("etapa"),
                                                                        "semana_inicio": obra.get("semana_inicio")},
        "modo": _ajuste(c, "modo", "demo"), "revision": revision, "lista_enviada": _ajuste(c, f"lista:{hoy}"),
        "agente": _estado_agente(ahora),
        "agenda": seccion("agenda", lambda: _agenda(contrato, ahora), []),
        "personas": [{"id": pid, "rol": roles.de(pid), "tipo": p["rol"], "telefono_real": bool(p.get("chat_id"))}
                     for pid, p in sorted(roles.personas.items(), key=lambda x: roles.de(x[0]))],
        "tablero": list(tab.values()),
        "mensajes": seccion("mensajes", lambda: _mensajes(c, roles, ahora), []),
        # Preguntas en cola (MOTOR-A: una pregunta con botones a la vez; la siguiente sale cuando la persona contesta).
        "mensajes_en_cola": seccion("mensajes_en_cola", lambda: {r[0]: r[1] for r in c.execute(
            "SELECT persona_id, count(*) FROM mensajes WHERE direccion='saliente' AND canal='cola' GROUP BY persona_id")}, {}),
        "timeline": seccion("timeline", lambda: _linea_de_tiempo(c, ctx), []),
        "persecucion": seccion("persecucion", lambda: _persecucion(c, ctx), []),
        "lista_corta": seccion("lista_corta", lambda: _lista_corta(c, ctx, tab, contrato), []),
        "lista_enviada_detalle": seccion("lista_enviada_detalle", lambda: _lista_enviada(c, ctx), None),
        "lista_extras": seccion("lista_extras", lambda: _lista_extras(c, ctx), None),
        "reservas": seccion("reservas", lambda: _reservas(c, ctx), []),
        "cierre": ctx["cierre"],
        "semana": seccion("semana", lambda: _semana(c, ctx), {}),
        "cambios": seccion("cambios", lambda: _cambios(c, ctx), {}),
        "fuentes": seccion("fuentes", lambda: _fuentes(c, ctx), {}),
        "recetas": seccion("recetas", lambda: _recetas(c), []),
        "variables": [{"clave": v, "etiqueta": e, **RECETA_VARIABLES[v]} for v, e, _ in VARIABLES],
        "cifras": seccion("cifras", lambda: _cifras(c, ctx, tab), {}),
        "contrato": contrato,
        "motor": {  # MOTOR-B (CONTRATO_VISTA §2.13): si está, manda; si falla, la pantalla usa el respaldo de arriba
            "reservas": seccion("motor.reservas", lambda: _de_motor("reserva", c), None),
            "cambios": seccion("motor.cambios", lambda: _cambios_con_programa(c), None),
            "semana": seccion("motor.semana", lambda: _de_motor("semana", c), None),
            "fuentes": seccion("motor.fuentes", lambda: _fuentes_con_whatsapp(c, ctx, _de_motor("fuentes", c)), None),
        },
        "errores": errores,
    }
    _semana_desde_motor(vista)
    try:
        _reservas_con_whatsapp(vista)
    except Exception as e:  # la pantalla tiene su propio respaldo; esto no puede tumbar la vista
        errores.append({"seccion": "motor.reservas.whatsapp", "error": f"{type(e).__name__}: {e}"})
    return vista


# Mensajes que no salieron (o todavía no): la tarjeta no los muestra como «lo que recibió».
NO_SALIERON = ("cola", "pendiente", "noche")
_PROPUESTA_RESERVA = re.compile(r"reserva|propongo", re.I)
_CODIGOS_TAREA = re.compile(r"\s*\((?:T|TR)-\d+(?:\s*(?:,|y)\s*(?:T|TR)-\d+)*\)")   # = herramientas._CODIGOS_ENTRE_PARENTESIS


def _es_propuesta_reserva(m):
    clave = m.get("clave") or ""
    if clave.startswith(("reserva_aceptada", "reserva_rechazada")):
        return False
    return "reserva" in clave or bool(_PROPUESTA_RESERVA.search(m.get("texto") or ""))


def _reservas_con_whatsapp(vista):
    """R8: por cada embudo de Reservas, el WhatsApp que de verdad recibió el capataz, buscado por `mensajes.tarea_id`
    (la tarea que no parte) y no por el código dentro del texto: desde `herramientas.sin_codigos` los mensajes a
    capataces ya no traen «T-017» ni «TR-05». Agrega a cada embudo:
      whatsapp      el último mensaje saliente de propuesta de reserva a ese capataz por esa tarea (o None);
      conversacion  ese día, desde la primera propuesta: lo que se le envió por esa tarea y lo que contestó;
      por_enviar    si todavía no sale nada: el texto del agente sin códigos, tal como saldría por WhatsApp."""
    mot = (vista.get("motor") or {}).get("reservas")
    if not isinstance(mot, dict):
        return
    def corto(m):
        return {k: m.get(k) for k in ("id", "hora", "fecha", "direccion", "texto", "botones", "boton", "canal", "clave")}
    ms = [m for m in vista.get("mensajes") or [] if m.get("canal") not in NO_SALIERON]
    for e in mot.get("embudos") or []:
        t = e.get("tarea") or {}
        tid, cap = t.get("id"), t.get("capataz_id")
        suyos = [m for m in ms if m.get("persona_id") == cap]
        props = [m for m in suyos if m.get("direccion") == "saliente" and m.get("tarea_id") == tid and _es_propuesta_reserva(m)]
        e["whatsapp"] = corto(props[-1]) if props else None
        conv = []
        if props:
            dia = props[-1].get("fecha")
            desde = next(m["id"] for m in props if m.get("fecha") == dia)
            enviados = set()
            for m in suyos[next(i for i, x in enumerate(suyos) if x["id"] == desde):]:
                if m.get("direccion") == "saliente" and m.get("tarea_id") == tid:
                    conv.append(corto(m)); enviados.add(m["id"])
                elif m.get("direccion") == "entrante" and (m.get("clave") or "")[5:] in enviados:
                    conv.append(corto(m))
        e["conversacion"] = conv[-6:]
        texto = e.get("mensaje") or ""
        e["por_enviar"] = _CODIGOS_TAREA.sub("", texto) if (e.get("propuesta_id") and not props and texto) else None


def _semana_desde_motor(vista):
    """La pantalla Semana usa el PPC y el Pareto del motor (semana.para_la_vista). Para que vista.json no traiga dos
    cuentas distintas, el respaldo propio toma esos mismos números cuando el motor responde."""
    sem, ppc = vista.get("semana"), ((vista.get("motor") or {}).get("semana") or {}).get("ppc")
    if not isinstance(sem, dict) or not isinstance(ppc, dict) or not ppc.get("semana"):
        return
    try:
        etiquetas = {**ETIQUETA_VARIABLE, "clima": "Clima", "otra": "Otra"}
        sem["pareto"] = [{"causa": x["causa"], "etiqueta": x.get("nombre") or etiquetas.get(x["causa"], x["causa"]),
                          "n": x.get("n", 0), "pct": x.get("pct", 0), "acumulado": x.get("acumulado_pct", 0)}
                         for x in ppc.get("pareto") or []]
        sem["ppc_semana"] = ppc["semana"].get("ppc")
        sem["planificadas"] = ppc["semana"].get("comprometidas")
        sem["cumplidas"] = ppc["semana"].get("cumplidas")
        por_dia = {d["fecha"]: d for d in ppc.get("por_dia") or []}
        for d in sem.get("dias") or []:
            m = por_dia.get(d["fecha"])
            if m:
                d.update({"planificadas": m.get("comprometidas"), "cumplidas": m.get("cumplidas"), "ppc": m.get("ppc")})
        sem["fuente"] = "motor"
    except (KeyError, TypeError):
        pass


def _agenda(contrato, ahora):
    """Cuándo habla el agente hoy: la agenda del motor (agente.agenda.agenda_del_dia); la propia solo de respaldo."""
    hitos = (contrato or {}).get("agenda")
    if isinstance(hitos, list) and hitos:
        salida = []
        for h in hitos:
            # «D…D+5» es notación interna: en pantalla, en palabras.
            que = (h.get("que") or "").replace("de D…D+5", "de las tareas de mañana a 5 días hábiles")
            if h.get("clave") == "frescura" or que.startswith("Revisa la frescura de las fuentes"):
                que = "Foto del día: base semanal + lo de hoy por WhatsApp"   # ESPEC §19
            if h.get("estado") == "no_aplica":   # p. ej. el PPC del viernes 17:00 en otro día
                continue
            salida.append({"hora": h.get("hora"), "regla": h.get("regla"), "a": h.get("a_quien") or "—", "que": que,
                           "pasada": h.get("estado") == "hecho" or (h.get("fecha_hora") or "") <= ahora,
                           "clave": h.get("clave")})
        return salida
    return [{"hora": h, "regla": r, "a": a, "que": q, "pasada": ahora[11:16] >= h} for h, r, a, q in AGENDA]


def _de_motor(modulo, c):
    f = _motor(modulo, "para_la_vista")
    return f(c) if f else None


def _cambios_con_programa(c):
    """`cambios.para_la_vista` más, por fila, cómo la ve el programa de la obra, con las mismas funciones que arman el
    CSV y el XML de MS Project: campo para oficina técnica, UID, WBS, nombre en el programa y si es tarea nueva.
    Así la vista no fija ningún texto sobre el programa."""
    datos = _de_motor("cambios", c)
    if not isinstance(datos, dict):
        return datos
    mod = importlib.import_module("agente.cambios")
    campo_of = getattr(mod, "_campo_oficina", None)
    uid_de = getattr(mod, "uid_de", None)
    wbs_de = getattr(mod, "_wbs_programa", None)
    nombre_de = getattr(mod, "_nombre_programa", None)
    archivo_de = getattr(mod, "_archivo_programa", None)
    try:
        datos["programa_archivo"] = archivo_de(c) if archivo_de else None
    except Exception:
        datos["programa_archivo"] = None
    hechos = {}
    for clave in ("pendientes", "aceptados", "rechazados", "propuestas"):
        for f in datos.get(clave) or []:
            if not isinstance(f, dict) or not f.get("id"):
                continue
            if f["id"] not in hechos:
                extra = {}
                try:
                    if campo_of:
                        extra["campo_programa"] = campo_of(c, f)
                    if uid_de:
                        uid, nueva = uid_de(c, f["tarea_id"])
                        extra.update(uid_programa=uid, nueva_en_programa=bool(nueva))
                    if wbs_de:
                        extra["wbs_programa"] = wbs_de(c, f["tarea_id"])
                    if nombre_de:
                        extra["nombre_programa"] = nombre_de(c, f["tarea_id"])
                except Exception:
                    pass
                hechos[f["id"]] = extra
            f.update(hechos[f["id"]])
    return datos


def _contrato(c):
    """Lo que publica MOTOR (estado_para_la_vista). Se usa tal cual; claves nuevas pasan sin tocarlas."""
    from .lista import estado_para_la_vista
    base = estado_para_la_vista(c)
    base.pop("mensajes", None)          # la vista ya trae los mensajes limpios de nombres
    base.pop("personas", None)
    return base


def _preguntas_cerradas(c, filas, respondidas):
    """Preguntas con botones que ya no esperan respuesta aunque nadie tocó un botón: la vista las muestra con los
    botones apagados. Solo lee lo que el motor ya decidió; no cambia el ruteo de lo que entra.
    · vencidas (ajustes «vencida:MSG-…»): el motor ya no les asigna respuestas;
    · «decision_reserva:T-…» cuando después salió «reserva_aceptada:T-…» o «reserva_rechazada:T-…» a la misma persona;
    · «revision:…:TIPO:DIA» cuando la persona contestó el reintento «reintento:TIPO:DIA:…»;
    · «cierre:…» que el motor da por contestado por otro camino (ESPEC §17.8)."""
    cerradas = {r[0][8:] for r in c.execute("SELECT clave FROM ajustes WHERE clave LIKE 'vencida:%'")}
    salientes = [m for m in filas if m["direccion"] == "saliente"]
    for m in salientes:
        if m["id"] in respondidas or m["id"] in cerradas or not json.loads(m["botones"] or "[]"):
            continue
        clave = m["clave"] or ""
        partes = clave.split(":")
        despues = [x for x in salientes if x["persona_id"] == m["persona_id"] and x["id"] > m["id"]]
        if clave.startswith("decision_reserva:") and len(partes) > 1:
            if any((x["clave"] or "").startswith((f"reserva_aceptada:{partes[1]}:", f"reserva_rechazada:{partes[1]}:"))
                   for x in despues):
                cerradas.add(m["id"])
        elif clave.startswith("revision:") and len(partes) >= 4:
            pref = f"reintento:{partes[2]}:{partes[3]}:"
            if any((x["clave"] or "").startswith(pref) and x["id"] in respondidas for x in despues):
                cerradas.add(m["id"])
        elif clave.startswith("cierre:"):
            try:
                from canal.entrantes import _cierre_cubierto
                if _cierre_cubierto(c, m["persona_id"], m):
                    cerradas.add(m["id"])
            except Exception:
                pass
    return cerradas


def _mensajes(c, roles, ahora):
    salida = []
    respondidas = {r[0][5:] for r in c.execute("SELECT clave FROM mensajes WHERE direccion='entrante' AND clave LIKE 'resp:%'")}
    filas = c.execute("SELECT * FROM mensajes WHERE fecha_hora<=? ORDER BY id", (ahora,)).fetchall()
    try:
        cerradas = _preguntas_cerradas(c, filas, respondidas)
    except Exception:
        cerradas = set()
    for m in filas:
        salida.append({"id": m["id"], "persona_id": m["persona_id"], "rol": roles.de(m["persona_id"]), "hora": _hora(m["fecha_hora"]),
                       "fecha": m["fecha_hora"][:10], "direccion": m["direccion"], "canal": m["canal"], "texto": roles.limpiar(m["texto"]),
                       "botones": json.loads(m["botones"] or "[]"), "boton": m["boton"], "respondida": m["id"] in respondidas,
                       "cerrada": m["id"] in cerradas, "tarea_id": m["tarea_id"], "clave": m["clave"]})
    return salida


def _cifras(c, ctx, tab):
    estados = Counter(t["estado_vista"] for t in tab.values() if t["es_manana"])
    # Una restricción viva cuya tarea ya llegó a su día cuenta como «no se resolvió a tiempo» (regla de cifras.json).
    def llego_el_dia(r):
        t = ctx["tareas"].get(r["tarea_id"])
        return bool(t) and t["fecha_inicio"] <= ctx["hoy"]
    abiertas = sum(1 for r in ctx["restricciones"] if r["estado"] in VIVAS and not llego_el_dia(r))
    resueltas = sum(1 for r in ctx["restricciones"] if r["estado"] == "liberada")
    # Levantadas por orden de quien decide (no son «un dato nuevo» ni una respuesta): se cuentan aparte en Agente en vivo.
    por_orden = sum(1 for r in ctx["restricciones"] if r["estado"] == "liberada" and r.get("liberada_como") == "orden")
    es_vencida = lambda r: r["estado"] == "vencida" or (r["estado"] in VIVAS and llego_el_dia(r))  # noqa: E731
    vencidas = sum(1 for r in ctx["restricciones"] if es_vencida(r))
    por_respuesta = [r for r in ctx["restricciones"] if r["estado"] == "liberada" and r.get("liberada_como") == "respuesta"
                     and (r.get("liberada_en") or "") <= ctx["ahora"]]
    # Tareas liberadas por una respuesta: la misma regla del motor (semana.liberadas_por_respuesta) que usan
    # cifras.json y «HH destrabadas»; incluye la tarea por confirmar cuyo capataz confirmó la previa.
    try:
        from .semana import liberadas_por_respuesta
        tareas_resp = [x["tarea_id"] for x in liberadas_por_respuesta(c, None, ctx["ahora"])]
    except Exception:
        tareas_resp = sorted({r["tarea_id"] for r in por_respuesta})
    con_reserva = {r[0] for r in c.execute("SELECT tarea_id FROM propuestas_reserva WHERE estado!='rechazada' AND propuesta<=?",
                                           (ctx["ahora"],))} if "propuestas_reserva" in _tablas(c) else set()
    vencidas_con_reserva = sum(1 for r in ctx["restricciones"] if es_vencida(r) and r["tarea_id"] in con_reserva)
    # §17.6: una sola fórmula (trabajadores × 8 h × min(1, jornadas)). Lo protegido se cuenta como en Reservas y en
    # Semana: min(jornadas de la tarea frenada, jornadas de la reserva).
    frenadas = [t for t in tab.values() if t["es_manana"] and t["estado_vista"] in ("bloqueada", "en_riesgo")]
    # Como en la lista corta: por cuadrilla y día, la suma de sus tareas con tope de una jornada (§17.6).
    por_cuadrilla = defaultdict(list)
    for t in frenadas:
        base = ctx["tareas"].get(t["id"]) or t
        por_cuadrilla[(base.get("cuadrilla_id") or t.get("cuadrilla"), t.get("fecha"))].append(base)
    hh_riesgo = round(sum(_hh_linea(ts, c) for ts in por_cuadrilla.values()), 1)
    hh_aceptada = round(sum(_hh_protegidas(c, ctx, t["id"], ctx["reservas_aceptadas"].get(t["id"])) for t in frenadas
                            if ctx["reservas_aceptadas"].get(t["id"])), 1)
    hh_propuesta = round(sum(_hh_protegidas(c, ctx, t["id"], t["reserva"]) for t in frenadas
                             if t["reserva"] and not ctx["reservas_aceptadas"].get(t["id"])), 1)
    hh_protegidas = round(hh_aceptada + hh_propuesta, 1)
    try:
        from .lista import dias_cuadrilla_protegidos
        prot = dias_cuadrilla_protegidos(c)
    except Exception:
        prot = {}
    # Solo lo que la persona ya vio (la misma regla de cifras.json): una pregunta en cola o retenida de noche no cuenta.
    vistos = "AND COALESCE(canal,'') NOT IN ('cola','noche')"
    salientes = c.execute(f"SELECT count(*) FROM mensajes WHERE direccion='saliente' AND fecha_hora<=? {vistos}", (ctx["ahora"],)).fetchone()[0]
    entrantes = c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND fecha_hora<=?", (ctx["ahora"],)).fetchone()[0]
    personas = c.execute(f"SELECT count(DISTINCT persona_id) FROM mensajes WHERE direccion='saliente' AND fecha_hora<=? {vistos}", (ctx["ahora"],)).fetchone()[0]
    return {"manana": dict(estados), "manana_total": sum(estados.values()), "restricciones_abiertas": abiertas, "restricciones_resueltas": resueltas,
            "restricciones_vencidas": vencidas, "restricciones_vencidas_con_reserva": vencidas_con_reserva,
            "liberadas_por_respuesta": len(por_respuesta), "liberadas_por_orden": por_orden,
            "tareas_liberadas_por_respuesta": len(tareas_resp), "tareas_liberadas_por_respuesta_ids": tareas_resp,
            "hh_en_riesgo": hh_riesgo, "hh_protegidas_con_reserva": hh_protegidas,
            "hh_protegidas_aceptadas": hh_aceptada, "hh_protegidas_propuestas": hh_propuesta,
            "hh_formula": "trabajadores × 8 h × min(1, jornadas)",
            "mensajes_enviados": salientes, "mensajes_recibidos": entrantes,
            "personas_contactadas": personas,
            **{f"protegidas_{k}": v for k, v in prot.items()}}


def _estado_agente(ahora):
    hora = ahora[11:16]
    dia = datetime.strptime(ahora[:10], "%Y-%m-%d").weekday()
    if dia == 6:
        return {"estado": "silencio", "texto": "En silencio · domingo", "proximo": None}
    activo = "07:00" <= hora < "20:00"
    fin = "13:00" if dia == 5 else None
    proximo = None
    for h, regla, a, que in AGENDA:
        if h > hora and regla != "silencio":
            proximo = {"hora": h, "que": que, "a": a, "regla": regla}
            break
    if proximo is None:
        proximo = {"hora": "07:00", "que": "Plan del día a cada capataz", "a": "Cada capataz", "regla": "reloj", "manana": True}
    return {"estado": "activo" if activo else "silencio", "texto": "Agente activo" if activo else "En silencio (20:00–07:00)",
            "proximo": proximo, "sabado": fin}


# ---------------------------------------------------------------- caché por huella
_CACHE = {"huella": None, "vista": None, "t": 0.0}


def _huella():
    ruta = str(db.ruta_db())
    partes = []
    for suf in ("", "-wal"):
        try:
            st = os.stat(ruta + suf)
            partes.append(f"{st.st_mtime_ns}:{st.st_size}")
        except FileNotFoundError:
            partes.append("-")
    return "|".join(partes)


def vista_actual(forzar=False):
    with CANDADO:
        h = _huella()
        if not forzar and _CACHE["huella"] == h and _CACHE["vista"] is not None and time.time() - _CACHE["t"] < 20:
            return _CACHE["vista"]
        try:
            with _lectura() as c:
                datos = componer(c)
        except FileNotFoundError as exc:
            datos = {"ok": False, "cargando": True, "error": str(exc)}
        except sqlite3.Error as exc:
            datos = {"ok": False, "cargando": True, "error": f"Base ocupada: {exc}"}
        datos["huella"] = _hash(json.dumps(datos, ensure_ascii=False, sort_keys=True, default=str))
        _CACHE.update(huella=h, vista=datos, t=time.time())
        return datos


def _hash(texto):
    import hashlib
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- escenarios para el inyector
def _escenarios():
    if not ESCENARIOS.exists():
        return []
    try:
        datos = json.loads(ESCENARIOS.read_text(encoding="utf-8"))
    except Exception:
        return []
    roles = None
    try:
        with _lectura() as c:
            roles = Roles(c)
    except Exception:
        pass
    salida = []
    for e in datos.get("escenarios", []):
        en = e.get("entrada") or {}
        persona = en.get("persona_id") or ""
        canal = en.get("canal") or ""
        contenido = str(en.get("contenido") or "")
        ejecutable, accion = False, None
        if persona.startswith("PER-") and canal.startswith("whatsapp") and contenido:
            ejecutable = True
            accion = {"tipo": "entrante", "persona": persona, "boton" if canal == "whatsapp_boton" else "texto": contenido}
        elif canal == "reloj" and contenido.startswith("avanzar "):
            ejecutable = True
            accion = {"tipo": "avanzar", "hasta": contenido.split(" ", 1)[1]}
        elif "stock MAT-" in contenido:
            m = re.search(r"stock (MAT-[A-Z]+) (\d+)", contenido)
            if m:
                ejecutable, accion = True, {"tipo": "stock", "material": m[1], "cantidad": int(m[2])}
        limpio = (lambda s: roles.limpiar(s)) if roles else (lambda s: s)
        salida.append({"id": e.get("id"), "grupo": e.get("grupo"), "titulo": limpio(e.get("titulo") or ""),
                       "hora": (e.get("hora_simulada") or "")[11:16], "momento": e.get("hora_simulada"),
                       "persona": persona, "rol": (roles.de(persona) if roles and persona.startswith("PER-") else persona),
                       "contenido": limpio(contenido), "ejecutable": ejecutable, "accion": accion})
    return salida


# ---------------------------------------------------------------- escenarios rápidos (botones del simulador)
RAPIDOS = {
    "bodega_no": "Bodega dice que no",
    "oc_atrasada": "El proveedor atrasa la OC",
    "falta_cuadrilla": "Falta la cuadrilla",
    "subcontrato_si": "Subcontrato confirma",
    "protocolo_ok": "Oficina técnica aprueba el protocolo",
    "stock_repone": "Bodega repone pasta muro",
}


TITULOS_RAPIDOS = {
    "bodega_no": ("Bodega dice que no", "Después de las 18:00: «No hay nada pedido» y escala al tiro."),
    "oc_atrasada": ("El proveedor atrasa la OC", "La orden de compra de mañana llega dos días tarde."),
    "falta_cuadrilla": ("Falta la cuadrilla", "Una cuadrilla de mañana queda con menos gente."),
    "subcontrato_si": ("Subcontrato confirma", "Puertas y ventanas: «Sí, mañana vamos»."),
    "subcontrato_no": ("Subcontrato dice que no", "Puertas y ventanas: «No, mañana no vamos»."),
    "protocolo_ok": ("Oficina técnica aprueba el protocolo", "Protocolo del dormitorio 401 aprobado."),
    "stock_repone": ("Bodega repone pasta muro", "Entran 60 sacos al stock."),
    "llegada": ("Llegan 40 sacos de pasta muro", "Bodega avisa una recepción."),
    "conteo_no": ("Bodega corrige el conteo", "«No, hay 20»: el conteo manda sobre el registro."),
    "cierre_todo": ("Capataz eléctrico: «todo listo»", "Cierre de jornada en una frase."),
}


def _rapidos_del_motor():
    return list(getattr(demo, "ESCENARIOS", {}) or {})


def _lista_rapidos():
    ids = _rapidos_del_motor() or list(RAPIDOS)
    try:  # títulos que publica el motor (lista.ESCENARIOS_RAPIDOS) para escenarios que la vista todavía no conoce
        from .lista import ESCENARIOS_RAPIDOS
        del_motor = {e["id"]: e.get("titulo") for e in ESCENARIOS_RAPIDOS if e.get("id")}
    except Exception:
        del_motor = {}
    return [{"id": k, "titulo": TITULOS_RAPIDOS.get(k, (del_motor.get(k) or RAPIDOS.get(k) or k.replace("_", " ").capitalize(), ""))[0],
             "detalle": TITULOS_RAPIDOS.get(k, ("", ""))[1]} for k in ids]


def _rapido(tipo):
    """Cambios en vivo. Lo que dice una persona entra por demo.entrante (el mismo camino que WhatsApp);
    lo que cambia un dato de origen (stock, OC, asistencia) usa la función del motor si existe."""
    if tipo in _rapidos_del_motor():
        return demo.ejecutar("escenario", {"id": tipo})
    if tipo == "bodega_no":
        return demo.entrante("PER-BOD", "No hay nada pedido.")
    if tipo == "subcontrato_si":
        return demo.entrante("PER-SUB-CAR", "Sí, mañana vamos con los dos maestros.")
    if tipo == "protocolo_ok":
        return demo.entrante("PER-OT", "Aprobé el protocolo de instalaciones del dormitorio 401.")
    if tipo == "stock_repone":
        return demo.stock("MAT-PASTA", 60, "PER-BOD")
    if tipo == "oc_atrasada":
        f = getattr(demo, "atrasar_pedido", None) or getattr(demo, "atraso_oc", None)
        if f:
            return f("PED-01")
        return _evento_dato("oc_atrasada")
    if tipo == "falta_cuadrilla":
        f = getattr(demo, "falta_cuadrilla", None)
        if f:
            return f()
        return _evento_dato("falta_cuadrilla")
    raise ValueError("Escenario rápido desconocido.")


def _evento_dato(tipo):
    """Respaldo mientras MOTOR publica demo.atrasar_pedido / demo.falta_cuadrilla (pedido en COORDINACION_MOTOR.md).

    Simula la exportación de una fuente (ERP u hoja de asistencia) y le pide al motor que reevalúe, igual que demo.stock."""
    from . import motor
    from .db import abrir, fecha_hoy
    with abrir() as c:
        hoy = fecha_hoy(c)
        manana = _habil_siguiente(hoy)
        if tipo == "oc_atrasada":
            p = c.execute("SELECT * FROM pedidos WHERE estado IN ('confirmado','solicitado') ORDER BY fecha_llegada, id LIMIT 1").fetchone()
            if not p:
                raise ValueError("No hay órdenes de compra por llegar.")
            nueva = _sumar(max(p["fecha_llegada"], manana), 2)
            c.execute("UPDATE pedidos SET fecha_llegada=?, estado='atrasado' WHERE id=?", (nueva, p["id"]))
        else:
            t = c.execute("""SELECT t.cuadrilla_id, t.fecha_inicio, cu.capataz_id, cu.trabajadores FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                              WHERE t.fecha_inicio=? AND t.estado NOT IN ('bloqueada','cumplida') ORDER BY t.holgura_dias, t.id LIMIT 1""", (manana,)).fetchone()
            if not t:
                raise ValueError("No hay cuadrillas programadas para mañana.")
            c.execute("INSERT OR REPLACE INTO asistencia_cuadrilla(cuadrilla_id, fecha, requeridos, confirmados) VALUES(?,?,?,?)",
                      (t["cuadrilla_id"], t["fecha_inicio"], t["trabajadores"], max(t["trabajadores"] - 2, 0)))
        # Es un dato de origen (ERP u hoja de asistencia), no algo que dijo una persona: lo reevalúa el agente (§15.5).
        resultado = motor.reevaluar("agente", con=c)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return resultado


# ---------------------------------------------------------------- aplicación
# ---------------------------------------------------------------- /escenario: espejo del WhatsApp y «el pulpo» en vivo
ESCENARIO = WEB / "escenario.html"
HISTORIA_PERSONAS = ("PER-CAP-TAB", "PER-JT", "PER-CAP-CIE")
HITOS_HISTORIA = [  # respaldo si MOTOR-A no publica demo.HITOS_HISTORIA; «desde» = hora del día en que el hito se enciende
    {"hora": "17:00", "desde": "17:00", "titulo": "Cierre del día: el capataz cuenta qué hizo"},
    {"hora": "18:00–18:30", "desde": "18:00", "titulo": "Revisa mañana y persigue lo que falta"},
    {"hora": "19:05", "desde": "19:05", "titulo": "Propone el cambio al jefe de terreno"},
    {"hora": "07:00", "desde": "07:00", "titulo": "Plan del día para cada capataz"},
]
# Las notas de voz se marcan SOLO en la base (ajustes «voz:MSG-…», que escriben _marcar_voz y canal/whatsapp._marcar_voz).
# Antes había además un dict en memoria: al reiniciar la base los ids vuelven a MSG-0001 y un texto escrito aparecía
# como nota de voz (R8, escenario_vivo #2). La marca en la base se borra con la base.


def _sufijo(chat_id):
    """Solo los 4 últimos dígitos del teléfono real: el número completo nunca sale de la base."""
    d = re.sub(r"\D", "", str(chat_id or ""))
    return f"···{d[-4:]}" if len(d) >= 4 else ""


def _hitos_historia(ahora):
    """Los hitos de la historia (demo.HITOS_HISTORIA de MOTOR-A; si no está, los de respaldo). El actual es el último ya
    alcanzado por el reloj, igual que demo.estado_caso. Título corto para la franja y el resto como bajada."""
    hitos = getattr(demo, "HITOS_HISTORIA", None) or HITOS_HISTORIA
    destino = getattr(demo, "_destino_hito", None)
    hora = ahora[11:16]
    salida, actual = [], -1
    for i, h in enumerate(hitos):
        h = dict(h) if isinstance(h, dict) else {"hora": str(h), "titulo": ""}
        crudo = str(h.get("hora", ""))
        limpia = crudo.replace("manana_", "")
        titulo = str(h.get("titulo") or "")
        corto, _, bajada = titulo.partition(": ")
        etiqueta = h.get("etiqueta") or ("18:00–18:30" if limpia == "18:30" and "18:00" in titulo else limpia)
        if destino:
            try:
                alcanzado = destino(crudo) <= ahora
            except Exception:
                alcanzado = False
        else:   # respaldo sin fechas: por la hora del día (en la mañana manda el de las 07:00)
            d = str(h.get("desde") or limpia).zfill(5)
            alcanzado = (hora < "12:00" and d < "12:00" and hora >= d) or (hora >= "12:00" and d >= "12:00" and hora >= d) \
                or (hora < "12:00" and d >= "12:00")
        if alcanzado:
            actual = i
        # El minuto donde empieza la historia de este momento («18:00–18:30» empieza con la revisión de las 18:00): ahí
        # se para la pantalla al llegar al momento, no en el último paso del reloj (R9, escenario_vivo #5).
        ancla = None
        if destino:
            try:
                ancla = destino(crudo.replace(limpia, str(etiqueta).split("–")[0].strip()))
            except Exception:
                ancla = None
        salida.append({"hora": etiqueta, "destino": crudo, "desde": limpia, "ancla": ancla, "titulo": corto.strip(),
                       "bajada": bajada.strip(), "persona": h.get("persona"), "decir": list(h.get("decir") or []),
                       "alcanzado": alcanzado})
    for i, h in enumerate(salida):
        h["estado"] = "actual" if i == actual else ("pasado" if i < actual else "futuro")
    return salida


def _texto_corto(texto, n=140):
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def _voces(c):
    voces = {}
    try:
        for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'voz:MSG-%'"):
            try:
                voces[clave[4:]] = float(json.loads(valor).get("seg", 0)) if str(valor).startswith("{") else float(valor or 0)
            except (ValueError, TypeError, AttributeError):
                voces[clave[4:]] = 0
    except sqlite3.Error:
        pass
    return voces


def _causas(c, filas, previas):
    """Para cada saliente: el entrante que lo provocó («causa») y, si viene de horas antes, la nota de origen («raiz»).
    Si MOTOR-A publica mensajes.causa_id o demo.causa_de, manda eso; si no, el respaldo descrito en COORDINACION (15:50)."""
    causa, raiz = {}, {}
    cols = _columnas(c, "mensajes")
    if "causa_id" in cols:
        for f in c.execute("SELECT id, causa_id FROM mensajes WHERE causa_id IS NOT NULL"):
            causa[f[0]] = f[1]
    causa_de = getattr(demo, "causa_de", None)
    reportes = defaultdict(set)      # (persona, minuto) → tareas declaradas en ese reporte
    try:
        for f in c.execute("SELECT r.persona_id, r.fecha_hora, rt.tarea_id FROM reportes r JOIN reporte_tarea rt ON rt.reporte_id=r.id"):
            reportes[(f[0], f[1][:16])].add(f[2])
    except sqlite3.Error:
        pass
    restr = {f["id"]: f for f in _filas(c, "SELECT id, tarea_id, tipo, detalle, origen FROM restricciones")}
    reemplazos = defaultdict(set)
    try:
        for f in c.execute("SELECT tarea_id, tarea_reemplazada FROM cambios_programa WHERE tarea_reemplazada IS NOT NULL"):
            reemplazos[f[0]].add(f[1])
    except sqlite3.Error:
        pass
    tipos = {f[0]: f[1] for f in c.execute("SELECT id, rol FROM personas")}
    voces = _voces(c)
    ultimo = None          # último entrante visto (mismo minuto = causa directa)
    entrantes = []
    for m in filas:
        if m["direccion"] == "entrante":
            ultimo = m
            # solo un reporte (o la respuesta de un capataz) puede ser la nota de origen de algo que pasa horas después
            if tipos.get(m["persona_id"]) != "capataz" and (m["persona_id"], m["fecha_hora"][:16]) not in reportes:
                continue
            tareas = set(reportes.get((m["persona_id"], m["fecha_hora"][:16]), set()))
            if m["tarea_id"]:
                tareas.add(m["tarea_id"])
            r = restr.get(m["restriccion_id"]) if m["restriccion_id"] else None
            if r and r["tarea_id"]:
                tareas.add(r["tarea_id"])
            entrantes.append((m, tareas))
            continue
        mid = m["id"]
        if mid not in causa and causa_de:
            try:
                valor = causa_de(c, mid)
                if valor:
                    causa[mid] = valor
            except Exception:
                pass
        if mid not in causa:
            if ultimo is not None and ultimo["fecha_hora"][:16] == m["fecha_hora"][:16]:
                causa[mid] = ultimo["id"]
            else:
                causa[mid] = f"hito:{m['fecha_hora'][11:16]}"
        # la nota de origen: un entrante de antes que habló de esta tarea o de su tarea previa
        tareas = set()
        if m["tarea_id"]:
            tareas.add(m["tarea_id"])
        r = restr.get(m["restriccion_id"]) if m["restriccion_id"] else None
        if r:
            if r["tarea_id"]:
                tareas.add(r["tarea_id"])
            tareas |= set(re.findall(r"\bT-\d{3}\b", r["detalle"] or ""))
        for t in list(tareas):
            tareas |= set(previas.get(t, [])) | reemplazos.get(t, set())
        directo = causa[mid]
        for e, te in reversed(entrantes):
            if e["fecha_hora"][:16] >= m["fecha_hora"][:16] and e["id"] == directo:
                continue
            if e["fecha_hora"][:10] < _sumar(m["fecha_hora"][:10], -3):
                break
            if te & tareas and e["id"] != directo:
                # del mismo minuto y la misma persona, la nota de voz (o el primer mensaje): no el «Sí, correcto»
                grupo = [x for x, _ in entrantes if x["persona_id"] == e["persona_id"] and x["fecha_hora"][:16] == e["fecha_hora"][:16]]
                raiz[mid] = next((x["id"] for x in grupo if x["id"] in voces), grupo[0]["id"] if grupo else e["id"])
                break
    return causa, raiz


ESTADO_TAREA_TXT = {"en_ejecucion": "en ejecución", "en_riesgo": "en riesgo", "verificando": "en verificación",
                    "liberada": "liberada", "bloqueada": "bloqueada", "cumplida": "cumplida", "pendiente": "pendiente"}


_REF = re.compile(r"\b(?:REP|RES|CP)-\d+\b")


def _resultado_cierre(avance):
    """«terminado · 100 %», «avance parcial · 60 %», «no se hizo · 0 %»: el resultado del cierre confirmado."""
    if avance is None:
        return "sin dato", None
    a = int(round(float(avance)))
    if a >= 100:
        return f"terminado · 100\u00a0%", "cumplida"
    if a <= 0:
        return f"no se hizo · 0\u00a0%", "no_se_hizo"
    return f"avance parcial · {a}\u00a0%", "parcial"


def _efectos_del_minuto(c, roles, minuto, tareas_desc, estado_de):
    """Lo que quedó escrito en el plan en ese minuto, cada efecto con su referencia (REP-/RES-/CP-) y su actor, para
    atribuirlo al paso que lo causó (R9): registro Last Planner, cambios de estado reales, restricciones que se abren o
    se liberan y cambios al programa."""
    salida = []
    try:
        for f in c.execute("""SELECT r.id rid, r.persona_id, rt.tarea_id, rt.avance_declarado_pct, rt.causa FROM reportes r
                              JOIN reporte_tarea rt ON rt.reporte_id=r.id WHERE substr(r.fecha_hora,1,16)=?""", (minuto,)):
            resultado, estado = _resultado_cierre(f["avance_declarado_pct"])
            txt = f"{tareas_desc(f['tarea_id'])}: {resultado}"
            if f["causa"]:
                txt += f" · causa: {f['causa']}"
            salida.append({"tipo": "registro", "titulo": "Registro Last Planner", "texto": txt, "tarea_id": f["tarea_id"],
                           "estado": estado, "estado_texto": resultado.split(" · ")[0], "ref": f["rid"], "actor": f["persona_id"]})
    except sqlite3.Error:
        pass
    try:
        for f in c.execute("""SELECT tarea_id, estado_anterior, estado_nuevo, actor, motivo FROM eventos_tarea
                              WHERE substr(fecha_hora,1,16)=? ORDER BY id""", (minuto,)):
            if (f["estado_anterior"] or "") == (f["estado_nuevo"] or ""):
                continue                     # «en ejecución → en ejecución»: no cambió nada, no se dibuja
            nuevo = ESTADO_TAREA_TXT.get(f["estado_nuevo"], (f["estado_nuevo"] or "").replace("_", " "))
            ref = _REF.search(f["motivo"] or "")
            salida.append({"tipo": "tarea", "titulo": "Estado de la tarea", "estado": f["estado_nuevo"], "estado_texto": nuevo,
                           "texto": f"{tareas_desc(f['tarea_id'])}: {nuevo}", "tarea_id": f["tarea_id"],
                           "ref": ref.group(0) if ref else None, "actor": f["actor"] or "agente"})
    except sqlite3.Error:
        pass
    try:
        for f in c.execute("""SELECT id, tarea_id, tipo, estado, creada, liberada_en, liberada_por FROM restricciones
                              WHERE substr(creada,1,16)=? OR substr(liberada_en,1,16)=?""", (minuto, minuto)):
            liberada = f["estado"] == "liberada" and (f["liberada_en"] or "")[:16] == minuto
            if liberada:
                salida.append({"tipo": "tarea", "titulo": "Restricción liberada", "estado": "liberada", "estado_texto": "liberada",
                               "texto": f"{tareas_desc(f['tarea_id'])}: se levantó la restricción de {f['tipo']}",
                               "tarea_id": f["tarea_id"], "ref": f["id"], "actor": f["liberada_por"] or "agente"})
            if (f["creada"] or "")[:16] == minuto:
                estado = estado_de(f["tarea_id"])
                salida.append({"tipo": "tarea", "titulo": "Restricción abierta", "estado": estado,
                               "estado_texto": ESTADO_TAREA_TXT.get(estado, (estado or "").replace("_", " ")),
                               "texto": f"{tareas_desc(f['tarea_id'])}: restricción de {f['tipo']} abierta",
                               "tarea_id": f["tarea_id"], "ref": f["id"], "actor": "agente"})
    except sqlite3.Error:
        pass
    try:
        for f in c.execute("""SELECT id, tarea_id, campo, valor_nuevo, estado, tarea_reemplazada, decidido_por, decidido_en,
                                     propuesto_por FROM cambios_programa
                              WHERE substr(propuesto_en,1,16)=? OR substr(decidido_en,1,16)=?""", (minuto, minuto)):
            estado = {"aceptado": "aprobado", "propuesto": "propuesto", "rechazado": "rechazado"}.get(f["estado"], f["estado"])
            quien = f" por {roles.de(f['decidido_por']).lower()}" if f["decidido_por"] and estado != "propuesto" else ""
            nuevo = str(f["valor_nuevo"] or "")
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", nuevo):
                nuevo = f"{_dia(nuevo)} {int(nuevo[8:10])}"
            decidido_ahora = (f["decidido_en"] or "")[:16] == minuto
            salida.append({"tipo": "programa", "titulo": "Cambio al programa", "estado": f["estado"],
                           "texto": f"{f['id']} · {tareas_desc(f['tarea_id'])} → {nuevo} ({estado}{quien})",
                           "tarea_id": f["tarea_id"], "reemplaza": f["tarea_reemplazada"], "ref": f["id"],
                           "actor": (f["decidido_por"] if decidido_ahora else f["propuesto_por"]) or "agente"})
    except sqlite3.Error:
        pass
    vistos, unicos = set(), []
    for e in salida:
        k = (e["tipo"], e["texto"])
        if k not in vistos:
            vistos.add(k)
            unicos.append(e)
    return unicos


def _atribuir_efectos(pasos_del_minuto, efectos, msgs, reportados):
    """Reparte los efectos de un minuto entre sus pasos por causa y no por minuto (R9: con el reloj congelado en el
    final en vivo, todo cae en el mismo minuto). Reglas, en orden:
      1. Un efecto con referencia (REP-/RES-/CP-) va al paso cuyas salidas la citan (clave o restriccion_id).
      2. Si nadie la cita y lo hizo una persona, va al primer mensaje de esa persona en el minuto que habló de esa tarea.
      3. Si lo hizo el agente sin que nadie escribiera, va al hito del reloj de ese minuto.
    Lo que no calza con ninguna regla no se dibuja: una pregunta sin tarea («¿Eres una IA?») no tiene efectos."""
    citas, propias = {}, {}
    for p in pasos_del_minuto:
        refs, tareas = set(), set()
        for s in p["salidas"]:
            m = msgs.get(s["mensaje_id"]) or {}
            refs |= set(_REF.findall(m.get("clave") or ""))
            if m.get("restriccion_id"):
                refs.add(m["restriccion_id"])
            if s.get("tarea_id"):
                tareas.add(s["tarea_id"])
        if p["tipo"] == "entrante":
            m = msgs.get(p["id"]) or {}
            if m.get("restriccion_id"):
                refs.add(m["restriccion_id"])
            if m.get("tarea_id"):
                tareas.add(m["tarea_id"])
            tareas |= reportados.get((p["persona_id"], p["minuto"]), set())
        citas[p["id"]], propias[p["id"]] = refs, tareas
        p["registros"] = []
    hito = next((p for p in pasos_del_minuto if p["tipo"] == "hito"), None)
    for e in efectos:
        destino = None
        if e.get("ref"):
            destino = next((p for p in pasos_del_minuto if e["ref"] in citas[p["id"]]), None)
        if destino is None and e.get("actor") not in (None, "", "agente"):
            destino = next((p for p in pasos_del_minuto if p["tipo"] == "entrante" and p["persona_id"] == e["actor"]
                            and (e.get("tarea_id") in propias[p["id"]] or e.get("reemplaza") in propias[p["id"]])), None)
        if destino is None and e.get("actor") in (None, "", "agente"):
            if e.get("ref") and any(e["ref"] in citas[p["id"]] for p in pasos_del_minuto):
                continue
            destino = hito
        if destino is not None:
            destino["registros"].append({k: v for k, v in e.items() if k not in ("ref", "actor")})


def escenario_datos(c, v):
    """Lo que dibuja /escenario: chats (por persona), pasos con sus ramas y la franja de mañana. Sin teléfonos completos."""
    roles = Roles(c)
    ahora = v.get("ahora") or c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
    previas, _ = _dependencias(c)
    filas = _filas(c, "SELECT id, fecha_hora, direccion, persona_id, tarea_id, restriccion_id, texto, clave FROM mensajes "
                      "WHERE fecha_hora<=? ORDER BY rowid", (ahora,))
    causa, raiz = _causas(c, filas, previas)
    voces = _voces(c)
    tareas = v.get("tablero") or []
    descs = {t["id"]: t.get("descripcion") for t in tareas}

    def tareas_desc(tid):
        if not tid:
            return "—"
        if tid not in descs:
            t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
            descs[tid] = _desc(c, dict(t)) if t else tid
            if not t:                        # una reserva (TR-05) antes de aceptarse vive en tareas_reserva
                try:
                    from . import avisos
                    r = c.execute("SELECT partida_id, recinto_id FROM tareas_reserva WHERE id=?", (tid,)).fetchone()
                    if r:
                        descs[tid] = f"{avisos.partida(c, r[0])} del {avisos.lugar(c, r[1])}"
                except Exception:
                    pass
        d = descs.get(tid) or tid
        return d[0].upper() + d[1:] if d else tid

    personas = []
    for p in roles.personas.values():
        sufijo = _sufijo(p.get("chat_id"))
        personas.append({"id": p["id"], "rol": roles.de(p["id"]), "tipo": p.get("rol"), "real": bool(p.get("chat_id")),
                         "etiqueta": f"{roles.de(p['id'])} · {sufijo}" if sufijo else roles.de(p["id"])})
    personas.sort(key=lambda p: (p["id"] not in HISTORIA_PERSONAS, p["rol"]))
    por_id = {m["id"]: m for m in v.get("mensajes") or []}
    mensajes = []
    for f in filas:
        m = dict(por_id.get(f["id"]) or {"id": f["id"], "persona_id": f["persona_id"], "rol": roles.de(f["persona_id"]),
                                         "hora": f["fecha_hora"][11:16], "fecha": f["fecha_hora"][:10],
                                         "direccion": f["direccion"], "texto": roles.limpiar(f["texto"]), "botones": [],
                                         "respondida": False, "tarea_id": f["tarea_id"], "clave": f["clave"]})
        m["restriccion_id"] = f["restriccion_id"]
        m["minuto"] = f["fecha_hora"][:16]
        if f["direccion"] == "entrante" and f["id"] in voces:
            m["voz"] = {"seg": round(voces[f["id"]] or 0)}
        if f["direccion"] == "saliente":
            m["causa"] = causa.get(f["id"])
            if raiz.get(f["id"]):
                m["raiz"] = raiz[f["id"]]
        mensajes.append(m)
    # pasos: cada entrante con lo que provocó, o cada hito del reloj (salientes del mismo minuto sin entrante)
    pasos, indice = [], {}
    for m in mensajes:
        if m["direccion"] == "entrante":
            paso = {"id": m["id"], "tipo": "entrante", "minuto": m["minuto"], "hora": m["hora"], "persona_id": m["persona_id"],
                    "rol": m["rol"], "texto": _texto_corto(m["texto"], 160), "voz": m.get("voz"), "salidas": [], "raices": []}
            pasos.append(paso)
            indice[m["id"]] = paso
            continue
        clave = m.get("causa") or f"hito:{m['hora']}"
        paso = indice.get(clave) if not clave.startswith("hito:") else indice.get(f"{clave}@{m['minuto']}")
        if paso is None:
            hora = clave[5:] if clave.startswith("hito:") else m["hora"]
            agenda = next((a for a in v.get("agenda") or [] if a.get("hora") == hora), None)
            paso = {"id": f"{clave}@{m['minuto']}", "tipo": "hito", "minuto": m["minuto"], "hora": hora,
                    "titulo": (agenda or {}).get("que") or "Regla de la agenda", "salidas": [], "raices": []}
            pasos.append(paso)
            indice[paso["id"]] = paso
        paso["salidas"].append({"mensaje_id": m["id"], "persona_id": m["persona_id"], "rol": m["rol"],
                                "texto": _texto_corto(m["texto"]), "tarea_id": m.get("tarea_id"), "raiz": m.get("raiz")})
        if m.get("raiz") and m["raiz"] not in paso["raices"]:
            paso["raices"].append(m["raiz"])
    # Lo que el agente ya escribió pero espera en cola (la persona tiene otra pregunta abierta): cuelga del paso que lo
    # provocó, marcado «en cola», para que la rama no quede vacía cuando el agente dice «aviso a bodega».
    try:
        cola = _filas(c, "SELECT id, persona_id, tarea_id, texto, causa_id FROM mensajes "
                         "WHERE direccion='saliente' AND canal='cola' ORDER BY rowid")
    except sqlite3.Error:
        cola = []
    for f in cola:
        paso = indice.get(f["causa_id"] or "")
        if paso is not None:
            paso["salidas"].append({"mensaje_id": f["id"], "persona_id": f["persona_id"], "rol": roles.de(f["persona_id"]),
                                    "texto": _texto_corto(roles.limpiar(f["texto"])), "tarea_id": f["tarea_id"],
                                    "raiz": None, "en_cola": True})
    pasos.sort(key=lambda p: (p["minuto"], p["salidas"][0]["mensaje_id"] if p["salidas"] else p["id"]))
    reportados = defaultdict(set)
    try:
        for f in c.execute("SELECT r.persona_id, r.fecha_hora, rt.tarea_id FROM reportes r JOIN reporte_tarea rt ON rt.reporte_id=r.id"):
            reportados[(f[0], f[1][:16])].add(f[2])
    except sqlite3.Error:
        pass
    msgs = {m["id"]: m for m in mensajes}
    estado_vista = {t["id"]: t.get("estado_vista") for t in tareas}

    def estado_de(tid):
        if estado_vista.get(tid):
            return estado_vista[tid]
        f = c.execute("SELECT estado FROM tareas WHERE id=?", (tid,)).fetchone()
        return f[0] if f else "en_riesgo"

    pasos = pasos[-30:]
    por_minuto = defaultdict(list)
    for p in pasos:
        por_minuto[p["minuto"]].append(p)
    for minuto, grupo in por_minuto.items():
        _atribuir_efectos(grupo, _efectos_del_minuto(c, roles, minuto, tareas_desc, estado_de), msgs, reportados)
    origen = {m["id"]: {"persona_id": m["persona_id"], "rol": m["rol"], "hora": m["hora"], "fecha": m["fecha"],
                        "texto": _texto_corto(m["texto"], 90), "voz": m.get("voz")}
              for m in mensajes if m["direccion"] == "entrante"}
    raices = {r: origen[r] for p in pasos for r in p["raices"] if r in origen}
    # franja de mañana
    conteo = Counter(t.get("estado_vista") for t in tareas if t.get("es_manana"))
    cambios = []
    for f in (v.get("cambios") or {}).get("filas") or []:
        cambios.append({"id": f.get("id"), "tarea_id": f.get("tarea_id"), "tarea": tareas_desc(f.get("tarea_id")),
                        "campo": f.get("campo"), "de": f.get("valor_anterior"), "a": f.get("valor_nuevo"), "estado": f.get("estado"),
                        "reemplaza": tareas_desc(f.get("tarea_reemplazada")) if f.get("tarea_reemplazada") else None,
                        "decidido_por": roles.de(f["decidido_por"]) if f.get("decidido_por") else None,
                        "decidido_en": (f.get("decidido_en") or "")[11:16] or None, "propuesto_en": (f.get("propuesto_en") or "")[11:16]})
    try:
        from ia.llamar import estado as estado_ia
        ia = bool(estado_ia().get("encendido"))
    except Exception:
        ia = False
    try:
        import config
        en_vivo = bool(getattr(config, "EN_VIVO", False))
    except Exception:
        en_vivo = False
    return {
        "ok": True, "ahora": ahora, "hora": ahora[11:16], "dia": v.get("dia"), "fecha_larga": v.get("fecha_larga"),
        "manana_larga": v.get("manana_larga"), "en_vivo": en_vivo, "ia": ia,
        "hitos": _hitos_historia(ahora),
        "caso": _ajuste(c, "caso_en_vivo") or None,
        "en_vivo_personas": demo.en_vivo(c),
        "historia": list(getattr(demo, "HISTORIA", None) or HISTORIA_PERSONAS),
        "personas": personas, "mensajes": mensajes, "pasos": pasos, "raices": raices,
        # Mismo corte que los mensajes. El proyector solo necesita los dictámenes, sin los cálculos ni datos de contacto.
        "verificaciones": {t["id"]: {"nombre": t["descripcion"], "estado": t["estado_vista"],
                                    "previas": t.get("previas") or [],
                                    "chequeos": [{"nombre": ch["etiqueta"], "estado": ch["estado"]}
                                                 for ch in t.get("chequeos") or []]} for t in tareas},
        "manana": {"fecha": v.get("manana"), "texto": v.get("manana_larga"), "liberadas": conteo.get("liberada", 0),
                   "en_riesgo": conteo.get("en_riesgo", 0), "por_confirmar": conteo.get("por_confirmar", 0),
                   "bloqueadas": conteo.get("bloqueada", 0), "total": sum(conteo.values())},
        "cambios": cambios,
        "casos": [{"id": k, "titulo": (v or {}).get("titulo") if isinstance(v, dict) else str(v),
                   "personas": list((v or {}).get("personas") or []) if isinstance(v, dict) else []}
                  for k, v in (getattr(demo, "CASOS", None) or {"historia": {}, "1": {}, "2": {}, "3": {}}).items()],
        "preparar_disponible": bool(getattr(demo, "preparar_caso", None)),
        "avanzar_disponible": bool(getattr(demo, "avanzar_momento", None)),
    }


_CACHE_ESC = {"base": None, "datos": None}


def escenario_actual():
    v = vista_actual()
    with CANDADO:
        if _CACHE_ESC["base"] == v.get("huella") and _CACHE_ESC["datos"] is not None:
            return _CACHE_ESC["datos"]
        try:
            with _lectura() as c:
                datos = escenario_datos(c, v)
        except (FileNotFoundError, sqlite3.Error) as exc:
            datos = {"ok": False, "cargando": True, "error": str(exc)}
        datos["huella"] = _hash(json.dumps(datos, ensure_ascii=False, sort_keys=True, default=str))
        _CACHE_ESC.update(base=v.get("huella"), datos=datos)
        return datos


def _marcar_voz(persona, seg, antes):
    """Deja la marca de nota de voz en el entrante que acaba de registrar el plan B (para la burbuja de audio)."""
    with db.abrir() as c:
        f = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND direccion='entrante' AND rowid>? ORDER BY rowid LIMIT 1",
                      (persona, antes)).fetchone()
        if f:
            c.execute("INSERT OR REPLACE INTO ajustes(clave, valor) VALUES(?, ?)", (f"voz:{f[0]}", json.dumps({"seg": seg})))
            return f[0]
    return None


def _ultimo_rowid():
    with _lectura() as c:
        return c.execute("SELECT COALESCE(max(rowid), 0) FROM mensajes").fetchone()[0]


# ---------------------------------------------------------------- /obra: configuración de la obra (ESPEC §24)
OBRA_PAGINA = WEB / "obra.html"
ROLES_OBRA = {"PER-JT": "Jefe de terreno", "PER-OT": "Oficina técnica"}
# Qué edita cada rol (§24.2). Lo demás lo ve en solo lectura. La regla fina la valida agente.configuracion.
EDITA = {"equipo": "PER-JT", "cuadrillas": "PER-JT", "reloj": "PER-JT",
         "cargas": "PER-OT", "receta": "PER-OT", "confirmaciones": "PER-OT", "bitacora": None}
_TEL_CHILE = re.compile(r"\+?56[\s-]?9[\d\s-]{7,11}\d")
_TEL_DIGITOS = re.compile(r"(?<!\d)\d{9,15}(?!\d)")


def _configuracion():
    """El backend de /obra (STOCK, agente/configuracion.py). Mientras no esté, /obra solo lee la base."""
    try:
        from . import configuracion
        return configuracion
    except ImportError:
        return None


def _enmascarar_telefonos(valor):
    """Ningún teléfono completo sale en /obra.json: claves telefono/chat_id → «···NNNN»; y cualquier número de
    teléfono dentro de un texto (la bitácora de un cambio de teléfono, por ejemplo) queda igual de enmascarado."""
    if isinstance(valor, dict):
        salida = {}
        for k, v in valor.items():
            if k in ("telefono", "chat_id", "telefono_nuevo", "telefono_anterior") and v:
                salida[k + "_sufijo" if not k.endswith("_sufijo") else k] = _sufijo(v)
                continue
            salida[k] = _enmascarar_telefonos(v)
        return salida
    if isinstance(valor, list):
        return [_enmascarar_telefonos(v) for v in valor]
    if isinstance(valor, str) and any(ch.isdigit() for ch in valor):
        valor = _TEL_CHILE.sub(lambda m: _sufijo(m.group(0)), valor)
        return _TEL_DIGITOS.sub(lambda m: _sufijo(m.group(0)), valor)
    return valor


def _estado_whatsapp(p, en_vivo):
    """Texto del estado de WhatsApp de una persona (§24.3), con un tono para el punto de color."""
    if not p.get("tiene_telefono"):
        return {"texto": "Sin teléfono", "tono": "gris"}
    if not p.get("activo", True):
        return {"texto": "Inactivo: el agente no le escribe", "tono": "gris"}
    if not p.get("whatsapp_autorizado"):
        return {"texto": "No autorizado", "tono": "gris"}
    ultimo = (p.get("ultimo_entrante") or "")[11:16]
    if p.get("conversacion_abierta") or (p.get("chat_real") and ultimo):
        return {"texto": f"Conversación abierta (último mensaje {ultimo})" if ultimo else "Conversación abierta", "tono": "ok"}
    texto = "Autorizado, falta que escriba «hola»"
    if not en_vivo:
        texto += " · se activa en modo en vivo"
    return {"texto": texto, "tono": "warn"}


def _agenda_hitos():
    from . import agenda
    return agenda.HITOS


def _hora_hito(base, minutos):
    h, m = map(int, base.split(":"))
    t = h * 60 + m + minutos
    return f"{(t // 60) % 24:02d}:{t % 60:02d}"


def _obra_lectura(c):
    """Respaldo de solo lectura mientras no exista agente.configuracion: lo mismo que mostrará /obra, leído de la base."""
    roles = Roles(c)
    empresas = {e["id"]: e for e in _filas(c, "SELECT * FROM empresas")}
    cuadrillas = _filas(c, "SELECT * FROM cuadrillas ORDER BY id")
    partidas = _filas(c, "SELECT * FROM partidas ORDER BY orden, id")
    ultimo = {r[0]: r[1] for r in c.execute(
        "SELECT persona_id, max(fecha_hora) FROM mensajes WHERE direccion='entrante' GROUP BY persona_id")}
    equipo = []
    for pid, p in roles.personas.items():
        equipo.append({"id": pid, "cargo": roles.de(pid), "rol": p.get("rol"), "empresa_id": p.get("empresa_id"),
                       "empresa": (empresas.get(p.get("empresa_id")) or {}).get("nombre"),
                       "cuadrillas": [{"id": q["id"], "nombre": q["nombre"]} for q in cuadrillas if q.get("capataz_id") == pid],
                       "activo": bool(p.get("activo", 1)), "whatsapp_autorizado": bool(p.get("whatsapp_autorizado", 0)),
                       "telefono": p.get("telefono"), "chat_real": bool(p.get("chat_id")), "ultimo_entrante": ultimo.get(pid)})
    por_esp = defaultdict(list)
    for pa in partidas:
        por_esp[pa.get("especialidad")].append({"id": pa["id"], "nombre": pa["nombre"]})
    cuad = [{"id": q["id"], "nombre": q["nombre"], "especialidad": q.get("especialidad"), "capataz_id": q.get("capataz_id"),
             "capataz": roles.de(q.get("capataz_id")) if q.get("capataz_id") else None,
             "empresa": (empresas.get(q.get("empresa_id")) or {}).get("nombre"), "empresa_tipo": (empresas.get(q.get("empresa_id")) or {}).get("tipo"),
             "trabajadores": q.get("trabajadores"), "partidas": por_esp.get(q.get("especialidad"), [])} for q in cuadrillas]
    try:
        from . import fuentes as fu
        frescura = fu.frescura(c)
    except Exception:
        frescura = []
    mats = {m["id"]: m for m in _filas(c, "SELECT * FROM materiales")}
    receta = []
    for pa in partidas:
        receta.append({"partida_id": pa["id"], "nombre": pa["nombre"], "unidad": pa.get("unidad"), "especialidad": pa.get("especialidad"),
                       "rendimiento_dia": pa.get("rendimiento_dia"),
                       "materiales": [{"material_id": r["material_id"], "nombre": (mats.get(r["material_id"]) or {}).get("nombre"),
                                       "unidad": (mats.get(r["material_id"]) or {}).get("unidad"), "cantidad_por_unidad": r["cantidad_por_unidad"]}
                                      for r in _filas(c, "SELECT * FROM receta_material WHERE partida_id=?", (pa["id"],))],
                       "requisitos": _filas(c, "SELECT tipo, referencia FROM receta_requisito WHERE partida_id=?", (pa["id"],))})
    homs = _filas(c, "SELECT * FROM homologacion ORDER BY (estado='confirmada'), id")
    protos = _filas(c, "SELECT * FROM protocolos ORDER BY estado, fecha")
    horas = [{"clave": h[0], "hora": _hora_hito("08:00" if h[1] == "i" else "18:00", h[2]), "que": h[5], "a_quien": h[4]}
             for h in _agenda_hitos() if h[3] != "silencio"]
    for h in horas:
        h["defecto"] = h["hora"]
    return {"equipo": equipo, "cuadrillas": cuad, "fuentes": frescura, "receta": receta,
            "confirmaciones": {"homologaciones": homs, "protocolos": protos},
            "reloj": {"horas": horas, "umbrales": []}, "bitacora": [], "solo_lectura": True}


TONO_WHATSAPP = {"pendiente_sync": "warn", "sin_telefono": "gris", "sin_autorizar": "gris", "falta_hola": "warn", "abierta": "ok"}


def obra_datos(c):
    """/obra.json: sale de configuracion.estado (STOCK). Si el backend no está o falla, el respaldo de solo lectura."""
    cfg = _configuracion()
    error = None
    datos = None
    if cfg is not None and hasattr(cfg, "estado"):
        try:
            datos = cfg.estado(c)
        except Exception as exc:              # nunca una página en blanco: se ve la base y se dice qué falló
            error = f"{type(exc).__name__}: {exc}"
    respaldo = datos is None
    if respaldo:
        datos = _obra_lectura(c)
    try:
        import config
        en_vivo = bool(getattr(config, "EN_VIVO", False))
    except Exception:
        en_vivo = False
    for p in datos.get("equipo") or []:
        p.setdefault("tiene_telefono", bool(p.get("telefono") or p.get("telefono_sufijo")))
        if p.get("estado_whatsapp") and "whatsapp" not in p:
            texto = p["estado_whatsapp"]
            p["whatsapp"] = {"texto": texto[:1].upper() + texto[1:], "tono": TONO_WHATSAPP.get(p.get("estado_whatsapp_clave"), "gris")}
            if not p.get("activo", True):
                p["whatsapp"] = {"texto": "Inactiva: el agente no le escribe", "tono": "gris"}
        p.setdefault("whatsapp", _estado_whatsapp(p, en_vivo))
    o = c.execute("SELECT * FROM obra").fetchone()
    datos.update({"ok": True, "obra": dict(o) if o else {}, "en_vivo": en_vivo, "respaldo": respaldo, "error_backend": error,
                  "roles": ROLES_OBRA, "edita": EDITA})
    return _enmascarar_telefonos(datos)


def _num_obra(x, nombre):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"«{nombre}» debe ser un número.") from None


def _ejecutar_obra(cfg, c, accion, d, por):
    """Traduce cada acción de la página a la función del contrato de STOCK (COORDINACION 17:26)."""
    pid = d.get("persona_id")
    if accion == "agregar_persona":
        return cfg.agregar_persona(c, d.get("rol"), d.get("especialidad_o_empresa"), d.get("telefono"), por,
                                   empresa_id=d.get("empresa_id") or None)
    if accion == "guardar_persona":
        return cfg.editar_persona(c, pid, por, telefono=d.get("telefono") or None, empresa_id=d.get("empresa_id") or None,
                                  especialidad_o_empresa=d.get("especialidad_o_empresa") or None)
    if accion == "activar_persona":
        return cfg.desactivar_persona(c, pid, por, activo=bool(d.get("activo")))
    if accion == "autorizar_whatsapp":
        return cfg.autorizar_whatsapp(c, pid, bool(d.get("autorizar")), por)
    if accion == "reemplazar_persona":
        return cfg.reemplazar_persona(c, pid, nueva_id=d.get("nueva_id") or None, por=por, telefono=d.get("telefono") or None)
    if accion == "guardar_cuadrilla":
        t = d.get("trabajadores")
        return cfg.editar_cuadrilla(c, d.get("cuadrilla_id"), capataz_id=d.get("capataz_id") or None,
                                    trabajadores=int(_num_obra(t, "trabajadores")) if t not in (None, "") else None, por=por)
    if accion == "previa_carga":
        return cfg.previsualizar(c, d.get("fuente"), d.get("texto") or "")
    if accion == "aplicar_carga":
        return cfg.aplicar_carga(c, d.get("fuente"), d.get("texto") or "", por, origen=d.get("archivo") or None)
    if accion == "guardar_receta":
        partida = d.get("partida_id")
        actual = {m["material_id"]: m["cantidad_por_unidad"] for r in cfg.receta(c, partida) for m in r.get("materiales") or []}
        cambiados = 0
        for m in d.get("materiales") or []:
            valor = _num_obra(m.get("cantidad_por_unidad"), "cantidad por unidad")
            if m.get("material_id") in actual and abs(valor - float(actual[m["material_id"]] or 0)) < 1e-9:
                continue
            cfg.editar_receta_material(c, partida, m.get("material_id"), valor, por)
            cambiados += 1
        if not cambiados:
            raise ValueError("No cambiaste ninguna cantidad.")
        return {"mensaje": f"Receta guardada ({cambiados} {'cambio' if cambiados == 1 else 'cambios'}). El agente la usa desde el próximo cálculo."}
    if accion == "confirmar_homologacion":
        f = d.get("factor")
        return cfg.confirmar_homologacion(c, d.get("homologacion_id"), bool(d.get("aceptar")), codigo_apu=d.get("codigo_apu") or None,
                                          factor=_num_obra(f, "factor") if f not in (None, "") else None, por=por)
    if accion == "aprobar_protocolo":
        return cfg.aprobar_protocolo(c, d.get("protocolo_id"), por)
    if accion == "guardar_reloj":
        vigente = cfg.config_reloj(c)
        actual = {x["clave"]: x.get("hora", x.get("valor")) for x in (vigente.get("horas") or []) + (vigente.get("umbrales") or [])}
        nuevos = {**(d.get("horas") or {}), **(d.get("umbrales") or {})}
        cambios = [(k, v) for k, v in nuevos.items() if k in actual and str(v) != str(actual[k])
                   and not (isinstance(v, (int, float)) and _iguales(v, actual[k]))]
        if not cambios:
            raise ValueError("No cambiaste ninguna hora ni umbral.")
        if hasattr(cfg, "guardar_reloj"):          # R8c (STOCK): el orden del día se valida con el conjunto nuevo
            cfg.guardar_reloj(c, dict(cambios), por)
        else:
            for k, v in cambios:
                cfg.guardar_config(c, k, v, por)
        return {"mensaje": f"Guardado ({len(cambios)} {'cambio' if len(cambios) == 1 else 'cambios'}). Queda en la bitácora."}
    raise LookupError("Acción desconocida.")


def _iguales(a, b):
    try:
        return abs(float(a) - float(str(b).replace(",", "."))) < 1e-9
    except (TypeError, ValueError):
        return False


# acciones que la página puede pedir (cada una va a una función de agente.configuracion, contrato de STOCK)
ACCIONES_OBRA = {"guardar_persona", "agregar_persona", "activar_persona", "autorizar_whatsapp", "reemplazar_persona",
                 "guardar_cuadrilla", "previa_carga", "aplicar_carga", "guardar_receta", "confirmar_homologacion",
                 "aprobar_protocolo", "guardar_reloj"}


def obra_accion(accion, datos):
    if accion == "telefono":                  # solo para el formulario de edición: el número completo de una persona
        if datos.get("quien") != EDITA["equipo"]:   # lo pide quien edita el equipo (jefe de terreno), nadie más
            raise PermissionError("El número completo lo ve solo quien edita el equipo (jefe de terreno).")
        with _lectura() as c:
            f = c.execute("SELECT telefono FROM personas WHERE id=?", (str(datos.get("persona_id") or ""),)).fetchone()
        if not f:
            raise LookupError("No existe esa persona.")
        return {"telefono": f[0] or ""}
    if accion not in ACCIONES_OBRA:
        raise HTTPException(404, "Acción desconocida.")
    cfg = _configuracion()
    if cfg is None:
        raise HTTPException(501, "Esta acción todavía no está publicada (agente/configuracion.py).")
    por = datos.get("quien")
    if por not in ROLES_OBRA:
        raise PermissionError("Elige arriba si entras como jefe de terreno u oficina técnica.")
    try:
        with db.abrir() as c:
            resultado = _ejecutar_obra(cfg, c, accion, datos, por)
    except AttributeError as exc:              # el contrato todavía no trae esa función
        raise HTTPException(501, f"Esta acción todavía no está publicada ({exc}).") from exc
    try:                                       # lo que la acción dejó para enviar (un acuse, por ejemplo) sale ahora
        from canal import despachar
        despachar()
    except Exception:
        pass
    return resultado


def plantilla_obra(fuente, formato):
    cfg = _configuracion()
    leer = getattr(cfg, "datos_plantilla" if formato == "json" else "plantilla_csv", None)
    if leer is None:
        raise HTTPException(501, "La plantilla todavía no está publicada (agente/configuracion.py).")
    with _lectura() as c:
        return leer(c, fuente)


def crear_app():
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def sin_cache(request, call_next):
        # Solo se atiende a la propia máquina por su nombre: evita que otra página «se haga pasar» por localhost
        # (DNS rebinding). «testserver» es el nombre que usa el cliente de pruebas.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in HOSTS_PERMITIDOS:
            return JSONResponse({"detail": "Host no permitido."}, status_code=421)
        respuesta = await call_next(request)
        if request.url.path.startswith("/web/") or request.url.path in ("/", "/panel", "/simulador", "/escenario", "/obra"):
            respuesta.headers["Cache-Control"] = "no-cache"
        return respuesta

    app.mount("/web", StaticFiles(directory=str(WEB)), name="web")

    @app.get("/panel")
    def panel():
        return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})

    @app.get("/simulador")
    def simulador():
        return FileResponse(SIMULADOR, headers={"Cache-Control": "no-store"})

    @app.get("/escenario")
    def escenario():
        return FileResponse(ESCENARIO, headers={"Cache-Control": "no-store"})

    @app.get("/escenario.json")
    def escenario_json(h: str = ""):
        datos = escenario_actual()
        from agente.actividad import recientes
        vivo = datos.get("en_vivo")
        if h and h == datos.get("huella"):
            datos = {"sin_cambios": True, "huella": h}
        if vivo:
            datos = {**datos, "actividad": recientes()}
        return JSONResponse(datos, headers={"Cache-Control": "no-store"})

    @app.get("/")
    @app.get("/obra")
    def obra():
        return FileResponse(OBRA_PAGINA, headers={"Cache-Control": "no-store"})

    @app.get("/obra.json")
    def obra_json():
        with CANDADO:
            try:
                with _lectura() as c:
                    return JSONResponse(obra_datos(c), headers={"Cache-Control": "no-store"})
            except FileNotFoundError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, headers={"Cache-Control": "no-store"})

    @app.get("/obra/plantilla/{fuente}.{formato}")
    def obra_plantilla(fuente: str, formato: str):
        if formato not in ("csv", "json") or not re.fullmatch(r"[a-z_]{2,30}", fuente):
            raise HTTPException(404, "Fuente desconocida.")
        with CANDADO:
            try:
                contenido = plantilla_obra(fuente, formato)
            except (LookupError, ValueError) as exc:
                raise HTTPException(404, str(exc) or "Fuente desconocida.") from exc
        if formato == "json":
            return JSONResponse(contenido, headers={"Cache-Control": "no-store"})
        return Response(contenido, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="plantilla_{fuente}.csv"', "Cache-Control": "no-store"})

    @app.post("/api/obra/{accion}")
    async def obra_api(accion: str, request: Request):
        if request.headers.get("x-cancha") != "1":
            raise HTTPException(403, "Falta la cabecera de la vista.")
        cuerpo = await request.body()
        try:
            datos = json.loads(cuerpo) if cuerpo else {}
        except ValueError as exc:
            raise HTTPException(400, "El cuerpo no es JSON.") from exc
        if not isinstance(datos, dict):
            raise HTTPException(400, "El cuerpo debe ser un objeto JSON.")
        try:
            with CANDADO:
                resultado = obra_accion(accion, datos)
                _CACHE["huella"] = None            # el panel principal refleja el cambio en su próximo sondeo
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(403, str(exc) or "Ese rol no edita esta sección.") from exc
        except KeyError as exc:
            raise HTTPException(400, f"Falta un dato: {exc}") from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc) or "No existe.") from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc) or "Datos inválidos.") from exc
        except sqlite3.Error as exc:
            raise HTTPException(409, f"La base está ocupada: {exc}") from exc
        return {"ok": True, "resultado": _enmascarar_telefonos(_json_seguro(resultado))
                if accion != "telefono" else resultado}

    @app.get("/estado.json")
    def estado():
        with CANDADO:
            try:
                with _lectura() as c:
                    from .lista import estado_para_la_vista
                    return JSONResponse(estado_para_la_vista(c), headers={"Cache-Control": "no-store"})
            except FileNotFoundError as exc:
                return JSONResponse({"ok": False, "cargando": True, "error": str(exc)}, headers={"Cache-Control": "no-store"})

    @app.get("/vista.json")
    def vista(h: str = ""):
        datos = vista_actual()
        if h and h == datos.get("huella"):
            return JSONResponse({"sin_cambios": True, "huella": h}, headers={"Cache-Control": "no-store"})
        return JSONResponse(datos, headers={"Cache-Control": "no-store"})

    @app.get("/escenarios.json")
    def escenarios():
        return JSONResponse({"rapidos": _lista_rapidos(), "escenarios": _escenarios()},
                            headers={"Cache-Control": "no-store"})

    @app.get("/descargas/cambios_programa.{formato}")
    def descargar(formato: str):
        if formato not in ("csv", "xml"):
            raise HTTPException(404, "Formato desconocido.")
        with CANDADO:
            try:
                contenido = _exportar_cambios(formato)
            except FileNotFoundError as exc:
                raise HTTPException(503, str(exc)) from exc
        tipo = "text/csv; charset=utf-8" if formato == "csv" else "application/xml; charset=utf-8"
        nombre = f"cambios_programa.{formato}"
        return Response(contenido, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nombre}"',
                                                             "Cache-Control": "no-store"})

    @app.post("/api/{accion}")
    async def accion(accion: str, request: Request):
        # La cabecera propia obliga a una petición «con permiso previo»: otra página abierta en el navegador no puede mandarla.
        if request.headers.get("x-cancha") != "1":
            raise HTTPException(403, "Falta la cabecera de la vista.")
        cuerpo = await request.body()
        try:
            datos = json.loads(cuerpo) if cuerpo else {}
        except ValueError as exc:
            raise HTTPException(400, "El cuerpo no es JSON.") from exc
        if not isinstance(datos, dict):
            raise HTTPException(400, "El cuerpo debe ser un objeto JSON.")
        try:
            with CANDADO:
                resultado = _ejecutar(accion, datos)
                _CACHE["huella"] = None
        except HTTPException:
            raise
        except PermissionError as exc:
            raise HTTPException(403, str(exc) or "Esa persona no decide este cambio.") from exc
        except (KeyError, ValueError, SystemExit, TypeError) as exc:
            raise HTTPException(400, str(exc) or "Datos inválidos.") from exc
        except sqlite3.Error as exc:
            raise HTTPException(409, f"La base está ocupada: {exc}") from exc
        return {"ok": True, "resultado": _json_seguro(resultado)}

    return app


def _json_seguro(valor):
    try:
        json.dumps(valor, default=str)
        return json.loads(json.dumps(valor, default=str))
    except Exception:
        return None


DECISIONES = {  # acción del contrato §4 → argumentos que acepta agente.cambios
    "aceptar_reserva": ("tarea_id", "persona", "reserva_id"),
    "ver_otra_reserva": ("tarea_id", "persona"),
    "cambiar_reserva": ("tarea_id", "reserva_id", "persona"),
    "rechazar_reserva": ("tarea_id", "persona"),
    "reprogramar": ("tarea_id", "fecha", "persona", "motivo"),
    "aceptar_cambio": ("cambio_id", "persona"),
    "rechazar_cambio": ("cambio_id", "persona"),
    "exportar_cambios": ("formato",),
}


def _validar_hora(hasta):
    """«HH:MM», «mañana HH:MM» o «AAAA-MM-DD HH:MM». Un error claro en vez del texto crudo de Python."""
    texto = str(hasta).strip()
    m = re.search(r"(\d{1,2}):(\d{2})", texto)
    if m and (int(m[1]) > 23 or int(m[2]) > 59):
        raise ValueError(f"La hora «{texto}» no existe: usa HH:MM, de 00:00 a 23:59.")
    f = re.match(r"\d{4}-\d{2}-\d{2}", texto)
    if f:
        _validar_fecha(f[0])
    forma = texto.lower().replace("mañana", "manana")
    if not (re.fullmatch(r"(manana[_ ])?\d{1,2}:\d{2}", forma) or re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}", forma)):
        raise ValueError(f"No entendí la hora «{texto}»: usa HH:MM, «mañana HH:MM» o AAAA-MM-DD HH:MM.")


def _validar_fecha(fecha):
    try:
        datetime.strptime(str(fecha).strip()[:10], "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"La fecha «{fecha}» no existe: usa AAAA-MM-DD.") from None


def _validar_cantidad(cantidad):
    try:
        n = float(str(cantidad).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("La cantidad debe ser un número.") from None
    if n < 0 or n != n or n == float("inf"):
        raise ValueError("La cantidad no puede ser negativa.")
    return int(n) if n.is_integer() else n


def _ejecutar(accion, datos):
    """Una sola puerta (CONTRATO_VISTA §4): si el motor publica demo.ejecutar, todo pasa por ahí."""
    puerta = getattr(demo, "ejecutar", None)
    if accion == "reiniciar":
        auto = datos.get("auto", True)
        anterior = os.environ.get("RESPUESTAS_SIMULADAS")
        if not auto:
            os.environ["RESPUESTAS_SIMULADAS"] = ""
        try:
            modo = datos.get("modo", "demo")
            return puerta("reiniciar", {"modo": modo}) if puerta else demo.reiniciar(modo)
        finally:
            if not auto:
                if anterior is None:
                    os.environ.pop("RESPUESTAS_SIMULADAS", None)
                else:
                    os.environ["RESPUESTAS_SIMULADAS"] = anterior
    if accion == "entrante" and datos.get("voz_seg") not in (None, ""):
        # ensayo sin micrófono: el texto entra como si fuera la transcripción de una nota de voz (misma ruta que el texto)
        seg = max(1, min(120, int(_validar_cantidad(datos.get("voz_seg")))))
        antes = _ultimo_rowid()
        r = _ejecutar("entrante", {k: v for k, v in datos.items() if k != "voz_seg"})
        _marcar_voz(datos["persona"], seg, antes)
        return r
    if accion == "voz":
        return _voz_plan_b(datos)
    if accion in ("preparar_caso", "avanzar_momento"):
        f = getattr(demo, accion, None)
        if not f:
            raise HTTPException(501, "MOTOR-A todavía no publica esta acción (ver COORDINACION_MOTOR.md).")
        if accion == "preparar_caso":
            caso = str(datos.get("caso") or "").strip()
            if not re.fullmatch(r"[a-z0-9_]{1,20}", caso):
                raise ValueError("Caso desconocido.")
            return f(caso)
        if "desde" in datos:
            estado = demo.estado_caso()
            if estado["caso"] != "historia" or estado["ahora"] != datos["desde"]:
                raise ValueError("La historia ya cambió. Se detuvo el reloj automático.")
        return f()
    if accion == "entrante":
        texto = datos.get("texto")
        if texto is not None and len(str(texto)) > 1000:
            raise ValueError("El mensaje es demasiado largo.")
        if puerta:
            return puerta("entrante", {k: datos.get(k) for k in ("persona", "texto", "boton", "mensaje")})
        return demo.entrante(datos["persona"], texto, datos.get("boton"), datos.get("mensaje"))
    if accion in ("avanzar", "saltar"):
        hasta = str(datos.get("hasta") or datos.get("hito") or "")
        if not hasta:
            raise ValueError("Falta la hora de destino.")
        _validar_hora(hasta)
        return puerta(accion, {"hasta": hasta}) if puerta else demo.avanzar(hasta)
    if accion in ("stock", "conteo", "recepcion"):
        datos = dict(datos, cantidad=_validar_cantidad(datos.get("cantidad")))
        if puerta:
            return puerta(accion, datos)
        return demo.stock(datos["material"], datos["cantidad"], datos.get("persona", "PER-BOD"))
    if accion == "rapido":
        return _rapido(datos.get("tipo") or datos.get("id"))
    if accion == "escenario":
        ident = datos.get("id")
        if ident in _rapidos_del_motor():
            return puerta("escenario", {"id": ident})
        esc = next((e for e in _escenarios() if e["id"] == ident), None)
        if not esc or not esc["ejecutable"]:
            raise ValueError("Ese escenario no se puede ejecutar desde la vista.")
        a = esc["accion"]
        if a["tipo"] == "entrante":
            return _ejecutar("entrante", {"persona": a["persona"], "texto": a.get("texto"), "boton": a.get("boton")})
        if a["tipo"] == "avanzar":
            return _ejecutar("avanzar", {"hasta": a["hasta"]})
        if a["tipo"] == "stock":
            return _ejecutar("stock", {"material": a["material"], "cantidad": a["cantidad"]})
    # Decisiones de una persona (ESPEC §8): las ejecuta el motor; la vista solo las pide.
    if accion in DECISIONES:
        datos = {k: v for k, v in datos.items() if v not in (None, "")}
        if accion == "reprogramar" and "fecha" in datos:
            _validar_fecha(datos["fecha"])
            fecha = str(datos["fecha"]).strip()[:10]
            with _lectura() as c:
                hoy = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0][:10]
            if fecha <= hoy:
                raise ValueError(f"No se puede mover una tarea a un día que ya pasó o a hoy ({fecha}): elige un día desde mañana.")
            if datetime.strptime(fecha, "%Y-%m-%d").weekday() == 6:
                raise ValueError(f"El {fecha} es domingo: en la obra no se trabaja. Elige otro día.")
        ejecutar = getattr(demo, "ejecutar", None)
        if ejecutar:
            return ejecutar(accion, datos)
        f = _motor("cambios", accion)
        if not f:
            raise HTTPException(501, "Esta decisión todavía no la publica el motor (ver COORDINACION_MOTOR.md).")
        argumentos = {k: datos[k] for k in DECISIONES[accion] if k in datos}
        resultado = f(None, **argumentos)
        if accion != "exportar_cambios":
            try:
                from canal import despachar
                despachar()
            except Exception:
                pass
            db.exportar_estado()
        return resultado
    raise HTTPException(404, "Acción desconocida.")


AUDIO_MAX = 3_000_000          # ~90 s de WAV 16 kHz mono; una nota de voz de obra dura menos de un minuto
MIME_AUDIO = {"audio/wav", "audio/x-wav", "audio/ogg", "audio/webm", "audio/mpeg", "audio/mp4", "audio/aac", "audio/flac"}


def _voz_plan_b(datos):
    """Plan B en el escenario: la nota de voz grabada con el micrófono del computador entra por el mismo camino que una
    de WhatsApp (voz.transcribir → canal.entrantes.registrar_entrante). Sin IA no hay transcripción: solo texto."""
    import base64
    persona = str(datos.get("persona") or "")
    with _lectura() as c:
        if not c.execute("SELECT 1 FROM personas WHERE id=?", (persona,)).fetchone():
            raise ValueError("Esa persona no está en la obra.")
    mime = str(datos.get("mime") or "audio/wav").split(";")[0].strip().lower()
    if mime not in MIME_AUDIO:
        raise ValueError("Formato de audio no soportado.")
    try:
        audio = base64.b64decode(str(datos.get("audio") or ""), validate=True)
    except (ValueError, TypeError):
        raise ValueError("El audio no viene en base64.") from None
    if not audio:
        raise ValueError("Llegó un audio vacío.")
    if len(audio) > AUDIO_MAX:
        raise ValueError("El audio es demasiado largo: graba menos de un minuto.")
    try:
        from ia.llamar import estado as estado_ia
        encendida = bool(estado_ia().get("encendido"))
    except Exception:
        encendida = False
    if not encendida:
        raise ValueError("El modelo está apagado: sin transcripción, el plan B es por texto.")
    from voz.transcribir import transcribir
    texto = transcribir(audio, mime)
    seg = max(1, min(120, int(float(datos.get("seg") or 0) or 1)))
    antes = _ultimo_rowid()
    r = _ejecutar("entrante", {"persona": persona, "texto": texto or ""})
    _marcar_voz(persona, seg, antes)
    return {"transcripcion": texto, "resultado": r}


app = crear_app()


def main():
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PUERTO_VISTA", "8770")), log_level="warning")


if __name__ == "__main__":
    main()
