"""Tarea de reserva (ESPEC §6): «¿qué hace mañana esta cuadrilla si su tarea no puede partir?».

Es una decisión por cuadrilla y la toma el código, nunca el modelo de lenguaje. Base teórica: los criterios de
calidad de una asignación del Last Planner (Ballard, 2000): definición, solidez, secuencia, tamaño y aprendizaje.
El conjunto de tareas listas para hacer es el buffer de trabajo ejecutable; la bolsa `tareas_reserva` es eso.

1. Candidatas, solo de la misma cuadrilla: (a) tareas de su propio plan que se pueden adelantar (ventana de
   2 semanas) y (b) la bolsa de reservas.
2. Filtros duros (todos deben pasar):
   - solidez: la receta de seis chequeos para D. El material se cuenta sobre el stock que queda después de
     comprometer, en orden de fecha, lo del plan (ESPEC §17.1, `material_comprometido`: una tarea bloqueada retiene
     su material hasta que su día pasa o se reprograma). La reserva no puede dejar sin material a ninguna tarea
     posterior del plan: se exige el saldo mínimo desde D en adelante;
   - espacio: el recinto está libre ese día;
   - secuencia: las predecesoras están terminadas (para la bolsa: las partidas anteriores del recinto);
   - tamaño: cantidad / rendimiento_dia ≥ 0,5 (al menos media jornada).
3. Orden lexicográfico: plan antes que bolsa; más sucesoras y luego menor holgura; menos pisos y luego mismo
   departamento; mejor llenado |1 − cantidad/rendimiento|; código.
4. Propone la primera y guarda la segunda para «Ver otra». Decide el capataz; el jefe de terreno puede cambiarla.

Nada de este módulo escribe en la base: devuelve la propuesta y el embudo completo para explicarla.
"""
from collections import defaultdict

from . import avisos, textos
from .db import abrir, ahora, fecha_hoy, sumar_dias
from .motor import EPS, _llegadas, _recetas, necesita

MEDIA_JORNADA = 0.5
VENTANA_DIAS = 14
HORAS_JORNADA = 8            # horas-hombre = trabajadores × horas de jornada × días (ESPEC §7 y §11)
NO_PLANIFICADAS = ("cumplida", "desviada", "en_ejecucion")

FILTROS = (
    ("ya_asignada", "Ya propuesta para otra tarea"),
    ("material", "Solidez · material"),
    ("cuadrilla", "Solidez · cuadrilla"),
    ("equipo", "Solidez · equipo"),
    ("subcontrato", "Solidez · subcontrato"),
    ("protocolo", "Solidez · protocolo"),
    ("recinto_libre", "Espacio · recinto libre"),
    ("tarea_previa", "Secuencia · predecesoras terminadas"),
    ("tamano", "Tamaño · al menos media jornada"),
)
NOMBRE_FILTRO = dict(FILTROS)
MOTIVO_CORTO = {"ya_asignada": "ya propuestas a otra tarea", "material": "sin material", "cuadrilla": "sin cuadrilla completa",
                "equipo": "sin equipo", "subcontrato": "sin confirmación del subcontrato", "protocolo": "sin protocolo",
                "recinto_libre": "con el recinto ocupado", "tarea_previa": "con la tarea previa sin terminar",
                "tamano": "bajo media jornada"}
CRITERIOS = (
    ("origen", "Del propio plan antes que de la bolsa"),
    ("destraba", "Más sucesoras desbloqueadas; a igualdad, menor holgura"),
    ("cercania", "Más cerca: menos pisos y luego el mismo departamento"),
    ("llenado", "Mejor llenado de la jornada: menor |1 − cantidad/rendimiento|"),
    ("codigo", "Código de la tarea, para que sea reproducible"),
)
NOMBRE_CRITERIO = dict(CRITERIOS)
_CRITERIO_DE_POSICION = ("origen", "destraba", "destraba", "cercania", "cercania", "llenado", "codigo")


# ================================================================ material comprometido (ESPEC §17.1)
def material_comprometido(con, desde=None, hasta=None, excluir=(), incluir_hoy=False):
    """Una sola regla de asignación de material, la misma en la revisión de las 18:00 y en la reserva (ESPEC §17.1).

    - Stock base: el dato más confiable (`stock.stocks`: conteo de 24 h > recibido por regularizar > ERP).
    - El stock se compromete en el orden de fecha del plan (fecha_inicio, id), desde `desde` (por defecto mañana).
    - Una tarea comprometida **retiene** su material aunque hoy esté bloqueada, hasta que su día pasa sin ejecutarse
      (sale de la ventana, que parte mañana) o el jefe de terreno la reprograma (vuelve a la cola con su nueva fecha).
    - No comprometen las tareas ya en ejecución, cumplidas o desviadas (su consumo ya está en el stock esperado).
    - Con `incluir_hoy=True` (y la ventana desde mañana o antes), primero van las tareas de **hoy** que todavía no
      cierran: retienen lo que les falta hasta la revisión de las 18:00 (`motor._retienen_hoy`, como `revisar_recetas`).
      Desde la revisión de las 18:00 la lista está vacía y las dos formas dan lo mismo; las reservas se proponen a las
      18:00 y a las 19:30, así que en el flujo normal no cambia nada. Por defecto queda apagado (ver COORDINACION 11:26).
    Devuelve {"stock": {mat: n}, "llegadas": {mat: [(fecha, n)]}, "compromisos": {mat: [(fecha, n, tarea_id)]}}.
    """
    from .motor import _retienen_hoy
    from .stock import stocks
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        desde = desde or sumar_dias(hoy, 1)
        sql = """SELECT t.id, t.partida_id, t.cantidad, t.fecha_inicio FROM tareas t
                  WHERE t.fecha_inicio>=? AND t.estado NOT IN ('en_ejecucion','cumplida','desviada')"""
        args = [desde]
        if hasta:
            sql += " AND t.fecha_inicio<=?"
            args.append(hasta)
        recetas = _recetas(c)
        compromisos = defaultdict(list)
        if incluir_hoy and desde <= sumar_dias(hoy, 1):
            for t in _retienen_hoy(c, hoy):
                if t["id"] in excluir or t["fecha_inicio"] >= desde:
                    continue
                for material, por_unidad in recetas.get(t["partida_id"], []):
                    compromisos[material].append((hoy, necesita(t["cantidad"], por_unidad), t["id"]))
        for t in c.execute(sql + " ORDER BY t.fecha_inicio, t.id", args):
            if t["id"] in excluir:
                continue
            for material, por_unidad in recetas.get(t["partida_id"], []):
                compromisos[material].append((t["fecha_inicio"], necesita(t["cantidad"], por_unidad), t["id"]))
        return {"stock": stocks(c), "llegadas": _llegadas(c), "compromisos": compromisos}


def horas_hombre(trabajadores, jornadas):
    """La única fórmula de horas-hombre del producto (ESPEC §17.6): trabajadores × 8 h × min(1, jornadas)."""
    return round((trabajadores or 0) * HORAS_JORNADA * min(1.0, max(jornadas or 0, 0)), 1)


