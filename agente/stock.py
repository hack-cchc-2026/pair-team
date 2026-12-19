"""Stock confiable para el chequeo de material (ESPEC_FINAL §3.1, punto 2).

El stock del sistema no siempre es el que hay en bodega: las guías se regularizan días después y el kárdex se
descuadra. Por eso el stock disponible se toma en este orden de prioridad:

    1. conteo físico confirmado en las últimas 24 horas (más lo recibido después del conteo);
    2. stock de la carga semanal del ERP (kárdex, ESPEC §19) + llegadas «recibidas, por regularizar» que el bodeguero
       avisó por WhatsApp;
    3. stock de la carga semanal del ERP.

Conteo dirigido: a las 18:00 se agrega UNA línea al mismo mensaje del bodeguero («¿Hay 26 sacos de pasta muro?
Sí / No, hay __») para los materiales de mañana con margen estrecho (stock < 1,2 × requerido acumulado hasta
mañana), los marcados como críticos y los que llevan más de 7 días sin conteo. Cada dato guarda su fuente y su hora.
"""
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta

import config
from .db import ahora, siguiente_id, sumar_dias, FORMATO

EPS = 1e-9
VALES_DEL_DIA_SALEN = "10:00"     # los vales de salida del día salen de bodega en la mañana (VS de las 08:22 y 08:42)


def json_dumps(d):
    import json
    return json.dumps(d, ensure_ascii=False)


def _dt(texto):
    return datetime.strptime(texto[:16], FORMATO)


def ultimo_conteo(con, material_id):
    return con.execute("SELECT * FROM conteos WHERE material_id=? AND fecha_hora<=? ORDER BY fecha_hora DESC, id DESC LIMIT 1",
                       (material_id, ahora(con))).fetchone()


def base_erp(con, material_id=None):
    """Hasta cuándo trae consumos el stock del ERP. Las salidas de bodega se regularizan con días de atraso (ESPEC
    §3.1): el número del ERP de la obra simulada es el de la carga semanal del martes 17:30 (ESPEC §19) y no baja solo. Un cambio
    en vivo del stock del ERP (escenario de la vista) deja su propia hora."""
    from .db import ajuste
    propia = ajuste(con, f"erp_base:{material_id}") if material_id else None
    if propia:
        return propia
    inicio = con.execute("SELECT semana_inicio FROM obra").fetchone()[0]
    return f"{sumar_dias(inicio, 1)} 17:30"


def avance_cerrado(con, tarea_id, hasta):
    """(pct, hora): el mayor avance que la tarea tenía declarado o cerrado a esa hora: cierre de jornada, reporte del
    capataz o paso a «cumplida». La hora es la del último de esos datos."""
    filas = [tuple(f) for f in con.execute(
        """SELECT rt.avance_declarado_pct, r.fecha_hora FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
            WHERE rt.tarea_id=? AND r.fecha_hora<=?""", (tarea_id, hasta))]
    filas += [tuple(f) for f in con.execute("SELECT avance_pct, hora FROM cierre_tarea WHERE tarea_id=? AND hora<=?",
                                            (tarea_id, hasta))]
    filas += [(100, f[0]) for f in con.execute("SELECT fecha_hora FROM eventos_tarea WHERE tarea_id=? AND "
                                               "estado_nuevo='cumplida' AND fecha_hora<=?", (tarea_id, hasta))]
    filas = [(p or 0, h) for p, h in filas if h]
    if not filas:
        return 0, None
    return min(100, max(p for p, _ in filas)), max(h for _, h in filas)


def consumo_cerrado(con, material_id, desde, hasta=None):
    """[(tarea_id, cantidad, hora)]: lo que gastaron las tareas cerradas (avance declarado en el cierre o en un reporte)
    después de `desde`. Si una tarea iba al 50 % antes del dato y cerró al 100 % después, cuenta la mitad.

    R5 datos #2: el material de una tarea sale de bodega con su vale en la mañana de su día. Por eso el dato (carga
    semanal del kárdex o conteo físico) ya trae descontado lo de las tareas de ese día o de antes, aunque cierren
    después de la hora del dato: solo se restan las tareas de días posteriores al dato. Así el martes no queda
    «0 planchas menos 4», ni 116 en vez de 120 después de la llegada. Un dato tomado antes de que salgan los vales
    del día (conteo de las 07:00) todavía no los trae: ahí sí se restan las tareas de ese día."""
    from .motor import necesita
    hasta = hasta or ahora(con)
    salida = []
    if desde >= hasta:
        return salida
    corte = desde[:10] if desde[11:16] >= VALES_DEL_DIA_SALEN else sumar_dias(desde[:10], -1)
    for t in con.execute("""SELECT t.id, t.cantidad, rm.cantidad_por_unidad FROM tareas t
                             JOIN receta_material rm ON rm.partida_id=t.partida_id WHERE rm.material_id=?
                              AND t.fecha_inicio>?
                            ORDER BY t.fecha_inicio, t.id""", (material_id, corte)).fetchall():
        antes, _ = avance_cerrado(con, t["id"], desde)
        despues, hora = avance_cerrado(con, t["id"], hasta)
        if despues > antes:
            gasto = (necesita(t["cantidad"] * despues / 100, t["cantidad_por_unidad"])
                     - necesita(t["cantidad"] * antes / 100, t["cantidad_por_unidad"]))
            if gasto > 0:
                salida.append((t["id"], float(gasto), hora))
    return salida


def dato(con, material_id):
    """(cantidad, fuente, hora): el dato más confiable tal como llegó (ESPEC §3.1), sin descontar consumos."""
    reloj = ahora(con)
    m = con.execute("SELECT stock FROM materiales WHERE id=?", (material_id,)).fetchone()
    erp = float(m[0]) if m else 0.0
    conteo = ultimo_conteo(con, material_id)
    from .db import ajuste
    # R5 menor: un stock del ERP corregido en vivo después del conteo (escenario «Bodega repone pasta muro») es el
    # dato más nuevo y manda; si no, el conteo de las 18:14 tapaba los 60 sacos y no se liberaba nada.
    erp_nuevo = ajuste(con, f"erp_base:{material_id}")
    if conteo and erp_nuevo and erp_nuevo[:16] > conteo["fecha_hora"][:16]:
        conteo = None
    if conteo and _dt(reloj) - _dt(conteo["fecha_hora"]) <= timedelta(hours=config.VIGENCIA_CONTEO_H):
        # lo que llegó después del conteo, aunque sea en el mismo minuto (se ordena por registro, no solo por hora)
        tope = int(ajuste(con, f"conteo_rec_max:{conteo['id']}") or 0) if conteo["fecha_hora"] else 0
        despues = con.execute("SELECT COALESCE(SUM(cantidad),0) FROM recepciones WHERE material_id=? AND fecha_hora<=? "
                              "AND (fecha_hora>? OR (fecha_hora=? AND rowid>?))",
                              (material_id, reloj, conteo["fecha_hora"], conteo["fecha_hora"],
                               tope if ajuste(con, f"conteo_rec_max:{conteo['id']}") is not None else 10**12)).fetchone()[0]
        return float(conteo["cantidad"]) + float(despues), "conteo", conteo["fecha_hora"]
    por_reg = con.execute("SELECT COALESCE(SUM(cantidad),0), MAX(fecha_hora) FROM recepciones WHERE material_id=? "
                          "AND estado='por_regularizar' AND fecha_hora<=?", (material_id, reloj)).fetchone()
    if por_reg[0]:
        return erp + float(por_reg[0]), "por_regularizar", por_reg[1]
    return erp, "erp", _hora_erp(con)


