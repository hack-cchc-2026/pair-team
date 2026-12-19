"""Rondas de reloj de la agenda (ESPEC_FINAL §4) que no son la revisión: corte de las 19:30, plan del día de las 07:00 y
«¿partió la cuadrilla?» de las 08:30. Más la decisión de reserva con botones (ESPEC §6 y §8).

El agente propone; la persona decide con un botón:
    reserva          decide el capataz (el jefe de terreno puede cambiarla)
    reprogramación   decide el jefe de terreno
Lo aceptado se refleja en el plan de Cancha Lista, el registro del Last Planner, el paquete de cambios al programa
(CSV y XML de MS Project) y la bitácora. Nunca se escribe en el ERP ni en el programa oficial.
"""
import json
import re

from . import agenda, avisos, bitacora, textos
from .db import ahora, ajuste, fecha_hoy, guardar_ajuste
from .herramientas import notificar

BOTONES_RESERVA = ["Acepto la reserva", "Ver otra", "Prefiero esperar"]
BOTONES_PLAN = ["Partimos", "Tenemos un problema"]
MOTIVO = {"material": "falta material", "subcontrato": "el subcontrato no confirmó", "mano_obra": "faltan trabajadores",
          "equipo": "no hay equipo", "protocolo": "el protocolo sigue pendiente", "tarea_previa": "su tarea previa no está lista"}


def _cambios():
    try:
        from . import cambios
        return cambios
    except ImportError:
        return None


def _motivo_tarea(con, tarea_id):
    r = con.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id LIMIT 1",
                    (tarea_id,)).fetchone()
    return MOTIVO.get(r["tipo"], "tiene una restricción") if r else "tiene una restricción"


def _tareas_de(con, capataz_id, fecha):
    return [dict(t) for t in con.execute(
        """SELECT t.* FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
            WHERE cu.capataz_id=? AND t.fecha_inicio<=? AND t.fecha_fin>=? AND t.estado NOT IN ('cumplida','desviada')
            ORDER BY t.id""", (capataz_id, fecha, fecha))]


# ---------------------------------------------------------------- decisión del jefe de terreno (D5, jefe_terreno R5 #1)
# R7 (jefe_terreno #1, en_vivo #3, §21.5). La decisión ante la escalada de las 19:00 es parte del estado:
#   juntar     «júntalas»: entra lo que cabe en 1 jornada, contando solo lo que SÍ parte ese día. Lo que entra queda en el
#              plan como reserva aceptada por el jefe de terreno (cambios_programa): así entra al cierre de ese día, al
#              registro Last Planner y al paquete para MS Project.
#   no_viene   «que no venga».
#   reasignar  «reasígnala», «que apoyen a cielos» (apoyo) o «que vengan igual» (viene_igual).
# La misma cuenta vale a las 19:00, a las 19:30 y a las 07:00: lo que se le dice al jefe de terreno y lo que recibe el
# capataz nunca se contradicen.
TIPOS_DECISION = ("no_viene", "juntar", "reasignar")
NOTA_JUNTAR = "Juntar tareas cortas: decisión del jefe de terreno"


def _clave_decision(cuadrilla_id, fecha):
    return f"decision_jt:{cuadrilla_id}:{fecha}"


def _leer_decision(con, cuadrilla_id, fecha):
    try:
        d = json.loads(ajuste(con, _clave_decision(cuadrilla_id, fecha)) or "null")
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("tipo") in TIPOS_DECISION else None


def decision_jt(con, capataz_id, fecha):
    """Lo que decidió el jefe de terreno ante la escalada para la cuadrilla de este capataz y ese día («que no venga»,
    «júntalas» o «reasígnala»). Lo guardan entrantes y las funciones aplicar_* en ajustes['decision_jt:{cuadrilla}:{fecha}']
    y lo leen el corte y el plan."""
    for (cu,) in con.execute("SELECT id FROM cuadrillas WHERE capataz_id=? ORDER BY id", (capataz_id,)).fetchall():
        d = _leer_decision(con, cu, fecha)
        if d:
            return {**d, "cuadrilla_id": cu}
    return None


def _jornadas(con, tarea_id):
    tabla = "tareas_reserva" if str(tarea_id).startswith("TR-") else "tareas"
    f = con.execute(f"SELECT x.cantidad, p.rendimiento_dia FROM {tabla} x JOIN partidas p ON p.id=x.partida_id WHERE x.id=?",
                    (tarea_id,)).fetchone()
    if not f and tabla == "tareas_reserva":          # una de la bolsa que ya entró al plan
        f = con.execute("SELECT x.cantidad, p.rendimiento_dia FROM tareas x JOIN partidas p ON p.id=x.partida_id "
                        "WHERE x.id=?", (tarea_id,)).fetchone()
    return min(1.0, f[0] / f[1]) if f and f[1] else 1.0


def _no_parte(con, t):
    """Una tarea que no parte ese día: bloqueada, o con una restricción abierta (en riesgo o escalada: si nadie la
    resuelve, el corte de las 19:30 la bloquea). Lo liberado por una respuesta, un dato o una orden sí parte."""
    if t["estado"] == "bloqueada":
        return True
    return bool(con.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')",
                            (t["id"],)).fetchone())


def carga_que_parte(con, cuadrilla_id, fecha, excluir=()):
    """Jornadas que la cuadrilla hace ese día con lo que SÍ parte (sin las tareas bloqueadas ni las que tienen una
    restricción abierta) y sin `excluir`. Una tarea de varios días llena la jornada. {jornadas, tareas: [{id, jornadas}]}"""
    total, tareas = 0.0, []
    for t in con.execute("""SELECT t.*, p.rendimiento_dia FROM tareas t JOIN partidas p ON p.id=t.partida_id
                             WHERE t.cuadrilla_id=? AND t.fecha_inicio<=? AND COALESCE(t.fecha_fin, t.fecha_inicio)>=?
                               AND t.estado NOT IN ('cumplida','desviada') ORDER BY t.id""",
                         (cuadrilla_id, fecha, fecha)).fetchall():
        if t["id"] in excluir or _no_parte(con, t):
            continue
        j = (1.0 if (t["fecha_fin"] or t["fecha_inicio"]) > t["fecha_inicio"]
             else min(1.0, t["cantidad"] / t["rendimiento_dia"]) if t["rendimiento_dia"] else 1.0)
        total += j
        tareas.append({"id": t["id"], "jornadas": round(j, 2)})
    return {"jornadas": round(min(total, 1.0), 2), "tareas": tareas}


def _aplicadas(con, cuadrilla_id, fecha):
    """Lo que una decisión «júntalas» ya dejó en el plan: {tarea: cambio}, más la tarea que reemplaza."""
    try:
        d = json.loads(ajuste(con, f"juntar_aplicadas:{cuadrilla_id}:{fecha}") or "null")
    except ValueError:
        d = None
    return d if isinstance(d, dict) else {"tareas": {}, "original": None}


def juntar_en_jornada(con, cuadrilla_id, fecha, tareas):
    """«júntalas»: entra solo lo que cabe en 1 jornada, en el orden dado, contando lo que la cuadrilla ya tiene ese día y
    SÍ parte (R7: sin la tarea bloqueada o en riesgo que motivó la escalada). Devuelve (entran, no_caben, jornadas que
    ya tiene). Da lo mismo a las 19:00, a las 19:30 y a las 07:00, y no cambia al aplicar la decisión."""
    tareas = list(dict.fromkeys(tareas or []))
    excluir = set(tareas) | set(_aplicadas(con, cuadrilla_id, fecha)["tareas"])
    ya = carga_que_parte(con, cuadrilla_id, fecha, excluir)["jornadas"]
    libre, entran, fuera = 1.0 - ya, [], []
    for tid in tareas:
        j = _jornadas(con, tid)
        if j <= libre + 1e-6:
            entran.append(tid)
            libre -= j
        else:
            fuera.append(tid)
    return entran, fuera, round(ya, 2)


def _desc(con, tarea_id, con_id=True):
    """«el tabique del dormitorio 402 (T-032)»; con_id=False sin el código (en la escalada no se nombran códigos que
    no son opciones: entrantes toma de ese párrafo los códigos de lo que se puede juntar)."""
    if str(tarea_id).startswith("TR-") and not con.execute("SELECT 1 FROM tareas WHERE id=?", (tarea_id,)).fetchone():
        d = avisos.reserva_descripcion(con, tarea_id)
    else:
        d = avisos.descripcion(con, tarea_id)
    if con_id and f"({tarea_id})" not in d:
        d = f"{d} ({tarea_id})"
    elif not con_id:
        d = d.replace(f" ({tarea_id})", "")
    return d


def _descs(con, ids, con_id=True):
    return textos.unir([_desc(con, x, con_id) for x in ids])


def _no_cabe(con, ids):
    """«el tabique del estar 402 no cabe» / «el tabique del estar 402 y TR-09 no caben» (concordancia, R7 #1f)."""
    descs = [_desc(con, x) for x in ids]
    return f"{textos.unir(descs)} {_verbo(_n(descs), 'no cabe', 'no caben')}"


def _nombre_cuadrilla(con, cuadrilla_id):
    f = con.execute("SELECT nombre FROM cuadrillas WHERE id=?", (cuadrilla_id,)).fetchone()
    return f[0].lower() if f else cuadrilla_id


def _original_de(con, cuadrilla_id, fecha, excluir=()):
    """La tarea de ese día que no parte y que la decisión reemplaza (la de la escalada)."""
    for t in con.execute("""SELECT * FROM tareas WHERE cuadrilla_id=? AND fecha_inicio=? AND estado NOT IN
                             ('cumplida','desviada') ORDER BY id""", (cuadrilla_id, fecha)).fetchall():
        if t["id"] not in excluir and _no_parte(con, t):
            return t["id"]
    return None