# ================================================================ datos de un día
class _Dia:
    """Foto de los datos que usa la reserva para el día D. Se arma una vez por llamada."""

    def __init__(self, con, fecha, bloqueadas_extra=(), sin_contar=()):
        self.con = con
        self.fecha = fecha
        # ui_ux R8 menor 9: tareas cuyo material no se cuenta (la reserva aceptada, si se cambiara por otra)
        self.sin_contar = set(sin_contar)
        self.hoy = fecha_hoy(con)
        self.ahora = ahora(con)
        self.manana = sumar_dias(self.hoy, 1)
        self.tareas = {t["id"]: dict(t) for t in con.execute(
            """SELECT t.*, cu.empresa_id, cu.capataz_id, cu.trabajadores, cu.nombre AS cuadrilla_nombre,
                      p.rendimiento_dia, p.unidad, p.orden AS partida_orden, r.piso, r.depto
                 FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id JOIN partidas p ON p.id=t.partida_id
                 JOIN recintos r ON r.id=t.recinto_id""")}
        self.partidas = {p["id"]: dict(p) for p in con.execute("SELECT * FROM partidas")}
        self.materiales = {m["id"]: dict(m) for m in con.execute("SELECT * FROM materiales")}
        # ESPEC §17.1: el mismo stock y la misma regla de compromiso que la revisión de las 18:00.
        mc = material_comprometido(con, self.manana, sumar_dias(fecha, VENTANA_DIAS))
        self.stock = {m: mc["stock"].get(m, v["stock"]) for m, v in self.materiales.items()}
        self.llegadas = mc["llegadas"]
        self.compromisos = mc["compromisos"]
        self.recetas = _recetas(con)
        self.requisitos = defaultdict(list)
        for r in con.execute("SELECT * FROM receta_requisito"):
            self.requisitos[r["partida_id"]].append((r["tipo"], r["referencia"]))
        self.previas = defaultdict(list)
        for d in con.execute("SELECT * FROM dependencias ORDER BY depende_de"):
            self.previas[d["tarea_id"]].append(d["depende_de"])
        abiertas = {r[0] for r in con.execute("SELECT DISTINCT tarea_id FROM restricciones WHERE estado!='liberada'")}
        self.bloqueadas = ({i for i, t in self.tareas.items() if t["estado"] == "bloqueada"} | abiertas
                           | set(bloqueadas_extra))

    # -------------------------------------------------------------- lo que sí parte y consume
    def plan_que_parte(self, excluir=()):
        """Tareas del plan desde mañana hasta D + 2 semanas que van a partir (no bloqueadas), en orden de fecha."""
        hasta = sumar_dias(self.fecha, VENTANA_DIAS)
        return [t for t in sorted(self.tareas.values(), key=lambda x: (x["fecha_inicio"], x["id"]))
                if self.manana <= t["fecha_inicio"] <= hasta and t["estado"] not in NO_PLANIFICADAS
                and t["id"] not in self.bloqueadas and t["id"] not in excluir]

    def consumos(self, excluir=(), asignadas=()):
        """material -> [(fecha, cantidad)] comprometido por el plan (ESPEC §17.1: también las bloqueadas, que retienen
        su material hasta que su día pasa o se reprograman), más las reservas ya asignadas en esta ronda."""
        salida = defaultdict(list)
        for material, lista in self.compromisos.items():
            salida[material] += [(f, n) for f, n, tid in lista if tid not in excluir]
        for t in asignadas:
            for material, por_unidad in self.recetas.get(t["partida_id"], []):
                salida[material].append((t["fecha_inicio"], necesita(t["cantidad"], por_unidad)))
        return salida


def _candidata_de_tarea(dia, t):
    return {"id": t["id"], "grupo": "plan", "recinto_id": t["recinto_id"], "partida_id": t["partida_id"],
            "cuadrilla_id": t["cuadrilla_id"], "cantidad": t["cantidad"], "fecha_programada": t["fecha_inicio"],
            "fecha_fin": t["fecha_fin"], "sucesoras": t["sucesoras"], "holgura": t["holgura_dias"]}


def _candidata_de_bolsa(r):
    return {"id": r["id"], "grupo": "bolsa", "recinto_id": r["recinto_id"], "partida_id": r["partida_id"],
            "cuadrilla_id": r["cuadrilla_id"], "cantidad": r["cantidad"], "fecha_programada": None,
            "fecha_fin": None, "sucesoras": 0, "holgura": 0}


def _completar(dia, c):
    """Agrega piso, departamento, rendimiento, jornadas y descripción."""
    con = dia.con
    rec = con.execute("SELECT * FROM recintos WHERE id=?", (c["recinto_id"],)).fetchone()
    p = dia.partidas[c["partida_id"]]
    c.update(piso=rec["piso"], depto=rec["depto"], rendimiento_dia=p["rendimiento_dia"], unidad=p["unidad"],
             partida_orden=p["orden"], jornadas=round(c["cantidad"] / p["rendimiento_dia"], 3),
             descripcion=f"{textos.PARTIDA[c['partida_id']][0]} del {textos.lugar(rec)}")
    return c


def candidatas(con, tarea_id, fecha=None, dia=None):
    """Las candidatas de la misma cuadrilla: (a) su plan adelantable en 2 semanas y (b) su bolsa de reservas."""
    with abrir(con) as c:
        t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone())
        fecha = fecha or t["fecha_inicio"]
        dia = dia or _Dia(c, fecha)
        hasta = sumar_dias(fecha, VENTANA_DIAS)
        plan = [_candidata_de_tarea(dia, x) for x in sorted(dia.tareas.values(), key=lambda x: (x["fecha_inicio"], x["id"]))
                if x["cuadrilla_id"] == t["cuadrilla_id"] and x["id"] != tarea_id and fecha < x["fecha_inicio"] <= hasta
                and x["estado"] not in NO_PLANIFICADAS and not terminada(c, x["id"])]   # erp B1: nada ya hecho
        bolsa = [_candidata_de_bolsa(r) for r in c.execute(
            "SELECT * FROM tareas_reserva WHERE cuadrilla_id=? ORDER BY id", (t["cuadrilla_id"],))
            if r["id"] not in dia.tareas]                 # una reserva ya aceptada vive en tareas: no se repite
        return [_completar(dia, x) for x in plan + bolsa]


# ================================================================ filtros duros
def _ok(filtro, pasa, valor):
    return {"filtro": filtro, "nombre": NOMBRE_FILTRO[filtro], "pasa": bool(pasa), "valor": valor}


def _filtro_material(dia, c, asignadas):
    fecha = dia.fecha
    excluir = ({c["id"]} if c["grupo"] == "plan" else set()) | dia.sin_contar
    consumos = dia.consumos(excluir, asignadas)
    partes, pasa = [], True
    for material, por_unidad in dia.recetas.get(c["partida_id"], []):
        n = necesita(c["cantidad"], por_unidad)
        m = dia.materiales[material]
        llegadas = dia.llegadas[material]
        fechas = sorted({fecha} | {f for f, _ in consumos[material] if f > fecha} | {f for f, _ in llegadas if f > fecha})

        def saldo(d):
            return (dia.stock[material] + sum(q for f, q in llegadas if f <= d)
                    - sum(q for f, q in consumos[material] if f <= d))
        minimo = min(saldo(d) for d in fechas)
        ok = n <= minimo + EPS
        pasa &= ok
        unidad = m["unidad"] if n == 1 else avisos.plural_unidad(m["unidad"])
        partes.append(f"{avisos.material_corto(m['nombre'])}: pide {textos.numero(n)} {unidad} y quedan "
                      f"{textos.numero(max(round(minimo, 2), 0))} después de asignar el plan" + ("" if ok else " (no alcanza)"))
    return _ok("material", pasa, "; ".join(partes) if partes else "no usa material de bodega")


def _filtro_cuadrilla(dia, c):
    a = dia.con.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                        (c["cuadrilla_id"], dia.fecha)).fetchone()
    if not a:
        return _ok("cuadrilla", False, f"sin dato de asistencia para el {textos.nombre_dia(dia.fecha)} (se pregunta)")
    return _ok("cuadrilla", a["confirmados"] >= a["requeridos"],
               f"{a['confirmados']} de {a['requeridos']} confirmados para el {textos.nombre_dia(dia.fecha)}")


