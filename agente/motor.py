"""Revisión de la tarde anterior: seis chequeos por tarea, reservas y regla de tarea previa.

El código decide y calcula. Aquí no hay modelos de lenguaje: stock, fechas, asistencia,
protocolos y dependencias salen de la base. Las funciones `revisar_*` no escriben nada;
`revision_de_la_tarde` y `reevaluar` son las que dejan restricciones, estados y avisos.

El agente nunca lee las tablas de evaluación (solo evaluar.py).
"""
import math
import re
from collections import defaultdict
from datetime import datetime

import config
from . import textos
from .db import abrir, ahora, fecha_hoy, siguiente_id, sumar_dias, ajuste, guardar_ajuste, FORMATO
from .estados import cambiar_estado

CHEQUEOS = ("material", "cuadrilla", "equipo", "subcontrato", "protocolo", "tarea_previa")
ABIERTAS = ("abierta", "en_seguimiento", "escalada")
FIN_SEMANA = 5          # la semana simulada va de lunes a sábado
EPS = 1e-9


def _tareas_en_ventana(con, desde, hasta):
    return [dict(r) for r in con.execute(
        """SELECT t.*, cu.empresa_id, cu.capataz_id, cu.nombre AS cuadrilla,
                  p.nombre AS partida_nombre, p.rendimiento_dia, p.verificable_imagen
             FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id JOIN partidas p ON p.id=t.partida_id
            WHERE t.fecha_inicio BETWEEN ? AND ? AND t.estado NOT IN ('en_ejecucion','cumplida','desviada')
            ORDER BY t.fecha_inicio, t.id""", (desde, hasta))]


def _persona_con_rol(con, rol, empresa_id=None):
    sql, args = "SELECT id FROM personas WHERE rol=?", [rol]
    if empresa_id:
        sql += " AND empresa_id=?"
        args.append(empresa_id)
    fila = con.execute(sql + " ORDER BY id", args).fetchone()
    return fila[0] if fila else None


def necesita(cantidad, por_unidad):
    return math.ceil(cantidad * por_unidad - EPS)


def _recinto(con, recinto_id):
    return dict(con.execute("SELECT * FROM recintos WHERE id=?", (recinto_id,)).fetchone())


def _llegadas(con, prometidos=False):
    """Pedidos que cuentan: confirmados o recibidos, desde su fecha de llegada. Una promesa de palabra («solicitado»)
    solo se cuenta para estimar cuánto faltaría si se cumple; no libera nada."""
    llegadas = defaultdict(list)
    # un pedido atrasado sigue confirmado: cuenta desde su nueva fecha (escenario «El proveedor atrasa la OC»)
    # 'recibido' no: lo recibido ya está en el stock (seguimiento.avisar_llegadas crea la recepción); contarlo aquí lo
    # sumaría dos veces (VERIFICACION_R4 datos #1, arreglo de STOCK)
    estados = "('confirmado','atrasado','solicitado')" if prometidos else "('confirmado','atrasado')"
    for p in con.execute(f"SELECT * FROM pedidos WHERE estado IN {estados}"):
        fecha = p["fecha_llegada"]
        hora = p["hora_llegada"] if "hora_llegada" in p.keys() else None
        if hora and hora > config.HORA_LLEGADA_UTIL:
            fecha = sumar_dias(fecha, 1)          # «llega a las 10»: no sirve para lo que parte ese día a primera hora
        llegadas[p["material_id"]].append((fecha, p["cantidad"]))
    return llegadas


def _recetas(con):
    por_partida = defaultdict(list)
    for r in con.execute("SELECT * FROM receta_material"):
        por_partida[r["partida_id"]].append((r["material_id"], r["cantidad_por_unidad"]))
    return por_partida


def _pct_declarado(con, tarea_id):
    from .stock import avance_cerrado
    return avance_cerrado(con, tarea_id, ahora(con))[0]


def _tiene_cierre(con, tarea_id, hoy):
    return bool(con.execute("SELECT 1 FROM cierre_tarea WHERE tarea_id=? AND fecha=?", (tarea_id, hoy)).fetchone()
                or con.execute("SELECT 1 FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id "
                               "WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=?", (tarea_id, hoy)).fetchone())


def _retienen_hoy(con, hoy):
    """ESPEC §17.1: una tarea de hoy que todavía no cierra retiene su material hasta la revisión de las 18:00 de hoy
    (con el cierre de las 17:00 hecho). Desde esa revisión suelta su material la que cerró o la que no pudo partir
    (bloqueada); sin cierre sigue reteniendo. Lo que no se ejecutó queda libre salvo que se reprograme:
    entonces vuelve a la cola con su nueva fecha. Lo que ya cerró es consumo cerrado (stock.esperado), no retención."""
    revisada = ajuste(con, f"revision:{hoy}")
    salida = []
    for r in con.execute("""SELECT t.*, cu.empresa_id, cu.capataz_id, cu.nombre AS cuadrilla FROM tareas t
                             JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                            WHERE t.fecha_inicio=? AND t.estado NOT IN ('en_ejecucion','cumplida','desviada')
                            ORDER BY t.id""", (hoy,)).fetchall():
        t = dict(r)
        # después de la revisión suelta su material solo la que cerró (cierre o reporte de hoy) o la que no pudo partir
        # (bloqueada); una sin cierre sigue reteniendo lo que le falta (VERIFICACION_R4 last_planner #5, arreglo de STOCK)
        if revisada and (t["estado"] == "bloqueada" or _tiene_cierre(con, t["id"], hoy)):
            continue
        pct = _pct_declarado(con, t["id"])
        if pct < 100:
            t["cantidad"] = t["cantidad"] * (100 - pct) / 100
            t["_solo_material"] = True
            salida.append(t)
    return salida


def _frenada(con, t):
    """La tarea está bloqueada hoy: por su estado, o porque su tarea previa lo está."""
    if t.get("estado") == "bloqueada":
        return True
    return bool(con.execute("""SELECT 1 FROM dependencias d JOIN tareas p ON p.id=d.depende_de
                                WHERE d.tarea_id=? AND (p.estado='bloqueada' OR EXISTS (SELECT 1 FROM restricciones r
                                      WHERE r.tarea_id=p.id AND r.estado NOT IN ('liberada','vencida')
                                        AND r.origen!='revision_plan'))""", (t["id"],)).fetchone())


def _dia_corto(fecha):
    return textos.nombre_dia(fecha)[:3]


def avisos_plural(unidad):
    from .avisos import plural_unidad
    return plural_unidad(unidad)


def desglose_texto(d, unidad="", forma="formula", con=None):
    """El desglose de §17.1 en palabras. forma='formula': «26 en bodega − 8 para T-018 (mié) − 18 para T-020 (mié,
    hoy bloqueada) = 0 para el jueves». forma='frase': «T-030 (jueves): 0 sacos libres. De los 26 en bodega, 8 son
    para T-018 (mié) y 18 para T-020 (mié, hoy bloqueada). Si T-020 no parte el miércoles, esos 18 quedan para T-030.»
    Con `con`, la frase nombra las tareas como en obra, sin códigos (para bodega y capataces): «La primera mano del
    dormitorio 301 (jueves): 0 sacos libres. De los 26 en bodega, 8 son para la … (mié) …»."""
    antes = [x for x in d["antes"] if x["cantidad"] > EPS]
    if con is not None:
        from .avisos import descripcion

        def nombre(tid):
            return descripcion(con, tid)
    else:
        def nombre(tid):
            return tid

    def etiqueta(x):
        return f"{nombre(x['tarea_id'])} ({_dia_corto(x['fecha'])}{', hoy bloqueada' if x['bloqueada'] else ''})"
    llegan = f" + {textos.numero(d['llegan'])} que llegan" if d.get("llegan") else ""
    if forma == "formula":
        resta = "".join(f" − {textos.numero(x['cantidad'])} para {etiqueta(x)}" for x in antes)
        return (f"{textos.numero(d['stock'])} en bodega{llegan}{resta} = {textos.numero(d['libres'])} para el "
                f"{textos.nombre_dia(d['fecha'])}")
    unidad_pl = unidad or "unidades"
    cabeza = nombre(d["tarea_id"])
    texto = (f"{cabeza[0].upper() + cabeza[1:]} ({textos.nombre_dia(d['fecha'])}): {textos.numero(d['libres'])} "
             f"{unidad_pl} libres.")
    if antes:
        texto += (f" De los {textos.numero(d['stock'])} en bodega{llegan}, "
                  + textos.unir([f"{textos.numero(x['cantidad'])} {'es' if x['cantidad'] == 1 else 'son'} para {etiqueta(x)}"
                                 if i == 0 else f"{textos.numero(x['cantidad'])} para {etiqueta(x)}"
                                 for i, x in enumerate(antes)]) + ".")
    bloqueadas = [x for x in antes if x["bloqueada"]]
    if bloqueadas:
        b = bloqueadas[0]
        cuando_b = textos.cuando(b["fecha"], d["hoy"]) if d.get("hoy") and b["fecha"] > d["hoy"] else \
            ("hoy" if b["fecha"] == d.get("hoy") else f"el {textos.nombre_dia(b['fecha'])}")
        texto += (f" Si {nombre(b['tarea_id'])} no parte {cuando_b}, esos {textos.numero(b['cantidad'])} "
                  f"quedan para {nombre(d['tarea_id'])}.")
    return texto