def _texto_jt_juntar(con, cuadrilla_id, fecha, entran, fuera, ya):
    """Lo que se le dice al jefe de terreno después de «júntalas»: qué entra. Solo se pregunta «¿Qué priorizas?» si
    hay de verdad qué elegir (entran 2 o más y algo queda fuera); si cabe una sola, se le dice cuál (R7 #1)."""
    nombre, cuando = _nombre_cuadrilla(con, cuadrilla_id), textos.cuando(fecha, fecha_hoy(con))
    excluir = set(entran) | set(fuera) | set(_aplicadas(con, cuadrilla_id, fecha)["tareas"])
    parte = carga_que_parte(con, cuadrilla_id, fecha, excluir)["tareas"]
    base = (f"La cuadrilla de {nombre} ya tiene {textos.numero(ya)} jornada que parte {cuando} "
            f"({_descs(con, [x['id'] for x in parte], False)})"
            if parte and ya > 0 else f"La cuadrilla de {nombre} no tiene otra tarea que parta {cuando}")
    if not fuera:
        return avisos.de(f"Queda así: {cuando} la cuadrilla de {nombre} junta {_descs(con, entran)}. Cabe en la jornada.")
    if not entran:
        return avisos.de(f"{base}: de lo que pediste juntar no cabe ninguna en lo que le queda de jornada "
                         f"({_descs(con, fuera)}). Tú decides si la reasignas o si viene igual.")
    if len(entran) == 1:
        return avisos.de(f"{base}: de lo que pediste juntar entra solo {_descs(con, entran)}; {_no_cabe(con, fuera)} en la "
                         "jornada. Así queda para el capataz. Si prefieres otra, dime cuál.")
    return avisos.de(f"{base}: entran {_descs(con, entran)}; {_no_cabe(con, fuera)} en la jornada. ¿Qué priorizas? Si no "
                     f"me dices otra cosa, queda {_descs(con, entran)}.")


def texto_juntar_para_jt(con, cuadrilla_id, fecha, tareas):
    """Lo que se le dice al jefe de terreno si lo que mandó juntar no cabe entero en 1 jornada (None si cabe). Sin
    efectos: para aplicar la decisión está `aplicar_juntar`."""
    entran, fuera, ya = juntar_en_jornada(con, cuadrilla_id, fecha, tareas)
    if not fuera:
        return None
    return _texto_jt_juntar(con, cuadrilla_id, fecha, entran, fuera, ya)


def _texto_capataz_juntar(con, cuadrilla_id, fecha, entran, fuera, original, pregunta):
    cuando = textos.cuando(fecha, fecha_hoy(con))
    if not entran:
        return avisos.de(f"Lo que el jefe de terreno decidió juntar no cabe en la jornada de {cuando}: tu cuadrilla hace "
                         "lo que parte.")
    en_lugar = f", en lugar de {avisos.descripcion(con, original)}" if original else ""
    if pregunta:
        return avisos.de(f"El jefe de terreno decidió juntar tareas cortas {cuando}{en_lugar}. Por ahora entran "
                         f"{_descs(con, entran, False)}; le pregunté si prefiere otras y te confirmo.")
    return avisos.de(f"El jefe de terreno decidió que {cuando} tu cuadrilla junta {_descs(con, entran, False)}{en_lugar}. "
                     "Si algo lo impide, avísame.")


def _frase_decision(con, dec, fecha, momento):
    """La frase para el capataz con la decisión del jefe de terreno (sin «lo ve el jefe de terreno»: ya decidió)."""
    dia = "Hoy" if momento == "plan" else "Mañana"
    if dec["tipo"] == "no_viene":
        return f"{dia} {textos.nombre_dia(fecha)} tu cuadrilla no viene (decisión del jefe de terreno)."
    if dec["tipo"] == "reasignar":
        return _frase_reasignar(con, dec, fecha)
    entran, _, _ = juntar_en_jornada(con, dec["cuadrilla_id"], fecha, dec.get("tareas") or [])
    if not entran:
        return "Lo que el jefe de terreno decidió juntar no cabe en la jornada: tu cuadrilla hace lo que parte."
    original = _aplicadas(con, dec["cuadrilla_id"], fecha).get("original") or _original_de(
        con, dec["cuadrilla_id"], fecha, entran)
    en_lugar = f"en lugar de {avisos.descripcion(con, original)}, " if original else ""
    return avisos.de(f"Por decisión del jefe de terreno, {en_lugar}tu cuadrilla junta {_descs(con, entran, False)}.")


def _frase_reasignar(con, dec, fecha):
    parte = carga_que_parte(con, dec["cuadrilla_id"], fecha)["tareas"]
    resto = " el resto de la jornada" if parte else ""
    if dec.get("apoyo"):
        return (f"Por decisión del jefe de terreno, tu cuadrilla apoya a la cuadrilla de "
                f"{_nombre_cuadrilla(con, dec['apoyo'])}{resto}.")
    if dec.get("viene_igual"):
        return ("Por decisión del jefe de terreno, tu cuadrilla viene igual" +
                (": hace lo que parte." if parte else "; él te dice qué hace."))
    return f"Por decisión del jefe de terreno, tu cuadrilla viene y él la reasigna{resto}: te dice dónde."


def _texto_jt_reasignar(con, dec, fecha):
    nombre, cuando = _nombre_cuadrilla(con, dec["cuadrilla_id"]), textos.cuando(fecha, fecha_hoy(con))
    if dec.get("apoyo"):
        return (f"Anotado como decisión tuya: {cuando} la cuadrilla de {nombre} apoya a la cuadrilla de "
                f"{_nombre_cuadrilla(con, dec['apoyo'])}.")
    if dec.get("viene_igual"):
        return f"Anotado como decisión tuya: {cuando} la cuadrilla de {nombre} viene igual y hace lo que parte."
    return f"Anotado como decisión tuya: {cuando} la cuadrilla de {nombre} viene y tú la reasignas."


# ---------------------------------------------------------------- aplicar la decisión (para CONVERSACION; no notifican)
def _guardar_decision(con, cuadrilla_id, fecha, cambios_):
    try:
        previa = json.loads(ajuste(con, _clave_decision(cuadrilla_id, fecha)) or "{}") or {}
    except ValueError:
        previa = {}
    cap = con.execute("SELECT capataz_id FROM cuadrillas WHERE id=?", (cuadrilla_id,)).fetchone()
    d = {**previa, **cambios_, "cuadrilla": cuadrilla_id, "fecha": fecha, "capataz": cap[0] if cap else None,
         "hora": ahora(con)[11:16]}
    if not d.get("persona"):
        d["persona"] = _jefe_terreno(con)
    guardar_ajuste(con, _clave_decision(cuadrilla_id, fecha), json.dumps(d, ensure_ascii=False))
    return {**d, "cuadrilla_id": cuadrilla_id}


def _jefe_terreno(con):
    f = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno' ORDER BY id").fetchone()
    return f[0] if f else None


def _proponer_junta(con, cambios, tid, original, fecha, persona):
    """El cambio al programa de una tarea que entra por «júntalas»: se adelanta (del plan) o entra desde la bolsa."""
    motivo = (f"Juntar tareas cortas: el jefe de terreno decidió que {_desc(con, tid)} ({tid}) entre el "
              f"{textos.nombre_dia(fecha)} {int(fecha[8:10])}"
              + (f" en lugar de {avisos.descripcion(con, original)} ({original}), que no puede partir." if original else "."))
    plan = con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tid,)).fetchone()
    if plan:
        if plan[0] == fecha:
            return None                       # ya es de ese día: no hay nada que mover
        return cambios.proponer(con, tid, "fecha_inicio", fecha, motivo, "reserva", persona, plan[0], original, fecha,
                                "jefe_terreno")
    en_programa = cambios._comienzo_programa(con, tid) if hasattr(cambios, "_comienzo_programa") else None
    anterior = (f"{en_programa} (bolsa de reservas; fecha del programa)" if en_programa else "sin fecha (bolsa de reservas)")
    return cambios.proponer(con, tid, "alta", fecha, motivo, "reserva", persona, anterior, original, fecha, "jefe_terreno")


def sincronizar_juntar(con, cuadrilla_id, fecha):
    """Deja el plan igual a la decisión vigente: con «júntalas», lo que entra queda como reserva aceptada por el jefe de
    terreno; con otra decisión (o con otra prioridad), lo que se había juntado vuelve a su fecha o a la bolsa
    (cambios._retirar_aceptada, ESPEC §23.5). Idempotente. Devuelve la lista que quedó en el plan."""
    cambios = _cambios()
    if not cambios:
        return []
    dec = _leer_decision(con, cuadrilla_id, fecha)
    hechas = _aplicadas(con, cuadrilla_id, fecha)
    persona = (dec or {}).get("persona") or _jefe_terreno(con)
    quiero = juntar_en_jornada(con, cuadrilla_id, fecha, dec.get("tareas") or [])[0] if dec and dec["tipo"] == "juntar" else []
    actuales = dict(hechas.get("tareas") or {})
    if not quiero and not actuales:
        return []
    original = hechas.get("original") or _original_de(con, cuadrilla_id, fecha, set(quiero) | set(actuales))
    reemplazo = ", ".join(quiero) or "ninguna"
    for tid, cid in list(actuales.items()):
        if tid in quiero:
            continue
        f = con.execute("SELECT * FROM cambios_programa WHERE id=?", (cid,)).fetchone() if cid else None
        if f and f["estado"] == "aceptado":
            cambios._retirar_aceptada(con, f, persona, reemplazo)
        actuales.pop(tid)
    for tid in quiero:
        if tid in actuales:
            continue
        cid = _proponer_junta(con, cambios, tid, original, fecha, persona)
        if cid:
            try:
                cambios.aceptar(con, cid, persona, NOTA_JUNTAR)
            except PermissionError:          # §23.4: solo el jefe de terreno decide; lo de otro no se aplica
                con.execute("DELETE FROM cambios_programa WHERE id=? AND estado='propuesto'", (cid,))
                continue
        actuales[tid] = cid
    if original:
        previas = set((hechas.get("tareas") or {}).keys())
        fila = con.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id=?", (original,)).fetchone()
        if quiero:
            if not fila or fila["reserva_id"] in previas or fila["estado"] != "aceptada":
                pendiente = cambios._pendiente_de(con, original) if hasattr(cambios, "_pendiente_de") else None
                if pendiente:
                    try:
                        cambios.rechazar(con, pendiente, persona, NOTA_JUNTAR)
                    except (PermissionError, ValueError):
                        pass
                if fila and fila["reserva_id"] != quiero[0]:
                    con.execute("DELETE FROM propuestas_reserva WHERE tarea_id=?", (original,))
                cambios._sincronizar_propuesta(con, original, quiero[0], "aceptada", persona)
        elif fila and fila["reserva_id"] in previas:
            con.execute("DELETE FROM propuestas_reserva WHERE tarea_id=?", (original,))
    guardar_ajuste(con, f"juntar_aplicadas:{cuadrilla_id}:{fecha}",
                   json.dumps({"tareas": actuales, "original": original}))
    return quiero