def esperado(con, material_id):
    """ESPEC §17.1: stock esperado = el dato más confiable − el consumo de las tareas cerradas desde ese dato.
    Devuelve {cantidad, dato, fuente, hora, desde, consumos: [(tarea, cantidad, hora)]}."""
    cantidad, fuente, hora = dato(con, material_id)
    desde = hora if fuente == "conteo" else base_erp(con, material_id)
    consumos = consumo_cerrado(con, material_id, desde)
    gastado = sum(x[1] for x in consumos)
    salida = {"cantidad": max(0.0, cantidad - gastado), "dato": cantidad, "fuente": fuente, "hora": hora, "desde": desde,
              "consumos": consumos}
    if fuente == "conteo":
        # R7 menor (datos): «66 sacos» son 26 contados a las 18:14 más 40 que llegaron después; la etiqueta lo dice
        contado = float(ultimo_conteo(con, material_id)["cantidad"])
        salida.update(contado=contado, llegadas_despues=max(0.0, cantidad - contado))
    return salida


def disponible(con, material_id):
    """(cantidad, fuente, hora): el stock esperado que usa el chequeo de material y de dónde salió el dato."""
    e = esperado(con, material_id)
    return e["cantidad"], e["fuente"], e["hora"]


def ultima_carga(con, fuente):
    """Hora de la última carga semanal de esa fuente que ya llegó (tabla `cargas`, ESPEC §19), o None."""
    try:
        f = con.execute("SELECT MAX(cargado_en) FROM cargas WHERE fuente=? AND cargado_en<=?",
                        (fuente, ahora(con))).fetchone()
        return f[0][:16] if f and f[0] else None
    except Exception:            # base sin la tabla de cargas
        return None


def _hora_erp(con):
    """ESPEC §19: el stock de bodega llega en una carga semanal (kárdex). Vale la última carga de stock que ya llegó;
    si no hay registro, la hora base del ERP de la obra (`base_erp`). Nunca «hoy 17:30»."""
    return ultima_carga(con, "stock") or base_erp(con)


def etiqueta_carga(hora):
    """«carga semanal del martes 17:30»: así se nombra el dato del ERP en todo texto (ESPEC §19, nunca «de hoy»)."""
    from . import textos
    if not hora:
        return "carga semanal"
    return f"carga semanal del {textos.nombre_dia(hora[:10])} {hora[11:16]}"


def stocks(con):
    """{material_id: cantidad} con la prioridad de arriba, para el motor."""
    return {m["id"]: disponible(con, m["id"])[0] for m in con.execute("SELECT id FROM materiales")}


def registrar_conteo(con, material_id, cantidad, persona_id="PER-BOD", alertar=True):
    antes = esperado(con, material_id) if alertar else None
    cid = siguiente_id(con, "conteos", "CON-")
    con.execute("INSERT INTO conteos(id, material_id, cantidad, fecha_hora, persona_id) VALUES(?,?,?,?,?)",
                (cid, material_id, float(cantidad), ahora(con), persona_id))
    from .db import guardar_ajuste
    # lo que se registre después en el mismo minuto llegó después del conteo (ESPEC §15; hallazgo stock mismo minuto)
    guardar_ajuste(con, f"conteo_rec_max:{cid}", str(con.execute("SELECT COALESCE(MAX(rowid),0) FROM recepciones")
                                                     .fetchone()[0]))
    guardar_ajuste(con, f"conteo_respondido:{ahora(con)[:10]}:{material_id}", ahora(con))
    if antes is not None:
        alerta_por_conteo(con, material_id, float(cantidad), antes, cid)
    return cid


UMBRAL_SOSPECHOSO = 0.15       # ESPEC §3.1 y §17.1: conteo contra stock esperado


def _origen_esperado(con, e):
    """«la carga semanal del martes 17:30, menos 8 de los cierres»: de dónde sale el stock esperado."""
    from . import textos
    if e["fuente"] == "conteo":
        origen = f"el conteo anterior ({textos.nombre_dia(e['hora'][:10])} {e['hora'][11:16]})"
    elif e["fuente"] == "por_regularizar":
        origen = f"la {etiqueta_carga(_hora_erp(con))} más las llegadas por regularizar"
    else:
        origen = f"la {etiqueta_carga(e['hora'])}"
    gastado = sum(x[1] for x in e["consumos"])
    return origen + (f", menos {textos.numero(gastado)} de los cierres" if gastado > EPS else "")


def alerta_por_conteo(con, material_id, contado, e, conteo_id=None):
    """R4 datos_simulados #3 (ESPEC §3.1 y §17.1): si el conteo físico difiere más de 15 % del stock esperado, se
    activa la alerta de stock sospechoso, con el mismo tono que la de salidas: no acusa, pide revisar. Va al
    bodeguero y a la oficina técnica (de noche queda para la mañana). Manda el conteo. Devuelve el texto o None."""
    import json
    from . import avisos, textos
    from .db import guardar_ajuste
    base = e["cantidad"]
    if base <= EPS or abs(contado - base) < 1 or abs(contado - base) / base <= UMBRAL_SOSPECHOSO + EPS:
        return None
    m = con.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone()
    nombre = avisos.material_corto(m["nombre"])
    pct = round(100 * abs(contado - base) / base)
    dif = textos.numero(abs(contado - base))
    texto = (f"Revisión de stock: el conteo de bodega de las {ahora(con)[11:16]} da {cuantos(m, contado)} "
             f"y el stock esperado era {textos.numero(base)} ({_origen_esperado(con, e)}): "
             f"{dif} {'menos' if contado < base else 'más'} ({pct} %). Manda el conteo. No acusa a nadie: puede ser "
             f"una salida sin vale, una guía sin regularizar o material que se perdió. ¿Lo pueden revisar?")
    hoy = ahora(con)[:10]
    guardar_ajuste(con, f"stock_sospechoso_conteo:{hoy}:{material_id}", json.dumps(
        {"material_id": material_id, "conteo": contado, "esperado": base, "diferencia_pct": pct, "hora": ahora(con),
         "conteo_id": conteo_id, "texto": texto}, ensure_ascii=False))
    from .herramientas import notificar
    for (p,) in con.execute("SELECT id FROM personas WHERE rol IN ('bodega','oficina_tecnica') ORDER BY rol").fetchall():
        notificar(p, texto, clave=f"stock_sospechoso_conteo:{conteo_id or hoy}:{material_id}:{p}", con=con)
    from . import bitacora
    bitacora.anotar(con, "conteo", f"Stock sospechoso: el conteo de {nombre} difiere {pct} % del esperado",
                    f"Conteo {textos.numero(contado)}, esperado {textos.numero(base)}. Avisé a bodega y a oficina "
                    "técnica; manda el conteo.", personas=[])
    return texto