def _usuarios_equipo(dia, equipo, asignadas):
    """Cuadrillas que usan el equipo ese día. El equipo se cuenta por cuadrilla y día, no por tarea."""
    usan = set()
    for t in list(dia.plan_que_parte()) + list(asignadas):
        fin = t.get("fecha_fin") or t["fecha_inicio"]
        if t["fecha_inicio"] <= dia.fecha <= fin and ("equipo", equipo) in dia.requisitos.get(t["partida_id"], []):
            usan.add(t["cuadrilla_id"])
    return usan


def _filtro_equipo(dia, c, asignadas):
    partes, pasa = [], True
    for tipo, ref in dia.requisitos.get(c["partida_id"], []):
        if tipo != "equipo":
            continue
        nombre = dia.con.execute("SELECT nombre FROM equipos WHERE id=?", (ref,)).fetchone()[0].lower()
        d = dia.con.execute("SELECT * FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?", (ref, dia.fecha)).fetchone()
        if not d:
            pasa = False
            partes.append(f"{nombre}: sin dato para el {textos.nombre_dia(dia.fecha)}")
            continue
        usan = _usuarios_equipo(dia, ref, asignadas)
        hace_falta = len(usan) + (0 if c["cuadrilla_id"] in usan else 1)
        ok = d["disponibles"] >= hace_falta
        pasa &= ok
        partes.append(f"{nombre}: {d['disponibles']} disponible{'s' if d['disponibles'] != 1 else ''} el "
                      f"{textos.nombre_dia(dia.fecha)} y se necesita{'n' if hace_falta != 1 else ''} {hace_falta} "
                      f"(uno por cuadrilla)" + (f"; {d['nota'].lower()}" if d["nota"] and not ok else ""))
    return _ok("equipo", pasa, "; ".join(partes) if partes else "no pide equipo")


def _filtro_subcontrato(dia, c):
    e = dia.con.execute("SELECT e.* FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id WHERE cu.id=?",
                        (c["cuadrilla_id"],)).fetchone()
    if e["tipo"] != "subcontrato":
        return _ok("subcontrato", True, "cuadrilla propia")
    conf = dia.con.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                           (e["id"], dia.fecha)).fetchone()
    estado = conf[0] if conf else "sin dato"
    return _ok("subcontrato", estado == "confirmado", f"subcontrato {estado.replace('_', ' ')} para el "
                                                      f"{textos.nombre_dia(dia.fecha)}")


def _filtro_protocolo(dia, c):
    partes, pasa = [], True
    for tipo, ref in dia.requisitos.get(c["partida_id"], []):
        if tipo != "protocolo":
            continue
        p = dia.con.execute("SELECT * FROM protocolos WHERE recinto_id=? AND tipo=?", (c["recinto_id"], ref)).fetchone()
        estado = p["estado"] if p else "sin dato"
        pasa &= estado == "aprobado"
        partes.append(f"protocolo de {ref.replace('_', ' ')}: {estado}" + (f" ({p['id']})" if p else ""))
    return _ok("protocolo", pasa, "; ".join(partes) if partes else "la partida no pide protocolo")


def _filtro_recinto(dia, c, asignadas, reemplazada):
    ocupan = [t["id"] for t in list(dia.plan_que_parte({c["id"], reemplazada})) + list(asignadas)
              if t["recinto_id"] == c["recinto_id"] and t["id"] != c["id"]
              and t["fecha_inicio"] <= dia.fecha <= (t.get("fecha_fin") or t["fecha_inicio"])]
    ocupan += [t["id"] for t in dia.tareas.values() if t["estado"] == "en_ejecucion" and t["recinto_id"] == c["recinto_id"]
               and t["fecha_fin"] >= dia.fecha and t["id"] != c["id"]]
    if ocupan:
        return _ok("recinto_libre", False, f"ocupado el {textos.nombre_dia(dia.fecha)} por {', '.join(sorted(set(ocupan)))}")
    return _ok("recinto_libre", True, f"libre el {textos.nombre_dia(dia.fecha)}")


def terminada(con, tarea_id):
    """Terminada según el cierre de jornada: cumplida, o declarada al 100 % y sin diferencia con la imagen."""
    t = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if not t:
        return False
    if t[0] == "cumplida":
        return True
    reloj = ahora(con)
    decl = con.execute("""SELECT rt.avance_declarado_pct FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                           WHERE rt.tarea_id=? AND r.fecha_hora<=? ORDER BY r.fecha_hora DESC, r.id DESC LIMIT 1""",
                       (tarea_id, reloj)).fetchone()
    if not decl or decl[0] < 100:
        return False
    v = con.execute("SELECT estado FROM verificaciones WHERE tarea_id=? AND creada<=? ORDER BY creada DESC, id DESC",
                    (tarea_id, reloj)).fetchone()
    return not (v and v[0] == "con_diferencia")


def _filtro_secuencia(dia, c):
    con = dia.con
    if c["grupo"] == "plan":
        previas = dia.previas.get(c["id"], [])
        faltan = [p for p in previas if not terminada(con, p)]
        if not previas:
            return _ok("tarea_previa", True, "sin predecesoras")
        if not faltan:
            return _ok("tarea_previa", True, "predecesoras terminadas: " + ", ".join(previas))
        p = dia.tareas[faltan[0]]
        cuando = (f"programada para el {textos.nombre_dia(p['fecha_inicio'])}" if p["fecha_inicio"] >= dia.hoy
                  else f"estado: {p['estado'].replace('_', ' ')}")
        return _ok("tarea_previa", False, f"{faltan[0]} ({avisos.descripcion(con, faltan[0])}) no está terminada; {cuando}")
    # Bolsa: las partidas anteriores del mismo recinto (orden constructivo del itemizado) deben estar terminadas.
    faltan = []
    for it in con.execute("""SELECT i.partida_id, i.estado, p.orden FROM itemizado i JOIN partidas p ON p.id=i.partida_id
                              WHERE i.recinto_id=? AND p.orden<? ORDER BY p.orden""", (c["recinto_id"], c["partida_orden"])):
        cumplida = con.execute("SELECT 1 FROM tareas WHERE recinto_id=? AND partida_id=? AND estado='cumplida'",
                               (c["recinto_id"], it["partida_id"])).fetchone()
        if it["estado"] != "terminada" and not cumplida:
            faltan.append(it["partida_id"])
    if faltan:
        return _ok("tarea_previa", False, "falta terminar en el recinto: " + ", ".join(faltan))
    return _ok("tarea_previa", True, "partidas anteriores del recinto terminadas")


def _filtro_tamano(c):
    j = c["cantidad"] / c["rendimiento_dia"]
    valor = (f"{textos.numero(c['cantidad'])} {c['unidad']} ÷ {textos.numero(c['rendimiento_dia'])} por día = "
             f"{j:.2f} jornada".replace(".", ","))
    return _ok("tamano", j >= MEDIA_JORNADA - EPS, valor)


def evaluar(dia, c, asignadas=(), reemplazada=None, ya_asignada=None):
    """Los filtros duros de una candidata. Devuelve la lista de chequeos, con el valor que pasó o falló."""
    chequeos = []
    if ya_asignada:
        chequeos.append(_ok("ya_asignada", False, f"ya propuesta para {ya_asignada}"))
    chequeos += [
        _filtro_material(dia, c, asignadas),
        _filtro_cuadrilla(dia, c),
        _filtro_equipo(dia, c, asignadas),
        _filtro_subcontrato(dia, c),
        _filtro_protocolo(dia, c),
        _filtro_recinto(dia, c, asignadas, reemplazada),
        _filtro_secuencia(dia, c),
        _filtro_tamano(c),
    ]
    return chequeos