def _material_ok(con, tarea, consumido, stock, llegadas, recetas, reservar=False):
    """Devuelve (faltantes, usos). faltantes: [(material, necesita, quedan)]."""
    faltan, usos = [], []
    for material, por_unidad in recetas.get(tarea["partida_id"], []):
        n = necesita(tarea["cantidad"], por_unidad)
        quedan = (stock[material] + sum(c for f, c in llegadas[material] if f <= tarea["fecha_inicio"])
                  - consumido[material])
        usos.append((material, n))
        if n > quedan + EPS:
            faltan.append((material, n, max(quedan, 0)))
    return faltan, usos


def revisar_recetas(desde=None, hasta=None, con=None, prometidos=False):
    """Seis chequeos sobre las tareas de la ventana. No escribe nada."""
    with abrir(con) as c:
        hoy, reloj = fecha_hoy(c), ahora(c)
        manana = sumar_dias(hoy, 1)
        desde = desde or manana
        hasta = hasta or max(sumar_dias(c.execute("SELECT semana_inicio FROM obra").fetchone()[0], FIN_SEMANA), desde)
        tareas = _tareas_en_ventana(c, desde, hasta)
        ids = {t["id"] for t in tareas}
        from .stock import stocks
        stock = stocks(c)              # conteo de 24 h > recibido por regularizar > ERP (ESPEC §3.1)
        materiales = {m["id"]: dict(m) for m in c.execute("SELECT * FROM materiales")}
        llegadas, recetas = _llegadas(c, prometidos), _recetas(c)
        recetas_req = defaultdict(list)
        for r in c.execute("SELECT * FROM receta_requisito"):
            recetas_req[r["partida_id"]].append((r["tipo"], r["referencia"]))
        consumido = defaultdict(float)
        consumos = defaultdict(list)       # material -> [(fecha, cantidad)] para revisar las reservas por fecha
        resumen = {m: {"stock": stock[m], "semana": 0, "faltan": 0, "por_dia": defaultdict(int),
                       "fechas_faltan": [], "pedido": None} for m in stock}
        directas = defaultdict(list)       # tarea -> hallazgos propios
        faltantes_datos = []               # datos que no existen: se vuelven pregunta, no liberación

        def hallar(t, tipo, detalle, responsable, **extra):
            directas[t["id"]].append(dict(tarea_id=t["id"], tipo=tipo, detalle=detalle,
                                          responsable_id=responsable, fecha=t["fecha_inicio"], **extra))

        # 1. Material (ESPEC §17.1): una sola regla. El stock esperado se compromete en el orden de fecha del plan y una
        # tarea comprometida retiene su material aunque hoy esté bloqueada, hasta que su día pase sin ejecutarse
        # (revisión de las 18:00 de ese día) o el jefe de terreno la reprograme (vuelve a la cola con su nueva fecha).
        compromisos = defaultdict(list)      # material -> [{tarea_id, fecha, cantidad, bloqueada}] en orden
        desglose = defaultdict(dict)         # tarea -> material -> {stock, llegan, antes, libres, ...}
        cola = sorted(_retienen_hoy(c, hoy) + tareas, key=lambda x: (x["fecha_inicio"], x["id"]))
        for t in cola:
            faltan, usos = _material_ok(c, t, consumido, stock, llegadas, recetas)
            quedan_por = {f[0]: f[2] for f in faltan}
            for material, n in usos:
                llegan = sum(q for f, q in llegadas[material] if f <= t["fecha_inicio"])
                desglose[t["id"]][material] = {
                    "tarea_id": t["id"], "fecha": t["fecha_inicio"], "hoy": hoy, "stock": stock[material],
                    "llegan": llegan, "antes": [dict(x) for x in compromisos[material]], "necesita": n,
                    "libres": max(0.0, stock[material] + llegan - consumido[material])}
                usado = quedan_por.get(material, n)          # si falta, se gasta lo que quedaba y el resto falta
                if usado > 0:
                    consumido[material] += usado
                    consumos[material].append((t["fecha_inicio"], usado))
                    compromisos[material].append({"tarea_id": t["id"], "fecha": t["fecha_inicio"], "cantidad": usado,
                                                  "bloqueada": _frenada(c, t)})
            if t.get("_solo_material"):
                continue
            for material, n in usos:
                resumen[material]["semana"] += n
                resumen[material]["por_dia"][t["fecha_inicio"]] += n
            for material, n, quedan in faltan:
                m = materiales[material]
                resumen[material]["faltan"] += n - quedan
                resumen[material]["fechas_faltan"].append(t["fecha_inicio"])
                d = desglose[t["id"]][material]
                hallar(t, "material",
                       f"{m['nombre']}: se necesitan {textos.numero(n)} y quedan {textos.numero(quedan)} libres para "
                       f"el {textos.nombre_dia(t['fecha_inicio'])} (unidad: {m['unidad']}). "
                       f"{desglose_texto(d)}.",
                       _persona_con_rol(c, "bodega"), material=material, necesita=n, quedan=quedan,
                       desglose=desglose_texto(d, avisos_plural(m["unidad"]), "frase"))
        for t in tareas:
            recinto = _recinto(c, t["recinto_id"])
            if not recetas.get(t["partida_id"]):
                faltantes_datos.append((t["id"], "receta"))       # sin receta no se sabe qué consume: no se libera
            # 2. Cuadrilla.
            asis = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                             (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
            if not asis:
                faltantes_datos.append((t["id"], "cuadrilla"))
            elif asis["confirmados"] < asis["requeridos"]:
                hallar(t, "mano_obra",
                       f"La cuadrilla tiene {asis['confirmados']} de {asis['requeridos']} trabajadores confirmados "
                       f"para el {textos.nombre_dia(t['fecha_inicio'])}.", t["capataz_id"],
                       confirmados=asis["confirmados"], requeridos=asis["requeridos"])
            # 3 y 5. Equipo y protocolo, según la receta de la partida.
            for tipo, ref in recetas_req.get(t["partida_id"], []):
                if tipo == "equipo":
                    disp = c.execute("SELECT * FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?",
                                     (ref, t["fecha_inicio"])).fetchone()
                    nombre = c.execute("SELECT nombre FROM equipos WHERE id=?", (ref,)).fetchone()[0].lower()
                    if not disp:
                        faltantes_datos.append((t["id"], "equipo"))
                    elif disp["disponibles"] < 1:
                        hallar(t, "equipo", f"No hay {nombre} disponible {textos.cuando(t['fecha_inicio'], hoy)}.",
                               _persona_con_rol(c, "jefe_terreno"), equipo=ref, nota=disp["nota"])
                elif tipo == "protocolo":
                    prot = c.execute("SELECT * FROM protocolos WHERE recinto_id=? AND tipo=?",
                                     (t["recinto_id"], ref)).fetchone()
                    if not prot:
                        faltantes_datos.append((t["id"], "protocolo"))
                    elif prot["estado"] != "aprobado":
                        hallar(t, "protocolo",
                               f"El protocolo de {ref.replace('_', ' ')} no está aprobado: no se puede cerrar.",
                               _persona_con_rol(c, "oficina_tecnica"), protocolo=prot["id"])
            # 4. Subcontrato.
            empresa = c.execute("SELECT * FROM empresas WHERE id=?", (t["empresa_id"],)).fetchone()
            if empresa["tipo"] == "subcontrato":
                conf = c.execute("SELECT * FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                                 (t["empresa_id"], t["fecha_inicio"])).fetchone()
                if not conf:
                    faltantes_datos.append((t["id"], "subcontrato"))
                elif conf["estado"] != "confirmado" and \
                        ajuste(c, f"subcontrato_tarea:{t['id']}:{t['fecha_inicio']}") != "confirmado":
                    # R9 (CONVERSACION): «sí, pero sin las ventanas» confirma por tarea; lo confirmado no se reabre
                    hallar(t, "subcontrato",
                           f"El subcontrato no ha confirmado su asistencia para el {textos.nombre_dia(t['fecha_inicio'])}.",
                           _persona_con_rol(c, "contacto_subcontrato", t["empresa_id"]), empresa=t["empresa_id"])

        # 6. Tarea previa (regla de los casos a a e). Lee el reporte del día, no el estado del plan.
        revision_hora = ajuste(c, f"revision:{hoy}")
        previas = defaultdict(list)
        for d in c.execute("SELECT * FROM dependencias"):
            previas[d["tarea_id"]].append(d["depende_de"])
        arrastre, a_verificar, por_confirmar, en_replica, declaradas = {}, [], [], [], {}
        for t in tareas:
            for pid in previas.get(t["id"], []):
                p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                   "WHERE t.id=?", (pid,)).fetchone())
                abiertas_db = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') "
                                        "AND origen!='revision_plan'", (pid,)).fetchall()
                if pid in ids:
                    if directas.get(pid) or abiertas_db:                      # caso b
                        arrastre.setdefault(t["id"], []).append(pid)
                    continue
                if p["estado"] == "bloqueada" or abiertas_db:                  # caso a
                    from .avisos import de as _de, descripcion as _desc
                    # ESPEC §15.3: si la previa está frenada por algo que su capataz no resuelve (falta material,
                    # imagen), no se le pregunta si la termina ni se escala su «silencio».
                    # Responsable: el capataz de esta tarea (a él se le avisa y se le ofrece la reserva), no el de
                    # la previa, que no puede destrabarla.
                    propio = c.execute("SELECT capataz_id FROM cuadrillas WHERE id=?", (t["cuadrilla_id"],)).fetchone()
                    hallar(t, "tarea_previa",
                           _de(f"Depende de {_desc(c, pid)} ({pid}), que está bloqueada."),
                           propio[0] if propio else p["capataz_id"], previa=pid, previa_bloqueada=True)
                    continue
                # ESPEC §17.4: la previa se revisa por su cierre real, cualquiera sea su estado en el plan. Una previa
                # cumplida, o que todavía no le toca (es de hoy y no cierra, o es futura), no frena nada.
                # R9: si la dejó «cumplida» el cierre de HOY, igual pasa por la imagen de las 18:00 (casos c y d).
                cumplida_hoy = p["estado"] == "cumplida" and c.execute(
                    "SELECT 1 FROM cierre_tarea WHERE tarea_id=? AND fecha=?", (pid, hoy)).fetchone()
                if (p["estado"] in ("cumplida", "desviada") and not cumplida_hoy) or p["fecha_fin"] > hoy:
                    continue
                if p["fecha_fin"] == hoy and not revision_hora:
                    continue                    # es de hoy y la jornada no ha cerrado: su cierre se mira a las 18:00
                from .cierre import reabierta
                if reabierta(c, pid, hoy):
                    # §21.2 (R8): su capataz la corrigió y no ha confirmado lo nuevo: lo que depende de ella no parte
                    from .avisos import de as _de, descripcion as _desc
                    hallar(t, "tarea_previa", _de(f"{_desc(c, pid).capitalize()} ({pid}) se reabrió: su capataz corrigió "
                                                  "el avance y falta que lo confirme."), p["capataz_id"], previa=pid)
                    continue
                decl_hoy = _declaracion(c, pid, hoy)
                decl = decl_hoy or _declaracion_ultima(c, pid)
                if decl is not None and decl_hoy is None and decl["avance_declarado_pct"] >= 100:
                    continue                                                   # cerró antes de hoy: terminada
                if t["fecha_inicio"] != manana and not (decl and decl["avance_declarado_pct"] < 100):
                    continue                    # una dependiente más adelante solo se frena si la previa quedó a medias
                if decl is None:                                               # caso e
                    por_confirmar.append((t["id"], pid))
                elif decl["avance_declarado_pct"] >= 100:
                    declaradas[t["id"]] = (pid, decl)
                    verif = c.execute("SELECT * FROM verificaciones WHERE tarea_id=? AND creada<=? "
                                      "ORDER BY creada DESC, id DESC", (pid, reloj)).fetchone()
                    despues = bool(revision_hora) and decl["fecha_hora"] > revision_hora
                    if verif and verif["estado"] == "con_diferencia":
                        en_replica.append((t["id"], pid))                      # espera la réplica del capataz
                    elif verif or despues:
                        continue                                               # caso d, o declarada tras la revisión
                    elif not c.execute("SELECT 1 FROM capturas_360 WHERE recinto_id=? AND substr(fecha_hora,1,10)=? "
                                       "AND fecha_hora<=?", (p["recinto_id"], hoy, reloj)).fetchone():
                        continue                                               # sin imagen del recinto: vale lo declarado
                    else:
                        a_verificar.append((t["id"], pid))                     # caso c
                else:
                    hallar(t, "tarea_previa",
                           f"{pid} fue declarada al {decl['avance_declarado_pct']} % y esta tarea depende de ella.",
                           p["capataz_id"], previa=pid)

        # D4 (ui_ux R5 #2): lo que el jefe de terreno liberó por orden hoy, para esa tarea y esa variable, no se vuelve
        # a crear ni a preguntar al reevaluar. Solo él la cambia (o pasa el día).
        por_orden = _liberadas_por_orden(c, hoy)
        for tid in list(directas):
            directas[tid] = [h for h in directas[tid] if (h["tarea_id"], h["tipo"]) not in por_orden]
            if not directas[tid]:
                del directas[tid]
        restricciones = [h for t in tareas for h in directas.get(t["id"], [])]
        con_otra_restriccion = {r[0] for r in c.execute(
            "SELECT tarea_id FROM restricciones WHERE estado NOT IN ('liberada','vencida') AND origen!='revision_plan'")}
        frenadas = [t for t in tareas if directas.get(t["id"]) or t["id"] in con_otra_restriccion]
        reservas = _elegir_reservas(c, frenadas, consumos, stock, llegadas, recetas, recetas_req, hoy)
        return {
            "ahora": reloj, "desde": desde, "hasta": hasta,
            "tareas_revisadas": [t["id"] for t in tareas],
            "restricciones": restricciones,
            "arrastre": arrastre,
            "a_verificar": a_verificar,
            "por_confirmar": por_confirmar,
            "en_replica": en_replica,
            "datos_faltantes": faltantes_datos,
            "reservas": reservas,
            "material": _resumen_material(resumen, materiales, c),
            "desglose": {t: dict(ms) for t, ms in desglose.items()},
        }