def alertas_por_conteo(con):
    """Alertas de stock sospechoso por conteo de las últimas 24 horas: {material_id: {...}} (para la vista)."""
    import json
    desde = (_dt(ahora(con)) - timedelta(hours=24)).strftime(FORMATO)
    salida = {}
    for clave, valor in con.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'stock_sospechoso_conteo:%' "
                                    "ORDER BY clave"):
        try:
            d = json.loads(valor)
        except Exception:
            continue
        if desde <= d.get("hora", "") <= ahora(con):
            salida[d["material_id"]] = d
    return salida


def recepcion_por_dato_sin_confirmar(con, material_id):
    """La llegada que el agente dio por hecha con el pedido confirmado (persona NULL) en las últimas 24 horas y que
    nadie de bodega ha confirmado todavía, o None."""
    desde = (_dt(ahora(con)) - timedelta(hours=24)).strftime(FORMATO)
    f = con.execute("SELECT * FROM recepciones WHERE material_id=? AND persona_id IS NULL AND fecha_hora>=? "
                    "AND fecha_hora<=? ORDER BY fecha_hora DESC, rowid DESC LIMIT 1",
                    (material_id, desde, ahora(con))).fetchone()
    return dict(f) if f else None


def registrar_recepcion(con, material_id, cantidad, persona_id="PER-BOD"):
    # R5 datos #3: «Llegaron las 120 planchas» después de que el pedido confirmado ya se dio por llegado (recepción
    # «por dato», sin persona) no es otra llegada: la confirma. Queda a nombre de quien la confirmó y, si dice otra
    # cantidad, manda la suya (bodega las contó). Nunca se suma dos veces (el jefe de terreno leía 236).
    previa = recepcion_por_dato_sin_confirmar(con, material_id) if persona_id else None
    if previa:
        from .db import guardar_ajuste
        con.execute("UPDATE recepciones SET persona_id=?, cantidad=? WHERE id=?", (persona_id, float(cantidad), previa["id"]))
        guardar_ajuste(con, f"recepcion_confirmada:{previa['id']}", json_dumps(
            {"persona_id": persona_id, "hora": ahora(con), "por_dato": previa["cantidad"], "dice": float(cantidad)}))
        if abs(float(cantidad) - float(previa["cantidad"])) > EPS:
            guardar_ajuste(con, f"recepcion_en:{ahora(con)}:{persona_id}", previa["id"])   # cambió el dato: reevalúa
        from . import avisos, bitacora, textos
        m = con.execute("SELECT nombre, unidad FROM materiales WHERE id=?", (material_id,)).fetchone()
        bitacora.anotar(con, "conteo", f"Bodega confirma la llegada: {cuantos(m, float(cantidad))}",
                        f"Ya estaba registrada por dato del pedido confirmado ({textos.numero(previa['cantidad'])}, "
                        f"{previa['fecha_hora'][11:16]}); no se suma otra vez.", personas=[persona_id])
        return previa["id"]
    rid = siguiente_id(con, "recepciones", "REC-")
    con.execute("INSERT INTO recepciones(id, material_id, cantidad, fecha_hora, persona_id, estado) VALUES(?,?,?,?,?,"
                "'por_regularizar')", (rid, material_id, float(cantidad), ahora(con), persona_id))
    from .db import guardar_ajuste
    guardar_ajuste(con, f"recepcion_en:{ahora(con)}:{persona_id}", rid)     # una llegada libera «por dato» (§16.2)
    # R4 datos_simulados #1: lo que llegó ya está en el stock (recepción). El pedido abierto que cubre queda
    # «recibido» (o baja su saldo si llegó una parte), para que no se cuente otra vez como «que llegan».
    ped = con.execute("SELECT * FROM pedidos WHERE material_id=? AND estado IN ('confirmado','atrasado','solicitado') "
                      "ORDER BY fecha_llegada, id LIMIT 1", (material_id,)).fetchone()
    if ped:
        if float(cantidad) + EPS >= float(ped["cantidad"]):
            con.execute("UPDATE pedidos SET estado='recibido' WHERE id=?", (ped["id"],))
            guardar_ajuste(con, f"llegada_avisada:{ped['id']}", ahora(con))   # ya se avisó por la recepción
        else:
            con.execute("UPDATE pedidos SET cantidad=? WHERE id=?", (float(ped["cantidad"]) - float(cantidad), ped["id"]))
    return rid


def a_contar(con, manana):
    """Materiales de mañana que necesitan conteo dirigido: [(material, stock usado, motivo)]."""
    from .motor import necesita
    req = defaultdict(float)
    for t in con.execute("""SELECT t.id, t.cantidad, rm.material_id, rm.cantidad_por_unidad FROM tareas t
                             JOIN receta_material rm ON rm.partida_id=t.partida_id
                            WHERE t.fecha_inicio>=? AND t.fecha_inicio<=? AND t.estado NOT IN ('cumplida','desviada')""",
                         (ahora(con)[:10], manana)):
        # R9 menor (datos): lo que ya cerró hoy ya está descontado del stock esperado (consumo_cerrado); contarlo
        # también como requerido lo restaba dos veces. Una tarea cerrada a medias pide solo lo que le falta.
        pct = avance_cerrado(con, t["id"], ahora(con))[0]
        if pct < 100:
            req[t["material_id"]] += (necesita(t["cantidad"], t["cantidad_por_unidad"])
                                      - (necesita(t["cantidad"] * pct / 100, t["cantidad_por_unidad"]) if pct else 0))
    salida = []
    for material_id, requerido in sorted(req.items()):
        m = con.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone()
        usado, fuente, _ = disponible(con, material_id)
        if fuente == "conteo":
            continue                      # ya hay un conteo de las últimas 24 horas
        llegan = con.execute("SELECT COALESCE(SUM(cantidad),0) FROM pedidos WHERE material_id=? AND estado IN "
                             "('confirmado','recibido') AND fecha_llegada<=? AND fecha_llegada>?",
                             (material_id, manana, ahora(con)[:10])).fetchone()[0]
        conteo = ultimo_conteo(con, material_id)
        viejo = (not conteo) or (_dt(ahora(con)) - _dt(conteo["fecha_hora"]) > timedelta(days=config.DIAS_SIN_CONTEO))
        motivo = None
        if usado + llegan < config.MARGEN_CONTEO * requerido - EPS and usado > 0:
            motivo = "margen estrecho"
        elif m["critico"] and usado > 0:
            motivo = "crítico"
        elif viejo and usado > 0:
            motivo = "más de 7 días sin conteo"
        if motivo:
            salida.append((dict(m), usado, motivo))
    return salida


