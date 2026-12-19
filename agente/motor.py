"""Revisión de la tarde anterior: seis chequeos por tarea, reservas y regla de tarea previa.

El código decide y calcula. Aquí no hay modelos de lenguaje: stock, fechas, asistencia,
protocolos y dependencias salen de la base. Las funciones `revisar_*` no escriben nada;
`revision_de_la_tarde` y `reevaluar` son las que dejan restricciones, estados y avisos.

El agente nunca lee las tablas de evaluación (solo evaluar.py).
"""
import math
from collections import defaultdict

import config
from . import textos
from .db import abrir, ahora, fecha_hoy, siguiente_id, sumar_dias, ajuste, guardar_ajuste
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
    estados = "('confirmado','recibido','solicitado')" if prometidos else "('confirmado','recibido')"
    for p in con.execute(f"SELECT * FROM pedidos WHERE estado IN {estados}"):
        llegadas[p["material_id"]].append((p["fecha_llegada"], p["cantidad"]))
    return llegadas


def _recetas(con):
    por_partida = defaultdict(list)
    for r in con.execute("SELECT * FROM receta_material"):
        por_partida[r["partida_id"]].append((r["material_id"], r["cantidad_por_unidad"]))
    return por_partida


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
        stock = {m["id"]: m["stock"] for m in c.execute("SELECT id, stock FROM materiales")}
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

        for t in tareas:
            recinto = _recinto(c, t["recinto_id"])
            # 1. Material: se consume en orden de fecha y se reserva según el plan, aunque la tarea esté bloqueada.
            faltan, usos = _material_ok(c, t, consumido, stock, llegadas, recetas)
            for material, n in usos:
                resumen[material]["semana"] += n
                resumen[material]["por_dia"][t["fecha_inicio"]] += n
            quedan_por = {f[0]: f[2] for f in faltan}
            for material, n in usos:
                usado = quedan_por.get(material, n)          # si falta, se gasta lo que quedaba y el resto falta
                if usado > 0:
                    consumido[material] += usado
                    consumos[material].append((t["fecha_inicio"], usado))
            for material, n, quedan in faltan:
                m = materiales[material]
                resumen[material]["faltan"] += n - quedan
                resumen[material]["fechas_faltan"].append(t["fecha_inicio"])
                hallar(t, "material",
                       f"{m['nombre']}: se necesitan {textos.numero(n)} y quedan {textos.numero(quedan)} en bodega para "
                       f"el {textos.nombre_dia(t['fecha_inicio'])} (unidad: {m['unidad']}).",
                       _persona_con_rol(c, "bodega"), material=material, necesita=n, quedan=quedan)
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
                elif conf["estado"] != "confirmado":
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
                abiertas_db = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada' "
                                        "AND origen!='revision_plan'", (pid,)).fetchall()
                if pid in ids:
                    if directas.get(pid) or abiertas_db:                      # caso b
                        arrastre.setdefault(t["id"], []).append(pid)
                    continue
                if p["estado"] == "bloqueada" or abiertas_db:                  # caso a
                    ref = c.execute("SELECT nombre FROM partidas WHERE id=?", (p["partida_id"],)).fetchone()[0]
                    rp = _recinto(c, p["recinto_id"])
                    hallar(t, "tarea_previa",
                           f"Depende de {pid} ({ref} en {p['recinto_id']}), que está bloqueada.",
                           p["capataz_id"], previa=pid)
                    continue
                if p["estado"] != "en_ejecucion" or t["fecha_inicio"] != manana:
                    continue
                decl = _declaracion(c, pid, hoy)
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
                    else:
                        a_verificar.append((t["id"], pid))                     # caso c
                else:
                    hallar(t, "tarea_previa",
                           f"{pid} fue declarada al {decl['avance_declarado_pct']} % y esta tarea depende de ella.",
                           p["capataz_id"], previa=pid)

        restricciones = [h for t in tareas for h in directas.get(t["id"], [])]
        con_otra_restriccion = {r[0] for r in c.execute(
            "SELECT tarea_id FROM restricciones WHERE estado!='liberada' AND origen!='revision_plan'")}
        reservas = reservar_tareas(c, [t for t in tareas if directas.get(t["id"]) or t["id"] in con_otra_restriccion],
                                   consumos, stock, llegadas, recetas, recetas_req, hoy)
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
        }


def _declaracion(con, tarea_id, hoy):
    """La declaración vigente de hoy: la última, visible a la hora simulada."""
    fila = con.execute(
        """SELECT rt.*, r.fecha_hora, r.persona_id FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
            WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
            ORDER BY r.fecha_hora DESC, r.id DESC LIMIT 1""", (tarea_id, hoy, ahora(con))).fetchone()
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
    stock = {m["id"]: m for m in con.execute("SELECT * FROM materiales")}
    llegadas = _llegadas(con)
    for material, por_unidad in _recetas(con).get(tarea["partida_id"], []):
        n = necesita(tarea["cantidad"], por_unidad)
        quedan = stock[material]["stock"] + sum(c for f, c in llegadas[material] if f <= tarea["fecha_inicio"])
        if n > quedan + EPS:
            return stock[material], n, quedan
    return None