def _liberadas_por_orden(con, hoy):
    """(tarea, variable) que el jefe de terreno liberó por orden («libera el tabique del 401») y cuyo día no ha pasado.
    La orden vale hasta el día de la tarea, incluido el plan de las 07:00."""
    cols = {f[1] for f in con.execute("PRAGMA table_info(restricciones)")}
    if "liberada_como" not in cols:
        return set()
    return {(r[0], r[1]) for r in con.execute(
        """SELECT r.tarea_id, r.tipo FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
            WHERE r.estado='liberada' AND r.liberada_como='orden' AND t.fecha_inicio>=?""", (hoy,))}


def _declaracion(con, tarea_id, hoy):
    """La declaración vigente de hoy: la última, visible a la hora simulada."""
    fila = con.execute(
        """SELECT rt.*, r.fecha_hora, r.persona_id FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
            WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
            ORDER BY r.fecha_hora DESC, r.id DESC LIMIT 1""", (tarea_id, hoy, ahora(con))).fetchone()
    return dict(fila) if fila else None


def _declaracion_ultima(con, tarea_id):
    """La última declaración de la tarea, de cualquier día, visible a la hora simulada (cierre o reporte)."""
    fila = con.execute(
        """SELECT rt.*, r.fecha_hora, r.persona_id FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
            WHERE rt.tarea_id=? AND r.fecha_hora<=? ORDER BY r.fecha_hora DESC, r.id DESC LIMIT 1""",
        (tarea_id, ahora(con))).fetchone()
    cierre = con.execute("SELECT avance_pct, hora, persona_id FROM cierre_tarea WHERE tarea_id=? AND hora<=? "
                         "ORDER BY hora DESC LIMIT 1", (tarea_id, ahora(con))).fetchone()
    if cierre and (not fila or cierre["hora"] > fila["fecha_hora"]):
        return {"tarea_id": tarea_id, "avance_declarado_pct": cierre["avance_pct"], "fecha_hora": cierre["hora"],
                "persona_id": cierre["persona_id"], "causa": None}
    return dict(fila) if fila else None