def linea_de_conteo(con, materiales):
    """La línea que se agrega al mensaje de las 18:00: «¿Hay 26 sacos de pasta muro en bodega? Sí / No, hay __»."""
    from . import avisos, textos
    # R5 menor: un solo «¿» aunque sean dos materiales («¿hay 18 sacos de pasta muro y 66 tiras de perfil… en bodega?»)
    partes = [cuantos(m, usado) for m, usado, _ in materiales]
    if not partes:
        return ""
    return ("Y una pregunta de conteo para mañana: ¿hay " + textos.unir(partes) + " en bodega? "
            "Esa contéstamela por escrito: «Sí, están» o «No, hay __».")


NUMERO = r"(\d+(?:[.,]\d+)?)"
_DIECI = {"dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19}


def _con_numeros(t):
    """R4 en_vivo #5 (ESPEC §17.8): los números en palabras los leen las reglas antes que nada, también del 16 al 19.
    Así «No, hay dieciocho» es un conteo de 18 y no un «no hay pedido»."""
    from canal.conversacion import numeros_en_palabras
    t = re.sub(r"\b(" + "|".join(_DIECI) + r")\b", lambda m: str(_DIECI[m.group(1)]), t)
    return numeros_en_palabras(t)


def material_mencionado(con, texto_plano, preferidos=None):
    """El material que nombra el texto («pasta», «yeso», «planchas»). None si no se reconoce. A igual puntaje gana uno
    de `preferidos` (ids): «hay 20 sacos» con el conteo de pasta pendiente es pasta, no adhesivo."""
    from . import avisos
    from voz.extraer import plano
    preferidos = set(preferidos or ())
    palabras = set(re.findall(r"[a-z0-9]+", texto_plano))
    palabras |= {w[:-1] for w in palabras if w.endswith("s") and len(w) > 4}       # «planchas» → «plancha»
    mejor, puntos = None, (0, 0.0, False)
    for f in con.execute("SELECT * FROM materiales"):
        claves = {w for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(f["nombre"]) + " " + f["unidad"]))
                  if len(w) > 3}
        claves |= {w[:-1] for w in claves if w.endswith("s") and len(w) > 4}
        n = len(claves & palabras)
        # a igual número de palabras gana el que se nombra más completo («planchas de yeso cartón» no son tornillos)
        p = (n, n / len(claves) if claves else 0.0, f["id"] in preferidos)
        if n and p > puntos:
            mejor, puntos = f, p
    return dict(mejor) if mejor else None


def _ultimo_afirmado(t):
    """R5 en_vivo #11: «no hay 26, hay como 22» → 22. El último número afirmado; uno negado («no hay 26») no cuenta."""
    patron = re.compile(rf"\b(?:hay|quedan|tengo|tenemos|son|estan|contamos|conte)\s+(?:solo\s+|como\s+|unos\s+|unas\s+)?"
                        rf"(?:los\s+|las\s+)?{NUMERO}\b")
    afirmados = [m for m in patron.finditer(t) if not re.search(r"\bno\s*$", t[:m.start()])]
    if afirmados:
        return float(afirmados[-1].group(1).replace(",", "."))
    m = re.search(rf"^no[, ]+(?:hay\s+)?{NUMERO}\b", t)
    return float(m.group(1).replace(",", ".")) if m else None


# ---------------------------------------------------------------- R7 datos #1: la cantidad de una llegada escrita
LLEGADA = re.compile(r"\b(llegaron|llego|llegaro|recibimos|recibi|recibidos|recibidas|entraron|descargaron|descargamos)\b")
# palabras que, antes de un número, lo hacen número de documento («guía 38561», «OC 65», «folio 1203»)
_DOCUMENTO = {"guia", "guias", "oc", "folio", "factura", "boleta", "vale", "codigo", "cod", "nro", "numero", "num",
              "despacho", "patente", "orden", "compra", "ped", "documento", "doc", "remito"}
# envases o medidas que no son la unidad del material («2 pallets de pasta muro, 40 sacos»)
_ENVASES = {"pallet", "pallets", "palet", "palets", "paquete", "paquetes", "camion", "camiones", "bulto", "bultos",
            "atado", "atados", "rollo", "rollos", "tarima", "tarimas", "viaje", "viajes", "kilo", "kilos", "kg", "litros"}
_RELLENO = {"de", "las", "los", "unas", "unos"}


def cuantos(mat, n=None):
    """«40 sacos de pasta muro», «120 planchas de yeso cartón», «10 artefactos sanitarios» (nunca «10 un de artefacto»
    ni «planchas de plancha»). Sin n, solo lo que va después del número."""
    from . import avisos, textos
    nombre = avisos.material_corto(mat["nombre"])
    if mat["unidad"] == "un":
        from .fuentes import _plural_nombre
        que = _plural_nombre(nombre, 2 if n is None else round(n))
    else:
        unidad = mat["unidad"] if n is not None and abs(n - 1) < EPS else avisos.plural_unidad(mat["unidad"])
        primera, _, resto = nombre.partition(" ")
        que = f"{unidad} {resto}" if resto and unidad.lower().startswith(primera.lower()) else f"{unidad} de {nombre}"
    return f"{textos.numero(n)} {que}" if n is not None else que


def _formas_unidad(mat):
    """Palabras que, después de un número, dicen que ese número es de este material: la unidad y el nombre."""
    from . import avisos
    from voz.extraer import plano
    u = plano(mat["unidad"])
    formas = {u, u + "s", u + "es"}
    if u == "m2":
        formas |= {"mt2", "mts2", "m", "mts", "metro", "metros"}
    if u == "un":
        formas |= {"unidad", "unidades"}
    for w in re.findall(r"[a-z0-9]+", plano(avisos.material_corto(mat["nombre"]))):
        if len(w) > 3:
            formas |= {w, w + "s", w + "es"}
    return formas