def _resultado_juntar(con, dec, fecha):
    cu = dec["cuadrilla_id"]
    entran, fuera, ya = juntar_en_jornada(con, cu, fecha, dec.get("tareas") or [])
    pregunta = len(entran) >= 2 and bool(fuera)
    original = _aplicadas(con, cu, fecha).get("original") or _original_de(con, cu, fecha, set(entran) | set(fuera))
    return {"tipo": "juntar", "entran": entran, "fuera": fuera, "ya": ya, "pregunta": pregunta,
            "texto_jt": _texto_jt_juntar(con, cu, fecha, entran, fuera, ya),
            "texto_capataz": _texto_capataz_juntar(con, cu, fecha, entran, fuera, original, pregunta),
            "cambios": [c for c in _aplicadas(con, cu, fecha)["tareas"].values() if c]}


def aplicar_juntar(con, cuadrilla_id, fecha, tareas, persona_id=None):
    """«júntalas» (CONVERSACION la llama; no notifica). Guarda la decisión, deja en el plan lo que entra y devuelve
    {tipo, entran, fuera, ya, pregunta, texto_jt, texto_capataz, cambios}."""
    dec = _guardar_decision(con, cuadrilla_id, fecha, {"tipo": "juntar", "tareas": list(dict.fromkeys(tareas or [])),
                                                       **({"persona": persona_id} if persona_id else {})})
    sincronizar_juntar(con, cuadrilla_id, fecha)
    return _resultado_juntar(con, dec, fecha)


def aplicar_prioridad(con, cuadrilla_id, fecha, tareas, persona_id=None):
    """Respuesta a «¿Qué priorizas?» (no notifica). `tareas` en el orden que las nombró; detrás van las demás de la
    decisión y entra lo que cabe. Devuelve lo mismo que aplicar_juntar."""
    previa = _leer_decision(con, cuadrilla_id, fecha) or {}
    resto = [x for x in (previa.get("tareas") or []) if x not in (tareas or [])] if previa.get("tipo") == "juntar" else []
    orden = list(dict.fromkeys(list(tareas or []) + resto))
    dec = _guardar_decision(con, cuadrilla_id, fecha, {"tipo": "juntar", "tareas": orden, "prioridad": True,
                                                       **({"persona": persona_id} if persona_id else {})})
    sincronizar_juntar(con, cuadrilla_id, fecha)
    salida = _resultado_juntar(con, dec, fecha)
    elegidas = [x for x in (tareas or []) if x in salida["entran"]]
    nombre, cuando = _nombre_cuadrilla(con, cuadrilla_id), textos.cuando(fecha, fecha_hoy(con))
    if salida["entran"]:
        no_entran = [x for x in (tareas or []) if x not in salida["entran"]]
        salida["texto_jt"] = avisos.de(
            f"Queda así: {cuando} la cuadrilla de {nombre} junta {_descs(con, salida['entran'])}"
            + (f"; {_no_cabe(con, no_entran)} en la jornada" if no_entran else "") + ".")
        salida["texto_capataz"] = _texto_capataz_juntar(con, cuadrilla_id, fecha, salida["entran"], [], None, False)
    salida["pregunta"] = False
    salida["elegidas"] = elegidas
    return salida


def aplicar_reasignar(con, cuadrilla_id, fecha, persona_id=None, apoyo=None, viene_igual=False):
    """«reasígnala», «que apoyen a cielos» (apoyo=CUA-CIE) o «que vengan igual» (viene_igual=True). No notifica. Si antes
    se había juntado algo, vuelve a su fecha. Devuelve {tipo, apoyo, viene_igual, entran, fuera, pregunta, texto_jt,
    texto_capataz, cambios}."""
    dec = _guardar_decision(con, cuadrilla_id, fecha, {"tipo": "reasignar", "apoyo": apoyo, "viene_igual": bool(viene_igual),
                                                       "tareas": [], **({"persona": persona_id} if persona_id else {})})
    sincronizar_juntar(con, cuadrilla_id, fecha)
    cuando = textos.cuando(fecha, fecha_hoy(con))
    capataz = _frase_reasignar(con, dec, fecha)
    capataz = capataz.replace("Por decisión del jefe de terreno, tu cuadrilla",
                              f"El jefe de terreno decidió que {cuando} tu cuadrilla", 1)
    return {"tipo": "reasignar", "apoyo": apoyo, "viene_igual": bool(viene_igual), "entran": [], "fuera": [], "ya": None,
            "pregunta": False, "texto_jt": _texto_jt_reasignar(con, dec, fecha), "texto_capataz": capataz, "cambios": []}


