"""Cambios al programa (ESPEC §8): el agente propone, una persona decide con un botón.

Cancha Lista no escribe en MS Project ni en el ERP. Cuando una propuesta se acepta, se refleja al instante en
cuatro lugares, todos dentro de Cancha Lista:

1. El plan de mañana de Cancha Lista (tabla `tareas`, su propio tablero): la reserva entra al día de la cuadrilla.
   Si es de la bolsa, se da de alta como tarea; si es del plan, se adelanta su fecha. La original queda bloqueada.
2. El registro del Last Planner (`compromisos`): la original queda «no cumplida» con su causa y la reserva
   «agregada al plan semanal». Eso entra al PPC.
3. El paquete de actualización del programa (`cambios_programa`), que se exporta en CSV (Excel) y en XML de
   MS Project (MSPDI, solo con las tareas cambiadas). La oficina técnica lo carga en su ciclo normal.
4. La bitácora (`eventos_tarea`), con quién, cuándo y por qué.

Quién decide: la reserva, el capataz de la cuadrilla (el jefe de terreno puede cambiarla); una reprogramación,
el jefe de terreno. El agente nunca acepta por su cuenta.
"""
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

from . import avisos, textos
from .db import RAIZ, abrir, ahora, fecha_hoy, siguiente_id, sumar_dias
from .estados import cambiar_estado

NS_MSPDI = "http://schemas.microsoft.com/project"
UID_BOLSA = 1000              # solo si la base no trae el programa: TR-05 → 1005 (con programa: máximo + número)
FIELD_TEXT2 = "188743734"     # Text2 «Código del plan semanal» en el programa de la obra (EMI-PLA-PRG-0001-R8)
HORA_INICIO, HORA_FIN = "08:00:00", "16:30:00"     # calendario del R8: lunes a viernes, 7,5 h (08:00 a 16:30)
ORIGEN_TXT = {"reserva": "reserva", "reprogramacion": "reprogramación", "otro": "otro cambio"}
DECIDEN = {      # ESPEC §15.12: reprogramar lo decide el jefe de terreno; la reserva, el capataz (o el jefe de terreno)
    # §8, §15.1 y §20 (erp R5 #3): el jefe de obra recibe el resumen del viernes; no acepta reservas ni actúa por
    # encima del jefe de terreno.
    "reserva": ("capataz", "jefe_terreno"),
    "reprogramacion": ("jefe_terreno",),
    "otro": ("jefe_terreno",),
}
CAUSA_DE_TIPO = {"material": "material", "mano_obra": "cuadrilla", "cuadrilla": "cuadrilla", "equipo": "equipo",
                 "subcontrato": "subcontrato", "protocolo": "protocolo", "tarea_previa": "tarea_previa"}
ETIQUETA_ROL = {"jefe_obra": "Jefe de obra", "oficina_tecnica": "Oficina técnica", "jefe_terreno": "Jefe de terreno",
                "bodega": "Bodeguero"}
ROLES_VISIBLES = ("Jefe", "Capataz", "Bodeguero", "Oficina", "Subcontrato", "Contacto")


# ================================================================ roles, nunca nombres
def rol_de(con, persona_id):
    """«Capataz de cielos», «Jefe de terreno», «Subcontrato de puertas y ventanas». Nunca el nombre de la persona."""
    if not persona_id or persona_id == "agente":
        return "Cancha Lista (agente)"
    p = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not p:
        return persona_id
    if p["nombre"].startswith(ROLES_VISIBLES):
        return p["nombre"]
    if p["rol"] in ETIQUETA_ROL:
        return ETIQUETA_ROL[p["rol"]]
    cu = con.execute("SELECT nombre FROM cuadrillas WHERE " + ("capataz_id=?" if p["rol"] == "capataz" else "empresa_id=?")
                     + " ORDER BY id", (persona_id if p["rol"] == "capataz" else p["empresa_id"],)).fetchone()
    oficio = cu[0].lower() if cu else "obra"
    return f"Capataz de {oficio}" if p["rol"] == "capataz" else f"Subcontrato de {oficio}"


# ================================================================ proponer
def _fila(con, cambio_id):
    f = con.execute("SELECT * FROM cambios_programa WHERE id=?", (cambio_id,)).fetchone()
    if not f:
        raise ValueError(f"No existe el cambio {cambio_id}.")
    return dict(f)


def _ya_decidida_txt(con, f, sustantivo="Esa reserva"):
    """«Esa reserva ya está aceptada por el jefe de terreno.» / «Esa propuesta venció: …» (concordancia en femenino)."""
    nota = f.get("nota_decision") or ""
    if f["estado"] == "rechazado" and nota.startswith(VENCIDA):
        return f"{sustantivo} venció: {nota[len(VENCIDA):]}"
    estado = {"aceptado": "aceptada", "rechazado": "rechazada", "propuesto": "pendiente"}.get(f["estado"], f["estado"])
    quien = f.get("decidido_por")
    if quien and quien != "agente":
        rol = rol_de(con, quien)
        return f"{sustantivo} ya está {estado} por el {rol[:1].lower()}{rol[1:]}."
    return f"{sustantivo} ya está {estado}."


def proponer(con, tarea_id, campo, valor_nuevo, motivo, origen="otro", propuesto_por="agente", valor_anterior=None,
             tarea_reemplazada=None, fecha_objetivo=None, decide_rol=None):
    """Deja una propuesta en estado «propuesto». Si ya hay una igual pendiente, devuelve esa (no duplica)."""
    with abrir(con) as c:
        previo = c.execute("""SELECT id FROM cambios_programa WHERE tarea_id=? AND campo=? AND COALESCE(valor_nuevo,'')=?
                               AND origen=? AND COALESCE(tarea_reemplazada,'')=? AND estado='propuesto'""",
                           (tarea_id, campo, valor_nuevo or "", origen, tarea_reemplazada or "")).fetchone()
        if previo:
            return previo[0]
        cid = siguiente_id(c, "cambios_programa", "CP-")
        c.execute("""INSERT INTO cambios_programa(id, tarea_id, campo, valor_anterior, valor_nuevo, motivo, propuesto_por,
                       propuesto_en, estado, origen, tarea_reemplazada, fecha_objetivo, decide_rol)
                     VALUES(?,?,?,?,?,?,?,?,'propuesto',?,?,?,?)""",
                  (cid, tarea_id, campo, valor_anterior, valor_nuevo, motivo, propuesto_por, ahora(c), origen,
                   tarea_reemplazada, fecha_objetivo, decide_rol or ("capataz" if origen == "reserva" else "jefe_terreno")))
        return cid


def proponer_reserva(con, tarea_id, candidata_id=None, embudo=None, propuesto_por="agente"):
    """Propone la reserva para una tarea que no puede partir. Sin candidata, usa la primera del embudo.

    Devuelve el id del cambio, o None si no hay reserva (entonces se escala: lo hace quien llama).
    """
    from . import reserva
    with abrir(con) as c:
        t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
        fecha = t["fecha_inicio"]
        if embudo is None:
            vigentes, rechazadas = reserva._previas_y_rechazos(c)
            excluir = {cid: f"rechazada para {tarea_id}" for cid in rechazadas.get(tarea_id, ())}
            excluir.update({cid: otra for otra, cid in vigentes.items() if otra != tarea_id})
            embudo = reserva.embudo(c, tarea_id, fecha, excluir)
        candidata_id = candidata_id or embudo["propuesta_id"]
        if not candidata_id:
            return None
        cand = next((x for x in embudo["candidatas"] if x["id"] == candidata_id), None)
        es_plan = bool(c.execute("SELECT 1 FROM tareas WHERE id=?", (candidata_id,)).fetchone())
        motivo = (embudo["explicacion"] if cand and candidata_id == embudo["propuesta_id"]
                  else f"Reserva elegida por {rol_de(c, propuesto_por)}.")
        motivo = f"Reserva para {tarea_id} ({avisos.descripcion(c, tarea_id)}), que no puede partir el {_fecha_txt(fecha)}. {motivo}"
        if es_plan:
            anterior = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (candidata_id,)).fetchone()[0]
            return proponer(c, candidata_id, "fecha_inicio", fecha, motivo, "reserva", propuesto_por, anterior,
                            tarea_id, fecha, "capataz")
        en_programa = _comienzo_programa(c, candidata_id)
        return proponer(c, candidata_id, "alta", fecha, motivo, "reserva", propuesto_por,
                        f"{en_programa} (bolsa de reservas; fecha del programa)" if en_programa else
                        "sin fecha (bolsa de reservas)", tarea_id, fecha, "capataz")