def cantidad_de_llegada(con, t, mat):
    """(cantidad, motivo) de una llegada escrita, en texto ya plano y con números en cifras.

    La cantidad es el número pegado a la unidad o al material («40 sacos», «las 120 planchas», «30 m2»). No cuentan las
    horas («a las 7», «10:30»), los números de guía, OC, folio o código («guía 38561», «PED-01») ni lo que va con otro
    envase («2 pallets»). motivo: "ok"; "sin_numero" si no dijo cuántos; "ambigua" si quedan dos cantidades posibles."""
    limpio = _HORA_EN_TEXTO.sub(" ", t)
    limpio = re.sub(r"(?:n°|nº|no\.|#)\s*\d+", " ", limpio)
    limpio = re.sub(r"\b[a-z]{1,5}-\d+\b", " ", limpio)                   # códigos: PED-01, VS-00063, OC-65
    fichas = re.findall(r"\d+(?:[.,]\d+)?|[a-z0-9]+", limpio)
    unidad = _formas_unidad(mat)
    otras = set()
    for f in con.execute("SELECT unidad FROM materiales WHERE id!=?", (mat["id"],)):
        u = f[0].lower()
        otras |= {u, u + "s", u + "es"}
    otras = (otras | _ENVASES) - unidad
    pegados, sueltos, envases, previo = [], [], [], -1
    for i, f in enumerate(fichas):
        if not re.fullmatch(r"\d+(?:[.,]\d+)?", f):
            continue
        n = float(f.replace(",", "."))
        sig = [w for w in fichas[i + 1:i + 3] if w not in _RELLENO][:1]
        antes = fichas[max(previo + 1, i - 3):i]
        previo = i
        if sig and sig[0] in unidad:
            pegados.append(n)                                   # «40 sacos», «120 planchas»: manda aunque diga «pedido»
        elif _DOCUMENTO & set(antes):
            continue                                            # «guía 38561», «OC 65»
        elif sig and sig[0] in otras:
            envases.append(n)                                   # «2 pallets»: no es la unidad del material
        else:
            sueltos.append(n)
    for lista in (pegados, sueltos):
        if lista:
            return (lista[0], "ok") if len(set(lista)) == 1 else (None, "ambigua")
    return None, ("ambigua" if envases else "sin_numero")       # «llegaron 3 pallets»: ¿cuántos sacos son?


def _referencia_de_llegada(con, material_id):
    """Lo razonable que llegue de un material: el pedido abierto, la llegada por dato, lo que pide la semana o el stock."""
    from .motor import necesita
    ped = con.execute("SELECT COALESCE(MAX(cantidad),0) FROM pedidos WHERE material_id=?", (material_id,)).fetchone()[0]
    previa = recepcion_por_dato_sin_confirmar(con, material_id)
    lunes = con.execute("SELECT semana_inicio FROM obra").fetchone()[0]
    semana = sum(necesita(t["cantidad"], t["cantidad_por_unidad"]) for t in con.execute(
        """SELECT t.cantidad, rm.cantidad_por_unidad FROM tareas t JOIN receta_material rm ON rm.partida_id=t.partida_id
            WHERE rm.material_id=? AND t.fecha_inicio>=? AND t.fecha_inicio<=?""",
        (material_id, lunes, sumar_dias(lunes, 6))))
    erp = con.execute("SELECT stock FROM materiales WHERE id=?", (material_id,)).fetchone()[0] or 0
    return max(float(ped or 0), float(previa["cantidad"]) if previa else 0.0, float(semana), float(erp))


VECES_PLAUSIBLE = 3          # «llegaron 1000 sacos» con 60 en la semana: se pregunta antes de anotarlo


def _pregunta_de_llegada(con, persona_id, mat, cantidad, motivo):
    """La pregunta de una llegada que no se anota todavía. R9 (datos_simulados #3): cada frase que el agente sugiere
    («Sí, llegaron 1000», «Llegaron __ sacos de pasta muro») se anota tal cual; la frase lleva el material entero
    porque «Llegaron 40 sacos» solo no dice de cuál de los materiales en sacos es."""
    from . import textos
    from .db import guardar_ajuste
    que = cuantos(mat)
    unidad = que.split()[0]
    if motivo in ("dudosa", "dudosa_sin_numero"):
        if motivo == "dudosa":
            guardar_ajuste(con, f"llegada_dudosa:{persona_id}:{mat['id']}",
                           json_dumps({"cantidad": cantidad, "hora": ahora(con)}))
            texto = (f"¿Llegaron {cuantos(mat, cantidad)}? Es mucho más de lo pedido y de lo que usa la semana, así que no "
                     f"lo anoté todavía. Si es así, escríbeme «Sí, llegaron {textos.numero(cantidad)}»; si no, "
                     f"«Llegaron __ {que}».")
        else:
            # un «sí» suelto a esa pregunta: con una cantidad tan fuera de lo normal se pide el número escrito
            texto = (f"Para anotar {cuantos(mat, cantidad)} necesito el número, porque es mucho más de lo pedido: "
                     f"escríbeme «Sí, llegaron {textos.numero(cantidad)}». Si fueron otros, «Llegaron __ {que}». "
                     "No lo anoté todavía.")
    else:
        texto = (f"¿{'Cuántas' if unidad.endswith('as') else 'Cuántos'} {que} llegaron? No lo anoté todavía: escríbeme "
                 f"«Llegaron __ {que}» (sin la hora ni el número de guía).")
    return {"tipo": "pregunta", "material": mat["id"], "motivo": motivo, "texto": texto, "id": None}


def _dudosas(con, persona_id):
    """Las llegadas dudosas que el agente le preguntó a esta persona hace menos de 2 horas, la más nueva primero:
    [(material, cantidad preguntada)]."""
    import json
    salida = []
    for clave, valor in con.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE ?",
                                    (f"llegada_dudosa:{persona_id}:%",)).fetchall():
        try:
            d = json.loads(valor)
        except Exception:
            continue
        if _dt(ahora(con)) - _dt(d["hora"]) > timedelta(hours=2):
            continue
        m = con.execute("SELECT * FROM materiales WHERE id=?", (clave.split(":")[-1],)).fetchone()
        if m:
            salida.append((d["hora"], dict(m), float(d["cantidad"])))
    return [(m, n) for _, m, n in sorted(salida, key=lambda x: x[0], reverse=True)]


def _material_de_la_dudosa(con, persona_id, t):
    """R9 (datos_simulados #3): «Sí, llegaron 1000» no nombra el material: es el de la llegada dudosa que el agente
    acaba de preguntar. Primero la que tiene la misma cantidad; si no, la más nueva con una cantidad clara."""
    con_cantidad = []
    for m, n in _dudosas(con, persona_id):
        cantidad, motivo = cantidad_de_llegada(con, t, m)
        if motivo == "ok":
            if abs(cantidad - n) < EPS:
                return m
            con_cantidad.append(m)
    return con_cantidad[0] if con_cantidad else None