# ================================================================ orden lexicográfico
def clave_orden(c, ref):
    """La tupla que ordena: cada posición es un criterio de la ESPEC §6, en orden."""
    mismo_depto = 0 if (c["depto"] and ref.get("depto") and c["depto"] == ref["depto"]) else 1
    return (0 if c["grupo"] == "plan" else 1, -c["sucesoras"], c["holgura"], abs(c["piso"] - ref["piso"]),
            mismo_depto, round(abs(1 - c["cantidad"] / c["rendimiento_dia"]), 6), c["id"])


def _por_que_antes(a, b, ref):
    """Qué criterio puso a «a» delante de «b», con los valores que lo deciden."""
    ka, kb = clave_orden(a, ref), clave_orden(b, ref)
    for i, (x, y) in enumerate(zip(ka, kb)):
        if x == y:
            continue
        criterio = _CRITERIO_DE_POSICION[i]
        if i == 0:
            detalle = f"{a['id']} es del plan y {b['id']} de la bolsa"
        elif i == 1:
            detalle = f"destraba {a['sucesoras']} contra {b['sucesoras']}"
        elif i == 2:
            detalle = f"holgura {a['holgura']} contra {b['holgura']} (empatan en sucesoras)"
        elif i == 3:
            detalle = f"{_pisos(x)} contra {_pisos(y)}"
        elif i == 4:
            detalle = "mismo departamento"
        elif i == 5:
            detalle = f"llena {a['jornadas']:.2f} de la jornada contra {b['jornadas']:.2f}".replace(".", ",")
        else:
            detalle = f"{a['id']} antes que {b['id']} por código"
        return criterio, detalle
    return "codigo", "empate total"


def _pisos(n):
    return "mismo piso" if n == 0 else ("1 piso" if n == 1 else f"{n} pisos")


# ================================================================ la decisión
def _hh(trabajadores, jornadas):
    return horas_hombre(trabajadores, jornadas)


def _llenado_del_dia(dia, tarea, candidata):
    """Jornadas que hace la cuadrilla ese día con la reserva: sus otras tareas que parten más la candidata."""
    otras = [t for t in dia.plan_que_parte({tarea["id"], candidata["id"]})
             if t["cuadrilla_id"] == tarea["cuadrilla_id"] and t["fecha_inicio"] <= dia.fecha <= t["fecha_fin"]]
    return round(sum(t["cantidad"] / t["rendimiento_dia"] for t in otras) + candidata["jornadas"], 2), [t["id"] for t in otras]


def _explicacion(dia, tarea, prop, segunda):
    """Una línea para el capataz: «Te propongo X porque es de tu plan y destraba 2 tareas»."""
    if prop["grupo"] == "plan":
        razones = [f"es de tu plan (adelantas la del {textos.nombre_dia(prop['fecha_programada'])})"]
        if prop["sucesoras"]:
            razones.append(f"destraba {prop['sucesoras']} tarea{'s' if prop['sucesoras'] != 1 else ''}")
        elif segunda and segunda["grupo"] == "plan" and _por_que_antes(prop, segunda, tarea)[0] == "destraba":
            razones.append(f"es la que tiene menos holgura ({prop['holgura']} día{'s' if prop['holgura'] != 1 else ''})")
    else:
        distancia = abs(prop["piso"] - tarea["piso"])
        lugar = "está en el mismo piso" if distancia == 0 else f"está a {_pisos(distancia)}"
        razones = ["es de la bolsa de reservas", lugar, "tiene material",
                   "ese día tiene todo listo (recinto libre, tarea previa terminada, cuadrilla y equipo)"]
    return f"Te propongo {prop['descripcion']} ({prop['id']}) porque {textos.unir(razones)}."


def _jornada_txt(j):
    if abs(j - 0.5) < 0.03:
        return "media jornada"
    if j >= 0.95:
        return "una jornada"
    return f"{j:.2f} jornada".replace(".", ",")


def embudo(con, tarea_id, fecha=None, excluir=None, asignadas=(), bloqueadas_extra=(), sin_contar=()):
    """El embudo completo de la reserva para una tarea que no puede partir.

    excluir: {candidata_id: motivo} que no se pueden usar (ya propuestas a otra tarea o rechazadas).
    asignadas: reservas ya repartidas en esta ronda (cuentan su material, equipo y recinto).
    Devuelve propuesta, siguiente («Ver otra»), candidatas con su filtro o su posición, y la explicación.
    """
    excluir = dict(excluir or {})
    with abrir(con) as c:
        fila = c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not fila:
            raise ValueError(f"No existe la tarea {tarea_id}.")
        fecha = fecha or fila["fecha_inicio"]
        dia = _Dia(c, fecha, set(bloqueadas_extra) | {tarea_id}, sin_contar)
        tarea = dia.tareas[tarea_id]
        tarea["jornadas"] = round(tarea["cantidad"] / tarea["rendimiento_dia"], 3)
        lista = candidatas(c, tarea_id, fecha, dia)
        pasan, descartadas = [], []
        for cand in lista:
            cand["chequeos"] = evaluar(dia, cand, asignadas, tarea_id, excluir.get(cand["id"]))
            fallas = [ch for ch in cand["chequeos"] if not ch["pasa"]]
            cand["pasa"] = not fallas
            cand["fallas"] = [f["filtro"] for f in fallas]
            if fallas:
                cand["descarte"] = {"filtro": fallas[0]["filtro"], "nombre": fallas[0]["nombre"], "valor": fallas[0]["valor"]}
                descartadas.append(cand)
            else:
                cand["descarte"] = None
                pasan.append(cand)
        pasan.sort(key=lambda x: clave_orden(x, tarea))
        for i, cand in enumerate(pasan):
            cand["posicion"] = i + 1
            cand["clave"] = list(clave_orden(cand, tarea))
            if i + 1 < len(pasan):
                crit, det = _por_que_antes(cand, pasan[i + 1], tarea)
                cand["criterio"] = {"frente_a": pasan[i + 1]["id"], "criterio": crit, "nombre": NOMBRE_CRITERIO[crit],
                                    "detalle": det}
            else:
                cand["criterio"] = ({"frente_a": None, "criterio": "unica", "nombre": "Única que pasa los filtros",
                                     "detalle": "no hay otra"} if i == 0 else
                                    {"frente_a": pasan[i - 1]["id"], "criterio": "ultima",
                                     "nombre": "Queda última", "detalle": f"detrás de {pasan[i - 1]['id']}"})
        propuesta = pasan[0] if pasan else None
        siguiente = pasan[1] if len(pasan) > 1 else None
        # ESPEC §15.6: las que pasan toda la receta y solo fallan el tamaño (cada una de menos de media jornada).
        solo_tamano = [{"id": x["id"], "descripcion": x["descripcion"], "jornadas": round(x["jornadas"], 2),
                        "grupo": x["grupo"]} for x in descartadas if x["fallas"] == ["tamano"]]
        salida = {
            "tarea": {"id": tarea_id, "descripcion": avisos.descripcion(c, tarea_id), "cuadrilla_id": tarea["cuadrilla_id"],
                      "cuadrilla": tarea["cuadrilla_nombre"], "capataz_id": tarea["capataz_id"], "piso": tarea["piso"],
                      "depto": tarea["depto"], "jornadas": tarea["jornadas"], "trabajadores": tarea["trabajadores"]},
            "fecha": fecha,
            "criterios": [{"criterio": k, "nombre": v} for k, v in CRITERIOS],
            "filtros": [{"filtro": k, "nombre": v} for k, v in FILTROS if k != "ya_asignada"],
            "candidatas": pasan + descartadas,
            "pasan": [x["id"] for x in pasan],
            "descartadas": [{"id": x["id"], "filtro": x["descarte"]["filtro"], "valor": x["descarte"]["valor"],
                             "fallas": x["fallas"]} for x in descartadas],
            "propuesta": propuesta, "siguiente": siguiente,
            "propuesta_id": propuesta["id"] if propuesta else None,
            "siguiente_id": siguiente["id"] if siguiente else None,
            "solo_tamano": solo_tamano,
            "solo_tamano_jornadas": round(sum(x["jornadas"] for x in solo_tamano), 2),
        }
        if propuesta:
            llenado, otras = _llenado_del_dia(dia, tarea, propuesta)
            salida["explicacion"] = _explicacion(dia, tarea, propuesta, siguiente)
            salida["llenado_del_dia"] = llenado
            salida["otras_del_dia"] = otras
            salida["hh_protegidas"] = _hh(tarea["trabajadores"], min(tarea["jornadas"], propuesta["jornadas"]))
            salida["mensaje"] = mensaje_capataz(c, salida)
            salida["botones"] = ["Sí, la tomo", "Ver otra"] if siguiente else ["Sí, la tomo", "No, gracias"]
        else:
            salida["explicacion"] = sin_reserva_texto(salida)
            salida["llenado_del_dia"] = None
            salida["otras_del_dia"] = []
            salida["hh_protegidas"] = 0
            salida["mensaje"] = salida["explicacion"]
            salida["botones"] = []
        return salida


