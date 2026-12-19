"""Cuándo habla el agente (ESPEC_FINAL §4). Reloj, plazos y eventos; nunca lo decide el modelo de lenguaje.

Todo se ancla a la jornada de la obra (Tini, Tfin), configurable en config.py:

    plan del día        Tini − 60   07:00   cada capataz: su plan y su reserva
    recordatorio días   Tini        08:00   lo que vence en días y no tuvo respuesta ayer (uno como máximo)
    ¿partió?            Tini + 30   08:30   solo al capataz que no contestó el plan del día
    cierre de jornada   Tfin − 60   17:00   «¿Qué se hizo hoy?» a capataces sin reporte
    foto del día        Tfin − 30   17:30   base semanal + lo que llegó hoy por WhatsApp (§19); si una carga semanal
                                            tiene más de 8 días, se pide en el mensaje de las 18:00
    recordatorio cierre Tfin − 15   17:45   un recordatorio al capataz sin cierre
    revisión            Tfin        18:00   receta de las tareas de D…D+5, un mensaje por persona
    lista corta         Tfin + 15   18:15   al jefe de terreno, ordenada por impacto
    recordatorio        Tfin + 30   18:30   a quien no respondió (uno como máximo)
    escalamiento        Tfin + 60   19:00   al jefe de terreno, en un solo mensaje
    corte               Tfin + 90   19:30   cada capataz: si mañana parte y su reserva
    silencio            Tfin + 120  20:00 a Tini − 60: no se escribe; lo pendiente sale a las 07:00

Sábado: jornada corta (Tfin 13:00). Domingo y feriados: nada.

Plazo de una restricción: plazo = inicio de la tarea − tiempo de reacción. Como de noche no se escribe, el plazo
cae en el corte (19:30, Tfin + 90) del día hábil que queda `dias_reaccion` días hábiles antes del inicio: es la última
foto antes de que la opción desaparezca. Media hora antes, a las 19:00 (Tfin + 60), se escala al jefe de terreno lo que
nadie respondió, para que alcance a decidir. «Mismo día» y «la tarde anterior» son 1; un material por comprar es su
plazo de entrega + 1 (decidir hoy, pedir mañana temprano, llega a tiempo).
"""
from datetime import datetime, time, timedelta

import config

FORMATO = "%Y-%m-%d %H:%M"

# minutos respecto de Tini (i) o de Tfin (f)
HITOS = [
    ("plan_dia", "i", -60, "reloj", "Cada capataz", "Plan del día, con la reserva si hace falta"),
    ("recordatorio_dias", "i", 0, "plazo", "Quien no respondió ayer",
     "Un recordatorio de lo que vence en días y quedó sin respuesta"),
    ("partio", "i", 30, "reloj", "Capataz que no contestó", "«¿Partió la cuadrilla?», solo si falta la respuesta"),
    ("cierre", "f", -60, "reloj", "Capataces sin reporte", "Cierre de jornada: «¿Qué se hizo hoy?»"),
    ("frescura", "f", -30, "plazo", "—",
     "Foto del día: base semanal + lo que llegó hoy por WhatsApp. Si una carga semanal tiene más de 8 días, "
     "se pide en el mensaje de las 18:00"),
    ("recordatorio_cierre", "f", -15, "plazo", "Capataz sin cierre", "Un recordatorio del cierre"),
    ("revision", "f", 0, "reloj", "Responsables", "Revisión de la tarde: receta de D…D+5, un mensaje por persona"),
    ("lista", "f", 15, "reloj", "Jefe de terreno", "Lista corta ordenada por impacto"),
    ("recordatorio", "f", 30, "plazo", "Quien no respondió", "Un recordatorio, como máximo"),
    ("escalamiento", "f", 60, "plazo", "Jefe de terreno", "Escalamiento de lo no respondido, en un solo mensaje"),
    ("corte", "f", 90, "reloj", "Cada capataz y el jefe de terreno", "Corte: si mañana parte y su reserva"),
    ("silencio", "f", 120, "silencio", "—", "Silencio hasta las 07:00: lo pendiente sale en el plan del día"),
]
NOMBRES = {h[0]: h for h in HITOS}