def _llegada(con, persona_id, t, pedidos, preguntar):
    """El bloque de llegada de `interpretar`. Devuelve el registro, una pregunta, o None si no se puede anotar."""
    dirigidos = [p for p in pedidos if not _pedido_por_alerta(con, p["id"])]
    dudosas = _dudosas(con, persona_id)
    # «Llegaron 40 sacos»: con una llegada dudosa de pasta pendiente, a igual puntaje gana la pasta
    mat = material_mencionado(con, t, preferidos=[m["id"] for m, _ in dudosas])
    if not mat and dudosas:
        mat = _material_de_la_dudosa(con, persona_id, t)          # «Sí, llegaron 1000»: la que se acaba de preguntar
        if not mat and preguntar:
            m, n = dudosas[0]                                       # «sí, llegaron» sin el número: se pide el número
            return _pregunta_de_llegada(con, persona_id, m, n, "dudosa_sin_numero")
    cantidad, motivo = cantidad_de_llegada(con, t, mat) if mat else (None, "sin_material")
    if not mat and len(dirigidos) == 1:
        # «llegaron 40» con un conteo pedido: es de ese material, pero solo si dijo cuántos (no «llegó la guía 38561»)
        cantidad, motivo = cantidad_de_llegada(con, t, dirigidos[0])
        mat = dirigidos[0] if motivo == "ok" else None
        motivo = motivo if mat else "sin_material"
    if not mat:
        # «llegó la guía 38561»: no dice qué material ni cuántos; no se anota nada y se pregunta (menor R7)
        if preguntar and re.search(r"\d", t):
            return {"tipo": "pregunta", "material": None, "motivo": "sin_material", "id": None,
                    "texto": "¿Qué material llegó y cuántos? No lo anoté todavía: escríbeme, por ejemplo, «Llegaron 40 "
                             "sacos de pasta muro» (sin la hora ni el número de guía)."}
        return None
    ya = recepcion_por_dato_sin_confirmar(con, mat["id"])
    pedido = None
    if motivo == "sin_numero":
        # «Llegaron las planchas, la guía es la 40211»: la del pedido (o la ya registrada por dato), nunca la guía
        if ya:
            cantidad = float(ya["cantidad"])
        else:
            ped = con.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' ORDER BY fecha_llegada, id",
                              (mat["id"],)).fetchone()
            if not ped:
                return _pregunta_de_llegada(con, persona_id, mat, None, motivo) if preguntar else None
            cantidad, pedido = float(ped["cantidad"]), ped["id"]
    elif motivo == "ambigua":
        return _pregunta_de_llegada(con, persona_id, mat, None, motivo) if preguntar else None
    else:
        from .db import ajuste, guardar_ajuste
        dudosa = ajuste(con, f"llegada_dudosa:{persona_id}:{mat['id']}")
        confirmada = False
        if dudosa:
            import json
            d = json.loads(dudosa)
            # «Sí, llegaron 1000» confirma; repetir «llegaron 1000 sacos» sin el sí vuelve a preguntar
            confirmada = (abs(float(d["cantidad"]) - cantidad) < EPS and _dt(ahora(con)) - _dt(d["hora"]) <= timedelta(hours=2)
                          and bool(re.search(r"\b(si|confirmo|correcto|efectivamente|asi es)\b", t)))
            con.execute("DELETE FROM ajustes WHERE clave=?", (f"llegada_dudosa:{persona_id}:{mat['id']}",))
        ref = _referencia_de_llegada(con, mat["id"])
        if not confirmada and ref > EPS and cantidad > VECES_PLAUSIBLE * ref + EPS:
            return _pregunta_de_llegada(con, persona_id, mat, cantidad, "dudosa") if preguntar else None
    rid = registrar_recepcion(con, mat["id"], cantidad, persona_id)
    # «confirma»: la llegada ya estaba registrada por dato del pedido y esto la confirma (no suma otra)
    return {"tipo": "recepcion", "material": mat["id"], "cantidad": cantidad, "id": rid,
            **({"pedido": pedido} if pedido else {}),
            **({"confirma": True, "por_dato": ya["cantidad"]} if ya else {})}


def interpretar(con, persona_id, texto, boton=None, preguntar=False):
    """Mensajes de bodega sobre stock: «llegaron 40 sacos de pasta», «sí, están los 26», «no, hay 20».

    Devuelve {"tipo": "recepcion"|"conteo", ...} si lo reconoce y lo registra; None si no es de stock. Con
    `preguntar=True`, una llegada que no se puede anotar con seguridad (dos cantidades, ninguna, o mucho más de lo
    razonable) devuelve {"tipo": "pregunta", "texto": …}: quien llama manda ese texto y no se registra nada."""
    from voz.extraer import numeros_hablados, plano
    rol = con.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not rol or rol[0] != "bodega":
        return None
    t = _con_numeros(numeros_hablados(plano(boton or texto or "")))
    pedidos = _conteos_pedidos(con)
    if LLEGADA.search(t) and "?" not in t and not re.search(r"\b(llega|llegan|llegara|llegaran|manana)\b", t):
        r = _llegada(con, persona_id, t, pedidos, preguntar)
        if r or re.search(r"\d", t):
            return r                     # una llegada no es un conteo, aunque no se pueda anotar
    hay = _ultimo_afirmado(t)
    if hay is None and SI_SUELTO.fullmatch(t):
        dudosas = _dudosas(con, persona_id)
        ultima = con.execute("SELECT texto FROM mensajes WHERE persona_id=? AND direccion='saliente' "
                             "ORDER BY rowid DESC LIMIT 1", (persona_id,)).fetchone()
        if dudosas and (not pedidos or (ultima and "«Sí, llegaron " in (ultima[0] or ""))):
            # R9: un «sí» suelto a «¿Llegaron 1000 sacos de pasta muro?» no anota 1000 ni contesta otro conteo
            m, n = dudosas[0]
            return _pregunta_de_llegada(con, persona_id, m, n, "dudosa_sin_numero") if preguntar else None
    if not pedidos:
        return None
    repregunta = _repregunta_pendiente(con, persona_id)
    if repregunta and re.fullmatch(r"(otro numero|otra cantidad|no,? (es )?otro numero|no son)[.! ]*", t):
        return _pregunta_de_conteo(con, persona_id, repregunta, otro=True) if preguntar else None
    si = re.fullmatch(r"(si|si hay|si,? (estan|hay|cuadra)( todos| los \d+)?|correcto|cuadra|esta bien|estan)[.! ]*", t)
    if hay is None and not si:
        return None
    # R5 datos #1: el material es el que nombra el texto, aunque no sea el del conteo pedido («hay 10 artefactos»,
    # «tenemos 12 planchas», «de cerámica hay 76 m2»): ese conteo se anota a ese material y el de pasta sigue
    # pendiente. El conteo pedido se usa solo si el texto no nombra ningún material.
    ids = [p["id"] for p in pedidos]
    nombrado = material_mencionado(con, t, preferidos=ids)
    if si and hay is None and not nombrado:
        # «Sí, están» a la pregunta de conteo: vale para todos los materiales que esa pregunta nombró (menor R5).
        # R9 datos_simulados #1: nunca para un conteo que pidió la alerta de stock sospechoso («¿cuántos hay?»): un
        # «sí» sin número no es un conteo y no cierra la alerta. Se repregunta con el número esperado.
        dirigidos = [p for p in pedidos if not _pedido_por_alerta(con, p["id"])]
        if not dirigidos:
            return _pregunta_de_conteo(con, persona_id, repregunta or pedidos[0]) if preguntar else None
        salida = [_anotar_conteo(con, p, None, persona_id) for p in dirigidos]
        return {**salida[0], "otros": salida[1:]}
    # «Sí, son 10» o «Hay 7» después de la repregunta: es el material que se repreguntó
    mat = nombrado or repregunta or next((p for p in pedidos if not _pedido_por_alerta(con, p["id"])), pedidos[0])
    return _anotar_conteo(con, mat, hay, persona_id)