def mensaje_capataz(con, e):
    """El texto completo de la propuesta (sin saludo: el saludo por rol lo pone quien envía)."""
    p, t = e["propuesta"], e["tarea"]
    hoy = fecha_hoy(con)
    # «hoy» si la decisión quedó para la mañana del mismo día (ESPEC §15.4); «mañana miércoles» en el corte de la tarde.
    dia = "hoy" if e["fecha"] == hoy else textos.cuando(e["fecha"], hoy)
    texto = (f"{dia.capitalize()} no puede partir {t['descripcion']} ({t['id']}). {e['explicacion']} "
             f"Son {textos.numero(p['cantidad'])} {p['unidad']}, {_jornada_txt(p['jornadas'])}")
    if e["otras_del_dia"]:
        texto += f"; con {textos.unir(e['otras_del_dia'])} la cuadrilla llena {round(e['llenado_del_dia'] * 100)} % del día"
    return texto + ". Tú decides."


def _jornadas_exactas(chicas):
    """«T-032 de 0,35 jornada, T-033 de 0,48 y TR-09 de 0,23» (con decimales: aquí «media jornada» confundiría)."""
    partes = [f"{x['id']} de {x['jornadas']:.2f}".replace(".", ",") for x in chicas]
    partes[0] += " jornada"
    return textos.unir(partes)


def frase_sin_reserva(e):
    """La frase corta para el capataz cuando no hay reserva (ESPEC §15.6). Nunca dice «no tengo reserva que pase la
    receta» si hay tareas que pasan todo menos el tamaño: dice exactamente eso.

    «tengo 2 tareas de tu plan que pasan la receta (T-032 de 0,35 jornada y T-033 de 0,48), pero cada una es de menos
    de media jornada, el mínimo para mover la cuadrilla: lo ve el jefe de terreno»
    """
    chicas = e.get("solo_tamano") or []
    if chicas:
        del_plan = all(x["grupo"] == "plan" for x in chicas)
        de_bolsa = all(x["grupo"] != "plan" for x in chicas)
        origen = " de tu plan" if del_plan else " de la bolsa de reservas" if de_bolsa else ""
        if len(chicas) == 1:
            return (f"tengo 1 tarea{origen} que pasa la receta ({_jornadas_exactas(chicas)}), pero es de menos de media "
                    "jornada, el mínimo para mover la cuadrilla: lo ve el jefe de terreno")
        return (f"tengo {len(chicas)} tareas{origen} que pasan la receta ({_jornadas_exactas(chicas)}), pero cada una "
                f"es de menos de media jornada, el mínimo para mover la cuadrilla (juntas suman {_suma_txt(chicas)}): "
                "lo ve el jefe de terreno")
    if not e.get("candidatas"):
        return "no tengo tareas adelantables ni de la bolsa de reservas para tu cuadrilla: lo ve el jefe de terreno"
    return "ninguna tarea adelantable ni de la bolsa pasa la receta para tu cuadrilla: lo ve el jefe de terreno"


def _suma_txt(chicas):
    return f"{sum(x['jornadas'] for x in chicas):.2f} jornada".replace(".", ",")


def texto_sin_reserva_jt(e):
    """La misma situación que recibe el capataz (ESPEC §15.6, jefe_terreno B10), dicha al jefe de terreno: con las
    candidatas que pasan todo menos el tamaño y su suma, para que él decida. Nunca «no hay reserva» a secas si las hay."""
    t = e["tarea"]
    cuadrilla, dia = t["cuadrilla"].lower(), textos.nombre_dia(e["fecha"])
    chicas = e.get("solo_tamano") or []
    if chicas:
        del_plan = all(x["grupo"] == "plan" for x in chicas)
        de_bolsa = all(x["grupo"] != "plan" for x in chicas)
        origen = " de su plan" if del_plan else " de la bolsa de reservas" if de_bolsa else ""
        n = len(chicas)
        return (f"Para la cuadrilla de {cuadrilla} no hay reserva de media jornada el {dia}: "
                + (f"1 tarea{origen} pasa la receta ({_jornadas_exactas(chicas)}), pero es de menos de media jornada"
                   if n == 1 else
                   f"{n} tareas{origen} pasan la receta ({_jornadas_exactas(chicas)}), pero cada una es de menos de "
                   f"media jornada; juntas suman {_suma_txt(chicas)}")
                + (". Tú decides si la usas igual, si reasignas la cuadrilla o si le avisas que no venga." if n == 1 else
                   ". Tú decides si las juntas, si reasignas la cuadrilla o si le avisas que no venga."))
    if not e.get("candidatas"):
        return (f"Para la cuadrilla de {cuadrilla} no hay reserva el {dia}: no tiene tareas adelantables ni de la bolsa "
                "de reservas. Tú decides si la reasignas o si le avisas que no venga.")
    cuenta = defaultdict(int)
    for d in e["descartadas"]:
        cuenta[MOTIVO_CORTO[d["filtro"]]] += 1
    motivos = ", ".join(f"{k_n[1]} {k_n[0]}" for k_n in sorted(cuenta.items(), key=lambda x: (-x[1], x[0])))
    return (f"Para la cuadrilla de {cuadrilla} no hay reserva el {dia}: ninguna de sus {len(e['candidatas'])} candidatas "
            f"pasa la receta ({motivos}). Tú decides si la reasignas o si le avisas que no venga.")


def linea_sin_reserva(con, tarea_id):
    """Para el mensaje de las 19:00 y el corte del jefe de terreno: el mismo resultado de reserva que recibió el capataz."""
    with abrir(con) as c:
        return texto_sin_reserva_jt(embudo(c, tarea_id))