def sincronizar_reportes(con):
    """Una causa declarada en un reporte visible abre su restricción y bloquea la tarea (origen: reporte)."""
    from . import avisos
    from .herramientas import actualizar_restriccion, crear_restriccion, notificar
    hoy = fecha_hoy(con)
    creadas = []
    filas = con.execute(
        """SELECT rt.*, r.fecha_hora, r.persona_id, r.transcripcion FROM reporte_tarea rt
             JOIN reportes r ON r.id=rt.reporte_id WHERE rt.causa IS NOT NULL AND r.fecha_hora<=?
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
                               "Aviso a bodega y te cuento cuando llegue.",
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:capataz", con=con)
            notificar(responsable, f"{avisos._nombre(con, responsable)}: {avisos._nombre(con, capataz)} no pudo partir "
                                   f"{avisos.descripcion(con, t['id'])} porque falta {nombre_mat} (stock "
                                   f"{textos.numero(m['stock'])}). {pedido_bod}",
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:responsable", con=con)
        else:
            notificar(capataz, f"{avisos._nombre(con, capataz)}: anoté el bloqueo de {avisos.descripcion(con, t['id'])} "
                               f"({f['causa'].replace('_', ' ')}). Aviso a quien corresponde.",
                      tarea_id=t["id"], restriccion_id=rid, clave=f"reporte:{f['reporte_id']}:capataz", con=con)
            notificar(responsable, f"{avisos._nombre(con, responsable)}: {avisos._nombre(con, capataz)} reporta que "
                                   f"{avisos.descripcion(con, t['id'])} no puede partir ({f['causa'].replace('_', ' ')}). "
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
                               ORDER BY r.fecha_hora, r.id""", (hoy, ahora(con))).fetchall()
    for rep in reportes:
        items = [dict(i) for i in con.execute(
            "SELECT tarea_id, avance_declarado_pct AS avance_pct, causa FROM reporte_tarea WHERE reporte_id=? AND causa IS NULL",
            (rep["id"],))]
        _confirmar(con, rep["persona_id"], rep["id"], items)


def _abiertas(con, tarea_id):
    return con.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND estado!='liberada'", (tarea_id,)).fetchone()


def _persistir(c, rev, actor="agente", liberar=False):
    """Deja en la base lo que calculó revisar_recetas. Solo una persona libera restricciones."""
    from .herramientas import actualizar_restriccion, crear_restriccion
    vigentes = {(h["tarea_id"], h["tipo"]) for h in rev["restricciones"]}
    liberadas, nuevas = [], []
    if liberar:
        for r in c.execute("SELECT * FROM restricciones WHERE origen='revision_plan' AND estado!='liberada'").fetchall():
            if (r["tarea_id"], r["tipo"]) not in vigentes and r["tarea_id"] in rev["tareas_revisadas"]:
                actualizar_restriccion(c, r["id"], "liberada")
                liberadas.append(dict(r))
    for h in rev["restricciones"]:
        if c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND tipo=? AND origen='revision_plan' "
                     "AND estado!='liberada'", (h["tarea_id"], h["tipo"])).fetchone():
            continue
        rid = crear_restriccion(c, h["tarea_id"], h["tipo"], h["detalle"], "revision_plan", h["responsable_id"])
        nuevas.append({**h, "id": rid})
    for tarea, reserva in rev["reservas"].items():
        if reserva:
            c.execute("INSERT OR IGNORE INTO propuestas_reserva(tarea_id, reserva_id, propuesta) VALUES(?,?,?)",
                      (tarea, reserva, ahora(c)))
    verificando = {t for t, _ in rev["a_verificar"] + rev["por_confirmar"] + rev["en_replica"]}
    for tarea in rev["tareas_revisadas"]:
        if not _abiertas(c, tarea):
            c.execute("DELETE FROM propuestas_reserva WHERE tarea_id=?", (tarea,))      # sin restricción, no hace falta reserva
        if _abiertas(c, tarea):
            nuevo, motivo = "bloqueada", "Restricción abierta en la revisión de la tarde"
        elif tarea in verificando:
            nuevo, motivo = "verificando", "Falta confirmar la tarea previa"
        elif tarea in rev["arrastre"]:
            nuevo, motivo = "pendiente", "Su tarea previa tiene una restricción: en riesgo por arrastre"
        else:
            nuevo, motivo = "liberada", "Los seis chequeos pasan"
        cambiar_estado(c, tarea, nuevo, motivo, actor)
    return {"nuevas": nuevas, "liberadas": liberadas}