# Tiempo de reacción por variable de la receta, en días hábiles antes del inicio (ESPEC §3).
REACCION = {
    "tarea_previa": (1, "la tarde anterior (se resuelve en el cierre de las 17:00)"),
    "material": (1, "la tarde anterior si está en bodega; si hay que comprar, el plazo de entrega del proveedor + 1"),
    "mano_obra": (1, "la tarde anterior"),
    "equipo": (1, "la tarde anterior si es propio; 2 días si es arrendado"),
    "subcontrato": (1, "la tarde anterior (confirma con un botón)"),
    "protocolo": (1, "la tarde anterior (oficina técnica aprueba antes de las 08:00)"),
}


def _hm(texto):
    h, m = texto.split(":")
    return time(int(h), int(m))


def tini(fecha=None):
    return _hm(config.TINI)


def tfin(fecha):
    d = _fecha(fecha)
    return _hm(config.TFIN_SABADO if d.weekday() == 5 else config.TFIN)


def _fecha(fecha):
    if isinstance(fecha, datetime):
        return fecha.date()
    if isinstance(fecha, str):
        return datetime.strptime(fecha[:10], "%Y-%m-%d").date()
    return fecha


def es_habil(fecha):
    d = _fecha(fecha)
    return d.weekday() != 6 and d.strftime("%Y-%m-%d") not in config.FERIADOS


def tipo_jornada(fecha):
    d = _fecha(fecha)
    if not es_habil(d):
        return "sin_jornada"
    return "sabado" if d.weekday() == 5 else "habil"


def dia_habil(fecha, n):
    """El día hábil que queda n días hábiles después (n > 0) o antes (n < 0) de fecha."""
    d = _fecha(fecha)
    paso = 1 if n >= 0 else -1
    k = abs(n)
    while k:
        d += timedelta(days=paso)
        if es_habil(d):
            k -= 1
    return d


def hito(fecha, clave):
    """La fecha y hora de un hito en un día hábil (None si ese día no hay jornada)."""
    d = _fecha(fecha)
    if not es_habil(d):
        return None
    _, base, minutos, *_ = NOMBRES[clave]
    ancla = tini(d) if base == "i" else tfin(d)
    return datetime.combine(d, ancla) + timedelta(minutes=minutos)


def hitos_entre(desde, hasta):
    """Los hitos de reloj que caen en (desde, hasta], en orden. Sirve para saltar en la demo sin perderse ninguno."""
    salida, d = [], desde.date()
    while d <= hasta.date():
        if es_habil(d):
            for clave, *_ in HITOS:
                if clave == "silencio":
                    continue
                t = hito(d, clave)
                if desde < t <= hasta:
                    salida.append((t, clave))
        d += timedelta(days=1)
    return sorted(salida)


def en_silencio(momento):
    """True de 20:00 a 07:00 (según la jornada) y todo el domingo o feriado."""
    d = momento.date()
    if not es_habil(d):
        return True
    inicio = hito(d, "plan_dia")
    fin = hito(d, "silencio")
    return momento < inicio or momento >= fin


def fuera_del_silencio(momento):
    """Si el momento cae de noche o en día sin jornada, lo mueve a las 07:00 del siguiente día hábil."""
    if not en_silencio(momento):
        return momento
    d = momento.date()
    if es_habil(d) and momento < hito(d, "plan_dia"):
        return hito(d, "plan_dia")
    return hito(dia_habil(d, 1), "plan_dia")


# ---------------------------------------------------------------- plazos de las restricciones
def dias_reaccion(con, restriccion):
    """Días hábiles de reacción de una restricción. Material por comprar: plazo de entrega del proveedor + 1."""
    tipo = restriccion["tipo"]
    if tipo == "material":
        m = con.execute("SELECT plazo_entrega_dias FROM materiales WHERE ?||'' LIKE nombre||'%'",
                        (restriccion["detalle"],)).fetchone()
        if m and m[0] is not None:
            return int(m[0]) + 1
        return 2
    return REACCION.get(tipo, (1, ""))[0]


def texto_reaccion(con, restriccion):
    tipo = restriccion["tipo"]
    if tipo == "material":
        n = dias_reaccion(con, restriccion) - 1
        return f"plazo de entrega del proveedor ({n} día{'s' if n != 1 else ''} hábil{'es' if n != 1 else ''}) + la tarde anterior"
    return REACCION.get(tipo, (1, "la tarde anterior"))[1]