def sin_reserva_texto(e):
    t = e["tarea"]
    if not e["candidatas"]:
        motivo = "no tiene tareas adelantables ni bolsa de reservas"
    else:
        cuenta = defaultdict(int)
        for d in e["descartadas"]:
            cuenta[MOTIVO_CORTO[d["filtro"]]] += 1
        inicio = ("su única candidata no pasa los filtros (" if len(e["candidatas"]) == 1 else
                  "ninguna de sus " + str(len(e["candidatas"])) + " candidatas pasa los filtros (")
        motivo = (inicio
                  + ", ".join(f"{n} {k}" for k, n in sorted(cuenta.items(), key=lambda x: (-x[1], x[0]))) + ")")
        chicas = e.get("solo_tamano") or []
        if chicas:
            motivo += (f"; {_jornadas_exactas(chicas)} {'pasa' if len(chicas) == 1 else 'pasan'} toda la receta, pero "
                       f"{'es' if len(chicas) == 1 else 'cada una es'} de menos de media jornada"
                       + (f" (juntas suman {_suma_txt(chicas)})" if len(chicas) > 1 else ""))
    return (f"Para la cuadrilla de {t['cuadrilla'].lower()} no hay reserva para el {textos.nombre_dia(e['fecha'])}: "
            f"{motivo}. Lo escalo al jefe de terreno, que decide si reasigna, avisa que no vengan o deja el día.")


def describir(con, candidata_id):
    """«el cielo del pasillo del piso 4 (TR-05)» o «la segunda mano del pasillo del piso 2 (T-035)»."""
    fila = (con.execute("SELECT recinto_id, partida_id FROM tareas WHERE id=?", (candidata_id,)).fetchone()
            or con.execute("SELECT recinto_id, partida_id FROM tareas_reserva WHERE id=?", (candidata_id,)).fetchone())
    if not fila:
        raise ValueError(f"No existe la candidata {candidata_id}.")
    rec = con.execute("SELECT * FROM recintos WHERE id=?", (fila["recinto_id"],)).fetchone()
    return f"{textos.PARTIDA[fila['partida_id']][0]} del {textos.lugar(rec)} ({candidata_id})"


# ================================================================ ninguna cuadrilla sin carga (ESPEC §17.7)
def carga_de_cuadrilla(con, cuadrilla_id, fecha):
    """Jornadas de trabajo que la cuadrilla tiene ese día: tareas del plan (y reservas ya aceptadas) que parten o siguen
    ese día y no están bloqueadas. Una tarea de varios días llena cada día que ocupa (1 jornada)."""
    with abrir(con) as c:
        total, tareas = 0.0, []
        for t in c.execute("""SELECT t.*, p.rendimiento_dia FROM tareas t JOIN partidas p ON p.id=t.partida_id
                               WHERE t.cuadrilla_id=? AND t.fecha_inicio<=? AND COALESCE(t.fecha_fin, t.fecha_inicio)>=?
                                 AND t.estado NOT IN ('cumplida','desviada','bloqueada')""", (cuadrilla_id, fecha, fecha)):
            j = 1.0 if (t["fecha_fin"] or t["fecha_inicio"]) > t["fecha_inicio"] else min(1.0, t["cantidad"] / t["rendimiento_dia"])
            total += j
            tareas.append({"id": t["id"], "jornadas": round(j, 2)})
        return {"cuadrilla_id": cuadrilla_id, "fecha": fecha, "jornadas": round(min(total, 1.0), 2), "tareas": tareas}


def texto_carga_que_queda(con, tarea_id):
    """jefe_terreno R4 #6: qué le queda a la cuadrilla el día de una tarea que no parte y cuya reserva no se tomó.
    «La cuadrilla queda con 0,47 jornada mañana (el cielo del dormitorio 301 y el del baño 302); el resto del día lo
    decides tú.» «Sin tarea» solo si de verdad no le queda nada."""
    with abrir(con) as c:
        t = c.execute("SELECT * FROM tareas WHERE id=?", (tarea_id,)).fetchone()
        if not t:
            return ""
        fecha = t["fecha_inicio"]
        cuando = textos.cuando(fecha, fecha_hoy(c))
        carga = carga_de_cuadrilla(c, t["cuadrilla_id"], fecha)
        otras = [x for x in carga["tareas"] if x["id"] != tarea_id]
        if not otras:
            return f"La cuadrilla queda sin tarea {cuando} si no se resuelve."
        descripcion = avisos.descripcion
        j = min(1.0, sum(x["jornadas"] for x in otras))
        lleno = j >= 1.0 - 1e-9
        return (f"La cuadrilla queda con {_jornada_txt(j) if not lleno else 'la jornada completa'} {cuando} "
                f"({textos.unir(descripcion(c, x['id']) for x in otras)})"
                + ("." if lleno else "; el resto del día lo decides tú."))


def bolsa_para_cuadrilla(con, cuadrilla_id, fecha, excluir=None):
    """El embudo de la bolsa para una cuadrilla sin carga: mismas candidatas de bolsa, mismos filtros duros y mismo orden
    que la reserva (§6), con la última tarea de la cuadrilla como referencia de cercanía."""
    excluir = dict(excluir or {})
    with abrir(con) as c:
        dia = _Dia(c, fecha)
        cu = c.execute("SELECT * FROM cuadrillas WHERE id=?", (cuadrilla_id,)).fetchone()
        ref = c.execute("""SELECT r.piso, r.depto FROM tareas t JOIN recintos r ON r.id=t.recinto_id
                            WHERE t.cuadrilla_id=? AND t.fecha_inicio<=? ORDER BY t.fecha_inicio DESC, t.id DESC LIMIT 1""",
                        (cuadrilla_id, fecha)).fetchone()
        ref = dict(ref) if ref else {"piso": 0, "depto": None}
        lista = [_completar(dia, _candidata_de_bolsa(r)) for r in c.execute(
            "SELECT * FROM tareas_reserva WHERE cuadrilla_id=? ORDER BY id", (cuadrilla_id,)) if r["id"] not in dia.tareas]
        pasan, descartadas = [], []
        for cand in lista:
            cand["chequeos"] = evaluar(dia, cand, (), None, excluir.get(cand["id"]))
            fallas = [ch for ch in cand["chequeos"] if not ch["pasa"]]
            cand["pasa"], cand["fallas"] = not fallas, [f["filtro"] for f in fallas]
            cand["descarte"] = ({"filtro": fallas[0]["filtro"], "nombre": fallas[0]["nombre"], "valor": fallas[0]["valor"]}
                                if fallas else None)
            (descartadas if fallas else pasan).append(cand)
        pasan.sort(key=lambda x: clave_orden(x, ref))
        prop = pasan[0] if pasan else None
        salida = {"cuadrilla_id": cuadrilla_id, "cuadrilla": cu["nombre"], "capataz_id": cu["capataz_id"], "fecha": fecha,
                  "candidatas": pasan + descartadas, "pasan": [x["id"] for x in pasan],
                  "propuesta_id": prop["id"] if prop else None,
                  "siguiente_id": pasan[1]["id"] if len(pasan) > 1 else None,
                  "descartadas": [{"id": x["id"], "filtro": x["descarte"]["filtro"], "valor": x["descarte"]["valor"]}
                                  for x in descartadas]}
        if prop:
            distancia = abs(prop["piso"] - (ref.get("piso") or 0))
            lugar = "está en el mismo piso" if distancia == 0 else f"está a {_pisos(distancia)}"
            salida["explicacion"] = (f"Te propongo {prop['descripcion']} ({prop['id']}) porque es de la bolsa de reservas, "
                                     f"{lugar}, tiene material y ese día tiene todo listo (recinto libre, tarea previa "
                                     f"terminada, cuadrilla y equipo).")
            salida["hh"] = _hh(cu["trabajadores"], prop["jornadas"])
        return salida