def validar_fecha(con, fecha):
    """Una fecha de reprogramación tiene que ser un día hábil futuro: ni pasado, ni hoy, ni domingo."""
    from datetime import datetime
    try:
        datetime.strptime(fecha, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError(f"«{fecha}» no es una fecha (AAAA-MM-DD).")
    hoy = fecha_hoy(con)
    if fecha <= hoy:
        raise ValueError(f"El {_fecha_txt(fecha)} ya pasó o es hoy: se reprograma a un día que venga.")
    if textos.nombre_dia(fecha) == "domingo":
        raise ValueError(f"El {_fecha_txt(fecha)} es domingo: en la obra no se trabaja.")


def proponer_reprogramacion(con, tarea_id, nueva_fecha, motivo, propuesto_por="agente"):
    """Mover la fecha de una tarea. Lo decide el jefe de terreno."""
    with abrir(con) as c:
        t = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not t:
            raise ValueError(f"No existe la tarea {tarea_id}.")
        validar_fecha(c, nueva_fecha)
        return proponer(c, tarea_id, "fecha_inicio", nueva_fecha, motivo, "reprogramacion", propuesto_por, t[0],
                        None, nueva_fecha, "jefe_terreno")


PREVIA_ABIERTA = "tarea previa abierta: "


def _previas_abiertas(c, tarea_id):
    """Previas que hoy no dejan reprogramar (erp R4 #2): no terminadas y con problema propio (bloqueadas, con una
    restricción viva, o cuyo día ya pasó sin cerrarse). Una previa sana planificada más adelante no bloquea: solo
    obliga a que la fecha nueva sea posterior a su término."""
    from .reserva import terminada
    hoy, reloj = fecha_hoy(c), ahora(c)
    abiertas, sanas = [], []
    for (pid,) in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=? ORDER BY depende_de", (tarea_id,)):
        if terminada(c, pid):
            continue
        pt = c.execute("SELECT * FROM tareas WHERE id=?", (pid,)).fetchone()
        if not pt:
            continue
        fin = pt["fecha_fin"] or pt["fecha_inicio"]
        viva = c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND estado!='liberada'", (pid,)).fetchone()
        vencida = fin < hoy or (fin == hoy and reloj[11:16] >= "17:00")
        (abiertas if (pt["estado"] == "bloqueada" or viva or vencida) else sanas).append(dict(pt))
    return abiertas, sanas


def sugerir_fecha(con, tarea_id, dias=5):
    """Primer día hábil (D+1…D+5) en que la tarea pasaría la receta completa: material, cuadrilla, equipo,
    subcontrato, protocolo, recinto y secuencia.

    Usa la misma regla que la revisión de las 18:00 (ESPEC §17.1, `reserva.material_comprometido`): las tareas
    anteriores del plan retienen su material aunque estén bloqueadas. Así nunca se sugiere un día que la propia revisión
    rechazaría. Secuencia (erp R4 #2): mientras una tarea previa siga abierta con un problema propio, no se sugiere
    ningún día («cuando se cierre T-010»); una previa sana planificada más adelante obliga a una fecha posterior a su
    término. Devuelve (fecha, motivos de los días descartados) o (None, motivos): si ningún día pasa, no se sugiere
    ninguno (`texto_sin_fecha` lo dice).
    """
    with abrir(con) as c:
        t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
        abiertas, sanas = _previas_abiertas(c, tarea_id)
        if abiertas:
            return None, [PREVIA_ABIERTA + textos.unir(f"{avisos.descripcion(c, x['id'])} ({x['id']})" for x in abiertas)]
        despues_de = max([x["fecha_fin"] or x["fecha_inicio"] for x in sanas], default="")
        descartes = []
        # R8 (pedido de STOCK): nunca un día que ya pasó ni hoy. Es la misma regla de `validar_fecha` (se reprograma a
        # un día que venga); el loop suma un día antes de evaluar, así que el primer candidato es mañana o después.
        fecha = max(t["fecha_inicio"], fecha_hoy(c))
        for _ in range(dias):
            fecha = sumar_dias(fecha, 1)
            if textos.nombre_dia(fecha) == "domingo":
                continue
            falla = _falla_del_dia(c, tarea_id, fecha, despues_de)
            if not falla:
                return fecha, descartes
            descartes.append(f"{textos.nombre_dia(fecha)}: {falla}")
        return None, descartes


def _falla_del_dia(c, tarea_id, fecha, despues_de=""):
    """Lo primero que falla de la receta si la tarea se hiciera ese día, o None si pasa (la regla de `sugerir_fecha`)."""
    from . import reserva
    if fecha <= despues_de:
        return f"su tarea previa termina el {_fecha_txt(despues_de)}"
    dia = reserva._Dia(c, fecha, {tarea_id})
    cand = reserva._completar(dia, reserva._candidata_de_tarea(dia, dia.tareas[tarea_id]))
    fallas = [ch for ch in reserva.evaluar(dia, cand, reemplazada=tarea_id)
              if not ch["pasa"] and ch["filtro"] not in ("tarea_previa", "tamano")]
    return _solo_lo_que_falla(fallas[0]) if fallas else None


def revisar_dia(con, tarea_id, fecha):
    """verif R7 last_planner menor 6: el día que pidió el jefe de terreno, revisado con la misma receta aunque sea
    ANTES de la fecha actual de la tarea (adelantarla). `sugerir_fecha` solo mira hacia adelante. Devuelve el motivo
    por el que no pasa, o None si pasa."""
    with abrir(con) as c:
        abiertas, sanas = _previas_abiertas(c, tarea_id)
        if abiertas:
            return "sigue abierta su tarea previa, " + textos.unir(
                f"{avisos.descripcion(c, x['id'])} ({x['id']})" for x in abiertas)
        despues_de = max([x["fecha_fin"] or x["fecha_inicio"] for x in sanas], default="")
        return _falla_del_dia(c, tarea_id, fecha, despues_de)


def _solo_lo_que_falla(chequeo):
    """erp R4 menor 5: del chequeo de material, solo los materiales que no alcanzan («látex: pide 1 y quedan 13» no es
    un motivo para descartar un día)."""
    valor = chequeo["valor"]
    if chequeo["filtro"] != "material":
        return valor
    return "; ".join(p for p in valor.split("; ") if p.endswith("(no alcanza)")) or valor


def _dato_que_falta(descartes):
    """El ejemplo que corresponde a lo que de verdad falta (no siempre es un pedido)."""
    txt = " ".join(descartes).lower()
    if "pide " in txt and "quedan" in txt:
        return "la llegada del material que no alcanza"
    if "protocolo" in txt:
        return "la aprobación del protocolo"
    if "andamio" in txt or "equipo" in txt or "disponibles" in txt:
        return "que se libere el equipo"
    if "subcontrato" in txt:
        return "la confirmación del subcontrato"
    if "cuadrilla" in txt or "asistencia" in txt:
        return "la confirmación de la cuadrilla"
    return None


def texto_sin_fecha(descartes, dias=5):
    """Lo que se dice cuando ningún día pasa la receta (en vez de ofrecer un botón con una fecha que no pasa)."""
    if descartes and descartes[0].startswith(PREVIA_ABIERTA):
        previa = descartes[0][len(PREVIA_ABIERTA):]
        return (f"No sugiero fecha mientras siga abierta su tarea previa, {previa}. Cuando se cierre, te propongo el "
                "primer día en que pase la receta.")
    n = sum(1 for d in descartes if ":" in d) or dias      # erp R5 menor 5: los días que de verdad se revisaron
    base = f"No hay un día en los próximos {n} días hábiles en que pase la receta"
    dato = _dato_que_falta(descartes)
    return (base + (": " + "; ".join(descartes) if descartes else "") +
            (f". Conviene esperar el dato que falta ({dato}) antes de mover la tarea." if dato else
             ". Conviene esperar el dato que falta antes de mover la tarea."))


def _para_oficina(descartes):
    """Los días descartados como los lee oficina técnica: sin lo que el agente hace por WhatsApp («(se pregunta)»)."""
    return [d.replace(" (se pregunta)", "") for d in descartes]


def _revision_sin_fecha(descartes, dias=5):
    """erp R7 menor 5: lo que revisó la receta cuando ningún día pasa, en tercera persona, para el CSV y el XML."""
    if descartes and descartes[0].startswith(PREVIA_ABIERTA):
        return f"Sin fecha sugerida: sigue abierta su tarea previa, {descartes[0][len(PREVIA_ABIERTA):]}."
    n = sum(1 for d in descartes if ":" in d) or dias
    dato = _dato_que_falta(descartes)
    return (f"Ningún día de los próximos {n} días hábiles pasa la receta"
            + (": " + "; ".join(_para_oficina(descartes)) if descartes else "") + "."
            + (f" Dato que falta: {dato}." if dato else ""))


# ================================================================ decidir
def _puede_decidir(con, cambio, persona_id):
    p = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not p:
        raise ValueError(f"No existe la persona {persona_id}.")
    if p["rol"] not in DECIDEN[cambio["origen"]]:
        raise PermissionError(f"{rol_de(con, persona_id)} no decide este cambio: lo decide "
                              f"{'el capataz de la cuadrilla o el jefe de terreno' if cambio['origen'] == 'reserva' else 'el jefe de terreno'}.")
    if cambio["origen"] == "reserva" and p["rol"] == "capataz" and cambio["tarea_reemplazada"]:
        capataz = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                              (cambio["tarea_reemplazada"],)).fetchone()[0]
        if capataz != persona_id:
            raise PermissionError("La reserva la decide el capataz de esa cuadrilla.")
    elif cambio["origen"] == "reserva" and p["rol"] == "capataz":       # §17.7: bolsa sin tarea reemplazada
        f = (con.execute("SELECT cu.capataz_id FROM tareas_reserva r JOIN cuadrillas cu ON cu.id=r.cuadrilla_id "
                         "WHERE r.id=?", (cambio["tarea_id"],)).fetchone()
             or con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                            (cambio["tarea_id"],)).fetchone())
        if f and f[0] != persona_id:
            raise PermissionError("La reserva la decide el capataz de esa cuadrilla.")