def dia_del_plazo(con, restriccion, fecha_tarea=None):
    if fecha_tarea is None:
        fecha_tarea = con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (restriccion["tarea_id"],)).fetchone()[0]
    return dia_habil(fecha_tarea, -dias_reaccion(con, restriccion))


def plazo(con, restriccion, fecha_tarea=None):
    """Hasta cuándo se puede resolver: el corte de las 19:30 del día hábil (inicio − días de reacción)."""
    return hito(dia_del_plazo(con, restriccion, fecha_tarea), "corte")


def _por_silencio(restriccion, con=None):
    """Solo lo que se preguntó en la revisión y sigue sin respuesta tiene recordatorio y escalamiento por silencio
    (igual que `seguimiento._toques`). Lo de la imagen ya tiene la respuesta del capataz; una promesa o una previa
    bloqueada están en seguimiento sin esperar respuesta: se revisan en el corte (ESPEC §17.3)."""
    origen = restriccion["origen"] if "origen" in restriccion.keys() else "revision_plan"
    if origen != "revision_plan":
        return False
    if con is not None:
        from .herramientas import esperando_respuesta
        return esperando_respuesta(con, restriccion)
    return restriccion["estado"] == "abierta"


def escala(con, restriccion, ahora_dt=None):
    """Cuándo se escala al jefe de terreno si nadie responde: siempre a las 19:00, en el mensaje agrupado (ESPEC §15.2).
    None si no se escala por silencio: ya respondieron, no es una pregunta de la revisión, o no alcanza y va al corte."""
    if not _por_silencio(restriccion, con):
        return None
    return calendario(con, restriccion, ahora_dt)["escalamiento"]


def calendario(con, restriccion, ahora_dt=None):
    """Los toques de una restricción abierta: pregunta, recordatorio (uno) y escalamiento.

    Escalar es un solo mensaje al jefe de terreno a las 19:00 (ESPEC §15.2); nunca a otra hora.
    - Vence hoy: recordatorio a los 30 minutos y escalamiento a las 19:00 de hoy. Lo que se crea después de las 18:30
      por un evento (una respuesta o un dato nuevo) no alcanza a tener su media hora: no escala suelto, va al corte
      de las 19:30 (escalamiento None) y solo tiene recordatorio si cae antes del corte.
    - Vence en días: recordatorio a las 08:00 del día hábil siguiente y escalamiento a las 19:00 del día hábil
      anterior al plazo (o el día del plazo, si ese día ya es el del recordatorio).
    Nada cae en el silencio: lo que tocaría de noche sale a las 07:00.
    """
    creada = datetime.strptime(restriccion["creada"][:16], FORMATO)
    p = plazo(con, restriccion)
    if p is None:
        p = creada
    if p.date() <= creada.date():
        recordatorio = creada + timedelta(minutes=config.REINTENTO_MIN)
        a_las_19 = hito(creada.date(), "escalamiento")
        if a_las_19 is not None and recordatorio <= a_las_19:
            escalamiento = a_las_19
        else:
            escalamiento = None                      # va al corte de las 19:30
            corte = hito(creada.date(), "corte")
            if corte is None or recordatorio >= corte:
                recordatorio = None
    else:
        siguiente = dia_habil(creada.date(), 1)
        recordatorio = datetime.combine(siguiente, tini(siguiente))
        dia_escala = max(dia_habil(p.date(), -1), siguiente)
        escalamiento = hito(dia_escala, "escalamiento")
    recordatorio = fuera_del_silencio(recordatorio) if recordatorio else None
    escalamiento = fuera_del_silencio(escalamiento) if escalamiento else None
    if escalamiento and recordatorio and escalamiento <= recordatorio:
        recordatorio = escalamiento                  # no alcanza el recordatorio: a las 19:00 se escala
    return {"pregunta": creada, "recordatorio": recordatorio, "escalamiento": escalamiento, "plazo": p}