def oferta_juntar(con, tarea_id, texto):
    """19:00 (§21.5, R7 jefe_terreno #1 y en_vivo #3): «si las juntas» (o «si la usas igual») se ofrece solo si cabe al
    menos una en lo que le queda de jornada a la cuadrilla, y se dice cuánto le queda. Si no cabe ninguna, la opción
    sale del texto."""
    if "si las juntas" not in (texto or "") and "si la usas igual" not in (texto or ""):
        return texto
    t = con.execute("SELECT cuadrilla_id, fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    ids = list(dict.fromkeys(re.findall(r"\b(TR-\d+|T-\d+)\b", texto)))
    if not t or not ids:
        return texto
    carga = carga_que_parte(con, t["cuadrilla_id"], t["fecha_inicio"], set(ids) | {tarea_id})
    libre = round(1.0 - carga["jornadas"], 2)
    cabe = any(_jornadas(con, x) <= libre + 1e-6 for x in ids)
    if not cabe:
        texto = re.sub(r"Tú decides si (las juntas|la usas igual), si ", "Tú decides si ", texto)
        texto = re.sub(r"Tú decides si (las juntas|la usas igual) o si ", "Tú decides si ", texto)
        return texto.replace("Tú decides si", f"No cabe{'n' if len(ids) > 1 else ''} en lo que le queda de jornada "
                                               f"({textos.numero(max(libre, 0))} jornada). Tú decides si", 1)
    if carga["tareas"] and carga["jornadas"] > 0:
        texto = texto.replace("Tú decides si", f"Con lo que ya parte ({_descs(con, [x['id'] for x in carga['tareas']], False)}) "
                                               f"le queda {textos.numero(libre)} jornada libre. Tú decides si", 1)
    return texto


def _reserva_de(con, tarea_id):
    f = con.execute("SELECT * FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone()
    return dict(f) if f else None


def _describir_reserva(con, reserva_id):
    try:
        from . import reserva
        return reserva.describir(con, reserva_id)
    except Exception:
        return avisos.reserva_descripcion(con, reserva_id)


def _por_que_reserva(con, tarea_id, reserva_id=None, excluir=None):
    """La razón en una línea que da el embudo de la reserva («Te propongo X porque …»), solo si habla de esa reserva."""
    try:
        from . import reserva
        e = reserva.embudo(con, tarea_id, excluir=excluir) if excluir else reserva.embudo(con, tarea_id)
        if reserva_id and e.get("propuesta_id") != reserva_id:
            return ""
        return (e.get("explicacion") or "").strip()
    except Exception:
        return ""


def _propuesta_texto(con, tarea_id, reserva_id, excluir=None):
    """«para el cielo del baño 302 te propongo … porque …» (sin repetir la reserva dos veces)."""
    por_que = _por_que_reserva(con, tarea_id, reserva_id, excluir)
    if por_que.lower().startswith("te propongo"):
        return por_que[0].lower() + por_que[1:].rstrip(".")
    base = f"te propongo {_describir_reserva(con, reserva_id)}"
    return base + (f". {por_que.rstrip('.')}" if por_que else "")


HORAS_JORNADA = 8


def duracion_obra(jornadas):
    """La duración como se dice en obra, sin decimales de jornada (R8c): «un par de horas», «casi media jornada»."""
    j = max(jornadas or 0, 0)
    h = j * HORAS_JORNADA
    if h < 1.25:
        return "una hora"
    if h < 2.5:
        return "un par de horas"
    if h < 3.5:
        return "unas tres horas"
    if j < 0.49:
        return "casi media jornada"
    if j < 0.6:
        return "media jornada"
    if j < 0.9:
        return "casi una jornada"
    return "una jornada"


def _trabajo_corto(con, x):
    """«el tabique del dormitorio 402 (unas tres horas)»: el lugar y la duración, sin código."""
    desc = _para_capataz(x.get("descripcion") or "") or _desc(con, x["id"], False)
    return f"{desc} ({duracion_obra(x.get('jornadas'))})"


def frase_capataz_sin_reserva(con, e):
    """La frase para el capataz cuando no hay reserva (ESPEC §15.6), en lenguaje de obra (R8c, pedido del coordinador
    17:58): nombra los lugares, dice la duración con palabras y no lleva códigos ni jornadas con decimales. Las cifras
    exactas («T-032 de 0,35 jornada») quedan para el jefe de terreno (`reserva.texto_sin_reserva_jt`) y la vista.

    «tengo 2 trabajos cortos que pueden partir si hace falta: el tabique del dormitorio 402 (unas tres horas) y el
    tabique del estar 402 (casi media jornada). Ninguno llega a media jornada: si conviene juntarlos lo decide el jefe de
    terreno» (sin mayúscula inicial ni punto final: quien la usa la pone en su frase)."""
    chicas = e.get("solo_tamano") or []
    if len(chicas) == 1:
        return (f"tengo 1 trabajo corto que puede partir si hace falta: {_trabajo_corto(con, chicas[0])}, pero no llega a "
                "media jornada; si conviene usarlo lo decide el jefe de terreno")
    if chicas:
        return (f"tengo {len(chicas)} trabajos cortos que pueden partir si hace falta: "
                f"{textos.unir([_trabajo_corto(con, x) for x in chicas])}. Ninguno llega a media jornada: si conviene "
                "juntarlos lo decide el jefe de terreno")
    if not e.get("candidatas"):
        return "no tengo otro trabajo que tu cuadrilla pueda adelantar: lo ve el jefe de terreno"
    return "los trabajos que tu cuadrilla podría adelantar tampoco están listos: lo ve el jefe de terreno"


def _frase_sin_reserva(con, tarea_id):
    """La frase para el capataz cuando no hay reserva (§15.6), en su idioma (R8 y R8c): ver `frase_capataz_sin_reserva`."""
    try:
        from . import reserva
        e = reserva.embudo(con, tarea_id)
    except Exception:
        return "no tengo otro trabajo listo para tu cuadrilla: lo ve el jefe de terreno"
    return frase_capataz_sin_reserva(con, e)


_CODIGO = re.compile(r"\s*\((?:T|TR)-\d+\)")


def _para_capataz(texto):
    """Lo que se le escribe a un capataz nombra la tarea por su recinto, sin el código T-/TR- (R8, pedido del
    coordinador 17:09): «el cielo del pasillo del piso 4», no «el cielo del pasillo del piso 4 (TR-05)»."""
    return _CODIGO.sub("", texto or "")


def _espera_al_jt(con, tareas, dec):
    """¿Hay una tarea bloqueada sin reserva cuya salida decide el jefe de terreno (juntar o reasignar) y él todavía no
    decidió?"""
    if dec:
        return False
    for t in tareas:
        if t["estado"] == "bloqueada":
            res = _reserva_de(con, t["id"])
            if not res or res["estado"] == "rechazada":
                return True
    return False


def _verbo(n, singular, plural):
    return singular if n == 1 else plural


def _juntar(partes):
    """«Mañana miércoles:» + la primera frase en minúscula + el resto tal cual."""
    if len(partes) > 1 and partes[0].endswith(":"):
        primera = partes[1]
        partes = [partes[0], primera[0].lower() + primera[1:]] + partes[2:]
    return " ".join(partes)


def _reservas_aceptadas(con):
    return {r[0] for r in con.execute("SELECT reserva_id FROM propuestas_reserva WHERE estado='aceptada'")}


def _reservas_movidas(con, capataz_id, fecha, nombradas, reservas_ya=()):
    """Reservas aceptadas para `fecha` de esta cuadrilla cuya tarea original ya no está ese día (el jefe de terreno la
    reprogramó): igual se nombran en el plan, con adónde pasó la original."""
    try:
        filas = con.execute("""SELECT cp.tarea_id AS reserva, cp.tarea_reemplazada AS original FROM cambios_programa cp
                                WHERE cp.origen='reserva' AND cp.estado='aceptado' AND cp.valor_nuevo=?""",
                            (fecha,)).fetchall()
    except Exception:
        return []
    salida, vistas = [], set(reservas_ya)
    for f in filas:
        # una reserva se nombra una sola vez: si ya va en «En lugar de … va tu reserva aceptada», o si quedó aceptada
        # en dos cambios (la original y su reprogramación), no se repite la línea (MOTOR-B, residual de rondas.py:122)
        if f["original"] in nombradas or f["reserva"] in vistas:
            continue
        vistas.add(f["reserva"])
        cap = con.execute("""SELECT cu.capataz_id FROM cuadrillas cu WHERE cu.id IN (
                               SELECT cuadrilla_id FROM tareas_reserva WHERE id=? UNION SELECT cuadrilla_id FROM tareas WHERE id=?)""",
                          (f["reserva"], f["reserva"])).fetchone()
        if not cap or cap[0] != capataz_id:
            continue
        orig = con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (f["original"],)).fetchone()
        donde = (f"; {avisos.descripcion(con, f['original'])} pasó al {textos.nombre_dia(orig[0])} "
                 f"{int(orig[0][8:10])}" if orig and orig[0] != fecha else "")
        salida.append(f"Va tu reserva aceptada: {_describir_reserva(con, f['reserva'])}{donde}.")
    return salida


def algo_parte(con, tareas, fecha=None, capataz_id=None):
    """¿Parte algo de esta cuadrilla ese día? (una tarea liberada, una reserva aceptada o una por decidir)."""
    aceptadas_ids = _reservas_aceptadas(con)
    for t in tareas:
        if t["estado"] in ("liberada", "en_ejecucion") or t["id"] in aceptadas_ids:
            return True
        res = _reserva_de(con, t["id"])
        if t["estado"] == "bloqueada" and res and res["estado"] in ("aceptada", "propuesta"):
            return True
    return bool(fecha and capataz_id and _reservas_movidas(con, capataz_id, fecha, {t["id"] for t in tareas}))


def _n(descs):
    """Cuántas, para el verbo: una sola tarea en plural («las puertas del baño 201») también pide «parten»."""
    return 2 if len(descs) == 1 and avisos.es_plural(descs[0]) else len(descs)


def _sincronizar_decisiones(con, fecha):
    """Antes del corte y del plan: lo que el jefe de terreno decidió juntar para ese día queda en el plan (si
    CONVERSACION no llamó a aplicar_juntar, se aplica aquí desde el ajuste). Nunca rompe la ronda."""
    for (clave,) in con.execute("SELECT clave FROM ajustes WHERE clave LIKE ?", (f"decision_jt:%:{fecha}",)).fetchall():
        cu = clave.split(":")[1]
        try:
            con.execute("SAVEPOINT decision_jt")
            sincronizar_juntar(con, cu, fecha)
            con.execute("RELEASE SAVEPOINT decision_jt")
        except Exception:
            con.execute("ROLLBACK TO SAVEPOINT decision_jt")
            con.execute("RELEASE SAVEPOINT decision_jt")


def _linea_decision_jt(con, dec, fecha):
    """«; decidiste juntar: entra el tabique del dormitorio 402 (T-032)» para el corte del jefe de terreno."""
    if dec["tipo"] == "no_viene":
        return "; decidiste que no venga"
    if dec["tipo"] == "reasignar":
        if dec.get("apoyo"):
            return f"; decidiste que apoye a la cuadrilla de {_nombre_cuadrilla(con, dec['apoyo'])}"
        return "; decidiste que venga igual" if dec.get("viene_igual") else "; decidiste reasignar la cuadrilla"
    entran = juntar_en_jornada(con, dec["cuadrilla_id"], fecha, dec.get("tareas") or [])[0]
    return (avisos.de(f"; decidiste juntar: {_verbo(len(entran), 'entra', 'entran')} {_descs(con, entran)}") if entran
            else "; decidiste juntar, pero no cabe ninguna en la jornada")


def _frases_del_dia(con, tareas, encabezado, momento, fecha=None, capataz_id=None, dec=None):
    """Qué parte, qué no (agrupado por motivo), qué reserva va en su lugar y qué queda en riesgo o por confirmar.
    Con una decisión del jefe de terreno (dec), lo que él decidió no se repite como reserva ni como «lo ve el jefe de
    terreno»: va en la frase de la decisión (R7 jefe_terreno #1d). Devuelve (frases, decisiones pendientes)."""
    aceptadas_ids = _reservas_aceptadas(con)
    juntadas = (set(_aplicadas(con, dec["cuadrilla_id"], fecha)["tareas"]) |
                set(juntar_en_jornada(con, dec["cuadrilla_id"], fecha, dec.get("tareas") or [])[0])
                if dec and dec["tipo"] == "juntar" and fecha else set())
    parte, riesgo, confirmar = [], [], []
    por_motivo, aceptadas, decisiones, sin_reserva = {}, [], [], []
    for t in tareas:
        if t["id"] in aceptadas_ids or t["id"] in juntadas:
            continue                                     # se nombra como reemplazo de la tarea que no parte
        desc = avisos.descripcion(con, t["id"])
        if t["estado"] in ("liberada", "en_ejecucion"):
            parte.append(desc)
        elif t["estado"] == "bloqueada":
            por_motivo.setdefault(_motivo_tarea(con, t["id"]), []).append(desc)
            res = _reserva_de(con, t["id"])
            if res and res["estado"] == "aceptada":
                if res["reserva_id"] not in juntadas:
                    aceptadas.append((desc, res))
            elif res and res["estado"] != "rechazada":
                decisiones.append((t, res))
            elif not dec:                                # con la decisión tomada, ya no «lo ve el jefe de terreno»
                sin_reserva.append((desc, t["id"]))
        elif t["estado"] == "en_riesgo":
            riesgo.append(f"{desc} ({_motivo_tarea(con, t['id'])})")
        else:
            confirmar.append(desc)
    frases = [encabezado]
    if parte:
        frases.append(_verbo(_n(parte), "Parte ", "Parten ") + textos.unir(parte) + ".")
    bloques = [f"{_verbo(_n(d), 'no parte', 'no parten')} {textos.unir(d)} ({m})" for m, d in por_motivo.items()]
    if bloques:
        frase = "; ".join(bloques)
        frases.append(frase[0].upper() + frase[1:] + ".")
    for desc, res in aceptadas:
        frases.append(avisos.de(f"En lugar de {desc} va tu reserva aceptada: {_describir_reserva(con, res['reserva_id'])}."))
    if fecha and capataz_id:
        frases += [avisos.de(x) for x in _reservas_movidas(con, capataz_id, fecha, {t["id"] for t in tareas},
                                                            {res["reserva_id"] for _, res in aceptadas})]
    if sin_reserva:
        # ESPEC §15.6: si hay tareas que pasan todo menos el tamaño, se dice exactamente eso
        por_frase = {}
        for desc, tid in sin_reserva:
            por_frase.setdefault(_frase_sin_reserva(con, tid), []).append(desc)
        todas = sum(len(d) for d in por_motivo.values()) == len(sin_reserva)
        for frase, descs in por_frase.items():
            if todas and len(por_frase) == 1:
                frases.append(frase[:1].upper() + frase[1:] + ".")
            else:
                frases.append(avisos.de(f"Para {textos.unir(descs)}, {frase}."))
    if riesgo:
        frases.append("En riesgo: " + "; ".join(riesgo) + (". Te confirmo a las 07:00." if momento == "corte" else
                                                            ". Espera mi aviso antes de partir con eso."))
    if confirmar:
        frases.append("Por confirmar: " + textos.unir(confirmar) + ". Cuéntame si quedó lista su tarea previa.")
    return frases, decisiones


# ---------------------------------------------------------------- 19:30 corte
def vencer_plazos(con):
    """19:30: lo que sigue sin solución y cuyo plazo venció deja de estar «en riesgo» y queda bloqueado."""
    from datetime import datetime
    from .estados import cambiar_estado
    from .motor import marcar_definitiva
    ahora_dt = datetime.strptime(ahora(con), "%Y-%m-%d %H:%M")
    vencidas = []
    for r in con.execute("""SELECT r.*, t.fecha_inicio, t.estado AS estado_tarea FROM restricciones r
                             JOIN tareas t ON t.id=r.tarea_id WHERE r.estado NOT IN ('liberada','vencida')""").fetchall():
        p = agenda.plazo(con, r, r["fecha_inicio"])
        if p is None or p > ahora_dt:
            continue
        marcar_definitiva(con, r["id"], "Venció el plazo sin solución")
        if r["estado_tarea"] not in ("bloqueada", "cumplida", "en_ejecucion", "desviada"):
            cambiar_estado(con, r["tarea_id"], "bloqueada", "Venció el plazo sin solución", "agente")
            vencidas.append(r["tarea_id"])
    return vencidas


def corte(con):
    """Cada capataz sabe si mañana parte y cuál es su reserva; al jefe de terreno le llega solo lo que sigue abierto."""
    vencer_plazos(con)
    hoy = fecha_hoy(con)
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    _sincronizar_decisiones(con, manana)          # lo que el jefe de terreno decidió juntar ya está en el plan
    escritos = []
    capataces = [r[0] for r in con.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id")]
    for cap in capataces:
        tareas = [t for t in _tareas_de(con, cap, manana) if t["fecha_inicio"] == manana]
        if not tareas:
            continue
        dec = decision_jt(con, cap, manana)
        if dec and dec["tipo"] == "no_viene":
            notificar(cap, _frase_decision(con, dec, manana, "corte") + " Si tienes dudas, háblalo con él.",
                      tarea_id=tareas[0]["id"], clave=f"corte:{hoy}:{cap}", con=con)
            escritos.append(cap)
            continue
        partes, decisiones = _frases_del_dia(con, tareas, f"Mañana {textos.nombre_dia(manana)}:", "corte", manana, cap,
                                             dec)
        if dec:                          # júntalas o reasígnala: lo decidió el jefe de terreno; no se ofrece otra reserva
            partes.append(_frase_decision(con, dec, manana, "corte"))
            decisiones = []
        botones, clave = None, f"corte:{hoy}:{cap}"
        decision = decisiones[0] if decisiones else None
        if decision:
            t, res = decision
            cambio = _proponer_cambio(con, t["id"], res["reserva_id"])
            partes.append(avisos.de(f"Para que la cuadrilla no pierda el día, en lugar de {avisos.descripcion(con, t['id'])} "
                                    f"{_propuesta_texto(con, t['id'], res['reserva_id'])}. Tú decides."))
            botones = BOTONES_RESERVA
            clave = f"decision_reserva:{t['id']}:{cambio or '-'}:{hoy}"
        # el corte es de reloj (agenda §4): no espera detrás de otra pregunta abierta, que a esta hora ya venció;
        # si esperara, saldría al día siguiente con botones viejos (VERIFICACION_R4, erp #7)
        notificar(cap, _para_capataz(_juntar(partes)), tarea_id=(decision[0]["id"] if decision else tareas[0]["id"]),
                  botones=botones, clave=clave, con=con, reloj=bool(botones))
        escritos.append(cap)
        for t, res in decisiones[1:]:            # una decisión por botón: las demás quedan en la cola de preguntas
            cambio = _proponer_cambio(con, t["id"], res["reserva_id"])
            notificar(cap, _para_capataz(avisos.de(f"Y en lugar de {avisos.descripcion(con, t['id'])}, "
                                                   f"{_propuesta_texto(con, t['id'], res['reserva_id'])}. Tú decides.")),
                      tarea_id=t["id"], botones=BOTONES_RESERVA, clave=f"decision_reserva:{t['id']}:{cambio or '-'}:{hoy}",
                      con=con)
    # §17.7: a la cuadrilla con menos de media jornada mañana se le ofrece trabajo de la bolsa (lo decide su capataz)
    cambios = _cambios()
    if cambios and hasattr(cambios, "proponer_bolsa_sin_carga"):
        try:
            con.execute("SAVEPOINT bolsa")
            cambios.proponer_bolsa_sin_carga(con, manana)
            con.execute("RELEASE SAVEPOINT bolsa")
        except Exception:
            con.execute("ROLLBACK TO SAVEPOINT bolsa")
            con.execute("RELEASE SAVEPOINT bolsa")
    # jefe de terreno: lo que sigue abierto
    jt = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
    abiertas = [dict(t) for t in con.execute(
        "SELECT * FROM tareas WHERE fecha_inicio=? AND estado IN ('bloqueada','en_riesgo','verificando') ORDER BY id",
        (manana,))]
    if abiertas:
        lineas = []
        for t in abiertas:
            res = _reserva_de(con, t["id"])
            desc_t = avisos.descripcion(con, t["id"])
            estado = {"bloqueada": avisos.segun(desc_t, "no parte", "no parten"), "en_riesgo": "en riesgo",
                      "verificando": "por confirmar"}[t["estado"]]
            reserva_txt = ""
            if t["estado"] == "bloqueada":
                reserva_txt = (f"; reserva {res['reserva_id']} {'aceptada' if res['estado'] == 'aceptada' else 'propuesta'}"
                               if res and res["estado"] != "rechazada" else "; sin reserva")
            cu = con.execute("SELECT capataz_id FROM cuadrillas WHERE id=?", (t["cuadrilla_id"],)).fetchone()
            dec = decision_jt(con, cu[0], manana) if cu else None
            if dec:
                reserva_txt = _linea_decision_jt(con, dec, manana)
            lineas.append(f"• {avisos.descripcion(con, t['id'])} ({t['id']}): {estado}, {_motivo_tarea(con, t['id'])}"
                          f"{reserva_txt}" if t["estado"] != "verificando" else
                          f"• {avisos.descripcion(con, t['id'])} ({t['id']}): por confirmar la tarea previa")
        notificar(jt, f"Corte de las {ahora(con)[11:16]}. Para mañana {textos.nombre_dia(manana)} sigue abierto:\n"
                      + "\n".join(lineas) + "\nLo demás parte. Vuelvo a revisar a las 07:00.",
                  clave=f"corte:{hoy}:{jt}", con=con)
        escritos.append(jt)
    bitacora.anotar(con, "corte", f"Corte: {len(abiertas)} tarea{'s' if len(abiertas) != 1 else ''} de mañana sigue"
                                  f"{'n' if len(abiertas) != 1 else ''} abierta{'s' if len(abiertas) != 1 else ''}",
                    f"Escribí a {textos.contar(len(escritos), 'persona', 'personas')}: cada capataz sabe si mañana parte.", personas=escritos)
    return escritos


def _proponer_cambio(con, tarea_id, reserva_id):
    """El cambio al programa que deja trazable la reserva (lo acepta el capataz con el botón)."""
    cambios = _cambios()
    if not cambios:
        return None
    vigente = con.execute("SELECT id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada=? AND tarea_id=? "
                          "AND estado='propuesto' ORDER BY id DESC LIMIT 1", (tarea_id, reserva_id)).fetchone()
    if vigente:
        return vigente[0]
    try:
        return cambios.proponer_reserva(con, tarea_id, reserva_id)
    except Exception:
        return None


# ---------------------------------------------------------------- respuestas a la reserva
def responder_reserva(con, persona_id, pregunta, texto=None, boton=None):
    partes = pregunta["clave"].split(":"); tarea_id, cambio_id = partes[1], partes[2]   # en_vivo R4 #1 (P0): 4 o más partes
    entrada = (boton or texto or "").strip()
    from voz.extraer import plano
    t = plano(entrada)
    acepta = t.startswith("acepto") or entrada.startswith("\U0001F44D") or re.fullmatch(r"(si|ya|ok|dale|acepto|vale|bueno|listo)[!. ]*.*", t) and "otra" not in t
    if acepta or "otra" in t:
        # erp R4 #3: si el jefe de terreno movió la tarea después de proponer la reserva, esa reserva ya no aplica.
        from . import cambios
        sin_efecto = cambios.reserva_sin_efecto(con, tarea_id)
        if sin_efecto:
            notificar(persona_id, sin_efecto, tarea_id=tarea_id, clave=f"reserva_sin_efecto:{tarea_id}:{ahora(con)}", con=con)
            return {"accion": "sin_efecto"}
    if acepta:
        return aceptar_reserva(con, tarea_id, persona_id, cambio_id=None if cambio_id == "-" else cambio_id)
    if "otra" in t:
        return ver_otra(con, tarea_id, persona_id, cambio_id=None if cambio_id == "-" else cambio_id)
    if "esperar" in t or re.match(r"^no\b", t):
        return rechazar_reserva(con, tarea_id, persona_id, cambio_id=None if cambio_id == "-" else cambio_id)
    notificar(persona_id, "¿Tomas la reserva? Toca «Acepto la reserva», «Ver otra» o «Prefiero esperar».",
              tarea_id=tarea_id, botones=BOTONES_RESERVA, clave=f"decision_reserva:{tarea_id}:{cambio_id}:{ahora(con)}",
              con=con)
    return {"accion": "repregunta"}


def _cambio_vigente(con, tarea_id):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='cambios_programa'").fetchone():
        return None
    f = con.execute("SELECT id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada=? AND estado='propuesto' "
                    "ORDER BY id DESC LIMIT 1", (tarea_id,)).fetchone()
    return f[0] if f else None


def puede_decidir(con, tarea_id, persona_id):
    """La reserva la decide el capataz de esa cuadrilla; el jefe de terreno puede cambiarla. El jefe de obra no
    (ESPEC §8, §15.1 y §20; erp R5 #3): recibe el texto de sin_permiso."""
    f = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                    (tarea_id,)).fetchone()
    rol = con.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
    return bool(f and rol and (f[0] == persona_id or rol[0] == "jefe_terreno"))


def _sin_permiso(con, tarea_id, persona_id):
    """No escribe nada en el plan ni en la bitácora: solo le explica a la persona quién decide."""
    cap = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                      (tarea_id,)).fetchone()
    quien = avisos.quien(con, cap[0]) if cap else "el capataz de esa cuadrilla"
    tiene_cuadrilla = con.execute("SELECT 1 FROM cuadrillas WHERE capataz_id=?", (persona_id,)).fetchone()
    texto = avisos.de(f"Esa reserva es para {avisos.descripcion(con, tarea_id)} ({tarea_id}) y la decide {quien} o el "
                      "jefe de terreno. No la anoté."
                      + (" Si tu cuadrilla necesita una reserva, pregúntame «¿qué hago mañana?»." if tiene_cuadrilla else ""))
    notificar(persona_id, texto, tarea_id=tarea_id, clave=f"sin_permiso:{tarea_id}:{ahora(con)}", con=con)
    return {"accion": "sin_permiso", "tarea": tarea_id, "mensaje": texto}