def _aviso_de_grupo(c, hoy, tipo, responsable, rs, rev, reintento=False):
    """Un solo mensaje por responsable, tipo y día: tres tareas del mismo subcontrato no son tres mensajes."""
    from . import avisos
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()) for r in rs]
    primera = tareas[0]
    if tipo == "material":
        textos_ = []
        for m, resumen in rev["material"].items():
            if resumen["faltan"]:
                textos_.append(avisos.material(c, responsable, resumen, avisos.pedido(c, resumen)))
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


def _avisos_revision(c, rev, nuevas):
    from . import avisos
    from .herramientas import notificar
    hoy = fecha_hoy(c)
    grupos = defaultdict(list)
    for n in nuevas:
        clave = (n["tipo"], n["responsable_id"], "semana" if n["tipo"] == "material" else n["fecha"])
        grupos[clave].append(n)
    for (tipo, responsable, fecha), rs in grupos.items():
        texto = _aviso_de_grupo(c, hoy, tipo, responsable, rs, rev)
        if texto:
            notificar(responsable, texto, tarea_id=rs[0]["tarea_id"], restriccion_id=rs[0]["id"],
                      clave=f"revision:{hoy}:{tipo}:{fecha}", con=c)
    # La cuadrilla afectada se entera cuando el problema es seguro (tarea previa o protocolo) y recibe su reserva.
    for n in nuevas:
        reserva = rev["reservas"].get(n["tarea_id"])
        if n["tipo"] in ("tarea_previa", "protocolo") and reserva:
            t = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                               "WHERE t.id=?", (n["tarea_id"],)).fetchone())
            motivo = (f"{textos.cuando(t['fecha_inicio'], hoy)} no puede partir {avisos.descripcion(c, t['id'])}: "
                      + ("su tarea previa sigue bloqueada" if n["tipo"] == "tarea_previa"
                         else "su protocolo sigue pendiente"))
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


def _preguntar_previa(c, tarea_id, previa, hoy):
    from . import avisos
    from .herramientas import notificar
    t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
    p = dict(c.execute("SELECT t.*, cu.capataz_id, pa.verificable_imagen FROM tareas t JOIN cuadrillas cu "
                       "ON cu.id=t.cuadrilla_id JOIN partidas pa ON pa.id=t.partida_id WHERE t.id=?",
                       (previa,)).fetchone())
    botones = ["Cerrado", "No todavía"] if p["verificable_imagen"] == "si" else None
    notificar(p["capataz_id"], avisos.pregunta_previa(c, p["capataz_id"], previa, t, hoy), tarea_id=previa,
              botones=botones, clave=f"previa:{previa}:{tarea_id}", con=c)


def revision_de_la_tarde(fecha=None, con=None):
    """La revisión de las 18:00. Seis chequeos por tarea; el resultado deja restricciones, estados y avisos."""
    with abrir(con) as c:
        sincronizar_reportes(c)
        hoy = fecha_hoy(c)
        if fecha and fecha != hoy:
            raise ValueError("La revisión se hace sobre el día simulado de hoy.")
        if not ajuste(c, f"revision:{hoy}"):
            guardar_ajuste(c, f"revision:{hoy}", ahora(c))
        rev = revisar_recetas(con=c)
        hecho = _persistir(c, rev, "agente", False)
        _avisos_revision(c, rev, hecho["nuevas"])
        resultado = _resumen(c, rev, hecho)
    if con is None:
        from canal import despachar
        despachar()
    return resultado


def _resumen(c, rev, hecho):
    abiertas = c.execute("SELECT count(*) FROM restricciones WHERE estado!='liberada'").fetchone()[0]
    return {"tareas_revisadas": len(rev["tareas_revisadas"]), "restricciones_nuevas": [n["id"] for n in hecho["nuevas"]],
            "restricciones_abiertas": abiertas, "reservas": rev["reservas"], "arrastre": rev["arrastre"],
            "a_verificar": [t for t, _ in rev["a_verificar"]], "por_confirmar": [t for t, _ in rev["por_confirmar"]],
            "material": rev["material"]}


def reevaluar(actor, con=None):
    """Vuelve a correr los seis chequeos después de que una persona cambió un dato (stock, asistencia, protocolo…).

    Lo que ya no se reproduce queda liberado, con el id de la persona como actor. No se crean avisos de otra cosa.
    """
    from . import avisos
    from .herramientas import notificar
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        rev = revisar_recetas(con=c)
        hecho = _persistir(c, rev, actor, True)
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
        _avisos_revision(c, rev, hecho["nuevas"])
        resultado = _resumen(c, rev, hecho)
        resultado["liberadas"] = [r["id"] for r in hecho["liberadas"]]
    if con is None:
        from canal import despachar
        despachar()
    return resultado