def proximo_toque(con, restriccion, ahora_dt):
    """(momento, acción) del próximo mensaje del agente por esta restricción, o None."""
    if restriccion["estado"] in ("liberada", "vencida"):
        return None
    cal = calendario(con, restriccion, ahora_dt)
    if _por_silencio(restriccion, con):
        recordado = con.execute("SELECT 1 FROM mensajes WHERE restriccion_id IN (SELECT id FROM restricciones WHERE "
                                "tipo=? AND responsable_id=?) AND clave LIKE 'reintento:%'",
                                (restriccion["tipo"], restriccion["responsable_id"])).fetchone()
        rec, esc = cal["recordatorio"], cal["escalamiento"]
        if not recordado and rec and rec > ahora_dt and (esc is None or rec < esc):
            return rec, "recordatorio"
        if esc and esc > ahora_dt:
            return esc, "escalamiento"
    fecha_tarea = con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (restriccion["tarea_id"],)).fetchone()[0]
    corte = hito(dia_habil(fecha_tarea, -1), "corte")
    if corte and corte > ahora_dt:
        return corte, "corte"
    plan = hito(fecha_tarea, "plan_dia")
    if plan and plan > ahora_dt:
        return plan, "plan_07"
    return None


def vence_texto(momento, ahora_dt):
    """«hoy 19:00», «mañana 19:00», «el jueves 19:00», «venció»."""
    if momento is None:
        return "—"
    if momento <= ahora_dt:
        return "venció"
    from .textos import nombre_dia
    delta = (momento.date() - ahora_dt.date()).days
    dia = "hoy" if delta == 0 else "mañana" if delta == 1 else f"el {nombre_dia(momento.strftime('%Y-%m-%d'))}"
    return f"{dia} {momento.strftime('%H:%M')}"


# ---------------------------------------------------------------- la agenda del día, para la vista
def agenda_del_dia(con, ahora_dt):
    d = ahora_dt.date()
    salida = []
    if not es_habil(d):
        return salida
    proximo_marcado = False
    for clave, base, minutos, regla, a_quien, que in HITOS:
        momento = hito(d, clave)
        estado = "hecho" if momento <= ahora_dt else "pendiente"
        if estado == "pendiente" and not proximo_marcado:
            estado, proximo_marcado = "proximo", True
        salida.append({"clave": clave, "hora": momento.strftime("%H:%M"), "fecha_hora": momento.strftime(FORMATO),
                       "regla": regla, "a_quien": a_quien, "que": que, "estado": estado})
    viernes = d.weekday() == 4
    momento = hito(d, "cierre")
    salida.append({"clave": "semana", "hora": momento.strftime("%H:%M"), "fecha_hora": momento.strftime(FORMATO),
                   "regla": "reloj", "a_quien": "Jefe de obra y jefe de terreno",
                   "que": "PPC de la semana, causas y horas de cuadrilla protegidas",
                   "estado": ("hecho" if momento <= ahora_dt else "pendiente") if viernes else "no_aplica"})
    salida.sort(key=lambda h: (h["fecha_hora"], h["clave"] == "semana"))
    return salida


def jornada(ahora_dt):
    from .textos import nombre_dia
    d = ahora_dt.date()
    manana = dia_habil(d, 1)
    return {"fecha": d.strftime("%Y-%m-%d"), "dia": nombre_dia(d.strftime("%Y-%m-%d")), "tipo": tipo_jornada(d),
            "tini": config.TINI, "tfin": tfin(d).strftime("%H:%M") if es_habil(d) else None,
            "manana": manana.strftime("%Y-%m-%d"), "manana_dia": nombre_dia(manana.strftime("%Y-%m-%d")),
            "silencio": en_silencio(ahora_dt), "horas_jornada": config.HORAS_JORNADA}


def reglas_tiempo():
    return {"formula": "plazo = corte de las 19:30 del día hábil (inicio de la tarea − días de reacción); "
                       "lo que nadie respondió se escala a las 19:00 de ese día",
            "vence_hoy": "pregunta 18:00 · recordatorio 18:30 · escalamiento 19:00",
            "vence_en_dias": "pregunta hoy 18:00 · recordatorio 08:00 del día hábil siguiente · escalamiento 19:00 del día "
                             "hábil anterior al plazo",
            "silencio": "de 20:00 a 07:00 no se escribe; lo pendiente sale a las 07:00",
            "reaccion": [{"variable": v, "dias": d, "texto": t} for v, (d, t) in REACCION.items()]}