def aceptar_reserva(con, tarea_id, persona_id, reserva_id=None, cambio_id=None):
    """El capataz (o el jefe de terreno) acepta la reserva. Queda en el plan, en el Last Planner, en el paquete de
    cambios y en la bitácora."""
    from .estados import anotar_evento
    if not puede_decidir(con, tarea_id, persona_id):
        return _sin_permiso(con, tarea_id, persona_id)
    res = _reserva_de(con, tarea_id)
    if reserva_id and res and res["estado"] == "aceptada" and res["reserva_id"] != reserva_id:
        # §23.5: el jefe de terreno cambia una reserva ya aceptada. Lo hace cambios.cambiar_reserva (MOTOR-B): la
        # anterior queda sin efecto, una sola vigente y un solo aviso al capataz. Aquí solo va el acuse al JT.
        rol = con.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
        if not rol or rol[0] != "jefe_terreno":
            texto = (f"Para {avisos.descripcion(con, tarea_id)} ya está aceptada la reserva: "
                     f"{_describir_reserva(con, res['reserva_id'])}. Cambiarla por otra lo decide el jefe de "
                     "terreno; no cambié nada.")
            notificar(persona_id, texto, tarea_id=tarea_id, clave=f"reserva_ya:{tarea_id}:{ahora(con)}", con=con)
            return {"accion": "ya_aceptada", "tarea": tarea_id, "reserva": res["reserva_id"], "mensaje": texto}
        r = _cambios().cambiar_reserva(con, tarea_id, reserva_id, persona_id, avisar=True)
        if r.get("texto_jt"):
            notificar(persona_id, r["texto_jt"], tarea_id=tarea_id,
                      clave=f"reserva_cambiada_jt:{tarea_id}:{reserva_id}:{ahora(con)}", con=con, inmediato=True)
        return {**r, "tarea": tarea_id, "reserva": reserva_id}
    if reserva_id and (not res or res["reserva_id"] != reserva_id):
        _guardar_propuesta(con, tarea_id, reserva_id, res["reserva_id"] if res else None)
        res = _reserva_de(con, tarea_id)
        cambio_id = None
    if not res:
        raise ValueError(f"La tarea {tarea_id} no tiene una reserva propuesta.")
    if res["estado"] == "aceptada":          # ya estaba decidida: no se escribe de nuevo
        notificar(persona_id, f"Esa reserva ya estaba aceptada por {avisos.quien(con, res['decidida_por'])}: "
                              f"la cuadrilla hace {_describir_reserva(con, res['reserva_id'])}.",
                  tarea_id=tarea_id, clave=f"reserva_ya:{tarea_id}:{ahora(con)}", con=con)
        return {"accion": "ya_aceptada", "tarea": tarea_id, "reserva": res["reserva_id"]}
    cambios = _cambios()
    reflejado = ["plan de Cancha Lista", "bitácora"]
    cambio_id = cambio_id or _cambio_vigente(con, tarea_id) or _proponer_cambio(con, tarea_id, res["reserva_id"])
    evento_hecho = False
    if cambios and cambio_id:
        try:
            r = cambios.aceptar(con, cambio_id, persona_id)
            reflejado = r.get("reflejado_en", reflejado)
            evento_hecho = True                    # cambios.aceptar ya dejó el evento en la tarea
        except PermissionError:
            return _sin_permiso(con, tarea_id, persona_id)
        except Exception as exc:          # un cambio ya decidido no rompe la conversación
            reflejado.append(f"cambio no aplicado: {exc}")
    con.execute("UPDATE propuestas_reserva SET estado='aceptada', decidida_por=?, decidida=? WHERE tarea_id=?",
                (persona_id, ahora(con), tarea_id))
    if not evento_hecho:
        anotar_evento(con, tarea_id, "reserva", f"Reserva {res['reserva_id']} aceptada por "
                                                f"{avisos.etiqueta(con, persona_id).lower()}",
                      persona_id, {"reserva": res["reserva_id"], "cambio": cambio_id})
    desc = _describir_reserva(con, res["reserva_id"])
    fecha_t = (con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone() or [None])[0]
    hoy_ = fecha_hoy(con)
    es_hoy = fecha_t == hoy_ or (ahora(con)[11:16] < "12:00" and (fecha_t or hoy_) <= hoy_)
    # el día de la tarea, no siempre «mañana» (VERIFICACION_R4 en vivo M1: la reserva de T-030 es del jueves)
    cuando = "hoy" if es_hoy else textos.cuando(fecha_t, hoy_) if fecha_t else "mañana"
    cola = ("" if es_hoy else "; a las 07:00 te mando el plan del día"
            if fecha_t == agenda.dia_habil(hoy_, 1).strftime("%Y-%m-%d") else "")
    cap = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                      (tarea_id,)).fetchone()[0]
    if persona_id == cap:
        notificar(persona_id, _para_capataz(f"Listo: {cuando} la cuadrilla hace {desc}. Queda en el plan y en el registro "
                                            f"de la semana{cola}."),
                  tarea_id=tarea_id, clave=f"reserva_aceptada:{tarea_id}:{res['reserva_id']}", con=con)
    else:          # decidió el jefe de terreno (desde el teléfono o la vista): el capataz siempre se entera
        notificar(cap, _para_capataz(f"{avisos.Quien(con, persona_id)} aceptó la reserva para "
                                     f"{avisos.descripcion(con, tarea_id)}: {cuando} la cuadrilla hace {desc}{cola}."),
                  tarea_id=tarea_id, clave=f"reserva_aceptada:{tarea_id}:{res['reserva_id']}", con=con)
        notificar(persona_id, f"Listo: anotado y avisado {avisos.quien(con, cap, 'a')}. {cuando.capitalize()} la cuadrilla hace "
                              f"{desc}.", tarea_id=tarea_id, clave=f"reserva_aceptada_ok:{tarea_id}:{res['reserva_id']}", con=con)
    jt = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
    if persona_id != jt:
        notificar(jt, f"{avisos.Quien(con, persona_id)} aceptó la reserva para {avisos.descripcion(con, tarea_id)} ({tarea_id}): "
                      f"la cuadrilla hace {desc}. Si prefieres otra, escríbeme «cambia la reserva de "
                      f"{avisos.descripcion(con, tarea_id)}».",          # R9 (erp_msproject #1): funciona por WhatsApp
                  tarea_id=tarea_id, clave=f"reserva_aceptada_jt:{tarea_id}:{res['reserva_id']}", con=con)
    bitacora.anotar(con, "reserva", f"Reserva aceptada: {res['reserva_id']} cubre {tarea_id}",
                    f"Decidió {avisos.etiqueta(con, persona_id).lower()}. Se refleja en: {', '.join(reflejado)}.",
                    "La reserva la propone el agente y la decide el capataz con un botón.", [persona_id, jt])
    return {"accion": "reserva_aceptada", "tarea": tarea_id, "reserva": res["reserva_id"], "cambio": cambio_id,
            "reflejado_en": reflejado}