def _resumen_material(resumen, materiales, con):
    salida = {}
    for m, r in resumen.items():
        if not r["semana"]:
            continue
        faltantes = sorted(r["fechas_faltan"])
        pedido = con.execute("SELECT id, cantidad, fecha_llegada, estado FROM pedidos WHERE material_id=? "
                             "AND estado!='recibido' ORDER BY fecha_llegada", (m,)).fetchone()
        salida[m] = {"nombre": materiales[m]["nombre"], "unidad": materiales[m]["unidad"], "stock": r["stock"],
                     "semana": r["semana"], "por_dia": dict(sorted(r["por_dia"].items())), "faltan": r["faltan"],
                     "desde": faltantes[0] if faltantes else None, "hasta": faltantes[-1] if faltantes else None,
                     "pedido": dict(pedido) if pedido else None}
    return salida


def _elegir_reservas(con, frenadas, consumos, stock, llegadas, recetas, recetas_req, hoy):
    """La reserva de cada tarea frenada. Usa agente.reserva (ESPEC §6: plan antes que bolsa, filtros duros y orden
    lexicográfico). Una propuesta ya hecha se mantiene. Si el módulo no está, queda la regla anterior."""
    try:
        from . import reserva
        elegir = reserva.elegir_reservas
    except (ImportError, AttributeError):
        return reservar_tareas(con, frenadas, consumos, stock, llegadas, recetas, recetas_req, hoy)
    previas = {r[0]: r[1] for r in con.execute("SELECT tarea_id, reserva_id FROM propuestas_reserva")}
    nuevas = [t for t in frenadas if t["id"] not in previas]
    salida = {t["id"]: previas[t["id"]] for t in frenadas if t["id"] in previas}
    if nuevas:
        elegidas = elegir(con, nuevas)
        usadas = set(previas.values())
        for t in nuevas:
            r = elegidas.get(t["id"])
            salida[t["id"]] = r if r and r not in usadas else None
            if r:
                usadas.add(r)
    return salida


def reservar_tareas(con, tareas_con_restriccion, consumos, stock, llegadas, recetas, recetas_req, hoy):
    """Una reserva por tarea bloqueada, de su misma cuadrilla y que pase la misma receta. Nunca se repite."""
    usadas = {r[0] for r in con.execute("SELECT reserva_id FROM propuestas_reserva")} if _existe(con, "propuestas_reserva") else set()
    asignadas = {}
    for t in sorted(tareas_con_restriccion, key=lambda x: (x["fecha_inicio"], x["id"])):
        asignadas[t["id"]] = None
        previa = con.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (t["id"],)).fetchone() \
            if _existe(con, "propuestas_reserva") else None
        if previa:
            asignadas[t["id"]] = previa[0]
            continue
        for r in con.execute("SELECT * FROM tareas_reserva WHERE cuadrilla_id=? ORDER BY id", (t["cuadrilla_id"],)):
            if r["id"] in usadas or r["id"] in asignadas.values():
                continue
            if _reserva_pasa(con, dict(r), t["fecha_inicio"], consumos, stock, llegadas, recetas, recetas_req):
                asignadas[t["id"]] = r["id"]
                break
    return asignadas


def _existe(con, tabla):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (tabla,)).fetchone())


def _reserva_pasa(con, r, fecha, consumos, stock, llegadas, recetas, recetas_req):
    """La reserva pasa la misma receta que la tarea que reemplaza, en la fecha de esa tarea."""
    for material, por_unidad in recetas.get(r["partida_id"], []):
        n = necesita(r["cantidad"], por_unidad)
        quedan = (stock[material] + sum(c for f, c in llegadas[material] if f <= fecha)
                  - sum(c for f, c in consumos[material] if f <= fecha))
        if n > quedan + EPS:
            return False
    asis = con.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                       (r["cuadrilla_id"], fecha)).fetchone()
    if asis and asis["confirmados"] < asis["requeridos"]:
        return False
    for tipo, ref in recetas_req.get(r["partida_id"], []):
        if tipo == "equipo":
            disp = con.execute("SELECT disponibles FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?",
                               (ref, fecha)).fetchone()
            if not disp or disp[0] < 1:
                return False
        elif tipo == "protocolo":
            prot = con.execute("SELECT estado FROM protocolos WHERE recinto_id=? AND tipo=?",
                               (r["recinto_id"], ref)).fetchone()
            if not prot or prot[0] != "aprobado":
                return False
    empresa = con.execute("SELECT e.tipo, e.id FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id WHERE cu.id=?",
                          (r["cuadrilla_id"],)).fetchone()
    if empresa["tipo"] == "subcontrato":
        conf = con.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                           (empresa["id"], fecha)).fetchone()
        if not conf or conf[0] != "confirmado":
            return False
    return True


# ================================================================ lo que se escribe
def _persona_rol(con, rol, empresa_id=None):
    return _persona_con_rol(con, rol, empresa_id)


def _faltante_hoy(con, tarea):
    """Material de la receta que no alcanza para la tarea según el stock y los pedidos que ya llegaron."""
    from .stock import disponible
    stock = {m["id"]: {**dict(m), "stock": disponible(con, m["id"])[0]} for m in con.execute("SELECT * FROM materiales")}
    llegadas = _llegadas(con)
    for material, por_unidad in _recetas(con).get(tarea["partida_id"], []):
        n = necesita(tarea["cantidad"], por_unidad)
        quedan = stock[material]["stock"] + sum(c for f, c in llegadas[material] if f <= tarea["fecha_inicio"])
        if n > quedan + EPS:
            return stock[material], n, quedan
    return None


NOMBRE_CAUSA_REPORTE = {"mano_obra": "mano de obra", "material": "material", "equipo": "equipo", "subcontrato": "subcontrato"}


