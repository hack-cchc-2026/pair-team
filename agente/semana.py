"""Semana del Last Planner (pilar 3): PPC diario y semanal, causas de no cumplimiento y horas protegidas.

PPC = compromisos del plan semanal cumplidos / compromisos del plan semanal (Ballard, 2000). ESPEC §15.7:
- Cuenta cada tarea del plan semanal en su día de término. Una tarea del plan que se adelantó como reserva sigue
  siendo un compromiso de esta semana: deja de contar en su día original («reprogramada») y cuenta el día en que
  se hizo (origen «adelantada»).
- Una tarea de la bolsa de reservas hecha como reserva NO es un compromiso del plan: no entra al PPC. Se informa
  aparte, como trabajo de reserva ejecutado y horas de cuadrilla protegidas.
- La tarea original que no partió queda «no cumplida», con su causa: el PPC no se maquilla.

De dónde sale «cumplida» (en este orden):
0. Si la última imagen del recinto muestra una diferencia que nadie resolvió (por ejemplo, «Quedó en estructura»),
   NO cuenta como cumplida, diga lo que diga la declaración o el cierre.
1. El cierre de jornada del capataz (`cierre_tarea`, pilar 1): terminada, parcial o no se hizo, con su causa.
2. El estado de la tarea en el tablero (`cumplida`).
3. Lo declarado al 100 % en un reporte del día, sin diferencia con la imagen del recinto.
Si el día ya pasó y no hay nada, queda «no cumplida, sin cierre» y se le pregunta al capataz: nunca se da por hecha.

Cada causa dice de dónde salió (`origen_causa`): la dio el capataz en su cierre, la escribió en su reporte, la
dedujo el agente de la restricción registrada, o sale de la imagen y de la respuesta del capataz. Nunca se afirma
una confirmación que no existe.

Las causas usan las mismas seis variables de la receta, más clima y otra. Así el viernes se ve qué variable falla más.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime

from . import avisos, textos
from .db import abrir, ahora, fecha_hoy, siguiente_id, sumar_dias

CAUSAS = ("tarea_previa", "material", "cuadrilla", "equipo", "subcontrato", "protocolo", "clima", "otra")
NOMBRE_CAUSA = {"tarea_previa": "Tarea previa", "material": "Material", "cuadrilla": "Cuadrilla", "equipo": "Equipo",
                "subcontrato": "Subcontrato", "protocolo": "Protocolo", "clima": "Clima", "otra": "Otra"}
CAUSA_DE_TIPO = {"mano_obra": "cuadrilla", "cuadrilla": "cuadrilla", "material": "material", "equipo": "equipo",
                 "subcontrato": "subcontrato", "protocolo": "protocolo", "tarea_previa": "tarea_previa",
                 "clima": "clima", "otra": "otra"}
HORA_CIERRE = "17:00"        # desde esta hora el día de hoy se puede cerrar con lo que reportaron los capataces
HORAS_JORNADA = 8
CONTADAS = ("cumplida", "no_cumplida")
DEL_PLAN = ("plan_semanal", "adelantada")     # lo que mide el PPC (ESPEC §15.7); «reserva» (bolsa) va aparte
REGLA_PPC = ("Compromisos del plan semanal cumplidos / compromisos del plan semanal. Una tarea del plan adelantada "
             "como reserva cuenta en el día en que se hizo; las reservas de la bolsa no entran al PPC y se informan "
             "aparte (trabajo de reserva y horas protegidas). Una tarea con diferencia en la imagen sin resolver no "
             "cuenta como cumplida.")
ORIGEN_CAUSA = {        # de dónde sale la causa de un compromiso no cumplido (nunca se afirma lo que nadie dijo)
    "cierre": "La dio el capataz en su cierre de jornada",
    "reporte": "La escribió el capataz en su reporte",
    "confirmada": "La confirmó el capataz",
    "restriccion": "Deducida de la restricción registrada",
    "imagen": "Imagen del recinto y respuesta del capataz",
    "sin_cierre": "Sin cierre del capataz: se le pregunta",
    # verif R8 last_planner #1: el capataz SÍ cerró (avance parcial o «no se hizo») pero sin causa, y no hay reporte,
    # restricción ni imagen que la explique. No se dice «sin cierre» (sería falso): la causa queda por confirmar.
    "cierre_sin_causa": "Cierre del capataz, con la causa por confirmar: se le pregunta",
}


def _existe(con, tabla):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone())


def asegurar_columnas(con):
    """`compromisos.origen_causa` es nueva (ronda de verificación 1): una base creada antes la recibe aquí."""
    if _existe(con, "compromisos") and "origen_causa" not in {f[1] for f in con.execute("PRAGMA table_info(compromisos)")}:
        con.execute("ALTER TABLE compromisos ADD COLUMN origen_causa TEXT")


def semana(con):
    """(lunes, sábado) de la semana simulada."""
    lunes = con.execute("SELECT semana_inicio FROM obra").fetchone()[0]
    return lunes, sumar_dias(lunes, 5)


def _dia_corto(fecha):
    return f"{textos.nombre_dia(fecha)[:3]} {int(fecha[8:10])}"


# ================================================================ registro de compromisos
def sincronizar(con=None):
    """Asegura un compromiso por tarea del plan semanal (en su día de término). No pisa lo que ya existe."""
    with abrir(con) as c:
        lunes, sabado = semana(c)
        ya = {r[0] for r in c.execute("SELECT DISTINCT tarea_id FROM compromisos")}
        viernes_anterior = f"{sumar_dias(lunes, -3)} 17:30"
        nuevos = 0
        for t in c.execute("""SELECT t.id, t.cuadrilla_id, t.fecha_fin FROM tareas t
                               WHERE t.fecha_fin BETWEEN ? AND ? AND t.id NOT IN (SELECT id FROM tareas_reserva)
                               ORDER BY t.fecha_fin, t.id""", (lunes, sabado)).fetchall():
            if t["id"] in ya:
                continue
            c.execute("""INSERT INTO compromisos(fecha, tarea_id, cuadrilla_id, origen, estado, registrado_por, registrado_en)
                         VALUES(?,?,?,'plan_semanal','comprometida','agente',?)""",
                      (t["fecha_fin"], t["id"], t["cuadrilla_id"], viernes_anterior))
            nuevos += 1
        return nuevos


def _cierre(con, fecha, tarea_id):
    if not _existe(con, "cierre_tarea"):
        return None
    f = con.execute("SELECT * FROM cierre_tarea WHERE fecha=? AND tarea_id=? AND hora<=?",
                    (fecha, tarea_id, ahora(con))).fetchone()
    return dict(f) if f else None


def _causa_probable(con, tarea_id, fecha):
    """Si el capataz no dio la causa en su cierre: (causa, detalle, origen). Primero lo que él escribió en su reporte;
    si no, la restricción registrada; si no, la imagen. Nunca se inventa una causa ni se le atribuye a una persona."""
    r = con.execute("""SELECT rt.causa, r.transcripcion FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                        WHERE rt.tarea_id=? AND rt.causa IS NOT NULL AND r.fecha_hora<=? ORDER BY r.fecha_hora DESC""",
                    (tarea_id, ahora(con))).fetchone()
    if r:
        return CAUSA_DE_TIPO.get(r[0], "otra"), f"Reporte del capataz: «{r[1]}»", "reporte"
    # verif R8 last_planner menor 0: una restricción que se liberó ANTES de que partiera el día (p. ej. «Sí, vienen» a
    # las 18:40 de la víspera) no explica el no cumplimiento; una liberada durante el día, sí puede
    r = con.execute("""SELECT tipo, detalle FROM restricciones WHERE tarea_id=? AND creada<=?
                         AND (estado!='liberada' OR COALESCE(liberada_en, '') >= ?)
                       ORDER BY estado='liberada', id""",
                    (tarea_id, ahora(con), f"{fecha} 08:00")).fetchone()
    if r:
        return CAUSA_DE_TIPO.get(r[0], "otra"), r[1], "restriccion"
    d = diferencia_abierta(con, tarea_id)
    if d:
        return "otra", d["detalle"], "imagen"
    return "otra", "Sin cierre de jornada: se le pregunta al capataz.", "sin_cierre"


def diferencia_abierta(con, tarea_id):
    """La última imagen del recinto (hasta la hora simulada) muestra una diferencia que nadie resolvió.

    Se resuelve solo con una imagen posterior sin diferencia (o la validación de oficina técnica, que la deja
    «verificada»). La respuesta del capataz no la resuelve: «Quedó en estructura» la confirma y «Ya está cerrado»
    deja dos versiones que hay que ver en terreno. Devuelve {verificacion, replica, detalle} o None.
    """
    if not _existe(con, "verificaciones"):
        return None
    cols = {f[1] for f in con.execute("PRAGMA table_info(verificaciones)")}
    v = con.execute("SELECT * FROM verificaciones WHERE tarea_id=? AND creada<=? ORDER BY creada DESC, id DESC",
                    (tarea_id, ahora(con))).fetchone()
    if not v or v["estado"] != "con_diferencia":
        return None
    replica = v["replica"] if "replica" in cols else None
    hora_rep = (v["replica_hora"] or "")[11:16] if "replica_hora" in cols else ""
    if replica and "estructura" in replica.lower():
        detalle = f"Quedó en estructura (respuesta del capataz a las {hora_rep} a la pregunta por la imagen)."
    elif replica:
        detalle = (f"La imagen del recinto muestra una diferencia y el capataz respondió «{replica}» a las {hora_rep}: "
                   "queda por ver en terreno.")
    else:
        detalle = "La imagen del recinto muestra una diferencia; se le preguntó al capataz y falta su respuesta."
    return {"verificacion": v["id"], "replica": replica, "detalle": detalle}


def _resultado(con, fecha, tarea_id, dia_cerrado):
    """('cumplida' | 'no_cumplida' | None, causa, detalle, quien, origen_causa)."""
    from .reserva import terminada
    d = diferencia_abierta(con, tarea_id)
    if d:
        # §15.7: con una diferencia sin resolver en la imagen no cuenta como cumplida, aunque se haya declarado o cerrado.
        return "no_cumplida", "otra", d["detalle"], "agente", "imagen"
    cierre = _cierre(con, fecha, tarea_id)
    if cierre:
        if cierre["resultado"] == "terminada":
            return "cumplida", None, "Cierre de jornada: terminada", cierre["persona_id"], None
        causa = CAUSA_DE_TIPO.get(cierre["causa"] or "", None)
        if not causa:
            # verif R8 last_planner #1: hubo cierre (parcial o «no se hizo») sin causa. La causa sale del reporte, la
            # restricción o la imagen si existen; si no, queda «por confirmar». Nunca «Sin cierre de jornada».
            causa, det, origen = _causa_probable(con, tarea_id, fecha)
            dicho = (f"avance parcial al {cierre['avance_pct']} %" if cierre["resultado"] == "parcial" else
                     "no se hizo")
            if origen == "sin_cierre":
                causa, origen = "otra", "cierre_sin_causa"
                det = f"Cierre del capataz: {dicho}; la causa se le pregunta al capataz."
            else:
                det = f"Cierre del capataz: {dicho}. {det}"
        else:
            # MOTOR-A R9 y coordinador R10: el detalle dice lo que cerró el capataz y la causa que dio (por botón o con
            # sus palabras), nunca «Cierre de jornada: parcial»
            dicho = (f"avance parcial al {cierre['avance_pct']} %" if cierre["resultado"] == "parcial"
                     and cierre["avance_pct"] is not None else cierre["resultado"].replace("_", " "))
            det = f"Cierre del capataz: {dicho} (causa: {NOMBRE_CAUSA[causa].lower()})"
            dijo = (cierre["causa_texto"] or "").strip()
            det += f". Dijo: «{dijo}»" if dijo else ""
            origen = "cierre" if cierre["confirmado"] else "reporte"
        return "no_cumplida", causa, det, cierre["persona_id"], origen
    estado = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if estado and estado[0] == "cumplida":
        return "cumplida", None, "Tarea cumplida en el tablero", "agente", None
    if terminada(con, tarea_id):
        return "cumplida", None, "Declarada al 100 % y sin diferencia con la imagen", "agente", None
    if not dia_cerrado and estado and estado[0] == "bloqueada" and con.execute(
            "SELECT 1 FROM restricciones WHERE tarea_id=? AND estado!='liberada'", (tarea_id,)).fetchone():
        # Desde el cierre de las 17:00 ya se sabe que una tarea bloqueada por una restricción no partió hoy. El cierre no
        # se lo pregunta al capataz («ya está anotado por qué»): la causa sale de la restricción registrada.
        causa, det, origen = _causa_probable(con, tarea_id, fecha)
        return "no_cumplida", causa, det, "agente", origen
    if not dia_cerrado:
        # Antes de terminar el día, solo cuenta un «no se hizo» explícito del capataz (reporte con causa).
        r = con.execute("""SELECT rt.causa, r.transcripcion FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                            WHERE rt.tarea_id=? AND rt.causa IS NOT NULL AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
                            ORDER BY r.fecha_hora DESC""", (tarea_id, fecha, ahora(con))).fetchone()
        if not r:
            return None, None, None, None, None
        return "no_cumplida", CAUSA_DE_TIPO.get(r[0], "otra"), f"Reporte del capataz: «{r[1]}»", "agente", "reporte"
    causa, det, origen = _causa_probable(con, tarea_id, fecha)
    return "no_cumplida", causa, det, "agente", origen


def cerrar_dias(con=None):
    """Evalúa los compromisos de los días ya cerrados (y de hoy desde las 17:00). Idempotente.

    Una causa confirmada por el capataz no se pisa.
    """
    with abrir(con) as c:
        asegurar_columnas(c)
        sincronizar(c)
        hoy, reloj = fecha_hoy(c), ahora(c)
        hoy_cerrable = reloj[11:16] >= HORA_CIERRE
        cambiados = 0
        for k in c.execute("""SELECT * FROM compromisos WHERE (fecha<? OR (fecha=? AND ?)) AND estado!='reprogramada'
                               ORDER BY fecha, tarea_id""", (hoy, hoy, int(hoy_cerrable))).fetchall():
            if k["causa_confirmada"]:
                continue
            res, causa, det, quien, origen = _resultado(c, k["fecha"], k["tarea_id"], k["fecha"] < hoy)
            if res is None:
                continue
            if res == "no_cumplida" and k["estado"] == "no_cumplida" and origen in ("sin_cierre",) and k["origen_causa"]:
                continue                     # ya tenía una causa con origen: no se pisa con «sin cierre»
            if res == "no_cumplida" and k["estado"] == "no_cumplida" and origen == "cierre_sin_causa" and \
                    k["origen_causa"] not in (None, "sin_cierre", "cierre_sin_causa"):
                continue                     # ni con «por confirmar» si ya tenía una causa con su origen
            cambio_detalle = res == "no_cumplida" and det != k["detalle"]
            if (res, causa, origen) != (k["estado"], k["causa"], k["origen_causa"]) or cambio_detalle \
                    or k["cerrado_en"] is None:
                c.execute("""UPDATE compromisos SET estado=?, causa=?, detalle=?, origen_causa=?, cerrado_por=?, cerrado_en=?
                             WHERE fecha=? AND tarea_id=?""",
                          (res, causa, det if res == "no_cumplida" else (k["detalle"] if k["detalle"] and
                                                                         k["estado"] != "no_cumplida" else det),
                           origen, quien, reloj, k["fecha"], k["tarea_id"]))
                cambiados += 1
        return cambiados


def confirmar_causa(con, fecha, tarea_id, causa, persona_id, detalle=None):
    """El capataz confirma (o corrige) la causa de no cumplimiento. ESPEC §8: la causa la confirma el capataz.

    En el flujo normal la causa llega con los botones del cierre de las 17:00 (`registrar_cierre`, origen «cierre»).
    Esta función es la entrada para corregirla después (origen «confirmada»). Hoy ningún flujo del canal ni de la
    vista la llama: queda como API probada (pruebas/test_semana.py), no como paso de la demo."""
    if causa not in CAUSAS:
        causa = CAUSA_DE_TIPO.get(causa)
        if not causa:
            raise ValueError(f"La causa debe ser una de: {', '.join(CAUSAS)}.")
    with abrir(con) as c:
        asegurar_columnas(c)
        fila = c.execute("SELECT * FROM compromisos WHERE fecha=? AND tarea_id=?", (fecha, tarea_id)).fetchone()
        if not fila:
            raise ValueError(f"No hay compromiso de {tarea_id} el {fecha}.")
        c.execute("""UPDATE compromisos SET estado='no_cumplida', causa=?, detalle=COALESCE(?, detalle), causa_confirmada=?,
                       origen_causa='confirmada', cerrado_por=COALESCE(cerrado_por, ?), cerrado_en=COALESCE(cerrado_en, ?)
                       WHERE fecha=? AND tarea_id=?""",
                  (causa, detalle, persona_id, persona_id, ahora(c), fecha, tarea_id))
        return {"fecha": fecha, "tarea_id": tarea_id, "causa": causa, "confirmada_por": persona_id}


def registrar_cierre(con, fecha, tarea_id, resultado, persona_id, causa=None, causa_texto=None, avance_pct=None,
                     hora=None, confirmado=1):
    """Escribe una línea del cierre de jornada (tabla `cierre_tarea` del pilar 1). Lo usa el ensayo para los días
    que salta; en la demo en vivo el cierre llega por WhatsApp y lo escribe el canal."""
    if resultado not in ("terminada", "parcial", "no_se_hizo"):
        raise ValueError("resultado: terminada, parcial o no_se_hizo")
    with abrir(con) as c:
        if not _existe(c, "cierre_tarea"):
            raise RuntimeError("Falta la tabla cierre_tarea (pilar 1).")
        causa_db = {"cuadrilla": "mano_obra"}.get(causa, causa)
        c.execute("""INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, cantidad, causa,
                       causa_texto, hora, confirmado, reporte_id) VALUES(?,?,?,?,?,NULL,?,?,?,?,NULL)""",
                  (fecha, tarea_id, persona_id, resultado, 100 if resultado == "terminada" else (avance_pct or 0),
                   causa_db, causa_texto, hora or ahora(c), confirmado))


# ================================================================ PPC, causas y horas
REDONDEO_TXT = ("Cada tarea se muestra redondeada a un decimal; el total se suma con las cifras sin redondear, así que "
                "la suma de la lista puede diferir del total en 0,1.")


def redondear(x, decimales=0):
    """Redondeo comercial (0,5 hacia arriba), no el bancario de round(): 82,5 % → 83 %."""
    from decimal import ROUND_HALF_UP, Decimal
    q = Decimal(1).scaleb(-decimales)
    r = Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP)
    return int(r) if decimales == 0 else float(r)


def _hh_exactas(trabajadores, jornadas):
    """ESPEC §17.6, la única fórmula: trabajadores × 8 h × min(1, jornadas). Sin redondear (los totales se suman así)."""
    return (trabajadores or 0) * HORAS_JORNADA * min(1.0, max(jornadas or 0, 0))


def _hh(con, tarea_id, jornadas=None, exactas=False):
    t = con.execute("""SELECT t.cantidad, p.rendimiento_dia, cu.trabajadores FROM tareas t JOIN partidas p ON p.id=t.partida_id
                        JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?""", (tarea_id,)).fetchone()
    if not t:
        return 0.0
    j = jornadas if jornadas is not None else t["cantidad"] / t["rendimiento_dia"]
    h = _hh_exactas(t["trabajadores"], j)
    return h if exactas else redondear(h, 1)


def hh_tarea(con, tarea_id):
    """Horas-hombre de una tarea con la fórmula única (ESPEC §17.6). La usan Mañana, Reservas, Semana y cifras.json."""
    with abrir(con) as c:
        return _hh(c, tarea_id)


def hh_protegidas(con=None):
    """Horas de cuadrilla protegidas por reservas aceptadas: trabajadores × 8 h × jornadas que la reserva cubre
    (lo menor entre lo que dejó de hacer la tarea bloqueada y lo que llena la reserva)."""
    with abrir(con) as c:
        if not _existe(c, "cambios_programa"):
            return {"reservas_aceptadas": 0, "cubrieron_bloqueada": 0, "sin_carga": [], "hh": 0.0, "detalle": []}
        # arquitectura R7 menor 4: si se levantó el bloqueo de la tarea cubierta antes de partir, la reserva quedó sin
        # efecto y no protege horas (la misma regla que el plan de las 07:00)
        from .cambios import reservas_sin_efecto
        reservas_sin_efecto(c)
        detalle, sin_carga, aceptadas = [], [], 0
        # verif R8 last_planner #2: con «Júntalas» + «Prioriza» dos reservas cubren la MISMA tarea bloqueada el mismo
        # día. Lo protegido es una vez por (tarea bloqueada, día): trabajadores × 8 × min(jornadas de la bloqueada,
        # Σ jornadas de sus reservas, 1). Se reparte en orden de cambio: cada reserva toma lo que le queda al tope.
        tope = {}
        for r in c.execute("SELECT * FROM cambios_programa WHERE origen='reserva' AND estado='aceptado' ORDER BY id"):
            aceptadas += 1
            if not r["tarea_reemplazada"]:          # bolsa a una cuadrilla sin carga (§17.7): no cubrió una bloqueada
                sin_carga.append(r["tarea_id"])
                continue
            b = c.execute("""SELECT t.cantidad, p.rendimiento_dia, cu.trabajadores FROM tareas t JOIN partidas p ON p.id=t.partida_id
                              JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?""", (r["tarea_reemplazada"],)).fetchone()
            x = c.execute("""SELECT t.cantidad, p.rendimiento_dia FROM tareas t JOIN partidas p ON p.id=t.partida_id
                              WHERE t.id=?""", (r["tarea_id"],)).fetchone()
            if not b or not x:
                continue
            clave = (r["tarea_reemplazada"], r["fecha_objetivo"])
            queda = tope.setdefault(clave, min(b["cantidad"] / b["rendimiento_dia"], 1.0))
            j = max(0.0, min(queda, x["cantidad"] / x["rendimiento_dia"]))
            tope[clave] = queda - j
            exactas = _hh_exactas(b["trabajadores"], j)
            detalle.append({"cambio": r["id"], "tarea_bloqueada": r["tarea_reemplazada"], "reserva": r["tarea_id"],
                            "fecha": r["fecha_objetivo"], "trabajadores": b["trabajadores"], "jornadas": round(j, 2),
                            "tipo": "adelantada" if c.execute("SELECT 1 FROM tareas_reserva WHERE id=?",
                                                              (r["tarea_id"],)).fetchone() is None else "bolsa",
                            "hh": redondear(exactas, 1), "_exactas": exactas})
        total = redondear(sum(d.pop("_exactas") for d in detalle), 1)
        # last_planner R4 #2: una sola cifra de reservas aceptadas (todas); las HH las suman solo las que cubrieron
        # una tarea bloqueada. La de una cuadrilla sin carga llenó un día, no protegió una tarea.
        return {"reservas_aceptadas": aceptadas, "cubrieron_bloqueada": len(detalle), "sin_carga": sin_carga,
                "hh": total, "detalle": detalle,
                "regla": "Trabajadores × 8 h × min(1, jornadas cubiertas), con jornadas cubiertas = lo menor entre lo que "
                         "deja de hacer la tarea bloqueada y lo que llena la reserva (ESPEC §17.6). Si dos reservas "
                         "cubren la misma tarea el mismo día, se cuenta una vez: lo menor entre la tarea bloqueada y la "
                         "suma de sus reservas.",
                "nota": "Una tarea del plan adelantada como reserva reordena la semana: las horas protegidas cuentan el "
                        "día que se habría perdido; el hueco que la adelantada deja en su día original se llena con la "
                        "bolsa de reservas en el corte de las 19:30 (ESPEC §17.7)."}


PARTIO = """(t.estado IN ('en_ejecucion','cumplida')
               OR EXISTS (SELECT 1 FROM compromisos k WHERE k.tarea_id=t.id AND k.estado='cumplida'))"""


def _col(c, tabla, columna):
    return any(f[1] == columna for f in c.execute(f"PRAGMA table_info({tabla})"))


def liberadas_por_respuesta(c, desde=None, hasta=None, solo_partieron=False):
    """Tareas que una respuesta liberó antes de partir: la persona contestó (el subcontrato confirmó, la cuadrilla
    dijo cuántos van, el jefe de terreno liberó el andamio, el capataz confirmó la tarea previa) y la tarea pasó a
    «liberada». Se lee del registro de estados: `eventos_tarea` con estado nuevo «liberada» y actor = una persona
    (no el agente), antes del inicio de la tarea (07:30). Solo cuenta si la tarea no volvió a bloquearse y no le
    queda una restricción abierta. Devuelve [{tarea_id, hora, actor, antes, como}]."""
    if not _existe(c, "eventos_tarea"):
        return []
    filas = c.execute(
        """SELECT e.tarea_id, min(e.fecha_hora) AS hora, e.actor, e.estado_anterior AS antes
             FROM eventos_tarea e JOIN tareas t ON t.id=e.tarea_id
            WHERE e.estado_nuevo='liberada' AND COALESCE(e.tipo,'estado')='estado'
              AND COALESCE(e.estado_anterior,'') NOT IN ('liberada','bolsa')
              AND COALESCE(e.actor,'agente') NOT IN ('agente','sistema')
              AND e.actor IN (SELECT id FROM personas)
              AND e.fecha_hora < t.fecha_inicio || ' 07:30'
              AND (? IS NULL OR e.fecha_hora >= ?) AND (? IS NULL OR e.fecha_hora <= ?)
              AND t.estado NOT IN ('bloqueada','en_riesgo','verificando','pendiente')
              AND NOT EXISTS (SELECT 1 FROM restricciones x WHERE x.tarea_id=e.tarea_id
                                 AND x.estado != 'liberada' AND x.creada <= COALESCE(?, '9999'))"""
        + (f" AND {PARTIO}" if solo_partieron else "") +
        """ GROUP BY e.tarea_id ORDER BY hora, e.tarea_id""", (desde, desde, hasta, hasta, hasta)).fetchall()
    como_col = _col(c, "restricciones", "liberada_como")
    salida = []
    for f in filas:
        r = c.execute(f"""SELECT id, tipo, {'liberada_como' if como_col else 'NULL'} AS como FROM restricciones
                           WHERE tarea_id=? AND estado='liberada'
                             AND {'COALESCE(liberada_en, actualizada)' if como_col else 'actualizada'}=?
                           ORDER BY id LIMIT 1""", (f["tarea_id"], f["hora"])).fetchone()
        if r and r["como"] == "dato":
            continue            # ESPEC §17.2: la liberó un dato (p. ej. un conteo que ya cuadraba), no una respuesta
        como = (f"restricción resuelta ({r['tipo']}, {r['id']})" if r else
                "tarea previa confirmada por su capataz" if f["antes"] == "verificando" else
                "se destrabó su tarea previa")
        salida.append({"tarea_id": f["tarea_id"], "hora": f["hora"], "actor": f["actor"], "antes": f["antes"],
                       "como": como, "restriccion_id": r["id"] if r else None})
    return salida


def hh_destrabadas(con=None):
    """Horas de cuadrilla de las tareas que una respuesta liberó antes de partir (ver `liberadas_por_respuesta`):
    trabajadores × 8 h × jornadas del primer día (máximo 1). Es lo que la pregunta de la tarde le ahorra a la obra:
    sin esa respuesta, la tarea habría quedado en riesgo o por confirmar a las 07:00."""
    with abrir(con) as c:
        ids = [x["tarea_id"] for x in liberadas_por_respuesta(c, solo_partieron=True)]
        # las de antes (restricción de la revisión liberada, aunque el registro de estados no diga quién);
        # nunca las liberadas por un dato o por una orden (ESPEC §16.2 y §17.2)
        como = "AND COALESCE(r.liberada_como,'respuesta')='respuesta'" if _col(c, "restricciones", "liberada_como") else ""
        for f in c.execute(f"""SELECT DISTINCT r.tarea_id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                               WHERE r.origen='revision_plan' AND r.estado='liberada' {como}
                                 AND r.actualizada < t.fecha_inicio || ' 07:30'
                                 AND t.estado NOT IN ('bloqueada','en_riesgo','verificando','pendiente')
                                 AND {PARTIO}
                                 AND NOT EXISTS (SELECT 1 FROM restricciones x WHERE x.tarea_id=r.tarea_id
                                                    AND x.estado != 'liberada')"""):
            if f[0] not in ids:
                ids.append(f[0])
        detalle = [{"tarea_id": t, "hh": _hh(c, t)} for t in ids]
        return {"tareas": len(detalle), "hh": redondear(sum(_hh(c, t, exactas=True) for t in ids), 1), "detalle": detalle,
                "regla": "Tareas que partieron gracias a una respuesta (liberadas por una respuesta antes de partir) × "
                         "trabajadores × 8 h × min(1, jornadas) (ESPEC §16.4 y §17.6).",
                # datos_simulados R8 menor 11: los ítems suman 53,0 y el total dice 52,9; no es un error de cuenta
                "redondeo": REDONDEO_TXT}


def trazabilidad(con=None, desde=None, hasta=None):
    """¿De dónde salen los puntos del PPC? Compromisos del plan semanal cumplidos que partieron gracias a:
    - una respuesta: alguien contestó por WhatsApp antes de partir y la tarea quedó liberada (código: la restricción
      resuelta, o la tarea previa que su capataz confirmó);
    - una reserva: tarea del plan adelantada para cubrir una bloqueada, con su cambio aceptado (código: el cambio).
    Las reservas de la bolsa no están aquí: no son del plan semanal y no cuentan en el PPC (ESPEC §15.7)."""
    with abrir(con) as c:
        lunes, sabado = semana(c)
        desde, hasta = desde or lunes, hasta or sabado
        resp = {x["tarea_id"]: x for x in liberadas_por_respuesta(c)}
        nombre = {p[0]: p[1] for p in c.execute("SELECT id, nombre FROM personas")}
        salida = []
        for f in c.execute("""SELECT * FROM compromisos WHERE fecha BETWEEN ? AND ? AND estado='cumplida'
                               AND origen IN (?, ?) ORDER BY fecha, tarea_id""", (desde, hasta, *DEL_PLAN)).fetchall():
            tid = f["tarea_id"]
            if f["origen"] == "adelantada":
                cp = c.execute("""SELECT * FROM cambios_programa WHERE id=? OR (tarea_id=? AND origen='reserva'
                                   AND estado='aceptado') ORDER BY id=? DESC LIMIT 1""",
                               (f["cambio_id"], tid, f["cambio_id"])).fetchone()
                salida.append({"fecha": f["fecha"], "tarea_id": tid, "partio_por": "reserva",
                               "codigo": cp["id"] if cp else f["cambio_id"],
                               "como": (f"tarea del plan adelantada para cubrir {cp['tarea_reemplazada']}, que no podía "
                                        f"partir (cambio {cp['id']} aceptado por "
                                        f"{nombre.get(cp['decidido_por'], cp['decidido_por'] or 'jefe de terreno').lower()})")
                                       if cp else "tarea del plan adelantada como reserva",
                               "cubre": cp["tarea_reemplazada"] if cp else None, "hora": cp["decidido_en"] if cp else None,
                               "quien": cp["decidido_por"] if cp else None})
            elif tid in resp:
                x = resp[tid]
                previa = None
                if not x["restriccion_id"]:
                    previa = ", ".join(p[0] for p in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?",
                                                               (tid,))) or None
                salida.append({"fecha": f["fecha"], "tarea_id": tid, "partio_por": "respuesta",
                               "codigo": x["restriccion_id"] or (f"tarea previa {previa}" if previa else None),
                               "como": f"{x['como']}: contestó {nombre.get(x['actor'], x['actor']).lower()} "
                                       f"el {textos.nombre_dia(x['hora'][:10])} a las {x['hora'][11:16]}",
                               "cubre": None, "hora": x["hora"], "quien": x["actor"]})
        return salida


def ppc(con=None, desde=None, hasta=None, cerrar=True):
    """PPC diario y de la semana (solo compromisos del plan semanal, ESPEC §15.7), Pareto de causas con su origen,
    detalle de lo no cumplido y, aparte, el trabajo de reserva. Solo cuentan los días cerrados."""
    with abrir(con) as c:
        asegurar_columnas(c)
        if cerrar:
            cerrar_dias(c)
        lunes, sabado = semana(c)
        desde, hasta = desde or lunes, hasta or sabado
        todas = [dict(f) for f in c.execute(
            "SELECT * FROM compromisos WHERE fecha BETWEEN ? AND ? ORDER BY fecha, tarea_id", (desde, hasta))]
        filas = [f for f in todas if f["origen"] in DEL_PLAN]           # lo que mide el PPC
        bolsa = [f for f in todas if f["origen"] == "reserva"]          # trabajo de reserva: va aparte
        hoy, reloj = fecha_hoy(c), ahora(c)

        def cerrado(f):
            # Un día cuenta para el PPC cuando ya pasó o, si es hoy, desde el cierre de las 17:00. Una tarea de mañana
            # que ya se sabe que no parte (su reserva fue aceptada) queda «anticipada», no baja el PPC antes de tiempo.
            return f < hoy or (f == hoy and reloj[11:16] >= HORA_CIERRE)

        por_dia = []
        fecha = desde
        while fecha <= hasta:
            del_dia = [f for f in filas if f["fecha"] == fecha and f["estado"] != "reprogramada"]
            bolsa_dia = [f for f in bolsa if f["fecha"] == fecha]
            if cerrado(fecha):
                cumplidas = sum(f["estado"] == "cumplida" for f in del_dia)
                no = sum(f["estado"] == "no_cumplida" for f in del_dia)
                por_cerrar, anticipadas = sum(f["estado"] == "comprometida" for f in del_dia), 0
            else:
                cumplidas = no = 0
                por_cerrar = len(del_dia)
                anticipadas = sum(f["estado"] == "no_cumplida" for f in del_dia)
            por_dia.append({"fecha": fecha, "dia": _dia_corto(fecha), "comprometidas": len(del_dia), "cumplidas": cumplidas,
                            "no_cumplidas": no, "por_cerrar": por_cerrar, "anticipadas": anticipadas,
                            "ppc": redondear(100 * cumplidas / (cumplidas + no)) if cumplidas + no else None,
                            "adelantadas": sum(f["origen"] == "adelantada" for f in del_dia),
                            "reservas_bolsa": len(bolsa_dia),
                            "reservas_bolsa_hechas": sum(f["estado"] == "cumplida" for f in bolsa_dia if cerrado(fecha)),
                            "reservas": sum(f["origen"] == "adelantada" for f in del_dia) + len(bolsa_dia)})
            fecha = sumar_dias(fecha, 1)
        cerradas = [f for f in filas if f["estado"] in CONTADAS and cerrado(f["fecha"])]
        cumplidas = sum(f["estado"] == "cumplida" for f in cerradas)
        no_cumplidas_f = [f for f in cerradas if f["estado"] == "no_cumplida"]
        causas = Counter(f["causa"] or "otra" for f in no_cumplidas_f)
        total_no = sum(causas.values())
        pareto, acumulado = [], 0
        for causa, n in sorted(causas.items(), key=lambda x: (-x[1], CAUSAS.index(x[0]))):
            acumulado += n
            pareto.append({"causa": causa, "nombre": NOMBRE_CAUSA[causa], "n": n, "pct": redondear(100 * n / total_no),
                           "acumulado_pct": redondear(100 * acumulado / total_no)})
        origenes = Counter(_origen(f) for f in no_cumplidas_f)
        raices = {f["tarea_id"] + f["fecha"]: causa_raiz(c, f["tarea_id"], f["causa"], f["fecha"]) for f in no_cumplidas_f}
        no_cumplidas = [{"fecha": f["fecha"], "tarea_id": f["tarea_id"], "causa": f["causa"],
                         "detalle": avisos.de(f["detalle"]) if f["detalle"] else f["detalle"],
                         "confirmada": _origen(f) in ("cierre", "confirmada"), "origen_causa": _origen(f),
                         "origen_causa_texto": ORIGEN_CAUSA[_origen(f)], "origen": f["origen"],
                         "causa_raiz": raices[f["tarea_id"] + f["fecha"]][0],
                         "cadena_raiz": raices[f["tarea_id"] + f["fecha"]][1]}
                        for f in no_cumplidas_f]
        pareto_raiz = _pareto(Counter(x["causa_raiz"] or "otra" for x in no_cumplidas))
        dias_con_plan = [d for d in por_dia if d["comprometidas"]]
        bolsa_cerrada = [f for f in bolsa if cerrado(f["fecha"])]
        adelantadas = [f for f in filas if f["origen"] == "adelantada"]
        si_contara = [f for f in todas if f["estado"] in CONTADAS and cerrado(f["fecha"])]
        return {
            "desde": desde, "hasta": hasta, "ahora": ahora(c), "regla": REGLA_PPC,
            "semana": {"comprometidas": len(cerradas), "cumplidas": cumplidas,
                       "ppc": redondear(100 * cumplidas / len(cerradas)) if cerradas else None,
                       "por_cerrar": sum(f["estado"] == "comprometida" and f["fecha"] <= fecha_hoy(c) for f in filas),
                       "completa": bool(dias_con_plan) and all(cerrado(d["fecha"]) and not d["por_cerrar"]
                                                               for d in dias_con_plan)},
            "por_dia": por_dia, "pareto": pareto, "no_cumplidas": no_cumplidas,
            "pareto_raiz": pareto_raiz,
            "pareto_raiz_nota": ("Cuando la causa inmediata es «tarea previa», se sigue la "
                                 "cadena de dependencias hasta la previa que tuvo un problema propio (su compromiso no "
                                 "cumplido o su restricción sin liberar) y se cuenta esa causa."),
            "causas_por_origen": [{"origen": k, "texto": ORIGEN_CAUSA[k], "n": n}
                                  for k, n in sorted(origenes.items(), key=lambda x: (-x[1], list(ORIGEN_CAUSA).index(x[0])))],
            # Solo las causas que nadie informó (sin cierre, sin reporte, sin restricción ni imagen): se le preguntan.
            "causas_sin_confirmar": origenes.get("sin_cierre", 0),
            "parciales_sin_causa": origenes.get("cierre_sin_causa", 0),
            "trabajo_de_reserva": {
                "nota": "Aparte del PPC: las tareas de la bolsa no son compromisos del plan semanal.",
                # comprometidas: reservas de la bolsa aceptadas para esta semana (todas, también las de mañana);
                # cerradas: las de días ya cerrados; ejecutadas: las cerradas que se hicieron.
                "bolsa": {"comprometidas": len(bolsa), "cerradas": len(bolsa_cerrada),
                          "por_cerrar": len(bolsa) - len(bolsa_cerrada),
                          "ejecutadas": sum(f["estado"] == "cumplida" for f in bolsa_cerrada),
                          "tareas": [{"fecha": f["fecha"], "tarea_id": f["tarea_id"], "estado": f["estado"],
                                      "cambio_id": f["cambio_id"]} for f in bolsa]},
                "adelantadas": {"n": len(adelantadas), "cumplidas": sum(f["estado"] == "cumplida" for f in adelantadas),
                                "tareas": [{"fecha": f["fecha"], "tarea_id": f["tarea_id"], "estado": f["estado"]}
                                           for f in adelantadas],
                                "nota": "Son del plan semanal: cuentan en el PPC el día en que se hicieron."},
            },
            # Solo como referencia para quien compare con cifras antiguas: NO es el PPC.
            "si_se_contaran_las_reservas_de_la_bolsa": {
                "cumplidas": sum(f["estado"] == "cumplida" for f in si_contara), "comprometidas": len(si_contara),
                "ppc": redondear(100 * sum(f["estado"] == "cumplida" for f in si_contara) / len(si_contara)) if si_contara else None},
        }


def causa_raiz(c, tarea_id, causa, fecha):
    """Causa raíz de un no cumplimiento (last planner: no quedarse en la causa inmediata).

    Si la causa es «tarea previa», sigue la cadena de dependencias hasta la primera previa con un problema propio:
    su compromiso no cumplido (hasta esa fecha) o, si no lo tiene, su restricción sin liberar. Se detiene en la primera
    causa que no es «tarea previa». Devuelve (causa_raiz, cadena de previas). No inventa: si no encuentra la previa con
    problema, la raíz queda como «tarea previa» y la cadena vacía."""
    cadena, actual, causa_act = [], tarea_id, causa or "otra"
    for _ in range(8):
        if causa_act != "tarea_previa":
            break
        previas = [r[0] for r in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=? ORDER BY depende_de",
                                            (actual,))]
        sig = None
        for p in previas:
            f = c.execute("""SELECT causa FROM compromisos WHERE tarea_id=? AND fecha<=? AND estado='no_cumplida'
                              ORDER BY fecha DESC""", (p, fecha)).fetchone()
            if f:
                sig = (p, f[0] or "otra")
                break
        if not sig:
            for p in previas:
                r = c.execute("""SELECT tipo FROM restricciones WHERE tarea_id=? AND creada<=? AND estado!='liberada'
                                  ORDER BY id""", (p, ahora(c))).fetchone()
                if r:
                    sig = (p, CAUSA_DE_TIPO.get(r[0], "otra"))
                    break
        if not sig or sig[0] in cadena or sig[0] == tarea_id:
            break
        cadena.append(sig[0])
        actual, causa_act = sig
    return causa_act, cadena


def _pareto(causas):
    total, salida, acumulado = sum(causas.values()), [], 0
    for causa, n in sorted(causas.items(), key=lambda x: (-x[1], CAUSAS.index(x[0]))):
        acumulado += n
        salida.append({"causa": causa, "nombre": NOMBRE_CAUSA[causa], "n": n, "pct": redondear(100 * n / total),
                       "acumulado_pct": redondear(100 * acumulado / total)})
    return salida


def _origen(f):
    """Origen de la causa de un compromiso no cumplido (para filas antiguas sin la columna, se deduce del detalle)."""
    if f.get("causa_confirmada"):
        return "confirmada"
    o = f.get("origen_causa")
    if o in ORIGEN_CAUSA:
        return o
    det = f.get("detalle") or ""
    if det.startswith("Reporte del capataz"):
        return "reporte"
    if "imagen" in det or "estructura" in det:
        return "imagen"
    return "restriccion" if det and not det.startswith("Sin cierre") else "sin_cierre"


def anteriores(con=None):
    """Semanas anteriores de la misma obra, medidas con la misma regla: compromisos del plan semanal. En esas semanas
    no había reservas de la bolsa (Cancha Lista no estaba), así que la comparación es pareja."""
    with abrir(con) as c:
        if not _existe(c, "ppc_semanas_anteriores"):
            return []
        return [{"semana_inicio": r["semana_inicio"], "comprometidas": r["comprometidas"], "cumplidas": r["cumplidas"],
                 "ppc": redondear(100 * r["cumplidas"] / r["comprometidas"]) if r["comprometidas"] else None,
                 "causas": json.loads(r["causas"]), "regla": "plan semanal (sin reservas de la bolsa)"}
                for r in c.execute("SELECT * FROM ppc_semanas_anteriores ORDER BY semana_inicio")]


# ================================================================ el mensaje del viernes 17:00
def _rango(desde, hasta):
    return f"{int(desde[8:10])} al {int(hasta[8:10])} de diciembre" if desde[5:7] == hasta[5:7] == "12" else f"{desde} al {hasta}"


_ORIGEN_EN_MENSAJE = {   # (una, varias)
    "cierre": ("la dio el capataz en su cierre de jornada", "las dio el capataz en su cierre de jornada"),
    "reporte": ("la escribió el capataz en su reporte", "las escribió el capataz en su reporte"),
    "confirmada": ("la confirmó el capataz", "las confirmó el capataz"),
    "restriccion": ("la deduje de la restricción registrada", "las deduje de la restricción registrada"),
    "imagen": ("sale de la imagen del recinto y de la respuesta del capataz",
               "salen de la imagen del recinto y de la respuesta del capataz"),
    "sin_cierre": ("no tiene cierre del capataz", "no tienen cierre del capataz"),
    "cierre_sin_causa": ("tiene cierre del capataz y la causa por confirmar",
                         "tienen cierre del capataz y la causa por confirmar"),
}


def _origenes_txt(p):
    """«10 las dio el capataz en su cierre de jornada, 1 la escribió en su reporte y 2 las deduje de la restricción»."""
    return textos.unir([f"{o['n']} {_ORIGEN_EN_MENSAJE[o['origen']][0 if o['n'] == 1 else 1]}"
                        for o in p["causas_por_origen"]])


def mensaje_viernes(con=None, destino="jefe_obra"):
    """El mensaje del viernes 17:00 al jefe de obra o al jefe de terreno (por rol, sin nombres)."""
    with abrir(con) as c:
        p = ppc(c)
        hoy = fecha_hoy(c)
        h = hh_protegidas(c)
        d = hh_destrabadas(c)
        prev = anteriores(c)
        s = p["semana"]
        dias = [x for x in p["por_dia"] if x["ppc"] is not None]
        saludo = "Hola, jefe de obra." if destino == "jefe_obra" else "Hola, jefe de terreno."
        # Factual y sin adjetivos (ESPEC §16.6): la cifra y la de la semana anterior, sin «sube», «puntos» ni flechas.
        lineas = [saludo, f"Semana del {_rango(p['desde'], hoy)}. Cuenta los compromisos del plan semanal cerrados hasta "
                          f"hoy a las {p['ahora'][11:16]}.",
                  (f"PPC de la semana: {s['ppc']} % ({s['cumplidas']} de {s['comprometidas']})."
                   if s["ppc"] is not None else "PPC de la semana: todavía no hay días cerrados.")]
        if prev and prev[-1]["ppc"] is not None and s["ppc"] is not None:
            lineas[-1] += f" Semana anterior: {prev[-1]['ppc']} %."
        # verif R7 last_planner menor 12: lo que todavía no se cierra se dice explícito (el sábado del plan semanal)
        pendientes = [x for x in p["por_dia"] if x["fecha"] > hoy and x["comprometidas"]]
        if pendientes:
            n = sum(x["comprometidas"] for x in pendientes)
            cuando = textos.unir(f"{textos.nombre_dia(x['fecha'])} {int(x['fecha'][8:10])}" for x in pendientes)
            pl = n != 1
            lineas.append(f"Falta{'n' if pl else ''} {n} compromiso{'s' if pl else ''} del {cuando}: se "
                          f"cierra{'n' if pl else ''} ese día a las {HORA_CIERRE} y no entra{'n' if pl else ''} "
                          "en esta cifra.")
        if dias:
            lineas.append("Por día: " + ", ".join(f"{x['dia']} {x['ppc']} %" for x in dias) + ".")
        if p["pareto"]:
            top = p["pareto"][0]
            lineas.append("Causas de no cumplimiento: " + ", ".join(f"{x['nombre'].lower()} {x['n']}" for x in p["pareto"])
                          + f". La que más pesa es «{top['nombre'].lower()}» ({top['pct']} %).")
            if p.get("pareto_raiz") and [x["causa"] for x in p["pareto_raiz"]] != [x["causa"] for x in p["pareto"]]:
                lineas.append("Siguiendo cada tarea previa hasta su causa: "
                              + ", ".join(f"{x['nombre'].lower()} {x['n']}" for x in p["pareto_raiz"]) + ".")
        if p["causas_por_origen"]:
            lineas.append("De dónde sale cada causa: " + _origenes_txt(p) + ".")
        tr = p["trabajo_de_reserva"]
        bolsa, adel = tr["bolsa"], tr["adelantadas"]
        if bolsa["ejecutadas"] or adel["n"] or h["reservas_aceptadas"]:
            partes = []
            if bolsa["ejecutadas"]:
                hechas = [x["tarea_id"] for x in bolsa["tareas"] if x["estado"] == "cumplida"]
                partes.append(f"{bolsa['ejecutadas']} tarea{'s' if bolsa['ejecutadas'] != 1 else ''} de la bolsa de "
                              f"reservas ({', '.join(hechas)}), que no entra{'n' if bolsa['ejecutadas'] != 1 else ''} al PPC")
            if adel["n"]:
                ids = ", ".join(x["tarea_id"] for x in adel["tareas"])
                partes.append(f"{adel['n']} tarea{'s' if adel['n'] != 1 else ''} del plan adelantada{'s' if adel['n'] != 1 else ''} "
                              f"({ids}), que sí cuenta{'n' if adel['n'] != 1 else ''} porque "
                              + ("estaba comprometida" if adel["n"] == 1 else "estaban comprometidas") + " esta semana")
            linea = "Trabajo de reserva: " + (", y ".join(partes) + ". " if partes else "")
            if h["reservas_aceptadas"]:
                n, k = h["reservas_aceptadas"], h.get("cubrieron_bloqueada", h["reservas_aceptadas"])
                sc = h.get("sin_carga") or []
                linea += (f"{n} reserva{'s' if n != 1 else ''} aceptada{'s' if n != 1 else ''}"
                          + (f"; {'las ' + str(k) + ' que cubrieron' if k != 1 else 'la que cubrió'} una tarea bloqueada "
                             f"protegi{'eron' if k != 1 else 'ó'} {textos.numero(h['hh'])} horas de cuadrilla que se "
                             "habrían perdido" if k else "")
                          + (f"; {', '.join(sc)} llen{'aron' if len(sc) != 1 else 'ó'} un día sin carga" if sc else "")
                          + ".")
            lineas.append(linea.strip())
        if d["tareas"]:
            n = d["tareas"]
            lineas.append(f"Además, {n} tarea{'s' if n != 1 else ''} {'quedaron liberadas' if n != 1 else 'quedó liberada'} "
                          f"por una respuesta antes de partir ({textos.numero(d['hh'])} horas de cuadrilla destrabadas).")
        if p["causas_sin_confirmar"]:
            n = p["causas_sin_confirmar"]
            lineas.append(f"{n} tarea{'s' if n != 1 else ''} sin cierre del capataz: se {'les' if n != 1 else 'le'} "
                          "pregunta la causa.")
        if p.get("parciales_sin_causa"):
            n = p["parciales_sin_causa"]
            lineas.append(f"{n} tarea{'s' if n != 1 else ''} con cierre del capataz sin causa: se le pregunta.")
        if destino == "jefe_terreno":
            lineas.append("Para preparar la revisión del lunes necesito el programa de la semana siguiente (MS Project, "
                          "Primavera o Excel). Si cambió algo, oficina técnica puede subir la versión nueva.")
        else:
            lineas.append("El detalle por tarea y el Pareto están en la pantalla «Semana».")
        return "\n".join(lineas)


def enviar_mensaje_viernes(con=None):
    """Envía el resumen a jefe de obra y jefe de terreno. Un mensaje por persona y semana (clave idempotente)."""
    from .herramientas import notificar
    with abrir(con) as c:
        lunes, _ = semana(c)
        enviados = []
        for rol in ("jefe_obra", "jefe_terreno"):
            pid = c.execute("SELECT id FROM personas WHERE rol=? ORDER BY id", (rol,)).fetchone()
            if not pid:
                continue
            mid = notificar(pid[0], mensaje_viernes(c, rol), clave=f"ppc:{lunes}:{pid[0]}", con=c)
            enviados.append(mid)
        try:
            from . import bitacora
            p = ppc(c, cerrar=False)
            bitacora.anotar(c, "ppc", f"Viernes {ahora(c)[11:16]} · PPC de la semana {p['semana']['ppc']} %",
                            f"{p['semana']['cumplidas']} de {p['semana']['comprometidas']} compromisos; causas: "
                            + ", ".join(f"{x['nombre'].lower()} {x['n']}" for x in p["pareto"]),
                            "Viernes 17:00: cierre de la semana del Last Planner. Se mide el PPC y las causas con las "
                            "mismas seis variables de la receta.", ["PER-JO", "PER-JT"])
        except Exception:      # la bitácora es de MOTOR-A; si no está, el mensaje sale igual
            pass
    if con is None:
        from canal import despachar
        despachar()
    return enviados


# ================================================================ para el ensayo: un día que se salta
def simular_cierre(con, fecha, hora=None):
    """Cierre simulado de un día que el ensayo salta (no hay WhatsApp ese día). Regla, sin azar:
    - con restricción abierta o vencida → no se le pregunta (como en el cierre real): no se registra cierre y la causa
      queda «deducida de la restricción registrada»;
    - con una predecesora no cumplida → no se hizo, causa tarea previa;
    - si la receta de ese día falla (material, cuadrilla, equipo, subcontrato, protocolo) → no se hizo, con esa causa;
    - si no, terminada. Cada línea queda en `cierre_tarea` a nombre de su capataz.
    """
    from .estados import cambiar_estado
    from .reserva import _Dia, _candidata_de_tarea, _completar, evaluar, terminada
    with abrir(con) as c:
        sincronizar(c)
        hora = hora or f"{fecha} 17:10"
        dia = _Dia(c, fecha)
        filas = c.execute("""SELECT k.*, cu.capataz_id FROM compromisos k JOIN cuadrillas cu ON cu.id=k.cuadrilla_id
                              WHERE k.fecha=? AND k.estado='comprometida' ORDER BY k.tarea_id""", (fecha,)).fetchall()
        hechos = []
        for k in filas:
            tid = k["tarea_id"]
            t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
            r = c.execute("SELECT tipo, detalle FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id",
                          (tid,)).fetchone()
            causa = texto = None
            if r:
                # El cierre real no le pregunta al capataz por una tarea con restricción abierta o vencida («no partió y
                # ya está anotado por qué»): no se inventa un cierre a su nombre. `cerrar_dias` le pone la causa con
                # origen «restricción» (deducida de la restricción registrada), que es lo que de verdad pasó.
                hechos.append((tid, "no_se_hizo", CAUSA_DE_TIPO.get(r[0], "otra")))
                continue
            else:
                previas = [p[0] for p in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tid,))]
                malas = [p for p in previas if not terminada(c, p)]
                if malas:
                    causa, texto = "tarea_previa", f"{malas[0]} no se terminó"
                else:
                    cand = _completar(dia, _candidata_de_tarea(dia, dict(dia.tareas[tid])))
                    fallas = [ch for ch in evaluar(dia, cand, reemplazada=tid)
                              if not ch["pasa"] and ch["filtro"] in ("cuadrilla", "equipo", "subcontrato", "protocolo")]
                    if fallas:
                        causa, texto = CAUSA_DE_TIPO.get(fallas[0]["filtro"], "otra"), fallas[0]["valor"]
            if causa:
                registrar_cierre(c, fecha, tid, "no_se_hizo", k["capataz_id"], causa, texto, 0, hora)
                hechos.append((tid, "no_se_hizo", causa))
            else:
                registrar_cierre(c, fecha, tid, "terminada", k["capataz_id"], None, None, 100, hora)
                cambiar_estado(c, tid, "cumplida", "Cierre de jornada: terminada", k["capataz_id"])
                hechos.append((tid, "terminada", None))
        return hechos


# ================================================================ la vista
def para_la_vista(con):
    """Clave `semana` del estado de la vista (CONTRATO_VISTA §2.13)."""
    p = ppc(con)
    return {"ppc": p, "regla": REGLA_PPC, "hh_protegidas": hh_protegidas(con), "hh_destrabadas": hh_destrabadas(con),
            "anteriores": anteriores(con), "causas": [{"causa": k, "nombre": v} for k, v in NOMBRE_CAUSA.items()],
            "origenes_de_causa": [{"origen": k, "texto": v} for k, v in ORIGEN_CAUSA.items()],
            "trabajo_de_reserva": p["trabajo_de_reserva"],
            "compromisos": [{**dict(r), "cuenta_en_ppc": r["origen"] in DEL_PLAN} for r in con.execute(
                "SELECT fecha, tarea_id, cuadrilla_id, origen, estado, causa, detalle, causa_confirmada, origen_causa, "
                "cambio_id FROM compromisos ORDER BY fecha, tarea_id")]}


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "mensaje":
        print(mensaje_viernes(None, sys.argv[2] if len(sys.argv) > 2 else "jefe_obra"))
    else:
        print(json.dumps(ppc(), ensure_ascii=False, indent=1))