def _guardar_propuesta(con, tarea_id, reserva_id, segunda=None):
    """Deja `reserva_id` como la propuesta de `tarea_id`. Una reserva cubre una sola tarea a la vez."""
    otra = con.execute("SELECT tarea_id FROM propuestas_reserva WHERE reserva_id=? AND tarea_id!=? "
                       "AND estado IN ('propuesta','aceptada')", (reserva_id, tarea_id)).fetchone()
    if otra:
        raise ValueError(f"La reserva {reserva_id} ya está propuesta para {otra[0]}.")
    con.execute("DELETE FROM propuestas_reserva WHERE tarea_id=? OR reserva_id=?", (tarea_id, reserva_id))
    con.execute("INSERT INTO propuestas_reserva(tarea_id, reserva_id, propuesta, segunda) VALUES(?,?,?,?)",
                (tarea_id, reserva_id, ahora(con), segunda))


def _excluidas(con, tarea_id):
    """Lo que «Ver otra» no puede volver a ofrecer: lo ya visto para esta tarea y lo ya propuesto a otra."""
    excluir = {r: "ya la viste" for r in (ajuste(con, f"reservas_vistas:{tarea_id}") or "").split(",") if r}
    res = _reserva_de(con, tarea_id)
    if res:
        excluir[res["reserva_id"]] = "ya la viste"
    for (rid,) in con.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id!=? "
                              "AND estado IN ('propuesta','aceptada')", (tarea_id,)):
        excluir[rid] = "ya está propuesta para otra tarea"
    return excluir