def sincronizar_reportes(con):
    """Una causa declarada en un reporte visible abre su restricción y bloquea la tarea (origen: reporte)."""
    from . import avisos
    from .herramientas import actualizar_restriccion, crear_restriccion, notificar
    hoy = fecha_hoy(con)
    creadas = []
    filas = con.execute(
        """SELECT rt.*, r.fecha_hora, r.persona_id, r.transcripcion FROM reporte_tarea rt
             JOIN reportes r ON r.id=rt.reporte_id
            WHERE rt.causa IN ('material','mano_obra','equipo','subcontrato') AND r.fecha_hora<=?
            ORDER BY r.fecha_hora, r.id""", (ahora(con),)).fetchall()
    for f in filas:
        if con.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND origen='reporte' AND tipo=?",
                       (f["tarea_id"], f["causa"])).fetchone():
            continue
        t = dict(con.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                             "WHERE t.id=?", (f["tarea_id"],)).fetchone())
        material = f["causa"] == "material"
        responsable = _persona_rol(con, "bodega" if material else "jefe_terreno")
        falta = _faltante_hoy(con, t) if material else None
        detalle = f"Reporte {f['reporte_id']}: {f['transcripcion']}"
        if falta:
            detalle += f" Stock de {falta[0]['nombre']}: {textos.numero(falta[0]['stock'])}."
        rid = crear_restriccion(con, t["id"], f["causa"], detalle, "reporte", responsable, "en_seguimiento")
        cambiar_estado(con, t["id"], "bloqueada", f"Reporte {f['reporte_id']}: {f['causa']}", "agente")
        capataz = f["persona_id"]
        cuando_txt = None
        # el «no» del cierre de las 17:00 se acusa con este mismo mensaje (un solo acuse, como el reporte de mediodía):
        # por eso aquí va también cuándo le llega la respuesta de mañana
        del_cierre = (con.execute("SELECT 1 FROM reportes WHERE id=? AND COALESCE(audio_archivo,'') LIKE 'cierre:%'",
                                  (f["reporte_id"],)).fetchone() and ahora(con)[11:16] < "19:30")
        cola_cierre = " A las 19:30 te confirmo si mañana parte lo tuyo." if del_cierre else ""
        if falta:
            m, n, quedan = falta
            ped = con.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' "
                              "ORDER BY fecha_llegada LIMIT 1", (m["id"],)).fetchone()
            nombre_mat = avisos.material_corto(m["nombre"])
            if ped:
                cuando_txt = textos.cuando(ped["fecha_llegada"], hoy)
                pedido = (f"hay un pedido {ped['estado']} de {textos.numero(ped['cantidad'])} para {cuando_txt}")
                pedido_bod = (f"Tengo registrado el pedido {ped['id']}, {textos.numero(ped['cantidad'])} "
                              f"{avisos.plural_unidad(m['unidad'])} {ped['estado']} para {cuando_txt}. ¿Se mantiene?")
            else:
                pedido, pedido_bod = "no veo ningún pedido", "No veo pedido. ¿Hay algo en camino?"
            notificar(capataz, f"{avisos._nombre(con, capataz)}: anoté que {avisos.descripcion(con, t['id'])} no partió "
                               f"por falta de {nombre_mat}. Bodega tiene {textos.numero(m['stock'])} y {pedido}. "
                               "Aviso a bodega y te cuento cuando llegue." + cola_cierre,
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:capataz", con=con)
            notificar(responsable, f"{avisos._nombre(con, responsable)}: {avisos.quien(con, capataz)} no pudo partir "
                                   f"{avisos.descripcion(con, t['id'])} porque falta {nombre_mat} (stock "
                                   f"{textos.numero(m['stock'])}). {pedido_bod}",
                      tarea_id=t["id"], restriccion_id=rid, botones=(["Sí, se mantiene", "No", "No sé"] if ped
                                                                    else ["Sí, viene", "No hay", "No sé"]),
                      clave=f"reporte:{f['reporte_id']}:responsable", con=con)
        else:
            notificar(capataz, f"{avisos._nombre(con, capataz)}: anoté el bloqueo de {avisos.descripcion(con, t['id'])} "
                               f"({NOMBRE_CAUSA_REPORTE.get(f['causa'], f['causa'])}). Aviso a quien corresponde."
                               + cola_cierre,
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:capataz", con=con)
            notificar(responsable, f"{avisos._nombre(con, responsable)}: {avisos.quien(con, capataz)} reporta que "
                                   f"{avisos.descripcion(con, t['id'])} {avisos.segun(avisos.descripcion(con, t['id']), 'no puede', 'no pueden')} partir ({NOMBRE_CAUSA_REPORTE.get(f['causa'], f['causa'])}). "
                                   "¿Puedes revisarlo?",
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:responsable", con=con)
        creadas.append(rid)
    _acusar_declaraciones(con, hoy)
    return creadas


def _acusar_declaraciones(con, hoy):
    """Un reporte de avance de hoy se acusa una sola vez: «anotado como declarado… toca Corregir»."""
    from voz.extraer import _confirmar
    reportes = con.execute("""SELECT DISTINCT r.id, r.persona_id FROM reportes r JOIN reporte_tarea rt ON rt.reporte_id=r.id
                               WHERE rt.causa IS NULL AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
                                 AND COALESCE(r.audio_archivo,'') NOT LIKE 'cierre:%'
                               ORDER BY r.fecha_hora, r.id""", (hoy, ahora(con))).fetchall()
    for rep in reportes:
        if ajuste(con, f"reporte_confirmado:{rep['id']}"):
            continue          # D1: ya pasó por «Entendí… ¿Correcto?» y se acusó con «queda registrado»
        items = [dict(i) for i in con.execute(
            "SELECT tarea_id, avance_declarado_pct AS avance_pct, causa FROM reporte_tarea WHERE reporte_id=? AND causa IS NULL",
            (rep["id"],))]
        _confirmar(con, rep["persona_id"], rep["id"], items)


def _abiertas(con, tarea_id):
    return con.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (tarea_id,)).fetchone()


def _persistir(c, rev, actor="agente", liberar=False, como=None):
    """Deja en la base lo que calculó revisar_recetas. Solo una persona libera restricciones."""
    from .herramientas import actualizar_restriccion, crear_restriccion
    vigentes = {(h["tarea_id"], h["tipo"]) for h in rev["restricciones"]}
    liberadas, nuevas = [], []
    if liberar:
        for r in c.execute("SELECT * FROM restricciones WHERE origen='revision_plan' AND estado NOT IN ('liberada','vencida')").fetchall():
            if (r["tarea_id"], r["tipo"]) not in vigentes and r["tarea_id"] in rev["tareas_revisadas"]:
                actualizar_restriccion(c, r["id"], "liberada", por=actor, como=como)
                liberadas.append(dict(r))
    for h in rev["restricciones"]:
        if c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND tipo=? AND origen='revision_plan' "
                     "AND estado NOT IN ('liberada','vencida')", (h["tarea_id"], h["tipo"])).fetchone():
            continue
        rid = crear_restriccion(c, h["tarea_id"], h["tipo"], h["detalle"], "revision_plan", h["responsable_id"],
                                "en_seguimiento" if h.get("previa_bloqueada") else "abierta")
        nuevas.append({**h, "id": rid})
    for tarea, reserva in rev["reservas"].items():
        if reserva:
            c.execute("INSERT OR IGNORE INTO propuestas_reserva(tarea_id, reserva_id, propuesta) VALUES(?,?,?)",
                      (tarea, reserva, ahora(c)))
    verificando = {t for t, _ in rev["a_verificar"] + rev["por_confirmar"] + rev["en_replica"]}
    sin_receta = {t for t, dato in rev.get("datos_faltantes", []) if dato == "receta"}
    _preguntar_recetas(c, sin_receta)
    ahora_dt = datetime.strptime(ahora(c), FORMATO)
    persona = actor.startswith("PER-")
    for tarea in rev["tareas_revisadas"]:
        abiertas = [dict(r) for r in c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (tarea,))]
        actual = c.execute("SELECT estado FROM tareas WHERE id=?", (tarea,)).fetchone()[0]
        if not abiertas:
            # sin restricción no hace falta reserva (una ya aceptada queda: es una decisión de una persona)
            c.execute("DELETE FROM propuestas_reserva WHERE tarea_id=? AND estado='propuesta'", (tarea,))
        if abiertas:
            definitivas = [r for r in abiertas if es_definitiva(c, r, ahora_dt)]
            if definitivas or (actual == "bloqueada" and not persona):
                nuevo = "bloqueada"
                motivo = ("Falló " + VARIABLE[definitivas[0]["tipo"]].lower() + ": " + definitivas[0]["detalle"][:120]
                          if definitivas else "Sigue bloqueada")
            else:
                nuevo = "en_riesgo"
                motivo = "Espera respuesta: " + ", ".join(sorted({VARIABLE[r["tipo"]].lower() for r in abiertas}))
        elif tarea in sin_receta:
            nuevo, motivo = "verificando", "Falta un dato: la partida no tiene receta de materiales (pregunté a oficina técnica)"
        elif tarea in verificando:
            nuevo, motivo = "verificando", "Falta confirmar la tarea previa"
        elif tarea in rev["arrastre"]:
            nuevo, motivo = "en_riesgo", "Su tarea previa tiene un problema: en riesgo por arrastre"
        else:
            nuevo, motivo = "liberada", "Los seis chequeos pasan"
        if actual == "bloqueada" and nuevo != "bloqueada" and not persona:
            continue                      # levantar un bloqueo lo decide una persona
        cambiar_estado(c, tarea, nuevo, motivo, actor)
    return {"nuevas": nuevas, "liberadas": liberadas}


def _preguntar_recetas(c, tareas):
    """Una partida sin receta de materiales es un dato faltante, no «no consume material»: la tarea queda por
    confirmar y se le pregunta una vez al día a la oficina técnica, que es quien carga las recetas."""
    from .herramientas import notificar
    por_partida = defaultdict(list)
    for tid in sorted(tareas):
        t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
        por_partida[t["partida_id"]].append(t)
    ot = _persona_con_rol(c, "oficina_tecnica")
    if not ot:
        return
    from . import avisos
    for partida, ts in por_partida.items():
        nombre = c.execute("SELECT nombre FROM partidas WHERE id=?", (partida,)).fetchone()[0]
        primera = ts[0]
        notificar(ot, f"La partida «{nombre}» no tiene receta de materiales cargada y {avisos.descripcion(c, primera['id'])} "
                      f"parte el {textos.nombre_dia(primera['fecha_inicio'])}. ¿Qué materiales consume y cuánto por "
                      "unidad? Mientras no lo tenga, la dejo «por confirmar»: sin receta no la doy por liberada.",
                  tarea_id=primera["id"], clave=f"receta:{partida}:{fecha_hoy(c)}", con=c)


VARIABLE = {"tarea_previa": "Tarea previa", "material": "Material", "mano_obra": "Cuadrilla", "equipo": "Equipo",
            "subcontrato": "Subcontrato", "protocolo": "Protocolo", "clima": "Clima", "otra": "Otra"}