def _evento(con, tarea_id, motivo, actor, nuevo=None, anterior=None, tipo="cambio", cambio_id=None):
    """Una fila en eventos_tarea. Si el estado cambia, pasa por la máquina de estados; si no, se anota igual
    (con `estados.anotar_evento` de MOTOR-A cuando existe: tipo «reserva» o «cambio»)."""
    fila = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if nuevo and fila and nuevo != fila[0] and not anterior:
        cambiar_estado(con, tarea_id, nuevo, motivo, actor)
        return
    cols = {f[1] for f in con.execute("PRAGMA table_info(eventos_tarea)")}
    if anterior is None and "tipo" in cols:
        try:
            from .estados import anotar_evento
            anotar_evento(con, tarea_id, tipo, motivo, actor,
                          json.dumps({"cambio": cambio_id}) if cambio_id else None)
            return
        except ImportError:
            pass
    actual = anterior or (fila[0] if fila else "bolsa")
    if "tipo" in cols:
        con.execute("""INSERT INTO eventos_tarea(id, tarea_id, fecha_hora, estado_anterior, estado_nuevo, motivo, actor, tipo)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (siguiente_id(con, "eventos_tarea", "EVT-"), tarea_id, ahora(con), actual, nuevo or actual, motivo, actor,
                     tipo))
    else:
        con.execute("""INSERT INTO eventos_tarea(id, tarea_id, fecha_hora, estado_anterior, estado_nuevo, motivo, actor)
                       VALUES(?,?,?,?,?,?,?)""",
                    (siguiente_id(con, "eventos_tarea", "EVT-"), tarea_id, ahora(con), actual, nuevo or actual, motivo, actor))


def _causa_de(con, tarea_id):
    r = con.execute("SELECT tipo, detalle FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id",
                    (tarea_id,)).fetchone()
    return (CAUSA_DE_TIPO.get(r[0], "otra"), r[1]) if r else ("otra", "sin restricción registrada")


def _compromiso(con, fecha, tarea_id, origen, estado, causa=None, detalle=None, cambio_id=None, actor="agente",
                origen_causa=None):
    from .semana import asegurar_columnas
    asegurar_columnas(con)
    cuadrilla = con.execute("SELECT cuadrilla_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()[0]
    con.execute("""INSERT INTO compromisos(fecha, tarea_id, cuadrilla_id, origen, estado, causa, detalle, cambio_id,
                     registrado_por, registrado_en, origen_causa) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(fecha, tarea_id) DO UPDATE SET estado=excluded.estado, causa=excluded.causa,
                     detalle=excluded.detalle, cambio_id=COALESCE(excluded.cambio_id, compromisos.cambio_id),
                     origen_causa=excluded.origen_causa,
                     cerrado_por=CASE WHEN excluded.estado!='comprometida' THEN excluded.registrado_por
                                      ELSE compromisos.cerrado_por END,
                     cerrado_en=CASE WHEN excluded.estado!='comprometida' THEN excluded.registrado_en
                                     ELSE compromisos.cerrado_en END""",
                (fecha, tarea_id, cuadrilla, origen, estado, causa, detalle, cambio_id, actor, ahora(con), origen_causa))


VENCIDA = "Vencida: "


def vencer_propuestas(con):
    """Una propuesta cuyo día ya pasó no se puede aprobar: queda «vencida» (no se borra; se ve en la bitácora).
    Una reprogramación vence si su fecha nueva ya pasó; una reserva, si el día para el que era ya pasó."""
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        filas = c.execute("""SELECT id FROM cambios_programa WHERE estado='propuesto' AND COALESCE(fecha_objetivo,
                                 CASE WHEN campo='fecha_inicio' THEN valor_nuevo END) < ?""", (hoy,)).fetchall()
        for f in filas:
            # el esquema admite propuesto/aceptado/rechazado: «vencida» es un rechazo del sistema con su nota
            c.execute("""UPDATE cambios_programa SET estado='rechazado', decidido_por='agente', decidido_en=?,
                          nota_decision=? WHERE id=?""", (ahora(c), VENCIDA + "su día pasó sin que nadie la decidiera.", f[0]))
        # Una reserva pendiente para una tarea que ya quedó liberada (por respuesta, dato u orden) ya no hace falta:
        # queda cerrada con la hora en que se liberó la tarea, no cuando alguien abrió la vista.
        sin_efecto = c.execute("""SELECT cp.id, cp.tarea_reemplazada FROM cambios_programa cp
                                   JOIN tareas t ON t.id=cp.tarea_reemplazada
                                  WHERE cp.estado='propuesto' AND cp.origen='reserva'
                                    AND t.estado IN ('liberada','en_ejecucion','cumplida')
                                    AND NOT EXISTS (SELECT 1 FROM restricciones r WHERE r.tarea_id=t.id
                                                     AND r.estado!='liberada')""").fetchall()
        for cid, tid in sin_efecto:
            hora = c.execute("SELECT MAX(COALESCE(liberada_en, actualizada)) FROM restricciones WHERE tarea_id=?",
                             (tid,)).fetchone()[0] or ahora(c)
            c.execute("""UPDATE cambios_programa SET estado='rechazado', decidido_por='agente', decidido_en=?,
                          nota_decision=? WHERE id=?""",
                      (min(hora, ahora(c)), VENCIDA + f"ya no hace falta: {avisos.descripcion(c, tid)} ({tid}) quedó "
                                                       "liberada.", cid))
        # arquitectura R7 menor 4: una reserva ya ACEPTADA cuya tarea quedó liberada antes de partir también queda sin
        # efecto (el plan de las 07:00 ya no la trae); así no la cuentan las HH protegidas, el CSV ni el XML
        reservas_sin_efecto(c)
        return [f[0] for f in filas] + [f[0] for f in sin_efecto]


def reservas_sin_efecto(con=None):
    """Recorre las reservas aceptadas cuya tarea cubierta ya quedó liberada y las deja sin efecto
    (`sin_efecto_por_liberacion`, sin aviso: el aviso lo da quien levantó el bloqueo). Devuelve las tareas tocadas."""
    with abrir(con) as c:
        tareas = [r[0] for r in c.execute("""SELECT DISTINCT cp.tarea_reemplazada FROM cambios_programa cp
                                               JOIN tareas t ON t.id=cp.tarea_reemplazada
                                              WHERE cp.origen='reserva' AND cp.estado='aceptado'
                                                AND t.estado IN ('liberada','en_ejecucion','cumplida')""").fetchall()]
        return [t for t in tareas if sin_efecto_por_liberacion(c, t)]


def aceptar(con, cambio_id, persona_id, nota=None):
    """La persona acepta. Se refleja en el plan de Cancha Lista, el registro Last Planner, el paquete y la bitácora."""
    with abrir(con) as c:
        vencer_propuestas(c)
        cambio = _fila(c, cambio_id)
        if cambio["estado"] == "rechazado" and (cambio["nota_decision"] or "").startswith(VENCIDA):
            if "ya no hace falta" in cambio["nota_decision"]:
                raise ValueError(f"El cambio {cambio_id} {cambio['nota_decision'][len(VENCIDA):]}")
            raise ValueError(f"El cambio {cambio_id} era para el {_fecha_txt(cambio['fecha_objetivo'] or cambio['valor_nuevo'])}"
                             ", que ya pasó: quedó vencido.")
        if cambio["estado"] != "propuesto":
            raise ValueError(f"El cambio {cambio_id} ya está {cambio['estado']}.")
        _puede_decidir(c, cambio, persona_id)
        quien = rol_de(c, persona_id)
        hora = ahora(c)
        reflejado = []
        if cambio["origen"] == "reserva":
            reflejado = _aplicar_reserva(c, cambio, persona_id, quien)
        elif cambio["campo"] == "fecha_inicio":
            reflejado = _aplicar_reprogramacion(c, cambio, persona_id, quien)
        else:
            _evento(c, cambio["tarea_id"], f"Cambio aceptado por {quien}: {cambio['campo']} → "
                                           f"{cambio['valor_nuevo']}. {cambio['motivo']}", persona_id, cambio_id=cambio_id)
            reflejado = ["bitacora"]
        c.execute("UPDATE cambios_programa SET estado='aceptado', decidido_por=?, decidido_en=?, nota_decision=? WHERE id=?",
                  (persona_id, hora, nota, cambio_id))
        reflejado.append("cambios_programa")
        return {"cambio": cambio_id, "estado": "aceptado", "decidido_por": quien, "decidido_en": hora,
                "reflejado_en": reflejado}


def _aplicar_reserva(c, cambio, persona_id, quien):
    tarea_id, original, fecha = cambio["tarea_id"], cambio["tarea_reemplazada"], cambio["fecha_objetivo"]
    if cambio["campo"] == "alta":
        r = c.execute("SELECT * FROM tareas_reserva WHERE id=?", (tarea_id,)).fetchone()
        if not r:
            raise ValueError(f"No existe la reserva {tarea_id} en la bolsa.")
        if c.execute("SELECT 1 FROM tareas WHERE id=?", (tarea_id,)).fetchone():
            raise ValueError(f"La reserva {tarea_id} ya está en el plan.")
        c.execute("""INSERT INTO tareas(id, recinto_id, partida_id, cuadrilla_id, cantidad, fecha_inicio, fecha_fin, estado,
                       holgura_dias, sucesoras) VALUES(?,?,?,?,?,?,?,'liberada',?,0)""",
                  (tarea_id, r["recinto_id"], r["partida_id"], r["cuadrilla_id"], r["cantidad"], fecha, fecha, 14))
        _evento(c, tarea_id, f"Entra al plan del {_fecha_txt(fecha)} "
                             + (f"como reserva de {original}" if original else
                                "desde la bolsa de reservas, para que la cuadrilla no quede sin carga")
                             + f", aceptada por {quien}.", persona_id, "liberada", "bolsa", tipo="reserva",
                cambio_id=cambio["id"])
        origen_lp = "reserva"
    else:
        t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
        dur = _dias(t["fecha_inicio"], t["fecha_fin"])
        anterior = t["fecha_inicio"]
        c.execute("UPDATE tareas SET fecha_inicio=?, fecha_fin=? WHERE id=?", (fecha, sumar_dias(fecha, dur), tarea_id))
        motivo = (f"Adelantada del {_fecha_txt(anterior)} al {_fecha_txt(fecha)} como reserva de {original}, "
                  f"aceptada por {quien}.")
        _evento(c, tarea_id, motivo, persona_id, "liberada" if t["estado"] in ("pendiente", "liberada") else None,
                cambio_id=cambio["id"])
        cur = c.execute("""UPDATE compromisos SET estado='reprogramada', detalle=?, cerrado_por=?, cerrado_en=?
                            WHERE tarea_id=? AND fecha=? AND estado='comprometida'
                              AND origen IN ('plan_semanal','adelantada')""",
                        (f"Adelantada al {_fecha_txt(fecha)} como reserva de {original}", persona_id, ahora(c), tarea_id,
                         t["fecha_fin"]))
        # verif R7 last_planner menor 14 (§15.7): cuenta para el PPC solo en la semana en que estaba comprometida. Una
        # tarea sin compromiso esta semana (de la semana siguiente) entra como trabajo de reserva, aparte del PPC.
        from .semana import semana as _semana
        lunes_, sabado_ = _semana(c)
        origen_lp = "adelantada" if cur.rowcount and lunes_ <= t["fecha_fin"] <= sabado_ else "reserva"
    if not original:            # §17.7: cuadrilla con menos de media jornada de carga; no reemplaza a nadie
        _compromiso(c, fecha, tarea_id, origen_lp, "comprometida", None,
                    "Trabajo de la bolsa para una cuadrilla con menos de media jornada de carga.", cambio["id"], persona_id)
        return ["plan_de_manana", "registro_last_planner", "bitacora"]
    causa, detalle = _causa_de(c, original)
    # erp R5 menor 2: en Last Planner la tarea es UN compromiso de la semana. Si ya se reprogramó dentro de la semana
    # (su compromiso del día original quedó no cumplido), la reserva en su día nuevo no agrega otro.
    from .semana import semana as _semana
    lunes, sabado = _semana(c)
    ya_en_semana = c.execute("""SELECT 1 FROM compromisos WHERE tarea_id=? AND origen='plan_semanal' AND fecha!=?
                                 AND fecha BETWEEN ? AND ?""", (original, fecha, lunes, sabado)).fetchone()
    if not ya_en_semana:
        _compromiso(c, fecha, original, "plan_semanal", "no_cumplida", causa,
                    f"No parte: {detalle} La cuadrilla toma {tarea_id}.", cambio["id"], persona_id, "restriccion")
    _compromiso(c, fecha, tarea_id, origen_lp, "comprometida", None,
                f"Agregada al plan semanal como reserva de {original}.", cambio["id"], persona_id)
    _evento(c, original, f"No parte el {_fecha_txt(fecha)}: la cuadrilla toma {tarea_id} como reserva (aceptada por "
                         f"{quien}). Queda por reprogramar.", persona_id, tipo="reserva", cambio_id=cambio["id"])
    return ["plan_de_manana", "registro_last_planner", "bitacora"]


def _aplicar_reprogramacion(c, cambio, persona_id, quien):
    t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (cambio["tarea_id"],)).fetchone())
    dur = _dias(t["fecha_inicio"], t["fecha_fin"])
    anterior = t["fecha_inicio"]
    nueva = cambio["valor_nuevo"]
    c.execute("UPDATE tareas SET fecha_inicio=?, fecha_fin=? WHERE id=?", (nueva, sumar_dias(nueva, dur), t["id"]))
    _evento(c, t["id"], f"Reprogramada del {_fecha_txt(anterior)} al {_fecha_txt(nueva)}, aceptada por "
                        f"{quien}. {cambio['motivo']}", persona_id, cambio_id=cambio["id"])
    fila = c.execute("SELECT estado FROM compromisos WHERE fecha=? AND tarea_id=?", (t["fecha_fin"], t["id"])).fetchone()
    from .semana import semana as _semana
    lunes, sabado = _semana(c)
    nueva_fin = sumar_dias(nueva, dur)
    if fila and fila[0] == "comprometida" and nueva_fin < t["fecha_fin"] and lunes <= nueva_fin and t["fecha_fin"] <= sabado:
        # verif R7 last_planner menor 6: adelantarla dentro de la misma semana no es incumplir. En Last Planner el
        # compromiso de la semana se cumple si se hace antes (igual que una reserva «adelantada», §15.7): el del día
        # viejo queda «reprogramada» (fuera del PPC) y el compromiso pasa al día nuevo.
        c.execute("""UPDATE compromisos SET estado='reprogramada', detalle=?, cerrado_por=?, cerrado_en=?
                      WHERE tarea_id=? AND fecha=? AND estado='comprometida'""",
                  (f"Adelantada al {_fecha_txt(nueva)} dentro de la semana", persona_id, ahora(c), t["id"], t["fecha_fin"]))
        _compromiso(c, nueva_fin, t["id"], "adelantada", "comprometida", None,
                    f"Adelantada del {_fecha_txt(anterior)} dentro de la semana, aceptada por {quien}.", cambio["id"],
                    persona_id)
    elif fila and fila[0] == "comprometida":
        causa, detalle = _causa_de(c, t["id"])
        _compromiso(c, t["fecha_fin"], t["id"], "plan_semanal", "no_cumplida", causa,
                    f"Reprogramada al {_fecha_txt(nueva)}: {detalle}", cambio["id"], persona_id, "restriccion")
    # erp B1: la reserva de esta tarea era para su día viejo. Al moverla, esa propuesta de trabajo sale de la tabla
    # de trabajo `propuestas_reserva` (no reaparece en el plan del día nuevo; su historia queda en cambios_programa,
    # compromisos y la bitácora) y la que seguía pendiente queda vencida.
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone():
        c.execute("DELETE FROM propuestas_reserva WHERE tarea_id=? AND COALESCE(estado,'')!='rechazada'", (t["id"],))
    c.execute("""UPDATE cambios_programa SET estado='rechazado', decidido_por='agente', decidido_en=?, nota_decision=?
                  WHERE origen='reserva' AND tarea_reemplazada=? AND estado='propuesto'""",
              (ahora(c), VENCIDA + f"la tarea se reprogramó al {_fecha_txt(nueva)} y la reserva era para el día anterior.",
               t["id"]))
    # erp M1: la persecución vuelve a partir para el día nuevo. Una restricción ya escalada o vencida para el día viejo
    # queda otra vez «en seguimiento»: la víspera del día nuevo se le vuelve a preguntar a su responsable.
    from .herramientas import actualizar_restriccion
    for (rid,) in c.execute("SELECT id FROM restricciones WHERE tarea_id=? AND estado IN ('escalada','vencida')",
                            (t["id"],)).fetchall():
        actualizar_restriccion(c, rid, "en_seguimiento")
        c.execute("UPDATE restricciones SET vencida_en=NULL WHERE id=?", (rid,))
    return ["plan_de_manana", "registro_last_planner", "bitacora"]


def _fecha_txt(fecha):
    return f"{textos.nombre_dia(fecha)} {int(fecha[8:10])}"


def _dias(desde, hasta):
    from datetime import datetime
    return (datetime.strptime(hasta, "%Y-%m-%d") - datetime.strptime(desde, "%Y-%m-%d")).days


def rechazar(con, cambio_id, persona_id, nota=None):
    with abrir(con) as c:
        cambio = _fila(c, cambio_id)
        if cambio["estado"] != "propuesto":
            raise ValueError(f"El cambio {cambio_id} ya está {cambio['estado']}.")
        _puede_decidir(c, cambio, persona_id)
        quien = rol_de(c, persona_id)
        c.execute("UPDATE cambios_programa SET estado='rechazado', decidido_por=?, decidido_en=?, nota_decision=? WHERE id=?",
                  (persona_id, ahora(c), nota, cambio_id))
        destino = cambio["tarea_reemplazada"] or cambio["tarea_id"]
        if c.execute("SELECT 1 FROM tareas WHERE id=?", (destino,)).fetchone():
            if cambio["origen"] == "reserva":
                from .reserva import describir
                que = f"{describir(c, cambio['tarea_id'])} como reserva" + (
                    f" para el {_fecha_txt(cambio['fecha_objetivo'])}" if cambio["fecha_objetivo"] else "")
                texto = (f"{quien} pidió ver otra: no tomó {que}." if nota == "Ver otra" else
                         f"{quien} no tomó {que}" + (f": {nota[0].lower() + nota[1:]}." if nota else "."))
            else:
                valor = (_fecha_txt(cambio["valor_nuevo"]) if cambio["campo"] == "fecha_inicio" and cambio["valor_nuevo"]
                         else cambio["valor_nuevo"])
                texto = (f"{quien} rechazó el cambio propuesto ({cambio['campo'].replace('_', ' ')} → {valor})"
                         + (f": {nota}." if nota else "."))
            _evento(c, destino, texto, persona_id, cambio_id=cambio_id)
        return {"cambio": cambio_id, "estado": "rechazado", "decidido_por": quien}


def ver_otra(con, cambio_id, persona_id):
    """Botón «Ver otra»: rechaza la propuesta y propone la siguiente del embudo. Devuelve el nuevo cambio o None."""
    with abrir(con) as c:
        cambio = _fila(c, cambio_id)
        if cambio["origen"] != "reserva":
            raise ValueError("«Ver otra» es solo para reservas.")
        rechazar(c, cambio_id, persona_id, "Ver otra")
        return proponer_reserva(c, cambio["tarea_reemplazada"])


def cambiar_reserva_por_cambio(con, cambio_id, persona_id, candidata_id):
    """El jefe de terreno cambia la reserva por otra candidata y la deja aceptada (por id de cambio)."""
    with abrir(con) as c:
        cambio = _fila(c, cambio_id)
        p = c.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
        if not p or p[0] != "jefe_terreno":                      # erp R5 #3: el jefe de obra tampoco
            raise PermissionError("Cambiar la reserva lo hace el jefe de terreno.")
        if cambio["estado"] == "propuesto":
            rechazar(c, cambio_id, persona_id, f"Cambiada por {candidata_id}")
        nuevo = proponer_reserva(c, cambio["tarea_reemplazada"], candidata_id, propuesto_por=persona_id)
        aceptar(c, nuevo, persona_id, "Elegida por el jefe de terreno")
        return nuevo


# ================================================================ por tarea (lo que llama agente.demo.ejecutar)
def _columnas(con, tabla):
    return {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}


def _sincronizar_propuesta(con, tarea_id, reserva_id, estado, persona_id=None, segunda=None):
    """Refleja la decisión en `propuestas_reserva` (tabla de MOTOR-A), si existe y tiene esas columnas."""
    try:
        cols = _columnas(con, "propuestas_reserva")
        if not cols:
            return
        if con.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone():
            sets, args = ["reserva_id=?"], [reserva_id]
        else:
            con.execute("INSERT INTO propuestas_reserva(tarea_id, reserva_id, propuesta) VALUES(?,?,?)",
                        (tarea_id, reserva_id, ahora(con)))
            sets, args = [], []
        for col, val in (("estado", estado), ("decidida_por", persona_id), ("decidida", ahora(con) if persona_id else None),
                         ("segunda", segunda)):
            if col in cols and val is not None:
                sets.append(f"{col}=?")
                args.append(val)
        if sets:
            con.execute(f"UPDATE propuestas_reserva SET {', '.join(sets)} WHERE tarea_id=?", (*args, tarea_id))
    except Exception:          # la tabla es de MOTOR-A: si cambia, la decisión igual queda en cambios_programa
        pass


def sincronizar_propuestas(con):
    """Cada propuesta de reserva que el motor dejó en `propuestas_reserva` tiene su fila en cambios_programa."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone():
        return 0
    cols = _columnas(con, "propuestas_reserva")
    nuevas = 0
    for r in con.execute("SELECT * FROM propuestas_reserva").fetchall():
        if "estado" in cols and r["estado"] not in (None, "propuesta"):
            continue
        if con.execute("SELECT 1 FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada=? AND tarea_id=?",
                       (r["tarea_id"], r["reserva_id"])).fetchone():
            continue
        if not con.execute("SELECT 1 FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone():
            continue
        proponer_reserva(con, r["tarea_id"], r["reserva_id"])
        nuevas += 1
    return nuevas


def _pendiente_de(con, tarea_id):
    f = con.execute("""SELECT id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada=? AND estado='propuesto'
                        ORDER BY id DESC""", (tarea_id,)).fetchone()
    return f[0] if f else None


def _capataz_de(con, tarea_id):
    f = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                    (tarea_id,)).fetchone()
    if not f:
        raise ValueError(f"No existe la tarea {tarea_id}.")
    return f[0]


def _jefe_terreno(con):
    return con.execute("SELECT id FROM personas WHERE rol='jefe_terreno' ORDER BY id").fetchone()[0]


def _resumen_reserva(con, cambio_id):
    f = _fila(con, cambio_id)
    from .reserva import describir
    return {"cambio": cambio_id, "tarea_id": f["tarea_reemplazada"], "candidata_id": f["tarea_id"],
            "candidata": describir(con, f["tarea_id"]), "estado": f["estado"], "motivo": f["motivo"]}


def aceptar_reserva(con, tarea_id, persona=None, reserva_id=None):
    """«Sí, la tomo». Sin persona, decide el capataz de la cuadrilla. Con reserva_id, acepta esa candidata."""
    with abrir(con) as c:
        sincronizar_propuestas(c)
        persona = persona or _capataz_de(c, tarea_id)
        cid = _pendiente_de(c, tarea_id)
        if reserva_id and (not cid or _fila(c, cid)["tarea_id"] != reserva_id):
            if cid:
                rechazar(c, cid, persona, f"Eligió {reserva_id}")
            cid = proponer_reserva(c, tarea_id, reserva_id, propuesto_por=persona)
        if not cid:
            cid = proponer_reserva(c, tarea_id)
        if not cid:
            raise ValueError(f"No hay reserva que pase los filtros para {tarea_id}.")
        salida = aceptar(c, cid, persona)
        f = _fila(c, cid)
        _sincronizar_propuesta(c, tarea_id, f["tarea_id"], "aceptada", persona)
        return {**_resumen_reserva(c, cid), **salida}


def ver_otra_reserva(con, tarea_id, persona=None):
    """«Ver otra»: rechaza la propuesta vigente y propone la siguiente del embudo."""
    from .reserva import embudo
    with abrir(con) as c:
        sincronizar_propuestas(c)
        persona = persona or _capataz_de(c, tarea_id)
        cid = _pendiente_de(c, tarea_id) or proponer_reserva(c, tarea_id)
        if not cid:
            raise ValueError(f"No hay reserva para {tarea_id}.")
        nuevo = ver_otra(c, cid, persona)
        if not nuevo:
            _sincronizar_propuesta(c, tarea_id, _fila(c, cid)["tarea_id"], "rechazada", persona)
            return {"cambio": None, "tarea_id": tarea_id, "candidata_id": None,
                    "mensaje": "No queda otra reserva que pase los filtros. Lo escalo al jefe de terreno."}
        f = _fila(c, nuevo)
        _sincronizar_propuesta(c, tarea_id, f["tarea_id"], "propuesta")
        return {**_resumen_reserva(c, nuevo), "mensaje": f["motivo"]}


CAMBIADA = "Cambiada por el jefe de terreno: "
NOTA_JUNTAR_PREFIJO = "Juntar tareas cortas"     # rondas.NOTA_JUNTAR: la nota con que se acepta lo que se junta


def _mayus(s):
    return s[:1].upper() + s[1:]


def aceptada_de(con, tarea_id):
    """La reserva aceptada que hoy cubre esa tarea (fila de cambios_programa) o None. Solo la de su día (erp B1)."""
    from .reserva import de_su_dia
    for f in con.execute("""SELECT * FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'
                             AND tarea_reemplazada=? ORDER BY id DESC""", (tarea_id,)).fetchall():
        if de_su_dia(con, f):
            return f
    return None


def _retirar_aceptada(c, f, persona_id, nueva_id, nota=None, por_que=None):
    """ESPEC §23.5: la reserva aceptada queda sin efecto (no se duplica). Se deshace lo que hizo en el plan:
    - de la bolsa: sale del plan (vuelve a la bolsa) y se borra su compromiso de ese día;
    - del plan adelantada: vuelve a su fecha y a su compromiso original.
    En cambios_programa queda «rechazado» con la nota «Cambiada por el jefe de terreno: …», así el CSV y el XML (que
    exportan las aceptadas) traen una sola reserva para ese día."""
    rid, fecha, original = f["tarea_id"], f["fecha_objetivo"], f["tarea_reemplazada"]
    quien = rol_de(c, persona_id)
    if nota is None and (f["nota_decision"] or "").startswith(NOTA_JUNTAR_PREFIJO):
        # last_planner R8 menor 12: deshacer lo que se juntó («Júntalas» y después otra decisión) es un reacomodo, no
        # una reserva cambiada por otra: queda «sin efecto» (VENCIDA), igual que la que ya no hace falta.
        destino = "vuelve a la bolsa" if f["campo"] == "alta" else "vuelve a su día"
        nota = VENCIDA + f"reacomodo de «Júntalas»: el jefe de terreno cambió lo que se junta el {_fecha_txt(fecha)}; " \
                         f"{rid} {destino}."
        por_que = por_que or f"{quien.lower()} cambió lo que se junta ese día"
    por_que = por_que or f"{quien.lower()} eligió {nueva_id} como reserva de {original} el {_fecha_txt(fecha)}"
    c.execute("""UPDATE cambios_programa SET estado='rechazado', decidido_por=?, decidido_en=?, nota_decision=?
                  WHERE id=?""", (persona_id, ahora(c), nota or CAMBIADA + f"eligió {nueva_id} en lugar de {rid}.",
                                  f["id"]))
    c.execute("DELETE FROM compromisos WHERE tarea_id=? AND fecha=? AND cambio_id=?", (rid, fecha, f["id"]))
    if original:
        # erp_msproject R8 menor 1: el compromiso de la tarea que cubría deja de apuntar a la reserva retirada (si después
        # se acepta otra, _aplicar_reserva lo apunta a esa). Sigue «no cumplida» con su causa: la tarea sigue bloqueada.
        c.execute("""UPDATE compromisos SET cambio_id=NULL, detalle=REPLACE(detalle, ?, '')
                      WHERE tarea_id=? AND fecha=? AND cambio_id=?""",
                  (f" La cuadrilla toma {rid}.", original, fecha, f["id"]))
    if f["campo"] == "alta":
        # vuelve a la bolsa: la tarea sale del plan. Su historia queda en cambios_programa y en la bitácora; los
        # mensajes que la nombraban quedan atados a la tarea que cubría.
        c.execute("UPDATE mensajes SET tarea_id=? WHERE tarea_id=?", (original, rid))
        c.execute("DELETE FROM eventos_tarea WHERE tarea_id=?", (rid,))
        c.execute("DELETE FROM tareas WHERE id=?", (rid,))
    else:
        t = c.execute("SELECT * FROM tareas WHERE id=?", (rid,)).fetchone()
        antes = (f["valor_anterior"] or "")[:10]
        if t and antes:
            dur = _dias(t["fecha_inicio"], t["fecha_fin"])
            c.execute("UPDATE tareas SET fecha_inicio=?, fecha_fin=? WHERE id=?", (antes, sumar_dias(antes, dur), rid))
            c.execute("""UPDATE compromisos SET estado='comprometida', detalle=NULL, cerrado_por=NULL, cerrado_en=NULL
                          WHERE tarea_id=? AND fecha=? AND estado='reprogramada'""", (rid, sumar_dias(antes, dur)))
            _evento(c, rid, f"Vuelve a su día ({_fecha_txt(antes)}): {por_que}.", persona_id, cambio_id=f["id"])
    _evento(c, original, f"Reserva del {_fecha_txt(fecha)}: {rid} queda sin efecto; {por_que}.", persona_id,
            tipo="reserva", cambio_id=f["id"])


def sin_efecto_por_liberacion(con, tarea_id, persona_id=None, avisar=False):
    """arquitectura R7 menor 4: el jefe de terreno levantó el bloqueo de una tarea que ya tenía su reserva aceptada.
    La cuadrilla vuelve a su tarea (así lo arma el plan de las 07:00) y la reserva queda sin efecto, igual que una
    propuesta que ya no hace falta: en cambios_programa «rechazado» con la nota «Vencida: ya no hace falta: …» (la vista
    y el ensayo la cuentan como «sin efecto», no como un «no» de una persona), fuera de las HH protegidas, del CSV y del
    XML; la reserva vuelve a la bolsa o a su día; y el compromiso de la tarea liberada vuelve a «comprometida».
    Si la reserva ya partió o ya se hizo, o la tarea sigue con una restricción abierta, no se toca nada.
    Devuelve el texto para el capataz («La reserva … quedó sin efecto…») o None. avisar=True se lo manda."""
    from .herramientas import notificar
    from .reserva import terminada
    with abrir(con) as c:
        f = aceptada_de(c, tarea_id)
        t = c.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not f or not t or t[0] not in ("liberada", "en_ejecucion", "cumplida"):
            return None
        if c.execute("""SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')""",
                     (tarea_id,)).fetchone():
            return None
        hoy = fecha_hoy(c)
        if terminada(c, f["tarea_id"]) or f["fecha_objetivo"] < hoy or (
                f["fecha_objetivo"] == hoy and ahora(c)[11:16] >= "08:00"):
            return None
        persona_id = persona_id or _jefe_terreno(c)
        rid, fecha = f["tarea_id"], f["fecha_objetivo"]
        reserva_txt = describir_candidata(c, rid)
        c.execute("SAVEPOINT sin_efecto_liberacion")
        try:
            # primero el compromiso de la tarea liberada vuelve a «comprometida» (lo ubica su cambio_id, que
            # _retirar_aceptada suelta después)
            c.execute("""UPDATE compromisos SET estado='comprometida', causa=NULL, detalle=NULL, cerrado_por=NULL,
                                cerrado_en=NULL, origen_causa=NULL
                          WHERE tarea_id=? AND fecha=? AND cambio_id=? AND estado='no_cumplida'""",
                      (tarea_id, fecha, f["id"]))
            _retirar_aceptada(c, f, persona_id, None,
                              nota=VENCIDA + f"ya no hace falta: se levantó el bloqueo de {tarea_id} "
                                             f"({avisos.descripcion(c, tarea_id)}) y la cuadrilla vuelve a su tarea.",
                              por_que=f"se levantó el bloqueo de {tarea_id} y la cuadrilla vuelve a su tarea")
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone():
                c.execute("DELETE FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,))
        except Exception:
            c.execute("ROLLBACK TO sin_efecto_liberacion")
            c.execute("RELEASE sin_efecto_liberacion")
            raise
        c.execute("RELEASE sin_efecto_liberacion")
        # R8b (coordinador y CONSULTAS): quien levantó el bloqueo ya nombra la tarea, el día y «levantó el bloqueo» en su
        # frase (consultas._levantar); lo que se devuelve es solo lo que cambia para la cuadrilla, sin repetir nada.
        # Con avisar=True (sin esa frase) el aviso va completo.
        texto = avisos.de(f"La reserva que tenías para ese día, {reserva_txt}, queda sin efecto: la cuadrilla vuelve a "
                          "su tarea.")
        if avisar:
            texto = avisos.de(f"{_mayus(avisos.descripcion(c, tarea_id))} ({tarea_id}) ya puede partir "
                              f"{textos.cuando(fecha, hoy)}: la reserva que tenías, {reserva_txt}, queda sin efecto y la "
                              "cuadrilla vuelve a su tarea.")
            try:
                notificar(_capataz_de(c, tarea_id), texto, tarea_id=tarea_id,
                          clave=f"reserva_sin_efecto_liberada:{tarea_id}:{rid}", con=c)
            except ValueError:
                pass
        return texto


def opciones_para_cambiar(con, tarea_id):
    """Para la vista (botón «Cambiar reserva») y para WhatsApp («cambia la reserva del cielo del 302»): qué otras
    reservas pasarían la receta si la aceptada quedara sin efecto. No cambia nada (se prueba y se deshace).
    Devuelve {actual, opciones: [{id, descripcion}], texto}."""
    from . import reserva as rsv
    with abrir(con) as c:
        previa = aceptada_de(c, tarea_id) or (c.execute("SELECT * FROM cambios_programa WHERE id=?",
                                                         (_pendiente_de(c, tarea_id),)).fetchone()
                                              if _pendiente_de(c, tarea_id) else None)
        actual = previa["tarea_id"] if previa else None
        c.execute("SAVEPOINT opciones_reserva")
        try:
            if previa and previa["estado"] == "aceptado":
                _retirar_aceptada(c, previa, _jefe_terreno(c), "otra")
            vigentes, _ = rsv._previas_y_rechazos(c)
            excluir = {k: v for v, k in vigentes.items() if v != tarea_id}
            e = rsv.embudo(c, tarea_id, None, excluir)
            ids = [x for x in e["pasan"] if x != actual]
            opciones = [{"id": x, "descripcion": describir_candidata(c, x)} for x in ids]
        finally:
            c.execute("ROLLBACK TO opciones_reserva")
            c.execute("RELEASE opciones_reserva")
        desc = f"{avisos.descripcion(c, tarea_id)} ({tarea_id})"
        if not opciones:
            texto = (f"Para {desc} no hay otra reserva que pase la receta ese día"
                     + (f": sigue {describir_candidata(c, actual)}." if actual else "."))
        else:
            texto = (f"Para {desc}" + (f" va {describir_candidata(c, actual)}" if actual else "") + ". Puedo cambiarla por: "
                     + "; ".join(o["descripcion"] for o in opciones)
                     + f". Dime «cámbiala por {opciones[0]['id']}» y queda a tu nombre.")
        return {"actual": actual, "opciones": opciones, "texto": texto}


def cambiar_reserva(con, tarea_id, reserva_id, persona=None, avisar=True):
    """El jefe de terreno elige otra candidata; queda aceptada a su nombre (ESPEC §8, §20 y §23.5).

    Si ya había una reserva aceptada para esa tarea, queda sin efecto (`_retirar_aceptada`): nunca dos reservas para
    la misma cuadrilla y el mismo día, ni dos tareas movidas en el paquete de cambios. La nueva tiene que pasar la
    receta; si no pasa, no se cambia nada. Un solo aviso al capataz (avisar=True). Devuelve el resumen y
    `texto_jt`, la respuesta para el jefe de terreno."""
    from . import reserva as rsv
    from .herramientas import notificar
    with abrir(con) as c:
        sincronizar_propuestas(c)
        persona = persona or _jefe_terreno(c)
        p = c.execute("SELECT rol FROM personas WHERE id=?", (persona,)).fetchone()
        if not p or p[0] != "jefe_terreno":                      # erp R5 #3: el jefe de obra tampoco
            raise PermissionError("Cambiar la reserva lo hace el jefe de terreno.")
        previa = aceptada_de(c, tarea_id)
        if previa and previa["tarea_id"] == reserva_id:
            return {**_resumen_reserva(c, previa["id"]), "accion": "ya_era_esa",
                    "texto_jt": f"{_mayus(describir_candidata(c, reserva_id))} ya es la reserva aceptada para "
                                f"{avisos.descripcion(c, tarea_id)} ({tarea_id}). No cambié nada."}
        if previa:
            from .reserva import terminada
            if terminada(c, previa["tarea_id"]) or previa["fecha_objetivo"] < fecha_hoy(c) or (
                    previa["fecha_objetivo"] == fecha_hoy(c) and ahora(c)[11:16] >= "08:00"):
                raise ValueError(f"La reserva {previa['tarea_id']} ya partió o ya se hizo: no se cambia.")
        c.execute("SAVEPOINT cambiar_reserva")
        try:
            if previa:
                _retirar_aceptada(c, previa, persona, reserva_id)
            cid = _pendiente_de(c, tarea_id)
            if cid:
                rechazar(c, cid, persona, f"Cambiada por {reserva_id}")
            vigentes, rechazadas = rsv._previas_y_rechazos(c)
            excluir = {k: v for v, k in vigentes.items() if v != tarea_id}
            e = rsv.embudo(c, tarea_id, None, excluir)
            if reserva_id not in e["pasan"]:
                cand = next((x for x in e["candidatas"] if x["id"] == reserva_id), None)
                motivo = (cand["descarte"]["valor"] if cand and cand.get("descarte") else
                          "no es de la misma cuadrilla o no está en la bolsa")
                raise ValueError(f"{reserva_id} no pasa la receta para {tarea_id}: {motivo}. No cambié nada.")
            nuevo = proponer_reserva(c, tarea_id, reserva_id, embudo=e, propuesto_por=persona)
            c.execute("UPDATE cambios_programa SET motivo=? WHERE id=?",
                      (f"Reserva para {tarea_id} ({avisos.descripcion(c, tarea_id)}), elegida por el jefe de terreno"
                       + (f" en lugar de {previa['tarea_id']}" if previa else "") + ".", nuevo))
            salida = aceptar(c, nuevo, persona, "Elegida por el jefe de terreno")
            _sincronizar_propuesta(c, tarea_id, reserva_id, "aceptada", persona)
        except Exception:
            c.execute("ROLLBACK TO cambiar_reserva")
            c.execute("RELEASE cambiar_reserva")
            raise
        c.execute("RELEASE cambiar_reserva")
        fecha = _fila(c, nuevo)["fecha_objetivo"]
        nueva_txt, antes_txt = describir_candidata(c, reserva_id), (describir_candidata(c, previa["tarea_id"])
                                                                    if previa else None)
        aviso = avisos.de(f"El jefe de terreno cambió la reserva: {textos.cuando(fecha, fecha_hoy(c))} la cuadrilla hace "
                          f"{nueva_txt}" + (f" en lugar de {antes_txt}" if antes_txt else "")
                          + f" (cubre {avisos.descripcion(c, tarea_id)}). Queda en el plan.")
        if avisar:
            try:
                notificar(_capataz_de(c, tarea_id), aviso, tarea_id=tarea_id,
                          clave=f"reserva_cambiada:{tarea_id}:{reserva_id}", con=c)
            except ValueError:
                pass
        try:
            from . import bitacora
            bitacora.anotar(c, "cambio", f"Reserva cambiada: {tarea_id} → {reserva_id}",
                            (f"{previa['tarea_id']} queda sin efecto. " if previa else "") + "Decidió el jefe de terreno.",
                            "El jefe de terreno puede cambiar una reserva ya aceptada (ESPEC §23.5).", [persona])
        except Exception:
            pass
        texto_jt = (f"Listo: {textos.cuando(fecha, fecha_hoy(c))} la cuadrilla hace {nueva_txt}"
                    + (f"; {antes_txt} queda sin efecto" if antes_txt else "")
                    + ". Avisé a su capataz y quedó en el paquete de cambios al programa.")
        return {**_resumen_reserva(c, nuevo), **salida, "accion": "cambiada",
                "anterior": previa["tarea_id"] if previa else None, "aviso_capataz": aviso, "texto_jt": texto_jt}


def rechazar_reserva(con, tarea_id, persona=None):
    """«Prefiero esperar»: la cuadrilla no toma reserva. Queda anotado; el jefe de terreno lo ve en la lista."""
    with abrir(con) as c:
        sincronizar_propuestas(c)
        persona = persona or _capataz_de(c, tarea_id)
        cid = _pendiente_de(c, tarea_id)
        if not cid:
            raise ValueError(f"No hay una reserva propuesta para {tarea_id}.")
        salida = rechazar(c, cid, persona, "Prefiere esperar")
        _sincronizar_propuesta(c, tarea_id, _fila(c, cid)["tarea_id"], "rechazada", persona)
        return {**_resumen_reserva(c, cid), **salida}


def reprogramar(con, tarea_id, fecha, persona=None, motivo=None):
    """Propone mover la tarea; queda pendiente hasta que el jefe de terreno la apruebe."""
    with abrir(con) as c:
        persona = persona or "agente"
        if not motivo:
            sugerida, descartes = sugerir_fecha(c, tarea_id)
            quien = rol_de(c, persona) if persona != "agente" else "agente"
            if not quien[1:2].isupper():                            # «Jefe de terreno» → «el jefe de terreno»
                quien = quien[0].lower() + quien[1:]
            pidio = f"El {quien} pidió moverla al {_fecha_txt(fecha)}."
            falla = revisar_dia(c, tarea_id, fecha) if fecha != sugerida else None
            inicio = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()
            if fecha != sugerida and falla is None:
                # verif R7 last_planner menor 6: un día que pasa la receta aunque no sea el primero (p. ej. adelantarla)
                motivo = (f"{pidio} Ese día pasa la receta"
                          + (" (se adelanta dentro del plan)" if inicio and fecha < inicio[0] else "")
                          + ". Decide el jefe de terreno.")
            elif sugerida:
                if fecha != sugerida and not any(d.startswith(textos.nombre_dia(fecha) + ":") for d in descartes):
                    pidio += f" Ese día no pasa la receta: {falla}."
                motivo = (("" if sugerida == fecha else pidio + " ")
                          + f"Fecha que sugirió el agente: {_fecha_txt(sugerida)}, el primer día en que pasa la receta."
                          + (f" Días descartados: {'; '.join(_para_oficina(descartes))}." if descartes else "")
                          + " Decide el jefe de terreno.")
            else:
                # erp R7 menor 5: un motivo para oficina técnica (quién pidió, qué revisó la receta y qué falta), no el
                # diálogo con el jefe de terreno («se pregunta», «Conviene esperar…»)
                motivo = f"{pidio} {_revision_sin_fecha(descartes)} Decide el jefe de terreno."
        cid = proponer_reprogramacion(c, tarea_id, fecha, motivo, persona)
        return {"cambio": cid, "tarea_id": tarea_id, "fecha": fecha, "estado": "propuesto", "decide": "Jefe de terreno"}


# ================================================================ erp R4 #5: la orden de texto del jefe de terreno
BOTONES_APROBAR = ["Aprobar el cambio", "No, déjalo"]


def se_puede_mover(con, tarea_id, fecha=None):
    """erp R5 menor 1, para CONVERSACION: «¿se puede mover T-017 al viernes?» es una pregunta, no una orden. Contesta
    con la misma regla que la revisión (`sugerir_fecha`) y no crea ninguna propuesta. Devuelve {texto, sugerida, pasa}."""
    with abrir(con) as c:
        desc = f"{avisos.descripcion(c, tarea_id)} ({tarea_id})"
        if fecha:
            try:
                validar_fecha(c, fecha)
            except ValueError as exc:
                return {"texto": str(exc), "sugerida": None, "pasa": False}
        sugerida, descartes = sugerir_fecha(c, tarea_id)
        # verif R7 last_planner menor 6: el día pedido se revisa con la misma receta aunque `sugerir_fecha` no lo haya
        # mirado (un día antes de su fecha actual, para adelantarla, o uno después del primero que pasa)
        falla = revisar_dia(c, tarea_id, fecha) if fecha and fecha != sugerida else None
        if fecha and fecha != sugerida and falla is None:
            inicio = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()[0]
            texto = (f"Sí: el {_fecha_txt(fecha)} {desc} pasa la receta"
                     + (f" (hoy está para el {_fecha_txt(inicio)}: se adelanta)" if fecha < inicio else "") + ".")
            return {"texto": texto + " Si quieres moverla, dime «muévela al " + textos.nombre_dia(fecha)
                    + "» y te dejo el botón para aprobar.", "sugerida": sugerida, "pasa": True}
        if not sugerida:
            return {"texto": f"Para {desc}: {texto_sin_fecha(descartes)}", "sugerida": None, "pasa": False}
        if fecha and fecha != sugerida:
            texto = (f"El {_fecha_txt(fecha)} no pasa la receta ({falla})"
                     + f". El primer día en que pasa es el {_fecha_txt(sugerida)}.")
        else:
            texto = f"Sí: el {_fecha_txt(sugerida)} es el primer día en que {desc} pasa la receta."
        return {"texto": texto + " Si quieres moverla, dime «muévela al " + textos.nombre_dia(sugerida)
                + "» y te dejo el botón para aprobar.", "sugerida": sugerida, "pasa": fecha in (None, sugerida)}


def reprogramar_por_mensaje(con, tarea_id, fecha=None, persona=None, enviar=True):
    """Para CONVERSACION: «mueve el cielo del 302 al viernes», «reprograma T-017», «¿se puede mover T-023 al jueves?».

    - Sin fecha: se usa la que sugiere el agente (`sugerir_fecha`). Si no hay día que pase la receta, no se crea nada
      y se dice por qué (`texto_sin_fecha`).
    - Con fecha: se valida (día hábil futuro). Si ese día no pasa la receta, se dice cuál sí y se propone igual lo que
      pidió el jefe de terreno: él decide.
    - Crea la reprogramación «propuesta» y le manda al jefe de terreno los botones «Aprobar el cambio» / «No, déjalo»
      con la clave `aprobar_cambio:{cambio}` (respuesta: `responder_aprobacion`).
    Devuelve {accion, cambio, texto, botones, clave}.
    """
    from .herramientas import notificar
    with abrir(con) as c:
        persona = persona or _jefe_terreno(c)
        desc = f"{avisos.descripcion(c, tarea_id)} ({tarea_id})"
        rol = c.execute("SELECT rol FROM personas WHERE id=?", (persona,)).fetchone()
        if not rol or rol[0] not in DECIDEN["reprogramacion"]:        # §15.1: nadie actúa por encima del JT
            # verif R8 arquitectura menor 1: lo que se le dice es lo que pasa. El pedido le llega al jefe de terreno
            # (con la orden que puede escribir para que yo le proponga la fecha); aquí no se crea ninguna propuesta.
            jt = _jefe_terreno(c)
            cuando = f" al {_fecha_txt(fecha)}" if fecha else ""
            texto = avisos.de(f"Mover {desc} lo decide el jefe de terreno: le dejé tu pedido y, si le parece, yo le "
                              "propongo la fecha y él la aprueba con un botón. No anoté nada.")
            if enviar:
                notificar(persona, texto, tarea_id=tarea_id, clave=f"reprogramar_sin_permiso:{tarea_id}:{ahora(c)}", con=c)
                if jt and jt != persona:
                    notificar(jt, avisos.de(f"{_mayus(rol_de(c, persona))} pidió mover {desc}{cuando}. Mover fechas lo "
                                            f"decides tú: si te parece, escríbeme «mueve {tarea_id}"
                                            + (f" al {textos.nombre_dia(fecha)}" if fecha else "")
                                            + "» y te dejo el botón para aprobar."),
                              tarea_id=tarea_id, clave=f"pedido_reprogramar:{persona}:{tarea_id}:{ahora(c)}", con=c)
            return {"accion": "sin_permiso", "cambio": None, "texto": texto, "botones": [], "clave": None}
        sugerida, descartes = sugerir_fecha(c, tarea_id)
        if not fecha and not sugerida:
            texto = avisos.de(f"Para {desc}: {texto_sin_fecha(descartes)}")
            if enviar:
                notificar(persona, texto, tarea_id=tarea_id, clave=f"reprogramar_sin_fecha:{tarea_id}:{ahora(c)}", con=c)
            return {"accion": "sin_fecha", "cambio": None, "texto": texto, "botones": [], "clave": None}
        fecha = fecha or sugerida
        try:
            validar_fecha(c, fecha)
        except ValueError as exc:
            texto = str(exc)
            if enviar:
                notificar(persona, texto, tarea_id=tarea_id, clave=f"reprogramar_fecha_mala:{tarea_id}:{ahora(c)}", con=c)
            return {"accion": "fecha_invalida", "cambio": None, "texto": texto, "botones": [], "clave": None}
        r = reprogramar(c, tarea_id, fecha, persona)
        falla = revisar_dia(c, tarea_id, fecha) if fecha != sugerida else None
        # arquitectura R7 menor 6: sin paréntesis anidados; la nota va como frase, no entre paréntesis
        if fecha == sugerida:
            nota = ": es el primer día en que pasa la receta."
        elif falla is None:                         # verif R7 last_planner menor 6: un día que sí pasa (p. ej. antes)
            inicio = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()[0]
            nota = ": ese día pasa la receta" + ("; se adelanta." if fecha < inicio else ".")
        elif sugerida:
            nota = f". Ojo: ese día no pasa la receta; el primero que pasa es el {_fecha_txt(sugerida)}."
        else:
            sf = texto_sin_fecha(descartes)
            nota = ". Ojo: " + sf[0].lower() + sf[1:]
        texto = avisos.de(f"Propuse mover {desc} al {_fecha_txt(fecha)}{nota} ¿Lo apruebas? Queda en el plan y en "
                          "el paquete de cambios al programa; en el programa oficial lo carga la oficina técnica.")
        clave = f"aprobar_cambio:{r['cambio']}"
        if enviar:
            notificar(persona, texto, tarea_id=tarea_id, botones=list(BOTONES_APROBAR), clave=clave, con=c,
                      inmediato=True)        # MOTOR-A R8: la propuesta que él mismo pidió no queda en la cola
        return {"accion": "propuesta", "cambio": r["cambio"], "texto": texto, "botones": list(BOTONES_APROBAR),
                "clave": clave, "fecha": fecha, "sugerida": sugerida}


def responder_aprobacion(con, persona_id, pregunta, texto=None, boton=None):
    """Respuesta del jefe de terreno a `aprobar_cambio:{cambio}`: aprobar, rechazar o repreguntar."""
    from .herramientas import notificar
    cid = pregunta["clave"].split(":")[1]
    t = (boton or texto or "").strip().lower()
    with abrir(con) as c:
        f = _fila(c, cid)
        if f["estado"] != "propuesto":
            notificar(persona_id, _ya_decidida_txt(c, f, "Ese cambio").replace("ya está aceptada", "ya está aprobado")
                      .replace("ya está rechazada", "ya está rechazado"), clave=f"aprobar_ya:{cid}:{ahora(c)}", con=c)
            return {"accion": "ya_decidido", "cambio": cid, "estado": f["estado"]}
        palabras = re.findall(r"\w+", t)
        if (t.startswith("no") or "déjalo" in t or "dejalo" in t or "no" in palabras[:3]
                or "rechaz" in t):                                       # «ya no», «mejor no»: primero lo negativo
            try:
                rechazar_cambio(c, cid, persona_id)
            except PermissionError:
                notificar(persona_id, "Ese cambio lo decide el jefe de terreno. No anoté nada.",
                          tarea_id=f["tarea_id"], clave=f"aprobar_sin_permiso:{cid}:{ahora(c)}", con=c)
                return {"accion": "sin_permiso", "cambio": cid}
            notificar(persona_id, "Anotado: no se mueve.", tarea_id=f["tarea_id"], clave=f"no_aprobado:{cid}", con=c)
            return {"accion": "rechazado", "cambio": cid}
        if t.startswith(("aprob", "sí", "si ", "si,", "dale", "ok", "ya", "muével", "muevel")) or t in ("si", "sí"):
            try:
                r = aceptar_cambio(c, cid, persona_id)
            except PermissionError:                                          # erp R5 #3: solo el jefe de terreno
                notificar(persona_id, "Ese cambio lo aprueba el jefe de terreno. No anoté nada.",
                          tarea_id=f["tarea_id"], clave=f"aprobar_sin_permiso:{cid}:{ahora(c)}", con=c)
                return {"accion": "sin_permiso", "cambio": cid}
            notificar(persona_id, avisos.de(f"Listo: {avisos.descripcion(c, f['tarea_id'])} ({f['tarea_id']}) pasa al "
                                            f"{_fecha_txt(f['valor_nuevo'])}. Avisé a su capataz."),
                      tarea_id=f["tarea_id"], clave=f"aprobado:{cid}", con=c)
            return {"accion": "aprobado", "cambio": cid, **{k: v for k, v in r.items() if k in ("estado", "avisado")}}
        notificar(persona_id, "¿Apruebas el cambio? Toca «Aprobar el cambio» o «No, déjalo».", tarea_id=f["tarea_id"],
                  botones=list(BOTONES_APROBAR), clave=f"aprobar_cambio:{cid}", con=c)
        return {"accion": "repregunta", "cambio": cid}


# ================================================================ §17.7: ninguna cuadrilla sin carga
BOTONES_BOLSA = ["Sí, la tomo", "No, gracias"]


def proponer_bolsa_sin_carga(con, fecha, enviar=True):
    """Corte de las 19:30 (ESPEC §17.7): a la cuadrilla con menos de media jornada de carga mañana se le propone trabajo
    de la bolsa con la misma regla de reserva. Queda como cambio «propuesto» (origen reserva, sin tarea reemplazada) y
    se le manda al capataz con botones. Lo decide el capataz; el jefe de terreno puede cambiarlo. Idempotente."""
    from . import reserva
    from .herramientas import notificar
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        vigentes, _ = reserva._previas_y_rechazos(c)
        tomadas = {cid: otra for otra, cid in vigentes.items()}           # evaluar antepone «ya propuesta para»
        for f in c.execute("SELECT tarea_id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada IS NULL "
                           "AND estado IN ('propuesto','aceptado')"):
            tomadas.setdefault(f[0], "una cuadrilla sin carga")
        salida = []
        for x in reserva.cuadrillas_sin_carga(c, fecha):
            rechazadas = {f[0] for f in c.execute(
                """SELECT tarea_id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada IS NULL
                    AND fecha_objetivo=? AND estado='rechazado'""", (fecha,))}
            ya = c.execute("""SELECT id, tarea_id FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada IS NULL
                               AND fecha_objetivo=? AND estado IN ('propuesto','aceptado')
                               AND tarea_id IN (SELECT id FROM tareas_reserva WHERE cuadrilla_id=?)""",
                           (fecha, x["cuadrilla_id"])).fetchone()
            if ya:      # ya propuesta (por el corte o por un paso anterior): se informa igual, con su embudo
                b = reserva.bolsa_para_cuadrilla(c, x["cuadrilla_id"], fecha,
                                                 {k: v for k, v in tomadas.items() if k != ya[1]})
                salida.append({**x, "cambio": ya[0], "propuesta": ya[1], "nuevo": False, "bolsa": b})
                continue
            excluir = {**tomadas, **{r: "rechazada por el capataz" for r in rechazadas}}
            b = reserva.bolsa_para_cuadrilla(c, x["cuadrilla_id"], fecha, excluir)
            if not b["propuesta_id"]:
                salida.append({**x, "cambio": None, "propuesta": None, "nuevo": False, "bolsa": b})
                continue
            cand = next(k for k in b["candidatas"] if k["id"] == b["propuesta_id"])
            en_programa = _comienzo_programa(c, cand["id"])
            carga_txt = (f"tiene {textos.numero(x['jornadas'])} jornada de carga" if x["jornadas"] else "no tiene carga")
            motivo = (f"La cuadrilla de {b['cuadrilla'].lower()} {carga_txt} el {_fecha_txt(fecha)} "
                      f"(menos de media jornada). {b['explicacion']}")
            cid = proponer(c, cand["id"], "alta", fecha, motivo, "reserva", "agente",
                           f"{en_programa} (bolsa de reservas; fecha del programa)" if en_programa else
                           "sin fecha (bolsa de reservas)", None, fecha, "capataz")
            texto = avisos.de(
                f"{textos.cuando(fecha, hoy).capitalize()} tu cuadrilla tiene "
                + ("solo " + ", ".join(avisos.descripcion(c, t['id']) for t in x["tareas"]) if x["tareas"] else "el día libre")
                + f": no alcanza a media jornada. {b['explicacion']} Son {textos.numero(cand['cantidad'])} {cand['unidad']}, "
                + f"{reserva._jornada_txt(cand['jornadas'])}. Tú decides.")
            if enviar:
                # la tarea de la bolsa todavía no está en el plan: el mensaje no se ata a una tarea
                notificar(b["capataz_id"], texto, botones=list(BOTONES_BOLSA), clave=f"bolsa:{cid}:{hoy}", con=c)
            salida.append({**x, "cambio": cid, "propuesta": cand["id"], "nuevo": True, "texto": texto, "bolsa": b})
        return salida


def responder_bolsa(con, persona_id, pregunta, texto=None, boton=None):
    """Respuesta del capataz a la propuesta de la bolsa (clave `bolsa:{cambio}:{fecha}`): «Sí, la tomo» la acepta y entra
    al plan de mañana; «No, gracias» la rechaza (queda anotado; el jefe de terreno lo ve). Otra cosa: se repregunta."""
    from .herramientas import notificar
    with abrir(con) as c:
        cid = (pregunta["clave"] or "").split(":")[1]
        f = _fila(c, cid)
        t = (boton or texto or "").strip().lower()
        si = t.startswith(("sí", "si")) or t in ("dale", "ok", "ya", "sipo", "sí po", "👍") or "la tomo" in t
        no = t.startswith("no") or "gracias" in t and not si
        desc = describir_candidata(c, f["tarea_id"])
        if f["estado"] != "propuesto":
            notificar(persona_id, _ya_decidida_txt(c, f, "Esa propuesta"), clave=f"bolsa_ya:{cid}:{ahora(c)}", con=c)
            return {"accion": "ya_decidida", "cambio": cid, "estado": f["estado"]}
        if si:
            aceptar(c, cid, persona_id)
            notificar(persona_id, f"Anotado: {textos.cuando(f['fecha_objetivo'], fecha_hoy(c))} tu cuadrilla hace {desc}.",
                      tarea_id=f["tarea_id"], clave=f"bolsa_ok:{cid}", con=c)
            return {"accion": "bolsa_aceptada", "cambio": cid, "tarea": f["tarea_id"]}
        if no:
            rechazar(c, cid, persona_id, "No la toma")
            notificar(persona_id, "Anotado: no la tomas. Se lo cuento al jefe de terreno en el corte.",
                      clave=f"bolsa_no:{cid}", con=c)
            return {"accion": "bolsa_rechazada", "cambio": cid}
        notificar(persona_id, f"¿Tomas {desc}? Toca «Sí, la tomo» o «No, gracias».",
                  botones=list(BOTONES_BOLSA), clave=f"bolsa:{cid}:{ahora(c)}", con=c)
        return {"accion": "repregunta", "cambio": cid}


def describir_candidata(c, candidata_id):
    from . import reserva
    try:
        return reserva.describir(c, candidata_id)
    except ValueError:
        return candidata_id


def _rondas():
    try:
        from . import rondas
        return rondas
    except ImportError:
        return None


def aceptar_cambio(con, cambio_id, persona=None):
    """El botón «Aprobar» de la vista (por defecto, el jefe de terreno).

    Una reserva pasa por el mismo camino que el botón de WhatsApp (`rondas.aceptar_reserva`): avisa al capataz, deja la
    propuesta sincronizada y no repite si ya estaba aceptada. Una reprogramación la decide el jefe de terreno (§15.12):
    se le avisa al capataz de la cuadrilla y queda en la bitácora.
    """
    with abrir(con) as c:
        persona = persona or _jefe_terreno(c)
        f = _fila(c, cambio_id)
        rondas = _rondas()
        if f["origen"] == "reserva" and rondas and f["tarea_reemplazada"]:
            if f["estado"] != "propuesto":
                return {"cambio": cambio_id, "estado": f["estado"], "accion": "ya_decidido",
                        "mensaje": _ya_decidida_txt(c, f)}
            return rondas.aceptar_reserva(c, f["tarea_reemplazada"], persona, reserva_id=f["tarea_id"], cambio_id=cambio_id)
        r = aceptar(c, cambio_id, persona)
        if f["campo"] == "fecha_inicio" and f["origen"] != "reserva":
            r["avisado"] = _avisar_reprogramacion(c, f, persona)
        return r


def reserva_sin_efecto(con, tarea_id):
    """erp R4 #3: si el jefe de terreno movió la tarea después de que se le propuso una reserva al capataz, la reserva
    ya no aplica. Devuelve el texto para el capataz («Esa reserva quedó sin efecto: …») o None si la reserva sigue
    vigente. Una reserva que el capataz ya aceptó antes del cambio no queda sin efecto: sigue en su día."""
    with abrir(con) as c:
        f = c.execute("""SELECT * FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada=?
                          ORDER BY id DESC LIMIT 1""", (tarea_id,)).fetchone()
        t = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not f or not t or f["estado"] == "aceptado" or not f["fecha_objetivo"]:
            return None
        if t[0] == f["fecha_objetivo"]:
            return None
        mov = c.execute("""SELECT decidido_por FROM cambios_programa WHERE tarea_id=? AND campo='fecha_inicio'
                            AND origen!='reserva' AND estado='aceptado' ORDER BY id DESC LIMIT 1""", (tarea_id,)).fetchone()
        quien = rol_de(c, mov[0]) if mov and mov[0] else "Jefe de terreno"
        quien = quien[:1].lower() + quien[1:]
        return avisos.de(f"Esa reserva quedó sin efecto: el {quien} movió {avisos.descripcion(c, tarea_id)} ({tarea_id}) "
                         f"al {_fecha_txt(t[0])}. Para ese día te aviso a las 19:30 de la víspera qué parte.")


def _avisar_reprogramacion(c, f, persona):
    """Al capataz de la cuadrilla: qué tarea se movió, a qué día y quién lo decidió. Y una línea en la bitácora."""
    from .herramientas import notificar
    try:
        cap = _capataz_de(c, f["tarea_id"])
    except ValueError:
        return None
    nueva = f["valor_nuevo"]
    quien = rol_de(c, persona)
    desc = avisos.descripcion(c, f["tarea_id"])
    reserva = c.execute("""SELECT tarea_id, fecha_objetivo FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'
                            AND tarea_reemplazada=? ORDER BY id DESC""", (f["tarea_id"],)).fetchone()
    extra = ""
    if reserva:
        from .reserva import terminada
        hecha = terminada(c, reserva[0]) or (reserva[1] and reserva[1] < fecha_hoy(c))
        dia_r = f" el {_fecha_txt(reserva[1])}" if reserva[1] else ""
        extra = (f" Tu reserva aceptada, {_descripcion(c, reserva[0])}, ya se hizo{dia_r}: no se traslada." if hecha else
                 f" Tu reserva aceptada, {_descripcion(c, reserva[0])}, sigue en pie"
                 + (f" para el {_fecha_txt(reserva[1])}" if reserva[1] else "") + ": no se traslada al día nuevo.")
    sujeto = f"El {quien[0].lower()}{quien[1:]}" if quien.startswith(("Jefe", "Capataz")) else quien
    texto = avisos.de(f"{sujeto} movió {desc} ({f['tarea_id']}) al {_fecha_txt(nueva)}.{extra} Queda en el plan y en "
                      "el paquete de cambios al programa.")
    mid = notificar(cap, texto, tarea_id=f["tarea_id"], clave=f"reprogramada:{f['tarea_id']}:{f['id']}", con=c)
    try:
        from . import bitacora
        bitacora.anotar(c, "cambio", f"Reprogramación aceptada: {f['tarea_id']} al {_fecha_txt(nueva)}",
                        f"Decidió {quien.lower()}. Avisé a {rol_de(c, cap).lower()}.",
                        "Reprogramar lo decide el jefe de terreno; el agente lo propone y avisa.", [persona, cap])
    except Exception:          # la bitácora es de MOTOR-A: si cambia su firma, el aviso igual salió
        pass
    return mid


def rechazar_cambio(con, cambio_id, persona=None):
    with abrir(con) as c:
        persona = persona or _jefe_terreno(c)
        f = _fila(c, cambio_id)
        rondas = _rondas()
        if f["origen"] == "reserva" and rondas and f["tarea_reemplazada"] and f["estado"] == "propuesto":
            return rondas.rechazar_reserva(c, f["tarea_reemplazada"], persona, cambio_id=cambio_id)
        return rechazar(c, cambio_id, persona)


def exportar_cambios(con, formato="csv"):
    """{archivo, contenido} para descargar desde la vista. CSV con BOM para Excel; XML MSPDI para MS Project."""
    if formato == "csv":
        datos = exportar_csv(con)
        return {"archivo": "cambios_programa.csv", "contenido": datos.decode("utf-8-sig"), "bom": True,
                "tipo": "text/csv; charset=utf-8"}
    if formato == "xml":
        return {"archivo": "cambios_programa.xml", "contenido": exportar_mspdi(con), "tipo": "application/xml"}
    raise ValueError("formato: csv o xml")


def para_la_vista(con):
    """Clave `cambios_programa` del estado de la vista (CONTRATO_VISTA §2.13)."""
    try:
        sincronizar_propuestas(con)
        vencer_propuestas(con)
    except Exception:
        pass
    filas = listar(con)
    return {
        # Forma corta para la tabla de la vista: una fila por cambio, con el rol que lo aprobó (nunca un nombre).
        "filas": [{"id": f["id"], "hora": f["decidido_en"] or f["propuesto_en"], "tarea_id": f["tarea_id"],
                   "reemplaza_a": f["tarea_reemplazada"], "campo": f["campo"], "valor_anterior": f["valor_anterior"],
                   "valor_nuevo": f["valor_nuevo"], "motivo": f["motivo"], "origen": f["origen"],
                   "aprobado_por": f["decidido_por_rol"], "estado": f["estado"], "descripcion": f.get("descripcion")}
                  for f in filas],
        "propuestas": [f for f in filas if f["estado"] == "propuesto"],
        "pendientes": [f for f in filas if f["estado"] == "propuesto"],
        "aceptados": [f for f in filas if f["estado"] == "aceptado"],
        "rechazados": [f for f in filas if f["estado"] == "rechazado"],
        "vencidos": [f for f in filas if f["estado"] == "rechazado" and (f.get("nota_decision") or "").startswith(VENCIDA)],
        "exportables": sum(f["estado"] == "aceptado" for f in filas),
        "quien_decide": {"reserva": "Capataz de la cuadrilla; el jefe de terreno puede cambiarla",
                         "reprogramacion": "Jefe de terreno", "otro": "Jefe de terreno"},
        "se_refleja_en": ["Plan de mañana de Cancha Lista", "Registro del Last Planner (PPC)",
                          "Paquete para el programa (CSV y XML de MS Project)", "Bitácora de la tarea"],
        "nunca": ["Escribir en el ERP (compras, stock, pagos)", "Escribir en el programa oficial (MS Project, Primavera)",
                  "Reasignar cuadrillas por su cuenta"],
    }


# ================================================================ consultas
def listar(con=None, estado=None, origen=None):
    with abrir(con) as c:
        sql, args = "SELECT * FROM cambios_programa WHERE 1=1", []
        if estado:
            sql += " AND estado=?"
            args.append(estado)
        if origen:
            sql += " AND origen=?"
            args.append(origen)
        filas = []
        for f in c.execute(sql + " ORDER BY id", args):
            d = dict(f)
            d["propuesto_por_rol"] = rol_de(c, d["propuesto_por"])
            d["decidido_por_rol"] = rol_de(c, d["decidido_por"]) if d["decidido_por"] else None
            d["descripcion"] = _descripcion(c, d["tarea_id"])
            filas.append(d)
        return filas


def reservas_aceptadas(con=None, fecha=None):
    """{tarea_bloqueada: tarea_que_toma_la_cuadrilla} de las reservas aceptadas (para el corte de las 19:30 y las 07:00)."""
    with abrir(con) as c:
        sql = "SELECT tarea_reemplazada, tarea_id FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'"
        args = []
        if fecha:
            sql += " AND fecha_objetivo=?"
            args.append(fecha)
        return {r[0]: r[1] for r in c.execute(sql + " ORDER BY id", args)}


def _descripcion(con, tarea_id):
    try:
        from .reserva import describir
        return describir(con, tarea_id)
    except (ValueError, TypeError):
        return tarea_id


# ================================================================ exportar (no se escribe en ningún sistema externo)
COLUMNAS_CSV = ("Cambio", "Tarea", "Descripción", "Campo", "Valor anterior", "Valor nuevo", "Motivo", "Origen",
                "Reemplaza a", "Propuesto por", "Propuesto en", "Estado", "Decidido por", "Decidido en")


def _motivo_oficina(motivo):
    """El motivo tal como lo lee oficina técnica (en tercera persona, no como se le habló al capataz)."""
    return (motivo or "").replace("Te propongo", "Se propuso").replace("es de tu plan (adelantas la del",
                                                                        "es del plan de la cuadrilla (se adelanta la del")


def exportar_csv(con=None, estados=("aceptado",), ruta=None):
    """CSV para Excel en Windows: UTF-8 con BOM, separador «;», fin de línea CRLF. Devuelve bytes (y escribe si hay ruta)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    w.writerow(COLUMNAS_CSV)
    with abrir(con) as c:
        filas = [f for f in listar(c) if f["estado"] in estados]
        for f in filas:
            w.writerow((f["id"], f["tarea_id"], f["descripcion"], _campo_oficina(c, f), f["valor_anterior"] or "",
                        f["valor_nuevo"] or "", _motivo_oficina(f["motivo"]), ORIGEN_TXT.get(f["origen"], f["origen"]), f["tarea_reemplazada"] or "",
                        f["propuesto_por_rol"], f["propuesto_en"],
                        f["estado"], f["decidido_por_rol"] or "", f["decidido_en"] or ""))
    datos = buf.getvalue().encode("utf-8-sig")
    if ruta:
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta).write_bytes(datos)
    return datos


def uid_de(con, tarea_id):
    """(UID, es_nueva) de la tarea en el programa MS Project de la obra.

    T-017 → (312, False): el UID real, leído del programa (tabla `programa_uid`, sembrada desde EMI-PLA-PRG-0001-R8).
    TR-05 → (332, False): las reservas de la bolsa también están en el programa, más adelante (TR-05 comenzaba el
    lunes 21): la reserva mueve esa misma tarea. Solo una tarea que no esté en el programa es nueva: va sobre el máximo
    UID del programa (526) más su número, con la nota «Tarea nueva (reserva)», para no pisar ninguna tarea.
    """
    numero = int("".join(ch for ch in tarea_id if ch.isdigit()) or 0)
    try:
        f = con.execute("SELECT uid FROM programa_uid WHERE tarea_id=?", (tarea_id,)).fetchone()
        if f:
            return int(f[0]), False
        m = con.execute("SELECT max(uid_max) FROM programa_archivo").fetchone()
        base = int(m[0]) if m and m[0] is not None else UID_BOLSA
    except Exception:                    # base sin las tablas del programa (antes de la ronda 3)
        base = UID_BOLSA
    return base + numero + (0 if tarea_id.upper().startswith("TR-") else 100), True


def _comienzo_programa(con, tarea_id):
    try:
        f = con.execute("SELECT comienzo FROM programa_uid WHERE tarea_id=?", (tarea_id,)).fetchone()
        return f[0] if f else None
    except Exception:
        return None


def _wbs_programa(con, tarea_id):
    try:
        f = con.execute("SELECT wbs FROM programa_uid WHERE tarea_id=?", (tarea_id,)).fetchone()
        return f[0] if f and f[0] else None
    except Exception:
        return None


# erp R4 menor 6: la columna Campo en palabras de oficina técnica (en MS Project en español, «Comienzo» y «Fin»)
CAMPO_TXT = {"fecha_inicio": "Inicio", "fecha_fin": "Fin"}


def _campo_oficina(con, f):
    """El campo tal como lo lee oficina técnica. Internamente, una reserva de la bolsa es un «alta» al plan semanal;
    en el programa de la obra esa tarea ya existe (más adelante), así que para MS Project es un cambio de fecha de
    inicio. Solo si no está en el programa es una tarea nueva."""
    if f["campo"] != "alta":
        return CAMPO_TXT.get(f["campo"], f["campo"])
    return ("Inicio (entra al plan semanal desde la bolsa de reservas)" if _comienzo_programa(con, f["tarea_id"])
            else "Tarea nueva (no está en el programa)")


def _archivo_programa(con):
    try:
        f = con.execute("SELECT archivo FROM programa_archivo ORDER BY archivo DESC").fetchone()
        return f[0] if f else None
    except Exception:
        return None


def _nombre_programa(con, tarea_id):
    """El nombre de la tarea tal como está en el programa de la obra («Pintura: segunda mano · Pasillo común»). Una tarea
    nueva de la bolsa: «TR-05 · Cielo falso … · Pasillo del piso 4»."""
    try:
        f = con.execute("SELECT nombre FROM programa_uid WHERE tarea_id=?", (tarea_id,)).fetchone()
        if f:
            return f[0]
    except Exception:
        pass
    f = (con.execute("SELECT recinto_id, partida_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()
         or con.execute("SELECT recinto_id, partida_id FROM tareas_reserva WHERE id=?", (tarea_id,)).fetchone())
    if not f:
        return tarea_id
    p = con.execute("SELECT nombre FROM partidas WHERE id=?", (f["partida_id"],)).fetchone()[0]
    r = con.execute("SELECT * FROM recintos WHERE id=?", (f["recinto_id"],)).fetchone()
    lugar = textos.lugar(r)
    return f"{tarea_id} · {p} · {lugar[0].upper() + lugar[1:]}"


def _iso(fecha, hora):
    return f"{fecha}T{hora}"


def exportar_mspdi(con=None, estados=("aceptado",), ruta=None):
    """XML de MS Project (MSPDI) con solo las tareas cambiadas: UID, ID, Name, Start, Finish y Notes (motivo y aprobador).

    Si una tarea tiene varios cambios aceptados, vale el último. MS Project lo abre con Archivo → Abrir (XML) o se
    combina con el programa vigente. Devuelve el texto (y lo escribe si hay ruta).
    """
    with abrir(con) as c:
        filas = [f for f in listar(c) if f["estado"] in estados]
        ultima = {}
        for f in filas:
            ultima[f["tarea_id"]] = f
        hora = ahora(c)
        archivo = _archivo_programa(c)
        partes = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                  f'<Project xmlns="{NS_MSPDI}">',
                  "  <SaveVersion>14</SaveVersion>",
                  "  <Name>cancha_lista_cambios.xml</Name>",
                  "  <Title>Cancha Lista · cambios aceptados al programa</Title>"]
        if archivo:      # el orden de los campos sigue el esquema MSPDI: Title, Subject, Author, CreationDate
            partes += [f"  <Subject>{escape(f'UID según {archivo}; las tareas nuevas (reserva) van sobre el máximo del programa')}</Subject>"]
        partes += ["  <Author>Cancha Lista (propuestas aprobadas en obra)</Author>",
                   f"  <CreationDate>{hora.replace(' ', 'T')}:00</CreationDate>",
                   "  <ExtendedAttributes>",
                   "    <ExtendedAttribute>",
                   f"      <FieldID>{FIELD_TEXT2}</FieldID>",
                   "      <FieldName>Text2</FieldName>",
                   "      <Alias>Código del plan semanal</Alias>",
                   "    </ExtendedAttribute>",
                   "  </ExtendedAttributes>",
                   "  <Tasks>"]
        for i, (tid, f) in enumerate(sorted(ultima.items(), key=lambda x: (uid_de(c, x[0]), x[0])), start=1):
            t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
            inicio = f["valor_nuevo"] if f["campo"] in ("fecha_inicio", "alta") else (t["fecha_inicio"] if t else None)
            fin = (t["fecha_fin"] if t and t["fecha_inicio"] == inicio else inicio)
            uid, nueva = uid_de(c, tid)
            nombre = _nombre_programa(c, tid)
            # erp R5 menor 8: el Name es el del programa (puede repetirse, p. ej. «Pasillo común» de dos pisos); la nota
            # dice cuál es, en palabras de obra
            notas = (f"Tarea: {f['descripcion']}. "
                     f"{f['id']} · {ORIGEN_TXT.get(f['origen'], f['origen'])} · {_campo_oficina(c, f)}: "
                     f"{f['valor_anterior'] or '—'} → "
                     f"{f['valor_nuevo'] or '—'}. "
                     f"Motivo: {_motivo_oficina(f['motivo'])} Aprobó: {f['decidido_por_rol'] or '—'} el "
                     f"{f['decidido_en'] or '—'}.")
            if nueva:
                notas = "Tarea nueva (reserva): no está en el programa; agregarla. " + notas
            else:
                antes = _comienzo_programa(c, tid)
                if f["origen"] == "reserva" and antes and inicio and antes != inicio:
                    notas = (f"Reserva: en el programa comenzaba el {_fecha_txt(antes)}; se adelanta al {_fecha_txt(inicio)}. "
                             + notas)
            partes += ["    <Task>",
                       f"      <UID>{uid}</UID>",
                       f"      <ID>{uid}</ID>",          # en el R8, ID = UID: calzar por ID no pisa los hitos
                       f"      <Name>{escape(nombre)}</Name>"]
            wbs = _wbs_programa(c, tid)
            if wbs:      # orden MSPDI: UID, ID, Name, WBS, Start, Finish, Notes
                partes += [f"      <WBS>{escape(wbs)}</WBS>"]
            if inicio:
                partes += [f"      <Start>{_iso(inicio, HORA_INICIO)}</Start>",
                           f"      <Finish>{_iso(fin, HORA_FIN)}</Finish>"]
            partes += [f"      <Notes>{escape(notas)}</Notes>",
                       "      <ExtendedAttribute>",
                       f"        <FieldID>{FIELD_TEXT2}</FieldID>",
                       f"        <Value>{escape(tid)}</Value>",
                       "      </ExtendedAttribute>",
                       "    </Task>"]
        partes += ["  </Tasks>", "</Project>", ""]
        texto = "\n".join(partes)
    validar_mspdi(texto)
    if ruta:
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta).write_text(texto, encoding="utf-8")
    return texto


def validar_mspdi(texto):
    """Revisa que el XML esté bien formado y tenga la forma mínima de MSPDI. Devuelve la cantidad de tareas."""
    raiz = ET.fromstring(texto.encode("utf-8"))
    if raiz.tag != f"{{{NS_MSPDI}}}Project":
        raise ValueError("La raíz no es <Project> de MS Project.")
    tareas = raiz.findall(f"{{{NS_MSPDI}}}Tasks/{{{NS_MSPDI}}}Task")
    for t in tareas:
        for campo in ("UID", "ID", "Name"):
            if t.find(f"{{{NS_MSPDI}}}{campo}") is None:
                raise ValueError(f"Una tarea no tiene {campo}.")
    return len(tareas)


def exportar(con=None, carpeta=None):
    """Escribe demo/cambios_programa.csv y demo/cambios_programa.xml. Devuelve las rutas."""
    carpeta = Path(carpeta or RAIZ / "demo")
    csv_ruta, xml_ruta = carpeta / "cambios_programa.csv", carpeta / "cambios_programa.xml"
    with abrir(con) as c:
        exportar_csv(c, ruta=csv_ruta)
        exportar_mspdi(c, ruta=xml_ruta)
    return {"csv": str(csv_ruta), "xml": str(xml_ruta)}


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "exportar":
        print(json.dumps(exportar(), ensure_ascii=False))
    else:
        print(json.dumps(listar(), ensure_ascii=False, indent=1))