def _ya_aceptada(con, tarea_id, persona_id):
    """ui_ux R4 M4: un botón viejo («Ver otra», «Prefiero esperar») sobre una reserva que ya quedó aceptada no la
    deshace ni le avisa al jefe de terreno algo que no pasó. Se le dice a la persona cómo quedó y quién la cambia."""
    res = _reserva_de(con, tarea_id)
    if not res or res["estado"] != "aceptada":
        return None
    por = "por ti" if res["decidida_por"] == persona_id else f"por {avisos.quien(con, res['decidida_por'])}"
    rol = con.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
    cambia = ("Si hay que cambiarla, hazlo en «Cambios al programa»." if rol and rol[0] in ("jefe_terreno", "jefe_obra")
              else "Si no la pueden hacer, avísale al jefe de terreno: él puede cambiarla.")
    notificar(persona_id, avisos.de(f"Esa reserva ya quedó aceptada {por}: la cuadrilla hace "
                                    f"{_describir_reserva(con, res['reserva_id'])}. No cambié nada. {cambia}"),
              tarea_id=tarea_id, con=con,
              clave=f"reserva_ya:{tarea_id}:{ahora(con)}:{con.execute('SELECT count(*) FROM mensajes').fetchone()[0]}")
    return {"accion": "ya_aceptada", "tarea": tarea_id, "reserva": res["reserva_id"]}


def ver_otra(con, tarea_id, persona_id, cambio_id=None):
    if not puede_decidir(con, tarea_id, persona_id):
        return _sin_permiso(con, tarea_id, persona_id)
    ya = _ya_aceptada(con, tarea_id, persona_id)
    if ya:
        return ya
    res = _reserva_de(con, tarea_id)
    excluir = _excluidas(con, tarea_id)
    guardar_ajuste(con, f"reservas_vistas:{tarea_id}", ",".join(k for k, v in excluir.items() if v == "ya la viste"))
    nueva = None
    try:
        from . import reserva
        nueva = reserva.embudo(con, tarea_id, excluir=excluir).get("propuesta_id")
    except Exception:
        nueva = res["segunda"] if res and res.get("segunda") and res["segunda"] not in excluir else None
    cambios = _cambios()
    cambio_id = cambio_id or _cambio_vigente(con, tarea_id)
    if cambios and cambio_id:
        try:
            cambios.rechazar(con, cambio_id, persona_id, "Ver otra")
        except Exception:
            pass
    vistas = [r for r in (ajuste(con, f"reservas_vistas:{tarea_id}") or "").split(",") if r]
    if not nueva and vistas:
        # Hallazgo en vivo B11: «Ver otra» no es «Prefiero esperar». Si no queda otra libre, se dice con exactitud por
        # qué (la que sigue ya está guardada para otra tarea) y se vuelve a ofrecer la primera; no se marca rechazada
        # ni se le dice al jefe de terreno que el capataz no tomó la reserva.
        tomada = ""
        try:
            from . import reserva
            solo_vistas = {k: v for k, v in excluir.items() if v == "ya la viste"}
            otra = reserva.embudo(con, tarea_id, excluir=solo_vistas).get("propuesta_id")
            if otra and excluir.get(otra) == "ya está propuesta para otra tarea":
                duena = con.execute("SELECT p.tarea_id, t.fecha_inicio FROM propuestas_reserva p JOIN tareas t "
                                    "ON t.id=p.tarea_id WHERE p.reserva_id=? AND p.estado IN ('propuesta','aceptada')",
                                    (otra,)).fetchone()
                if duena:
                    tomada = (f" La otra que pasa ({otra}) ya está guardada para {avisos.descripcion(con, duena[0])} "
                              f"({duena[0]}, {textos.nombre_dia(duena[1])}).")
        except Exception:
            tomada = ""
        primera = vistas[0]
        libre = not con.execute("SELECT 1 FROM propuestas_reserva WHERE reserva_id=? AND tarea_id!=? AND estado IN "
                                "('propuesta','aceptada')", (primera, tarea_id)).fetchone()
        if libre:
            guardar_ajuste(con, f"reservas_vistas:{tarea_id}", "")         # puede volver a recorrerlas
            nuevo_cambio = None
            if cambios:
                try:
                    nuevo_cambio = cambios.proponer_reserva(con, tarea_id, primera)
                except Exception:
                    nuevo_cambio = None
            _guardar_propuesta(con, tarea_id, primera, res["reserva_id"] if res else None)
            n = con.execute("SELECT count(*) FROM mensajes").fetchone()[0]
            notificar(persona_id, f"No tengo otra libre que pase la receta para {avisos.descripcion(con, tarea_id)}.{tomada} "
                                  f"Te vuelvo a dejar la primera: {_describir_reserva(con, primera)}. ¿La tomas?",
                      tarea_id=tarea_id, botones=BOTONES_RESERVA,
                      clave=f"decision_reserva:{tarea_id}:{nuevo_cambio or '-'}:{fecha_hoy(con)}:{n}", con=con)
            return {"accion": "vuelve_a_la_primera", "reserva": primera, "cambio": nuevo_cambio}
    if not nueva:
        if res:
            con.execute("UPDATE propuestas_reserva SET estado='rechazada', decidida_por=?, decidida=? WHERE tarea_id=?",
                        (persona_id, ahora(con), tarea_id))
        jt = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
        notificar(persona_id, f"No tengo otra reserva que pase la receta para {avisos.descripcion(con, tarea_id)}. "
                              + ("Le aviso al jefe de terreno para que decida." if persona_id != jt else
                                 "La cuadrilla queda sin tarea si no lo resuelves."), tarea_id=tarea_id,
                  clave=f"sin_otra:{tarea_id}:{ahora(con)}", con=con)
        if persona_id != jt:
            notificar(jt, f"{avisos.Quien(con, persona_id)} no tomó la reserva para {avisos.descripcion(con, tarea_id)} "
                          f"({tarea_id}) y no queda otra que pase la receta. La cuadrilla queda sin tarea si no se resuelve.",
                      tarea_id=tarea_id, clave=f"sin_otra_jt:{tarea_id}:{ahora(con)}", con=con)
        return {"accion": "sin_otra"}
    nuevo_cambio = None
    if cambios:
        try:
            nuevo_cambio = cambios.proponer_reserva(con, tarea_id, nueva)
        except Exception:
            nuevo_cambio = None
    _guardar_propuesta(con, tarea_id, nueva, res["reserva_id"] if res else None)
    notificar(persona_id, f"Otra opción: {_propuesta_texto(con, tarea_id, nueva, excluir)}. ¿La tomas?",
              tarea_id=tarea_id, botones=BOTONES_RESERVA,
              clave=f"decision_reserva:{tarea_id}:{nuevo_cambio or '-'}:{fecha_hoy(con)}", con=con)
    return {"accion": "otra", "reserva": nueva, "cambio": nuevo_cambio}


def rechazar_reserva(con, tarea_id, persona_id, cambio_id=None):
    if not puede_decidir(con, tarea_id, persona_id):
        return _sin_permiso(con, tarea_id, persona_id)
    ya = _ya_aceptada(con, tarea_id, persona_id)
    if ya:
        return ya
    res = _reserva_de(con, tarea_id)
    cambios = _cambios()
    cambio_id = cambio_id or _cambio_vigente(con, tarea_id)
    if cambios and cambio_id:
        try:
            cambios.rechazar(con, cambio_id, persona_id, "Prefiere esperar")
        except Exception:
            pass
    if res:
        con.execute("UPDATE propuestas_reserva SET estado='rechazada', decidida_por=?, decidida=? WHERE tarea_id=?",
                    (persona_id, ahora(con), tarea_id))
    jt = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
    cap = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                      (tarea_id,)).fetchone()[0]
    desc = avisos.descripcion(con, tarea_id)
    if persona_id == cap:
        notificar(persona_id, "Anotado: prefieres esperar. Le aviso al jefe de terreno.", tarea_id=tarea_id,
                  clave=f"reserva_rechazada:{tarea_id}:{ahora(con)}", con=con)
        from .reserva import texto_carga_que_queda
        queda = texto_carga_que_queda(con, tarea_id) or "La cuadrilla queda sin tarea mañana si no se resuelve."
        notificar(jt, f"{avisos.Quien(con, persona_id)} prefiere no tomar la reserva para {desc} "
                      f"({tarea_id}). {queda}", tarea_id=tarea_id,
                  clave=f"reserva_rechazada_jt:{tarea_id}:{ahora(con)}", con=con)
    else:          # decidió el jefe de terreno: nunca se le escribe sobre sí mismo (ESPEC §15.1); se entera el capataz
        notificar(cap, avisos.de(f"{avisos.Quien(con, persona_id)} prefiere esperar: tu cuadrilla no toma la reserva para "
                                 f"{desc}. Él te dice qué hace la cuadrilla."), tarea_id=tarea_id,
                  clave=f"reserva_rechazada_cap:{tarea_id}:{ahora(con)}", con=con)
        notificar(persona_id, avisos.de(f"Anotado: esperamos. No se toma la reserva para {desc} ({tarea_id}); le avisé "
                                        f"{avisos.quien(con, cap, 'a')}."), tarea_id=tarea_id,
                  clave=f"reserva_rechazada:{tarea_id}:{ahora(con)}", con=con)
    return {"accion": "reserva_rechazada"}


# ---------------------------------------------------------------- 07:00 plan del día y 08:30 ¿partió?
def liberar_noche(con):
    """Lo que quedó esperando por el silencio sale a las 07:00."""
    filas = con.execute("SELECT id, texto FROM mensajes WHERE canal='noche' ORDER BY id").fetchall()
    hoy = fecha_hoy(con)
    dia = textos.nombre_dia(hoy)
    for mid, texto in filas:
        # se escribió anoche: lo que decía «mañana miércoles» hoy es «hoy miércoles» (hallazgo en vivo M6)
        texto = re.sub(rf"\b([Mm])añana {dia}\b", lambda m: ("Hoy" if m.group(1) == "M" else "hoy") + f" {dia}",
                       texto or "")
        con.execute("UPDATE mensajes SET canal='pendiente', fecha_hora=?, texto=? WHERE id=?", (ahora(con), texto, mid))
    return len(filas)