def es_definitiva(c, r, ahora_dt=None):
    """Una restricción bloquea (no solo pone en riesgo) si falló de forma definitiva: lo dijo el capataz o la
    imagen, la tarea previa no está, alguien respondió «no», o venció su plazo sin solución (ESPEC §3)."""
    from . import agenda
    if r["origen"] in ("reporte", "verificacion") or r["tipo"] == "tarea_previa":
        return True
    if ajuste(c, f"definitiva:{r['id']}"):
        return True
    if r["estado"] == "escalada":
        ahora_dt = ahora_dt or datetime.strptime(ahora(c), FORMATO)
        p = agenda.plazo(c, r)
        return p is not None and p <= ahora_dt
    return False


def marcar_definitiva(c, rid, motivo):
    guardar_ajuste(c, f"definitiva:{rid}", motivo)


def _aviso_de_grupo(c, hoy, tipo, responsable, rs, rev, reintento=False):
    """Un solo mensaje por responsable, tipo y día: tres tareas del mismo subcontrato no son tres mensajes."""
    from . import avisos
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()) for r in rs]
    primera = tareas[0]
    if tipo == "material":
        textos_ = []
        propios = {r.get("material") for r in rs} - {None}          # solo los materiales de estas restricciones
        for m, resumen in rev["material"].items():
            if resumen["faltan"] and (not propios or m in propios):
                linea = avisos.material(c, responsable, resumen, avisos.pedido(c, resumen))
                if textos_:                 # el vocativo va una vez, al comienzo del mensaje
                    linea = re.sub(r"^[^:]+:\s*", "", linea, count=1)
                    linea = "Y " + linea if linea.lower().startswith("con el plan") else linea[0].upper() + linea[1:]
                textos_.append(linea)
        # ESPEC §17.1: el desglose de la primera tarea que no alcanza, por material («T-030 (jueves): 0 sacos libres…»)
        vistos = set()
        for r in sorted(rs, key=lambda x: (x.get("fecha") or "", x["tarea_id"])):
            mat = r.get("material")
            d = (rev.get("desglose") or {}).get(r["tarea_id"], {}).get(mat) if mat else None
            if d and mat not in vistos and textos_:
                vistos.add(mat)
                unidad = c.execute("SELECT unidad FROM materiales WHERE id=?", (mat,)).fetchone()[0]
                textos_.append(desglose_texto(d, avisos_plural(unidad), "frase", con=c))   # a bodega: sin códigos
        return "\n".join(textos_)
    if tipo == "subcontrato":
        return avisos.subcontrato(c, responsable, tareas, hoy, reintento)
    if tipo == "protocolo":
        prot = c.execute("SELECT tipo FROM protocolos WHERE recinto_id=?", (primera["recinto_id"],)).fetchone()
        return avisos.protocolo(c, responsable, primera, hoy, prot[0] if prot else "instalaciones")
    if tipo == "mano_obra":
        a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (primera["cuadrilla_id"], primera["fecha_inicio"])).fetchone()
        dias, fecha = [], primera["fecha_inicio"]
        while fecha <= primera["fecha_fin"]:
            d = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                          (primera["cuadrilla_id"], fecha)).fetchone()
            dias.append((fecha, d["confirmados"] if d else None, d["requeridos"] if d else a["requeridos"]))
            fecha = sumar_dias(fecha, 1)
        return avisos.mano_obra(c, responsable, primera, hoy, a["confirmados"], a["requeridos"], dias)
    if tipo == "equipo":
        req = c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='equipo'",
                        (primera["partida_id"],)).fetchone()
        eq = c.execute("SELECT nombre FROM equipos WHERE id=?", (req[0],)).fetchone()[0]
        nota = c.execute("SELECT nota FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?",
                         (req[0], primera["fecha_inicio"])).fetchone()
        return avisos.equipo(c, responsable, primera, hoy, eq, nota[0] if nota else None)
    if tipo == "tarea_previa":
        previa = c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (primera["id"],)).fetchone()[0]
        return avisos.tarea_previa(c, responsable, primera, previa, hoy)
    return ""


# Botones de la pregunta de las 18:00 (ESPEC §2; WhatsApp: hasta 3, de 20 caracteres). Si el mensaje trae más de una
# pregunta, los botones contestan la primera; lo demás se contesta por escrito o sale después, en la cola.
BOTONES_REVISION = {
    "material": ["Sí, sale", "No hay", "No sé"],
    "subcontrato": ["Sí, vienen", "No vienen", "No sé"],
}


def _avisos_revision(c, rev, nuevas, conteo=False):
    from . import avisos
    from .herramientas import notificar
    hoy = fecha_hoy(c)
    grupos = defaultdict(list)
    for n in nuevas:
        if n.get("previa_bloqueada"):          # ESPEC §15.3: su capataz no puede resolverlo; va la reserva a la cuadrilla
            continue
        clave = (n["tipo"], n["responsable_id"], "semana" if n["tipo"] == "material" else n["fecha"])
        grupos[clave].append(n)
    # Conteo dirigido (ESPEC §3.1): una línea más en el mismo mensaje de las 18:00 al bodeguero, no un mensaje nuevo.
    linea_conteo, bodega = "", _persona_con_rol(c, "bodega")
    if conteo:
        from . import stock
        from .agenda import dia_habil
        a_contar = stock.a_contar(c, dia_habil(hoy, 1).strftime("%Y-%m-%d"))
        for m, _, motivo in a_contar:
            guardar_ajuste(c, f"conteo_pedido:{hoy}:{m['id']}", motivo)
        linea_conteo = stock.linea_de_conteo(c, a_contar)
    for (tipo, responsable, fecha), rs in grupos.items():
        texto = _aviso_de_grupo(c, hoy, tipo, responsable, rs, rev)
        if texto and linea_conteo and tipo == "material" and responsable == bodega:
            texto, linea_conteo = texto + "\n" + linea_conteo, ""
        if texto:
            clave = f"revision:{hoy}:{tipo}:{fecha}"
            if c.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND clave=?", (responsable, clave)).fetchone():
                # ya se le preguntó hoy por esto: lo nuevo (un dato que cambió después) sale como otro mensaje
                clave = f"cambio:{hoy}:{tipo}:{fecha}:" + "-".join(sorted(r["id"] for r in rs))
                if tipo == "material":
                    # su «no» vale solo para el material que se le preguntó: un faltante nuevo de otro material se le
                    # pregunta (con el pedido atrasado a la vista), no se escala a su nombre (hallazgo en vivo B10)
                    negados = materiales_negados(c, responsable)
                    ya = [r for r in rs if r.get("material") in negados]
                    if ya:
                        _escalar_cambio(c, ya, clave + ":no")
                    rs = [r for r in rs if r.get("material") not in negados]
                    if not rs:
                        continue
                    texto = _aviso_de_grupo(c, hoy, tipo, responsable, rs, rev)
                    clave = f"cambio:{hoy}:{tipo}:{fecha}:" + "-".join(sorted(r["id"] for r in rs))
                elif _ya_dijo_que_no(c, responsable, tipo):
                    # ya contestó que no hay: no se le vuelve a preguntar; el cambio va directo al jefe de terreno
                    _escalar_cambio(c, rs, clave)
                    continue
                from . import avisos as _av
                voc = _av._nombre(c, responsable)
                resto = texto[len(voc) + 2:] if texto.lower().startswith(voc.lower() + ": ") else texto
                texto = f"{voc}: cambió un dato y esto es nuevo. " + resto[0].upper() + resto[1:]
            # la pregunta de las 18:00 es de reloj: vence la que quedó abierta del mismo día (ESPEC §15.4)
            notificar(responsable, texto, tarea_id=rs[0]["tarea_id"], restriccion_id=rs[0]["id"],
                      botones=BOTONES_REVISION.get(tipo), clave=clave, con=c, reloj=clave.startswith("revision:"))
            from .herramientas import marcar_preguntada
            for r in rs:                    # ESPEC §17.3: preguntada = en seguimiento (sigue esperando respuesta)
                marcar_preguntada(c, r["id"])
    if linea_conteo and bodega:
        # la línea va sola (sin aviso de material antes): sin la «Y» de enlace
        sola = re.sub(r"^Y una pregunta", "Una pregunta", linea_conteo.strip())
        notificar(bodega, sola[0].upper() + sola[1:], clave=f"conteo:{hoy}", con=c)
    # La cuadrilla afectada se entera cuando el problema es seguro (tarea previa o protocolo) y recibe su reserva.
    for n in nuevas:
        reserva = rev["reservas"].get(n["tarea_id"])
        if n["tipo"] in ("tarea_previa", "protocolo") and reserva:
            t = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                               "WHERE t.id=?", (n["tarea_id"],)).fetchone())
            pct = re.search(r"declarada al (\d+) %", n.get("detalle") or "")
            previa_txt = ("su tarea previa sigue bloqueada" if n.get("previa_bloqueada") else
                          f"su tarea previa quedó al {pct.group(1)} %" if pct else "su tarea previa no está terminada")
            motivo = (f"{textos.cuando(t['fecha_inicio'], hoy)} {avisos.segun(avisos.descripcion(c, t['id']), 'no puede', 'no pueden')} partir {avisos.descripcion(c, t['id'])}: "
                      + (previa_txt if n["tipo"] == "tarea_previa" else "su protocolo sigue pendiente"))
            notificar(t["capataz_id"], avisos.reserva(c, t["capataz_id"], t, reserva, motivo, hoy),
                      tarea_id=t["id"], restriccion_id=n["id"], clave=f"reserva:{n['id']}", con=c)
    # Una tarea sin reporte de su previa se pregunta, no se bloquea. Si el capataz tiene que contestar antes
    # por una imagen, esa pregunta espera y sale después (verificar_declaradas).
    con_imagen = {p for _, p in rev["a_verificar"]}
    capataces_imagen = {c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                  "WHERE t.id=?", (p,)).fetchone()[0] for p in con_imagen}
    for tarea_id, previa in rev["por_confirmar"]:
        capataz = c.execute("SELECT cu.capataz_id, p.verificable_imagen FROM tareas t JOIN cuadrillas cu "
                            "ON cu.id=t.cuadrilla_id JOIN partidas p ON p.id=t.partida_id WHERE t.id=?",
                            (previa,)).fetchone()
        if capataz[0] in capataces_imagen:
            guardar_ajuste(c, f"pregunta_diferida:{tarea_id}", previa)
            continue
        _preguntar_previa(c, tarea_id, previa, hoy)