SI_SUELTO = re.compile(r"(si|si po|sip|correcto|asi es|efectivamente|confirmo|si,? confirmo|si,? correcto)[.! ]*")


def _pregunta_de_conteo(con, persona_id, mat, otro=False):
    """R9 datos_simulados #1: un «sí» no contesta «¿cuántos hay?». Se repregunta con el número que espera el sistema
    y dos botones [Sí, son N · Otro número]; «Otro número» pide el número escrito. Nada se anota hasta tener un número.
    Las frases sugeridas («Sí, son 10», «Hay __») se anotan al material de esta repregunta."""
    from . import textos
    from .db import guardar_ajuste
    n = disponible(con, mat["id"])[0]
    que = cuantos(mat)
    guardar_ajuste(con, f"conteo_repregunta:{persona_id}", json_dumps(
        {"material_id": mat["id"], "esperado": n, "hora": ahora(con)}))
    pregunta = f"¿{'cuántas' if que.split()[0].endswith('as') else 'cuántos'} {que}"
    if otro or n <= EPS:
        texto, botones = f"¿{pregunta[1].upper()}{pregunta[2:]} hay en bodega? Escríbeme el número: «Hay __».", None
    else:
        texto = (f"Para cerrar la revisión de stock necesito el número: {pregunta} contaste? Según los datos deberían "
                 f"ser {textos.numero(n)}. Si son {textos.numero(n)}, toca «Sí, son {textos.numero(n)}»; si no, "
                 "escríbeme «Hay __». No anoté nada todavía.")
        botones = [f"Sí, son {textos.numero(n)}", "Otro número"]
    return {"tipo": "pregunta", "material": mat["id"], "motivo": "conteo_sin_numero", "texto": texto,
            "botones": botones, "id": None}


def _repregunta_pendiente(con, persona_id):
    """El material de la repregunta de conteo de hoy a esta persona, si ese conteo sigue pendiente; si no, None."""
    import json
    from .db import ajuste
    try:
        d = json.loads(ajuste(con, f"conteo_repregunta:{persona_id}") or "null")
    except Exception:
        d = None
    if not d or (d.get("hora") or "")[:10] != ahora(con)[:10]:
        return None
    return next((p for p in _conteos_pedidos(con) if p["id"] == d["material_id"]), None)


_HORA_EN_TEXTO = re.compile(r"\b(?:a las?|tipo|como a las|para las|antes de las|despues de las|cerca de las|pasado las)\s+"
                           r"\d{1,2}(?:[:.]\d{2})?\b|\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:hrs?|horas|am|pm)\b")


def aviso_de_pedido(con, persona_id, texto):
    """R5 en_vivo #11: bodega avisa una llegada futura sin que haya una pregunta abierta («llegan ciento veinte planchas
    mañana a las diez», «llega pasado mañana a las 9»). El pedido abierto de ese material queda con el día, la hora y
    la cantidad que dijo bodega (si no hay pedido abierto y dio cantidad y día, se anota uno confirmado). No responde
    preguntas ni llegadas ya ocurridas. Devuelve {"tipo": "aviso_pedido", "material", "pedido", "fecha", "hora",
    "cantidad", "nuevo", "texto"} (el texto es el acuse para bodega) o None. Quien llama manda el acuse y reevalúa."""
    from canal.conversacion import interpretar_respuesta
    from voz.extraer import numeros_hablados, plano
    from . import avisos, bitacora, textos
    from .db import guardar_ajuste
    from .seguimiento import fecha_escrita
    rol = con.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not rol or rol[0] != "bodega" or not texto or "?" in texto or "¿" in texto:
        return None
    t = _con_numeros(numeros_hablados(plano(texto)))
    if not re.search(r"\b(llega|llegan|llegara|llegaran|llegaria|llegarian|viene|vienen|despachan|despacha|sale|salen)\b", t):
        return None
    hoy = ahora(con)[:10]
    resp = interpretar_respuesta(t, None, hoy)
    fecha, hora = fecha_escrita(t, hoy, resp.get("fecha")), resp.get("hora")
    if not (fecha or hora) or (fecha and fecha < hoy):
        return None
    n = re.search(rf"\b{NUMERO}\b", _HORA_EN_TEXTO.sub(" ", t))
    cantidad = float(n.group(1).replace(",", ".")) if n else None
    mat = material_mencionado(con, t)
    abiertos = [dict(p) for p in con.execute("SELECT * FROM pedidos WHERE estado!='recibido' ORDER BY fecha_llegada, id")
                if not mat or p["material_id"] == mat["id"]]
    if not mat and len({p["material_id"] for p in abiertos}) != 1:
        return None                     # no dice de qué material y hay más de uno (o ninguno) en juego: no se adivina
    ped, nuevo = (abiertos[0] if abiertos else None), False
    if ped:
        con.execute("UPDATE pedidos SET estado='confirmado', fecha_llegada=COALESCE(?, fecha_llegada), "
                    "hora_llegada=COALESCE(?, hora_llegada), cantidad=COALESCE(?, cantidad) WHERE id=?",
                    (fecha, hora, cantidad, ped["id"]))
    elif mat and cantidad and fecha:
        pid = siguiente_id(con, "pedidos", "PED-")
        con.execute("INSERT INTO pedidos(id, material_id, cantidad, fecha_llegada, estado, hora_llegada) "
                    "VALUES(?,?,?,?,'confirmado',?)", (pid, mat["id"], cantidad, fecha, hora))
        ped, nuevo = {"id": pid}, True
    else:
        return None
    ped = dict(con.execute("SELECT * FROM pedidos WHERE id=?", (ped["id"],)).fetchone())
    m = con.execute("SELECT * FROM materiales WHERE id=?", (ped["material_id"],)).fetchone()
    que = cuantos(m, float(ped["cantidad"]))           # nunca «120 planchas de plancha de yeso cartón»
    cuando = textos.cuando(ped["fecha_llegada"], hoy) + (f" a las {ped['hora_llegada']}" if ped.get("hora_llegada") else "")
    guardar_ajuste(con, f"aviso_pedido:{ped['id']}:{ahora(con)}", json_dumps(
        {"persona_id": persona_id, "fecha": ped["fecha_llegada"], "hora": ped.get("hora_llegada"), "cantidad": ped["cantidad"],
         "nuevo": nuevo}))
    bitacora.anotar(con, "conteo", f"Bodega avisa: el pedido {ped['id']} llega {cuando}",
                    f"{que}. Dato de bodega por WhatsApp; cuenta como llegada cuando llegue, no antes.", personas=[persona_id])
    return {"tipo": "aviso_pedido", "material": ped["material_id"], "pedido": ped["id"], "fecha": ped["fecha_llegada"],
            "hora": ped.get("hora_llegada"), "cantidad": float(ped["cantidad"]), "nuevo": nuevo,
            "texto": f"Anotado: el pedido {ped['id']} ({que}) llega {cuando}. Cuando llegue, avísame y lo cuento."}