def cuadrillas_sin_carga(con, fecha):
    """Cuadrillas con menos de media jornada de carga ese día (por ejemplo, porque una tarea adelantada dejó un hueco),
    con la propuesta de la bolsa para cada una. Solo cuadrillas que el plan semanal esperaba en obra ese día: tienen un
    compromiso con fecha ese día (aunque se haya adelantado o reprogramado) o una tarea que lo ocupaba en el programa."""
    with abrir(con) as c:
        salida = []
        for cu in c.execute("SELECT id FROM cuadrillas ORDER BY id"):
            esperada = c.execute("SELECT 1 FROM compromisos WHERE cuadrilla_id=? AND fecha=? AND origen='plan_semanal'",
                                 (cu[0], fecha)).fetchone()
            if not esperada:
                continue
            # una cuadrilla con una tarea bloqueada ese día ya está en el flujo de la reserva (§6): no se repite
            if c.execute("""SELECT 1 FROM tareas WHERE cuadrilla_id=? AND estado='bloqueada' AND fecha_inicio<=?
                             AND COALESCE(fecha_fin, fecha_inicio)>=?""", (cu[0], fecha, fecha)).fetchone():
                continue
            carga = carga_de_cuadrilla(c, cu[0], fecha)
            if carga["jornadas"] >= MEDIA_JORNADA:
                continue
            salida.append({**carga, "bolsa": bolsa_para_cuadrilla(c, cu[0], fecha)})
        return salida


# ================================================================ varias tareas a la vez
def de_su_dia(con, cp):
    """Una reserva (cambio de origen reserva) vale para el día de la tarea que cubría. Si el jefe de terreno reprogramó
    esa tarea, la reserva se queda en su día (ya está en el plan de ese día o ya se ejecutó) y no se traslada a la
    fecha nueva (erp B1). Sin tarea reemplazada (bolsa sin carga, §17.7) siempre es de su día."""
    if not cp["tarea_reemplazada"] or not cp["fecha_objetivo"]:
        return True
    t = con.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (cp["tarea_reemplazada"],)).fetchone()
    return not t or t[0] == cp["fecha_objetivo"]


def _clave_cubre(cp):
    """A qué cubre una reserva: la tarea bloqueada, o (bolsa a una cuadrilla sin carga, §17.7) una clave propia por
    propuesta. Antes todas las de la bolsa caían en la clave None: la segunda pisaba a la primera y la ya tomada se
    podía volver a ofrecer para otra tarea («ya propuesta para None» no excluía)."""
    return cp["tarea_reemplazada"] or f"una cuadrilla sin carga ({cp['id']})"


def _previas_y_rechazos(con):
    """Propuestas vigentes (no rechazadas) y rechazos, desde cambios_programa y propuestas_reserva. Una reserva de una
    tarea que se reprogramó queda en su día viejo: no es vigente para la fecha nueva."""
    vigentes, rechazadas = {}, defaultdict(set)
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='cambios_programa'").fetchone():
        for r in con.execute("SELECT * FROM cambios_programa WHERE origen='reserva' ORDER BY id"):
            if r["estado"] == "rechazado":
                rechazadas[r["tarea_reemplazada"]].add(r["tarea_id"])
            elif de_su_dia(con, r):
                vigentes[_clave_cubre(r)] = r["tarea_id"]
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone():
        for r in con.execute("SELECT tarea_id, reserva_id FROM propuestas_reserva"):
            if r[1] not in rechazadas[r[0]]:
                vigentes.setdefault(r[0], r[1])
    return vigentes, rechazadas


def _aceptadas(con):
    """Reservas ya aceptadas por una persona: {tarea_bloqueada: reserva}. Ya están en el plan; no se vuelven a elegir."""
    salida = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='cambios_programa'").fetchone():
        for r in con.execute("SELECT * FROM cambios_programa WHERE origen='reserva' AND estado='aceptado' ORDER BY id"):
            if de_su_dia(con, r):
                salida[_clave_cubre(r)] = r["tarea_id"]
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone():
        cols = {r[1] for r in con.execute("PRAGMA table_info(propuestas_reserva)")}
        if "estado" in cols:
            for r in con.execute("SELECT tarea_id, reserva_id FROM propuestas_reserva WHERE estado='aceptada'"):
                salida.setdefault(r[0], r[1])
    return salida


def elegir_reservas(con, tareas, detalle=False, mantener=True, bloqueadas_extra=()):
    """Una reserva por tarea que no puede partir, sin repetir candidatas entre tareas.

    tareas: ids o filas con «id». Se reparten en orden de fecha y código; cada reserva asignada descuenta su
    material, su equipo y su recinto para la siguiente. Si la tarea ya tenía una propuesta vigente, se mantiene.
    Devuelve {tarea_id: candidata_id | None} (el mismo formato que rev["reservas"] del motor);
    con detalle=True devuelve {tarea_id: embudo}.
    """
    with abrir(con) as c:
        ids = [t if isinstance(t, str) else t["id"] for t in tareas]
        filas = sorted((dict(c.execute("SELECT * FROM tareas WHERE id=?", (i,)).fetchone()) for i in ids),
                       key=lambda t: (t["fecha_inicio"], t["id"]))
        vigentes, rechazadas = _previas_y_rechazos(c)
        aceptadas = _aceptadas(c)
        vigentes.update(aceptadas)
        usadas = {v: k for k, v in vigentes.items() if mantener or k not in ids or k in aceptadas}
        asignadas_por_dia = defaultdict(list)
        salida = {}
        bloq = set(bloqueadas_extra) | set(ids)
        for t in filas:
            fecha = t["fecha_inicio"]
            excluir = {cid: f"rechazada para {t['id']}" for cid in rechazadas.get(t["id"], ())}
            excluir.update({cid: tid for cid, tid in usadas.items() if tid != t["id"]})
            e = embudo(c, t["id"], fecha, excluir, asignadas_por_dia[fecha], bloq)
            if t["id"] in aceptadas:
                # Ya la aceptó una persona: está en el plan (y en el Last Planner). Se muestra tal cual, no se reelige.
                e["elegida"], e["aceptada"] = aceptadas[t["id"]], True
                e["descripcion_aceptada"] = describir(c, aceptadas[t["id"]])
                salida[t["id"]] = e if detalle else aceptadas[t["id"]]
                continue
            # Una propuesta ya enviada no se cambia sola mientras siga pasando los filtros: la cambia una persona.
            previa = vigentes.get(t["id"]) if mantener else None
            elegida = previa if (previa and previa in e["pasan"]) else e["propuesta_id"]
            if elegida:
                usadas[elegida] = t["id"]
                cand = next((x for x in e["candidatas"] if x["id"] == elegida), None)
                if cand:
                    asignadas_por_dia[fecha].append({"id": cand["id"], "fecha_inicio": fecha, "fecha_fin": fecha,
                                                     "partida_id": cand["partida_id"], "cantidad": cand["cantidad"],
                                                     "cuadrilla_id": cand["cuadrilla_id"], "recinto_id": cand["recinto_id"]})
            e["elegida"] = elegida
            salida[t["id"]] = e if detalle else elegida
        return salida


def resumen_bolsa(con, fecha=None):
    """Cada reserva de la bolsa frente a los filtros para el día D (por defecto, mañana), para su propia cuadrilla."""
    with abrir(con) as c:
        fecha = fecha or sumar_dias(fecha_hoy(c), 1)
        dia = _Dia(c, fecha)
        filas = []
        for r in c.execute("SELECT * FROM tareas_reserva ORDER BY id"):
            if r["id"] in dia.tareas:
                continue
            cand = _completar(dia, _candidata_de_bolsa(r))
            chequeos = evaluar(dia, cand)
            fallas = [ch for ch in chequeos if not ch["pasa"]]
            filas.append({"id": r["id"], "descripcion": cand["descripcion"], "cuadrilla_id": r["cuadrilla_id"],
                          "jornadas": cand["jornadas"], "pasa": not fallas, "fallas": [f["filtro"] for f in fallas],
                          "valores": {f["filtro"]: f["valor"] for f in fallas}})
        return {"fecha": fecha, "reservas": filas, "pasan": [f["id"] for f in filas if f["pasa"]],
                "total": len(filas)}