def materiales_negados(c, responsable):
    """Los materiales por los que bodega ya contestó que no hay pedido. Su «no» vale solo para esos materiales."""
    mats = set()
    for (det,) in c.execute("""SELECT r.detalle FROM restricciones r JOIN ajustes a ON a.clave='definitiva:'||r.id
                                WHERE r.responsable_id=? AND r.tipo='material' AND a.valor LIKE ?""",
                            (responsable, f"{responsable} respondió que no")).fetchall():
        m = c.execute("SELECT id FROM materiales WHERE ?||'' LIKE nombre||'%'", (det or "",)).fetchone()
        if m:
            mats.add(m[0])
    return mats


def _ya_dijo_que_no(c, responsable, tipo):
    return c.execute("""SELECT 1 FROM restricciones r JOIN ajustes a ON a.clave='definitiva:'||r.id
                         WHERE r.responsable_id=? AND r.tipo=? AND r.origen='revision_plan' AND a.valor LIKE ?""",
                     (responsable, tipo, f"{responsable} respondió que no")).fetchone()


def _escalar_cambio(c, rs, clave):
    """Un dato cambió (un conteo, por ejemplo) y el responsable ya había dicho que no hay: se escala igual que su «no»,
    sin preguntarle de nuevo."""
    from .herramientas import actualizar_restriccion, notificar
    from .seguimiento import destino_de_escalamiento, texto_de_escalamiento
    from . import avisos
    for r in rs:
        actualizar_restriccion(c, r["id"], "escalada")
        marcar_definitiva(c, r["id"], f"{r['responsable_id']} respondió que no")
        if c.execute("SELECT estado FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()[0] != "bloqueada":
            cambiar_estado(c, r["tarea_id"], "bloqueada", "Cambió un dato y el responsable ya dijo que no hay", "agente")
    r0 = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (rs[0]["id"],)).fetchone())
    jt = destino_de_escalamiento(c, r0)
    texto = texto_de_escalamiento(c, r0, "niega")
    voc = avisos._nombre(c, jt)
    resto = texto[len(voc) + 2:] if texto.startswith(voc + ": ") else texto
    notificar(jt, f"{voc}: cambió un dato. " + resto[:1].upper() + resto[1:], tarea_id=r0["tarea_id"],
              restriccion_id=r0["id"], clave=clave, con=c)


def _preguntar_previa(c, tarea_id, previa, hoy):
    from . import avisos
    from .herramientas import notificar
    t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
    p = dict(c.execute("SELECT t.*, cu.capataz_id, pa.verificable_imagen FROM tareas t JOIN cuadrillas cu "
                       "ON cu.id=t.cuadrilla_id JOIN partidas pa ON pa.id=t.partida_id WHERE t.id=?",
                       (previa,)).fetchone())
    # «Cerrado» es del tabique; para las demás partidas el botón dice «Sí, quedó lista/o» (VERIFICACION_R4 jefe M9)
    botones = (None if p["verificable_imagen"] != "si" else ["Cerrado", "No todavía"] if p["partida_id"].startswith("TAB")
               else [f"Sí, {'quedaron' if avisos.es_plural(avisos.descripcion(c, previa)) else 'quedó'} "
                     f"{textos.listo(p['partida_id'])}", "No todavía"])
    notificar(p["capataz_id"], avisos.pregunta_previa(c, p["capataz_id"], previa, t, hoy), tarea_id=previa,
              botones=botones, clave=f"previa:{previa}:{tarea_id}", con=c)


def revision_de_la_tarde(fecha=None, con=None):
    """La revisión de las 18:00. Seis chequeos por tarea; el resultado deja restricciones, estados y avisos."""
    with abrir(con) as c:
        # D1 (ESPEC §20), regla sin respuesta: lo leído y no confirmado (texto, audio o cierre) se toma como
        # declarado sin confirmar a esta hora, como el cierre con botones. El reporte del día no se pierde.
        try:
            from voz.extraer import consolidar_sin_confirmar
            consolidar_sin_confirmar(c)
            from .cierre import consolidar_cierres_sin_confirmar
            consolidar_cierres_sin_confirmar(c)
        except ImportError:
            pass
        sincronizar_reportes(c)
        hoy = fecha_hoy(c)
        if fecha and fecha != hoy:
            raise ValueError("La revisión se hace sobre el día simulado de hoy.")
        if not ajuste(c, f"revision:{hoy}"):
            guardar_ajuste(c, f"revision:{hoy}", ahora(c))
        rev = revisar_recetas(con=c)
        hecho = _persistir(c, rev, "agente", False)
        _avisos_revision(c, rev, hecho["nuevas"], conteo=True)
        resultado = _resumen(c, rev, hecho)
    if con is None:
        from canal import despachar
        despachar()
    return resultado


def _resumen(c, rev, hecho):
    abiertas = c.execute("SELECT count(*) FROM restricciones WHERE estado NOT IN ('liberada','vencida')").fetchone()[0]
    return {"tareas_revisadas": len(rev["tareas_revisadas"]), "tareas": list(rev["tareas_revisadas"]),
            "restricciones_nuevas": [n["id"] for n in hecho["nuevas"]],
            "restricciones_abiertas": abiertas, "reservas": rev["reservas"], "arrastre": rev["arrastre"],
            "a_verificar": [t for t, _ in rev["a_verificar"]], "por_confirmar": [t for t, _ in rev["por_confirmar"]],
            "material": rev["material"]}


REEVALUABLES = ("material", "mano_obra", "equipo", "protocolo", "subcontrato", "tarea_previa")


def _previa_cerrada(c, r):
    """Una restricción de tarea previa se libera por dato solo si la previa ya cerró al 100 % (o está cumplida)."""
    for (pid,) in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (r["tarea_id"],)).fetchall():
        p = c.execute("SELECT estado FROM tareas WHERE id=?", (pid,)).fetchone()
        decl = _declaracion_ultima(c, pid)
        if not (p and p[0] == "cumplida") and not (decl and decl["avance_declarado_pct"] >= 100):
            return False
    return True


def _razon_material(c, r, rev):
    """«pasta muro: la de la primera mano del estar 302 queda libre hasta que se reprograme», o «pasta muro» a secas
    (va al capataz: sin códigos)."""
    from . import avisos
    m = c.execute("SELECT id, nombre FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"] or "",)).fetchone()
    if not m:
        return "el material"
    nombre = avisos.material_corto(m["nombre"])
    retenia = re.findall(r"(T-\d+) \([^)]*bloqueada\)", r["detalle"] or "")
    ahora_comprometidas = {x["tarea_id"] for x in (rev.get("desglose", {}).get(r["tarea_id"], {}).get(m["id"], {})
                                                     .get("antes") or [])}
    sueltas = [t for t in retenia if t not in ahora_comprometidas]
    if sueltas:
        return f"{nombre}: la de {avisos.descripcion(c, sueltas[0])} queda libre hasta que se reprograme"
    llego = c.execute("SELECT 1 FROM recepciones WHERE material_id=? AND fecha_hora>=? AND fecha_hora<=?",
                      (m["id"], r["creada"], ahora(c))).fetchone()
    return f"{nombre}: llegó a bodega" if llego else nombre