def plan_del_dia(con):
    """07:00. Mensaje de reloj: nunca espera en la cola (ESPEC §15.4). Vence la pregunta abierta anterior; si la
    decisión de reserva de anoche quedó sin contestar, entra aquí: «tu reserva sigue disponible: ¿la tomas?».
    Si no parte nada de esa cuadrilla, no se pregunta «¿Parte la cuadrilla?»."""
    hoy = fecha_hoy(con)
    from .herramientas import limpiar_cola
    limpiar_cola(con)                 # lo que esperaba en la cola de un día anterior ya lo absorbe este plan
    liberadas = liberar_noche(con)
    _sincronizar_decisiones(con, hoy)          # una decisión de después del corte también queda en el plan
    escritos = []
    for (cap,) in con.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id").fetchall():
        tareas = _tareas_de(con, cap, hoy)
        if not tareas and not _reservas_movidas(con, cap, hoy, set()):
            continue
        if _cuadrilla_no_viene(con, cap, hoy):
            # R7 en_vivo menor 9 (STOCK): «mañana no vamos» a las 22:00 dejó la asistencia de hoy en 0. No se pregunta
            # «¿Parte la cuadrilla?» ni se propone una reserva a una cuadrilla que no viene.
            notificar(cap, f"Plan de hoy {textos.nombre_dia(hoy)}: tengo anotado que hoy tu cuadrilla no viene, así que "
                           "no te pregunto si parte. Si cambia, escríbeme y le aviso al jefe de terreno.",
                      tarea_id=tareas[0]["id"] if tareas else None, clave=f"plan_sin_tarea:{hoy}:{cap}", con=con,
                      reloj=True)
            escritos.append(cap)
            continue
        dec = decision_jt(con, cap, hoy)
        if dec and dec["tipo"] == "no_viene":
            # D5: la cuadrilla no viene por decisión del jefe de terreno: no se pregunta «¿Parte la cuadrilla?»
            notificar(cap, _frase_decision(con, dec, hoy, "plan"), tarea_id=tareas[0]["id"] if tareas else None,
                      clave=f"plan_sin_tarea:{hoy}:{cap}", con=con, reloj=True)
            escritos.append(cap)
            continue
        frases, decisiones = _frases_del_dia(con, tareas, f"Plan de hoy {textos.nombre_dia(hoy)}:", "plan", hoy, cap, dec)
        if dec:
            frases.append(_frase_decision(con, dec, hoy, "plan"))
            decisiones = []
        if decisiones:
            t, res = decisiones[0]
            cambio = _proponer_cambio(con, t["id"], res["reserva_id"])
            frases.append(avisos.de(f"Tu reserva sigue disponible: en lugar de {avisos.descripcion(con, t['id'])}, "
                                    f"{_propuesta_texto(con, t['id'], res['reserva_id'])}. ¿La tomas?"))
            notificar(cap, _para_capataz(_juntar(frases)), tarea_id=t["id"], botones=BOTONES_RESERVA,
                      clave=f"decision_reserva:{t['id']}:{cambio or '-'}:{hoy}", con=con, reloj=True)
        elif algo_parte(con, tareas, hoy, cap) or (dec and dec["tipo"] == "reasignar"):
            notificar(cap, _para_capataz(_juntar(frases)) + " ¿Parte la cuadrilla?",
                      tarea_id=tareas[0]["id"] if tareas else None,
                      botones=BOTONES_PLAN, clave=f"plan:{hoy}:{cap}", con=con, reloj=True)
        elif _espera_al_jt(con, tareas, dec):
            # nada propio parte y la decisión (juntar o reasignar) es del jefe de terreno: no se le pregunta al capataz
            # algo que no decide él (pedido del coordinador, R8 17:09)
            notificar(cap, _para_capataz(_juntar(frases)) + " Hoy tu cuadrilla no tiene tarea que parta. Te aviso apenas "
                                                            "el jefe de terreno decida.", tarea_id=tareas[0]["id"],
                      clave=f"plan_sin_tarea:{hoy}:{cap}", con=con, reloj=True)
        else:
            notificar(cap, _para_capataz(_juntar(frases)) + " Hoy tu cuadrilla no tiene tarea que parta; el jefe de "
                                                            "terreno te dice qué hace.", tarea_id=tareas[0]["id"],
                      clave=f"plan_sin_tarea:{hoy}:{cap}", con=con, reloj=True)
        escritos.append(cap)
    bitacora.anotar(con, "plan_dia", f"Plan del día a {len(escritos)} capataces",
                    (f"Salieron también {liberadas} mensajes que esperaban el fin del silencio." if liberadas else None),
                    personas=escritos)
    return escritos


def partio(con):
    hoy = fecha_hoy(con)
    escritos = []
    for m in con.execute("""SELECT m.* FROM mensajes m WHERE m.clave LIKE ? AND NOT EXISTS
                             (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)""",
                         (f"plan:{hoy}:%",)).fetchall():
        # sin botones: la pregunta de las 07:00 sigue abierta y su respuesta sirve para las dos
        notificar(m["persona_id"], "¿Partió la cuadrilla? Respóndeme «Partimos» o cuéntame el problema en una frase.",
                  tarea_id=m["tarea_id"], clave=f"partio:{hoy}:{m['persona_id']}", con=con, reloj=True)
        escritos.append(m["persona_id"])
    if escritos:
        bitacora.anotar(con, "partio", f"Pregunté «¿Partió la cuadrilla?» a {textos.contar(len(escritos), 'capataz sin respuesta', 'capataces sin respuesta')}",
                        personas=escritos)
    return escritos


def responder_plan(con, persona_id, pregunta, texto=None, boton=None):
    from voz.extraer import plano
    t = plano(boton or texto or "")
    hoy = fecha_hoy(con)
    if t.startswith("partimos") or re.match(r"^(si|ya|ok|dale|listo|partio|partimos|vamos)\b", t):
        if texto and not boton and re.search(r"\b(pero|sin|falt\w*|menos|excepto|salvo|no hay|no tenemos)\b"
                                             r"(?! (problemas?|novedad\w*|drama|atados?)\b)", t):
            # R7 en_vivo menor 9 (STOCK): «partimos pero sin andamio» parte con un problema; no es un «partió» limpio
            return avisar_problema(con, persona_id, texto, partio=True)
        notificar(persona_id, "Bien. A las 17:00 te pregunto cómo quedó.", clave=f"partio_ok:{hoy}:{persona_id}", con=con)
        return {"accion": "partio"}
    if "problema" in t and len(t) < 25:
        notificar(persona_id, "¿Qué pasó? Cuéntamelo en una frase y le aviso al jefe de terreno.",
                  clave=f"problema:{hoy}:{persona_id}", con=con)
        return {"accion": "pregunta_problema"}
    return avisar_problema(con, persona_id, texto or boton or "")


_SIN_GENTE = re.compile(r"\b(nadie|ninguno|sin gente|no hay gente|no (vino|vinieron|llego|llegaron|llega|llegan|viene|vienen) "
                        r"(la gente|los maestros|la cuadrilla|el personal|ninguno|nadie))\b")


def _cuadrilla_no_viene(con, capataz_id, fecha):
    """True si la asistencia anotada para ese día es 0 («mañana no vamos»)."""
    f = con.execute("""SELECT a.confirmados, a.requeridos FROM asistencia_cuadrilla a JOIN cuadrillas cu ON cu.id=a.cuadrilla_id
                        WHERE cu.capataz_id=? AND a.fecha=?""", (capataz_id, fecha)).fetchone()
    return bool(f) and (f[0] or 0) == 0 and (f[1] or 0) > 0


def avisar_problema(con, persona_id, texto, partio=False):
    """Un problema al partir. Con `partio=True` («partimos pero sin andamio») la cuadrilla partió, pero con un
    problema: se le avisa al jefe de terreno igual y queda anotado (`partio_con_problema:{hoy}:{capataz}`)."""
    from voz.extraer import plano
    from .cierre import NOMBRE_CAUSA, clasificar_causa
    # R7 en_vivo menor 9 (STOCK): «no vino nadie» es mano de obra, no «otra»
    causa = clasificar_causa(texto) or ("mano_obra" if _SIN_GENTE.search(plano(texto)) else None) or "otra"
    jt = con.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]
    if partio:
        import json
        from .db import guardar_ajuste
        hoy = fecha_hoy(con)
        guardar_ajuste(con, f"partio_con_problema:{hoy}:{persona_id}",
                       json.dumps({"texto": texto.strip()[:200], "causa": causa, "hora": ahora(con)}, ensure_ascii=False))
        notificar(jt, f"{avisos.Quien(con, persona_id)} partió, pero avisa: «{texto.strip()[:200]}» (causa probable: "
                      f"{NOMBRE_CAUSA[causa].lower()}). Revisa si afecta lo de hoy; decides tú.",
                  clave=f"problema_jt:{persona_id}:{ahora(con)}", con=con)
        notificar(persona_id, "Anotado: partieron, pero con ese problema. Le avisé al jefe de terreno. A las 17:00 te "
                              "pregunto cómo quedó.", clave=f"problema_ok:{persona_id}:{ahora(con)}", con=con)
        return {"accion": "partio_con_problema", "causa": causa}
    notificar(jt, f"{avisos.Quien(con, persona_id)} avisa al partir: «{texto.strip()[:200]}» "
                  f"(causa probable: {NOMBRE_CAUSA[causa].lower()}).", clave=f"problema_jt:{persona_id}:{ahora(con)}", con=con)
    notificar(persona_id, "Anotado. Le avisé al jefe de terreno.", clave=f"problema_ok:{persona_id}:{ahora(con)}", con=con)
    return {"accion": "problema", "causa": causa}