def tareas_sin_partir(con, fecha=None):
    """Tareas de D (por defecto, mañana) que no pueden partir: bloqueadas o con una restricción abierta."""
    fecha = fecha or sumar_dias(fecha_hoy(con), 1)
    return [r[0] for r in con.execute(
        """SELECT t.id FROM tareas t WHERE t.fecha_inicio=? AND t.estado NOT IN ('cumplida','desviada','en_ejecucion')
              AND (t.estado='bloqueada' OR EXISTS (SELECT 1 FROM restricciones r WHERE r.tarea_id=t.id AND r.estado!='liberada'))
            ORDER BY t.id""", (fecha,))]


# Grupo de cada filtro tal como lo muestra la vista (criterios de Ballard: solidez, secuencia, tamaño; más espacio).
GRUPO_VISTA = {"material": "solidez", "cuadrilla": "solidez", "equipo": "solidez", "subcontrato": "solidez",
               "protocolo": "solidez", "recinto_libre": "espacio", "tarea_previa": "secuencia", "tamano": "tamano",
               "ya_asignada": "ya_asignada"}


def tarjeta(e):
    """El embudo en la forma corta que pide la vista: propuesta, segunda, descartadas (con su filtro) y el orden."""
    elegida = e.get("elegida", e["propuesta_id"])
    if e.get("aceptada"):
        return {"tarea_id": e["tarea"]["id"], "fecha": e["fecha"], "propuesta": elegida, "segunda": None,
                "aceptada": True, "candidatas": [], "descartadas": [], "orden": [],
                "explicacion": f"Reserva aceptada: {e.get('descripcion_aceptada') or elegida} ya está en el plan.",
                "mensaje": None, "botones": [], "hh_protegidas": None, "llenado_del_dia": None}
    razon_1 = e["explicacion"].split(" porque ", 1)[1].rstrip(".") if " porque " in (e["explicacion"] or "") else None
    pasan = sorted((c for c in e["candidatas"] if c["pasa"]), key=lambda c: c["posicion"])
    return {
        "tarea_id": e["tarea"]["id"], "fecha": e["fecha"], "propuesta": elegida, "aceptada": False,
        "segunda": e["siguiente_id"] if elegida == e["propuesta_id"] else None,
        "candidatas": [c["id"] for c in e["candidatas"]],
        "descartadas": [{"id": c["id"], "descripcion": c["descripcion"], "grupo": c["grupo"],
                         "filtro": GRUPO_VISTA.get(c["descarte"]["filtro"], c["descarte"]["filtro"]),
                         "filtro_detalle": c["descarte"]["filtro"], "nombre": c["descarte"]["nombre"],
                         "motivo": c["descarte"]["valor"]} for c in e["candidatas"] if not c["pasa"]],
        "orden": [{"id": c["id"], "descripcion": c["descripcion"], "grupo": c["grupo"], "jornadas": c["jornadas"],
                   "pisos": c["clave"][3], "sucesoras": c["sucesoras"], "holgura": c["holgura"],
                   "razon": (razon_1 if c["id"] == e["propuesta_id"] and razon_1 else
                             f"{c['criterio']['nombre']}: {c['criterio']['detalle']}")} for c in pasan],
        "explicacion": e["explicacion"], "mensaje": e["mensaje"], "botones": e["botones"],
        "hh_protegidas": e["hh_protegidas"], "llenado_del_dia": e["llenado_del_dia"],
        "solo_tamano": e.get("solo_tamano", []),
        "frase_sin_reserva": None if e["propuesta_id"] else frase_sin_reserva(e),
    }


def para_la_vista(con):
    """Clave `reservas` del estado de la vista (CONTRATO_VISTA §2.13): el embudo de cada tarea de mañana que no
    puede partir, la bolsa frente a los filtros y las propuestas con su estado."""
    fecha = sumar_dias(fecha_hoy(con), 1)
    ids = tareas_sin_partir(con, fecha)
    embudos = elegir_reservas(con, ids, detalle=True) if ids else {}
    for i in ids:
        try:
            embudos[i]["opciones_cambio"] = opciones_cambio(con, i)
        except Exception:                      # la vista nunca se cae por esto
            embudos[i]["opciones_cambio"] = None
    propuestas = []
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='cambios_programa'").fetchone():
        propuestas = [dict(r) for r in con.execute(
            """SELECT id AS cambio_id, tarea_reemplazada AS tarea_id, tarea_id AS candidata_id, estado, decidido_por,
                      decidido_en, fecha_objetivo FROM cambios_programa WHERE origen='reserva' ORDER BY id""")]
    return {"fecha": fecha, "tareas": ids, "embudos": [embudos[i] for i in ids],
            "por_tarea": [tarjeta(embudos[i]) for i in ids], "bolsa": resumen_bolsa(con, fecha),
            "propuestas": propuestas,
            "criterios": [{"criterio": k, "nombre": v} for k, v in CRITERIOS],
            "filtros": [{"filtro": k, "nombre": v} for k, v in FILTROS if k != "ya_asignada"],
            "media_jornada": MEDIA_JORNADA, "ventana_dias": VENTANA_DIAS, "horas_jornada": HORAS_JORNADA}


def opciones_cambio(con, tarea_id):
    """ui_ux R8 menor 9: con una reserva aceptada, las otras que pasarían la receta si se cambiara (sin contar el
    material de la aceptada), en el orden del embudo. Solo lee (la vista abre la base en query_only); es lo mismo que
    ofrece cambios.opciones_para_cambiar por WhatsApp. None si no hay reserva aceptada."""
    from .cambios import aceptada_de
    f = aceptada_de(con, tarea_id)
    if not f:
        return None
    vigentes, _ = _previas_y_rechazos(con)
    excluir = {k: v for v, k in vigentes.items() if v != tarea_id and k != f["tarea_id"]}
    e = embudo(con, tarea_id, f["fecha_objetivo"], excluir, sin_contar={f["tarea_id"]})
    return [{"id": x, "descripcion": describir(con, x)} for x in e["pasan"] if x != f["tarea_id"]]


def texto_embudo(e):
    """El embudo en texto, para la consola, el ensayo y los informes."""
    t = e["tarea"]
    lineas = [f"Reserva para {t['id']} ({t['descripcion']}), cuadrilla de {t['cuadrilla'].lower()}, "
              f"{textos.nombre_dia(e['fecha'])} {e['fecha']}:"]
    lineas.append(f"  Candidatas: {len(e['candidatas'])} · pasan los filtros: {len(e['pasan'])}")
    for cand in e["candidatas"]:
        if cand["pasa"]:
            crit = cand["criterio"]
            lineas.append(f"  {cand['posicion']}.º {cand['id']} [{cand['grupo']}] {cand['descripcion']} · "
                          f"{crit['nombre']}: {crit['detalle']}")
        else:
            otras = [MOTIVO_CORTO[f] for f in cand["fallas"][1:]]
            lineas.append(f"  ✗ {cand['id']} [{cand['grupo']}] {cand['descripcion']} · {cand['descarte']['nombre']}: "
                          f"{cand['descarte']['valor']}" + (f" (además: {', '.join(otras)})" if otras else ""))
    lineas.append(f"  → {e['explicacion']}")
    return "\n".join(lineas)


if __name__ == "__main__":
    import json
    import sys
    tid = sys.argv[1] if len(sys.argv) > 1 else "T-017"
    e = embudo(None, tid)
    print(texto_embudo(e))
    if "--json" in sys.argv:
        print(json.dumps(e, ensure_ascii=False, indent=1, default=str))