def _avisar_al_jt_lo_escalado(c, liberadas, por_que, hoy, actor=None):
    """Lo que ya se le había escalado al jefe de terreno y después se resolvió (una confirmación tardía, un dato): se
    le avisa en una línea, para que no siga contando con un problema que ya no existe (hallazgo erp R2 M12)."""
    from . import avisos
    from .herramientas import notificar
    jt = _persona_con_rol(c, "jefe_terreno")
    escaladas = [r for r in liberadas if r["estado"] == "escalada"]
    if not jt or not escaladas or actor == jt:
        return
    tareas = sorted({r["tarea_id"] for r in escaladas
                     if c.execute("SELECT estado FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()[0] == "liberada"})
    if not tareas:
        return
    descs = textos.unir([f"{avisos.descripcion(c, t)} ({t})" for t in tareas])
    causa = (f"{avisos.Quien(c, actor)} respondió" if actor and str(actor).startswith("PER-")
             else "cambió un dato")
    puede = "pueden" if len(tareas) > 1 or avisos.es_plural(descs) else "puede"
    notificar(jt, f"{avisos._nombre(c, jt)}: actualización de algo que te escalé: {causa} y {descs} ya {puede} partir.",
              tarea_id=tareas[0], clave=f"resuelta_tras_escalar:{'-'.join(tareas)}:{ahora(c)}", con=c)


def liberar_por_dato(con, actor="agente"):
    """ESPEC §17.2: en cada paso del reloj, las restricciones abiertas, en seguimiento o escaladas se vuelven a evaluar
    con los datos actuales. Si el chequeo ya pasa, quedan liberadas «por dato» (`liberada_como='dato'`) y se avisa al
    capataz: «Quedó liberada: … (hay pasta muro: …)». No crea restricciones nuevas: eso es de la revisión de las 18:00."""
    from . import avisos
    from .herramientas import actualizar_restriccion, notificar
    c = con
    vivas = [dict(r) for r in c.execute("SELECT * FROM restricciones WHERE origen='revision_plan' AND "
                                        "estado NOT IN ('liberada','vencida') ORDER BY id")]
    if not vivas:
        return []
    hoy = fecha_hoy(c)
    rev = revisar_recetas(con=c)
    vigentes = {(h["tarea_id"], h["tipo"]) for h in rev["restricciones"]}
    revisadas = set(rev["tareas_revisadas"])
    liberadas = []
    for r in vivas:
        if r["tipo"] not in REEVALUABLES or r["tarea_id"] not in revisadas or (r["tarea_id"], r["tipo"]) in vigentes:
            continue
        if r["tipo"] == "tarea_previa" and not _previa_cerrada(c, r):
            continue
        extra = _razon_material(c, r, rev) if r["tipo"] == "material" else None
        actualizar_restriccion(c, r["id"], "liberada", por=actor, como="dato")
        liberadas.append((r, extra))
    if not liberadas:
        return []
    verificando = {t for t, _ in rev["a_verificar"] + rev["por_confirmar"] + rev["en_replica"]}
    por_capataz = defaultdict(list)
    for r, extra in liberadas:
        tid = r["tarea_id"]
        if c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (tid,)).fetchone():
            continue                      # le queda otra restricción: sigue esperando eso
        if tid in verificando or tid in rev["arrastre"]:
            # ya no la frena el dato; queda esperando su tarea previa (se pregunta a su capataz), no bloqueada
            if c.execute("SELECT estado FROM tareas WHERE id=?", (tid,)).fetchone()[0] == "bloqueada":
                cambiar_estado(c, tid, "verificando" if tid in verificando else "en_riesgo",
                               f"Ya no la frena {VARIABLE[r['tipo']].lower()}; falta confirmar la tarea previa", actor,
                               por_dato=True)
            continue
        cambiar_estado(c, tid, "liberada", f"Quedó liberada por un dato ({VARIABLE[r['tipo']].lower()})", actor,
                       por_dato=True)
        c.execute("DELETE FROM propuestas_reserva WHERE tarea_id=? AND estado='propuesta'", (tid,))
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (tid,)).fetchone()[0]
        por_capataz[cap].append((tid, r["tipo"], extra))
    for capataz, partes in por_capataz.items():
        claves = "-".join(sorted(p[0] for p in partes))
        notificar(capataz, avisos.liberacion(c, capataz, partes, hoy), tarea_id=partes[0][0],
                  clave=f"liberacion:{claves}:{ahora(c)}", con=c)
    _avisar_al_jt_lo_escalado(c, [r for r, _ in liberadas], "un dato", hoy)
    from . import bitacora
    bitacora.anotar(c, "reevaluacion", f"Cambió un dato: liberé {len(liberadas)} restricci"
                                       f"{'ones' if len(liberadas) != 1 else 'ón'} sin preguntar a nadie",
                    "Tareas: " + ", ".join(sorted({r["tarea_id"] for r, _ in liberadas})), personas=[])
    return [r["id"] for r, _ in liberadas]


def reevaluar(actor, con=None):
    """Vuelve a correr los seis chequeos después de que una persona cambió un dato (stock, asistencia, protocolo…).

    Lo que ya no se reproduce queda liberado, con el id de la persona como actor. No se crean avisos de otra cosa.
    """
    from . import avisos
    from .herramientas import notificar
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        rev = revisar_recetas(con=c)
        # una recepción es un dato (§16.2), y un «Sí, están» que solo confirma lo que ya cuadraba no es una respuesta
        # que libere (§17.2): en los dos casos la liberación queda «por dato», aunque la haya traído una persona
        recepcion = ajuste(c, f"recepcion_en:{ahora(c)}:{actor}")
        confirma = ajuste(c, f"conteo_confirma:{ahora(c)}:{actor}")
        hecho = _persistir(c, rev, actor, True, como="dato" if (recepcion or confirma) else None)
        por_capataz = defaultdict(list)
        for r in hecho["liberadas"]:
            t = c.execute("SELECT cu.capataz_id, ta.estado FROM tareas ta JOIN cuadrillas cu ON cu.id=ta.cuadrilla_id "
                          "WHERE ta.id=?", (r["tarea_id"],)).fetchone()
            if t["estado"] != "liberada" or t["capataz_id"] == actor:
                continue        # si la tarea sigue esperando algo, o el capataz es quien respondió, no se le avisa de más
            extra = None
            if r["tipo"] == "material":
                m = c.execute("SELECT nombre FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
                extra = avisos.material_corto(m[0]) if m else "el material"
            por_capataz[t[0]].append((r["tarea_id"], r["tipo"], extra))
        for capataz, partes in por_capataz.items():
            claves = "-".join(sorted(p[0] for p in partes))
            notificar(capataz, avisos.liberacion(c, capataz, partes, hoy), tarea_id=partes[0][0],
                      clave=f"liberacion:{claves}:{ahora(c)}", con=c)
        _avisar_al_jt_lo_escalado(c, hecho["liberadas"], "un dato", hoy, actor)
        _avisos_revision(c, rev, hecho["nuevas"])
        if recepcion:
            from .seguimiento import avisar_llegadas          # «te cuento cuando llegue» (§17.5)
            avisar_llegadas(c)
        try:          # el detalle de material dice el desglose vigente, no el del día que se detectó (last_planner #3)
            from .seguimiento import refrescar_detalles
            refrescar_detalles(c, rev)
        except ImportError:
            pass
        resultado = _resumen(c, rev, hecho)
        resultado["liberadas"] = [r["id"] for r in hecho["liberadas"]]
        if hecho["nuevas"] or hecho["liberadas"]:
            from . import bitacora
            quien = avisos.etiqueta(c, actor) if str(actor).startswith("PER-") else "un dato de una fuente"
            partes = []
            if hecho["liberadas"]:
                partes.append(f"liberé {len(hecho['liberadas'])} restricci{'ones' if len(hecho['liberadas']) != 1 else 'ón'}")
            if hecho["nuevas"]:
                partes.append(f"encontré {len(hecho['nuevas'])} nueva{'s' if len(hecho['nuevas']) != 1 else ''}")
            bitacora.anotar(c, "reevaluacion", f"Cambió un dato ({quien}): " + " y ".join(partes),
                            "Tareas: " + ", ".join(sorted({r["tarea_id"] for r in hecho["liberadas"] + hecho["nuevas"]})),
                            personas=[actor] if str(actor).startswith("PER-") else [])
    if con is None:
        from canal import despachar
        despachar()
    return resultado