def _cerrar_alerta_con_conteo(con, mat, contado, esperado_, conteo_id):
    """R7 menor (datos): bodega contó el material de la alerta de stock sospechoso («Hay 10 artefactos»). El agente
    vuelve sobre la alerta: a oficina técnica le dice qué dio el conteo. Si el conteo difiere más de 15 %, ya salió la
    alerta por conteo (`alerta_por_conteo`) y no se repite."""
    from . import avisos, bitacora, textos
    from .db import guardar_ajuste
    from .herramientas import notificar
    hoy = ahora(con)[:10]
    guardar_ajuste(con, f"stock_sospechoso_contado:{hoy}:{mat['id']}", str(conteo_id))
    if con.execute("SELECT 1 FROM ajustes WHERE clave=?", (f"stock_sospechoso_conteo:{hoy}:{mat['id']}",)).fetchone():
        return
    nombre = avisos.material_corto(mat["nombre"])
    e = esperado_ if isinstance(esperado_, dict) else {"cantidad": float(esperado_)}
    base = e["cantidad"]
    cuadra = abs(contado - base) < 1 or (base > EPS and abs(contado - base) / base <= UMBRAL_SOSPECHOSO)
    origen = f" (según {_origen_esperado(con, e)})" if e.get("fuente") else ""
    # R9 menor (datos): el «cuadra» dice con qué cuadra. La alerta comparaba lo que el avance dice que se usó con las
    # salidas que registró bodega; si el material está, la diferencia es de vales, no de material.
    usados = salidas = None
    try:
        from . import fuentes
        a = next((x for x in fuentes.alertas_stock(con).get("alertas", []) if x.get("material_id") == mat["id"]), None)
        if a:
            usados, salidas = round(a["teorico"]), round(a["salidas"])
    except Exception:
        pass
    if cuadra and usados is not None and usados > salidas:
        falta = usados - salidas
        cierre = (f"Cuadra con el avance: el material está. Según el avance se usaron {textos.numero(usados)} y bodega "
                  f"registró {textos.numero(salidas)} salida{'' if salidas == 1 else 's'}, así que lo más probable es que "
                  f"falte{'' if falta == 1 else 'n'} {textos.numero(falta)} vale{'' if falta == 1 else 's'} de salida, "
                  "no material. Queda respondida la alerta; el conteo manda por 24 horas.")
    elif cuadra:
        cierre = "Cuadra: el material está. Queda respondida la alerta; el conteo manda por 24 horas."
    else:
        cierre = "No cuadra. El conteo manda por 24 horas; conviene revisar los vales de hoy."
    texto = (f"Revisión de stock: bodega contó {cuantos(mat, contado)} a las {ahora(con)[11:16]}; el stock esperado "
             f"era {textos.numero(base)}{origen}. " + cierre)
    for (p,) in con.execute("SELECT id FROM personas WHERE rol='oficina_tecnica'").fetchall():
        notificar(p, texto, clave=f"stock_sospechoso_contado:{conteo_id}:{p}", con=con)
    bitacora.anotar(con, "conteo", f"Alerta de stock de {nombre}: bodega contó {textos.numero(contado)}",
                    texto, personas=[])


def _pedido_por_alerta(con, material_id):
    from .db import ajuste
    return (ajuste(con, f"conteo_pedido:{ahora(con)[:10]}:{material_id}") or "") == "stock sospechoso"


def _anotar_conteo(con, mat, cantidad, persona_id):
    e = esperado(con, mat["id"])
    antes = e["cantidad"]
    cantidad = antes if cantidad is None else cantidad
    por_alerta = _pedido_por_alerta(con, mat["id"])
    cid = registrar_conteo(con, mat["id"], cantidad, persona_id)
    if por_alerta:
        _cerrar_alerta_con_conteo(con, mat, cantidad, e, cid)
    if abs(cantidad - antes) < EPS:
        # ESPEC §17.2: un «Sí, están» que solo confirma lo que ya cuadraba no libera nada «por respuesta»
        from .db import guardar_ajuste
        guardar_ajuste(con, f"conteo_confirma:{ahora(con)}:{persona_id}", cid)
    return {"tipo": "conteo", "material": mat["id"], "cantidad": cantidad, "id": cid, "confirma": abs(cantidad - antes) < EPS}


def _conteos_pedidos(con):
    """Materiales con conteo dirigido pedido hoy y todavía sin respuesta."""
    hoy = ahora(con)[:10]
    salida = []
    for (clave,) in con.execute("SELECT clave FROM ajustes WHERE clave LIKE ?", (f"conteo_pedido:{hoy}:%",)):
        material_id = clave.split(":")[-1]
        if con.execute("SELECT 1 FROM ajustes WHERE clave=?", (f"conteo_respondido:{hoy}:{material_id}",)).fetchone():
            continue
        m = con.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone()
        if m:
            salida.append(dict(m))
    return salida


def para_la_vista(con):
    hoy = ahora(con)[:10]
    pedidos = {k.split(":")[-1] for (k,) in con.execute("SELECT clave FROM ajustes WHERE clave LIKE ?", (f"conteo_pedido:{hoy}:%",))}
    sospechosos = alertas_por_conteo(con)
    salida = []
    for m in con.execute("SELECT * FROM materiales ORDER BY id"):
        e = esperado(con, m["id"])
        usado, fuente, hora = e["cantidad"], e["fuente"], e["hora"]
        conteo = ultimo_conteo(con, m["id"])
        por_reg = con.execute("SELECT COALESCE(SUM(cantidad),0) FROM recepciones WHERE material_id=? AND "
                              "estado='por_regularizar' AND fecha_hora<=?", (m["id"], ahora(con))).fetchone()[0]
        salida.append({"material_id": m["id"], "nombre": m["nombre"], "unidad": m["unidad"], "usado": usado,
                       "fuente": fuente, "hora": hora, "erp": m["stock"],
                       "conteo": conteo["cantidad"] if conteo else None,
                       "conteo_hora": conteo["fecha_hora"] if conteo else None, "por_regularizar": por_reg,
                       # ESPEC §17.1: el dato y lo que se gastó desde entonces (stock esperado = dato − consumo cerrado)
                       "dato": e["dato"], "consumo_cerrado": [{"tarea_id": t, "cantidad": q, "hora": h}
                                                              for t, q, h in e["consumos"]],
                       "conteo_pedido": m["id"] in pedidos, "plazo_entrega_dias": m["plazo_entrega_dias"],
                       "critico": bool(m["critico"]),
                       # ESPEC §3.1: conteo con más de 15 % de diferencia contra el esperado (últimas 24 horas)
                       "sospechoso": sospechosos.get(m["id"])})
    return salida
