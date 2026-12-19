"""Lista corta para el jefe de terreno, ordenada por impacto (ESPEC_FINAL §7), y el estado que lee la vista.

La ordena el código, nunca el modelo. Responde «¿qué problema sin resolver atiendo primero?». Orden lexicográfico:
el primer criterio que separa dos líneas decide.

    1. Vence antes            plazo = 19:00 del día hábil (inicio − días de reacción). Si el plazo pasa, la opción
                              desaparece: se atiende primero lo que se pierde primero.
    2. Sin reserva antes      si la cuadrilla tiene reserva, no se para: el costo de esperar es bajo.
    3. Menor holgura          holgura 0 es ruta crítica: un día perdido atrasa la entrega.
    4. Más sucesoras          efecto cascada: el arrastre deja «en riesgo» a las que dependen de ella.
    5. Más horas-hombre       trabajadores × horas de jornada × días de la tarea (una cuadrilla-día cuenta una vez).
    6. Código de la tarea     para que el orden sea siempre el mismo.

Una línea por problema: las tareas del mismo responsable, variable y día van juntas, igual que el mensaje de las 18:00.
"""
import json
from datetime import datetime, timedelta

import config
from . import agenda, avisos, textos
from .db import abrir, ahora, ajuste, fecha_hoy, sumar_dias, FORMATO

CRITERIOS = ["Vence antes", "Sin reserva antes", "Menor holgura", "Más sucesoras", "Más horas-hombre", "Código"]
VARIABLE = {"tarea_previa": "Tarea previa", "material": "Material", "mano_obra": "Cuadrilla", "equipo": "Equipo",
            "subcontrato": "Subcontrato", "protocolo": "Protocolo"}
MOTIVO = {"material": "falta material", "subcontrato": "el subcontrato no confirma", "mano_obra": "faltan trabajadores",
          "equipo": "no hay equipo", "protocolo": "el protocolo sigue pendiente",
          "tarea_previa": "su tarea previa no está lista"}
MOTIVO_DEFINITIVO = {"subcontrato": "el subcontrato no viene o no confirmó a tiempo",
                     "material": "falta material y no hay pedido a tiempo"}


def _dt(texto):
    return datetime.strptime(texto[:16], FORMATO)


def _abiertas(c, tarea_id):
    return [dict(r) for r in c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id",
                                       (tarea_id,))]


def _reserva_activa(c, tarea_id):
    f = c.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone()
    if f and (f["estado"] or "propuesta") in ("propuesta", "aceptada"):
        return f["reserva_id"]
    return None


def _dias_habiles(desde, hasta):
    d, salida = datetime.strptime(desde, "%Y-%m-%d").date(), []
    fin = datetime.strptime(hasta, "%Y-%m-%d").date()
    while d <= fin:
        if agenda.es_habil(d):
            salida.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return salida or [desde]


def cuadrilla_dias(c, t):
    """{(cuadrilla, día): trabajadores} de una tarea: lo que se pierde si no parte."""
    n = c.execute("SELECT trabajadores FROM cuadrillas WHERE id=?", (t["cuadrilla_id"],)).fetchone()[0]
    return {(t["cuadrilla_id"], d): n for d in _dias_habiles(t["fecha_inicio"], t["fecha_fin"])}


def horas_hombre(c, t):
    """ESPEC §17.6, la fórmula única: trabajadores × 8 h × min(1, jornadas). La misma de la vista, Reservas y Semana."""
    from .semana import hh_tarea
    return hh_tarea(c, t["id"])


def _plazo_tarea(c, t, abiertas):
    plazos = [p for p in (agenda.plazo(c, r, t["fecha_inicio"]) for r in abiertas) if p is not None]
    if plazos:
        return min(plazos)
    return agenda.hito(agenda.dia_habil(t["fecha_inicio"], -1), "escalamiento")


def _con_problema(c, hoy):
    """Tareas desde mañana bloqueadas, o en riesgo por una restricción propia."""
    salida = []
    for t in c.execute("SELECT * FROM tareas WHERE fecha_inicio>? AND estado IN ('bloqueada','en_riesgo') ORDER BY id",
                       (hoy,)).fetchall():
        abiertas = _abiertas(c, t["id"])
        if t["estado"] == "bloqueada" or abiertas:
            salida.append((dict(t), abiertas))
    return salida


def lineas_de_impacto(c, ahora_dt=None):
    """Las líneas de la lista corta, ya ordenadas, con sus valores y el criterio que las separa."""
    from .motor import es_definitiva
    hoy = fecha_hoy(c)
    ahora_dt = ahora_dt or _dt(ahora(c))
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    grupos = {}
    for t, abiertas in _con_problema(c, hoy):
        plazo = _plazo_tarea(c, t, abiertas)
        principal = min(abiertas, key=lambda r: (agenda.plazo(c, r, t["fecha_inicio"]) or plazo, r["id"])) if abiertas else None
        escala_r = (None if not principal or principal["estado"] == "escalada" else agenda.escala(c, principal, ahora_dt))
        clave = ((principal["tipo"], principal["responsable_id"], t["fecha_inicio"]) if principal else ("tarea", t["id"], ""))
        g = grupos.setdefault(clave, {"tareas": [], "restricciones": [], "plazo": plazo, "reservas": {},
                                      "holgura": t["holgura_dias"], "sucesoras": 0, "cuadrilla_dias": {},
                                      "variable": principal["tipo"] if principal else "tarea_previa",
                                      "responsable_id": principal["responsable_id"] if principal else None,
                                      "fecha": t["fecha_inicio"], "definitiva": False, "estados": set(),
                                      "escala": escala_r, "escalada": bool(principal and principal["estado"] == "escalada")})
        if escala_r and (g["escala"] is None or escala_r < g["escala"]):
            g["escala"] = escala_r
        g["tareas"].append(t)
        g["restricciones"] += [r["id"] for r in abiertas]
        g["plazo"] = min(g["plazo"], plazo)
        g["reservas"][t["id"]] = _reserva_activa(c, t["id"])
        g["holgura"] = min(g["holgura"], t["holgura_dias"])
        g["sucesoras"] += t["sucesoras"]
        g["cuadrilla_dias"].update(cuadrilla_dias(c, t))
        g.setdefault("hh_tareas", []).append(horas_hombre(c, t))
        g["trab"] = max(g.get("trab", 0), max(cuadrilla_dias(c, t).values(), default=0))
        g["estados"].add(t["estado"])
        g["definitiva"] = g["definitiva"] or any(es_definitiva(c, r, ahora_dt) for r in abiertas)
    lineas = []
    for g in grupos.values():
        ids = sorted(t["id"] for t in g["tareas"])
        con_reserva = all(g["reservas"].values())
        # §17.6: una línea es el día de una cuadrilla; suma sus tareas, como mucho una jornada completa (= servidor._hh_linea)
        hh = round(min(sum(g["hh_tareas"]), g["trab"] * config.HORAS_JORNADA), 1)
        bloqueada = "bloqueada" in g["estados"]
        lineas.append({
            "tareas": ids, "tarea_id": ids[0],
            "fecha": g["fecha"], "dia": textos.nombre_dia(g["fecha"]),
            "tramo": "manana" if g["fecha"] == manana else "resto_semana",
            "variable": g["variable"], "variable_nombre": VARIABLE.get(g["variable"], g["variable"]),
            "estado_vista": "bloqueada" if bloqueada else "en_riesgo",
            "responsable_id": g["responsable_id"],
            "responsable": avisos.etiqueta(c, g["responsable_id"]) if g["responsable_id"] else None,
            "restricciones": sorted(set(g["restricciones"])),
            "plazo": g["plazo"].strftime(FORMATO), "vence": agenda.vence_texto(g["plazo"], ahora_dt),
            "escala": g["escala"].strftime(FORMATO) if g["escala"] else None,
            "escala_texto": ("ya escalada" if g["escalada"] else
                             agenda.vence_texto(g["escala"], ahora_dt) if g["escala"] else None),
            "con_reserva": con_reserva,
            "reserva": next((r for r in g["reservas"].values() if r), None) if con_reserva else None,
            "reservas": {k: v for k, v in g["reservas"].items()},
            "holgura": g["holgura"], "sucesoras": g["sucesoras"], "hh_en_riesgo": hh,
            "motivo": (MOTIVO_DEFINITIVO.get(g["variable"]) if bloqueada and g["definitiva"] else None)
                      or MOTIVO.get(g["variable"], "tiene una restricción"),
            "_orden": (g["plazo"], 1 if con_reserva else 0, g["holgura"], -g["sucesoras"], -hh, ids[0]),
        })
    lineas.sort(key=lambda x: x["_orden"])
    for i, l in enumerate(lineas):
        l["posicion"] = i + 1
        tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (t,)).fetchone()) for t in l["tareas"]]
        l["descripcion"] = (avisos.descripcion(c, l["tarea_id"]) if len(tareas) == 1 else avisos.trabajos(c, tareas))
        l["titulo"] = _titulo(c, l, tareas)
        l["valores"] = {"plazo": l["vence"], "reserva": l["reserva"] or ("con reserva" if l["con_reserva"] else "sin reserva"),
                        "holgura": l["holgura"], "sucesoras": l["sucesoras"], "hh": l["hh_en_riesgo"]}
        vecina, es_ultima = (lineas[i + 1], False) if i + 1 < len(lineas) else ((lineas[i - 1], True) if i else (None, False))
        l["criterio"], l["criterio_detalle"] = _criterio(l, vecina, es_ultima)
    for l in lineas:
        l.pop("_orden")
    return lineas


def _titulo(c, l, tareas):
    sujeto = textos.PARTIDA.get(tareas[0]["partida_id"], (None, avisos.descripcion(c, tareas[0]["id"])))[1]
    sujeto = avisos.sin_articulo(sujeto) if len(tareas) > 1 else avisos.descripcion(c, tareas[0]["id"])
    if len({t["partida_id"] for t in tareas}) > 1:
        sujeto = textos.unir(sorted({avisos.sin_articulo(textos.PARTIDA[t["partida_id"]][1]) for t in tareas}))
    sujeto = sujeto[0].upper() + sujeto[1:]
    corto = {"subcontrato": "sin confirmar", "material": "sin material", "tarea_previa": "con su tarea previa sin terminar",
             "protocolo": "con protocolo pendiente", "mano_obra": "con cuadrilla incompleta", "equipo": "sin equipo"}
    estado = "bloqueada" if l["estado_vista"] == "bloqueada" else corto.get(l["variable"], "en riesgo")
    if l["estado_vista"] == "bloqueada":
        return f"{sujeto}: {l['motivo']}"
    return f"{sujeto} {estado}"


def _criterio(l, vecina, es_ultima):
    if vecina is None:
        return "Única línea", ""
    otra = "la anterior" if es_ultima else "la siguiente"
    a, b = l["_orden"], vecina["_orden"]
    for k in range(6):
        if a[k] != b[k]:
            break
    if k == 0:
        def v(x):
            return "su plazo ya venció" if x["vence"] == "venció" else f"vence {x['vence']}"
        return CRITERIOS[0], f"{v(l)}; {otra}: {v(vecina).replace('su plazo ya venció', 'plazo vencido')}"
    if k == 1:
        return CRITERIOS[1], ("sin reserva; " + otra + " tiene reserva") if not l["con_reserva"] else \
            ("tiene reserva; " + otra + " no")
    if k == 2:
        return CRITERIOS[2], f"holgura {l['holgura']} día{'s' if l['holgura'] != 1 else ''}; {otra}, {vecina['holgura']}"
    if k == 3:
        return CRITERIOS[3], f"{l['sucesoras']} tarea{'s' if l['sucesoras'] != 1 else ''} detrás; {otra}, {vecina['sucesoras']}"
    if k == 4:
        return CRITERIOS[4], f"{l['hh_en_riesgo']} horas-hombre; {otra}, {vecina['hh_en_riesgo']}"
    return CRITERIOS[5], "empatan en todo lo demás: decide el código de la tarea"


def lista_corta(con):
    return lineas_de_impacto(con)


def lista_priorizada(fecha=None, con=None):
    """Mañana y resto de la semana (bloqueadas y en riesgo, en el orden de impacto), y aparte lo que está en riesgo
    por arrastre o por confirmar."""
    from .motor import revisar_recetas
    with abrir(con) as c:
        hoy = fecha or fecha_hoy(c)
        lineas = lineas_de_impacto(c)
        arrastre = []
        for t in c.execute("SELECT * FROM tareas WHERE fecha_inicio>? AND estado NOT IN ('cumplida','desviada','en_ejecucion')",
                           (hoy,)).fetchall():
            for (previa,) in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (t["id"],)).fetchall():
                p = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (previa,)).fetchone()
                if p["fecha_inicio"] > hoy and c.execute(
                        "SELECT 1 FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (previa,)).fetchone():
                    arrastre.append(dict(t))
                    break
        arrastre.sort(key=lambda t: (t["fecha_inicio"], t["id"]))
        rev = revisar_recetas(con=c)
        por_confirmar = sorted(t for t, _ in rev["por_confirmar"])
        return {"manana": [t for l in lineas if l["tramo"] == "manana" for t in l["tareas"]],
                "resto_semana": [t for l in lineas if l["tramo"] != "manana" for t in l["tareas"]],
                "en_riesgo_por_arrastre": [t["id"] for t in arrastre],
                "por_confirmar": por_confirmar,
                "reprogramables": reprogramables(c)}


def reprogramables(c):
    """ESPEC §17.5: tareas atrasadas que ya tienen su material («ya se puede reprogramar»). Reprogramar lo decide el
    jefe de terreno; salen de aquí cuando él les pone una fecha nueva (o se hacen)."""
    import json
    hoy = fecha_hoy(c)
    salida = []
    for clave, valor in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'reprogramable:%' ORDER BY clave").fetchall():
        tid = clave.split(":", 1)[1]
        t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
        if not t or t["estado"] in ("cumplida", "desviada") or t["fecha_inicio"] > hoy:
            continue
        dato = json.loads(valor)
        m = c.execute("SELECT nombre FROM materiales WHERE id=?", (dato.get("material"),)).fetchone()
        material = avisos.material_corto(m[0]) if m else "el material"
        fecha, falta = _dia_para_reprogramar(c, tid)
        if fecha:
            texto = (f"{avisos.descripcion(c, tid)} ({tid}) ya se puede reprogramar: llegó {material} "
                     f"({dato.get('origen')}). El primer día en que pasa la receta es {textos.cuando(fecha, hoy)}")
        else:
            # R7 last_planner menor 8 (STOCK): llegó un material, pero ningún día pasa la receta: se dice qué falta
            texto = (f"{avisos.descripcion(c, tid)} ({tid}): llegó {material} ({dato.get('origen')}), pero todavía no "
                     f"hay un día en que pase la receta" + (f" ({falta})" if falta else ""))
        salida.append({"tarea_id": tid, "descripcion": avisos.descripcion(c, tid), "material": material,
                       "origen": dato.get("origen"), "hora": dato.get("hora"), "fecha_sugerida": fecha, "falta": falta,
                       "texto": texto})
    return salida


def _dia_para_reprogramar(c, tarea_id):
    """(fecha, None) si `cambios.sugerir_fecha` encuentra un día que pasa la receta; si no, (None, lo que falta). Nunca
    un día que ya pasó ni hoy después de las 17:00 (el plan de hoy ya partió)."""
    from .db import ahora
    from . import cambios
    try:
        fecha, descartes = cambios.sugerir_fecha(c, tarea_id)
    except Exception:
        return None, None
    hoy = fecha_hoy(c)
    if fecha and (fecha < hoy or (fecha == hoy and ahora(c)[11:16] >= "17:00")):
        descartes = [f"{textos.nombre_dia(fecha)}: ya no se puede (es hoy y el día ya partió)"] + list(descartes or [])
        fecha = None
    if fecha:
        return fecha, None
    falta = next((d.split(": ", 1)[1] if ": " in d else d for d in (descartes or [])
                  if "ya no se puede" not in d), None)
    return None, falta


def dias_cuadrilla_protegidos(con=None):
    """Tareas cuya restricción se encontró la tarde anterior, y los días de cuadrilla que habrían perdido."""
    with abrir(con) as c:
        filas = c.execute(
            """SELECT DISTINCT t.id, t.cantidad, p.rendimiento_dia FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                 JOIN partidas p ON p.id=t.partida_id WHERE r.origen IN ('revision_plan','verificacion')""").fetchall()
        dias = sum(f["cantidad"] / f["rendimiento_dia"] for f in filas)
        return {"tareas_protegidas": len(filas), "dias_cuadrilla": round(dias, 1)}


def _motivo(c, t):
    r = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id LIMIT 1",
                  (t["id"],)).fetchone()
    if not r:
        return ""
    tipo = r["tipo"]
    base = {"material": "falta material", "subcontrato": "subcontrato sin confirmar", "mano_obra": "faltan trabajadores",
            "equipo": "sin equipo", "protocolo": "protocolo pendiente", "tarea_previa": "su tarea previa no está lista"}[tipo]
    reserva = _reserva_activa(c, t["id"])
    return base + (f"; reserva {reserva}" if reserva else "; sin reserva")


MAX_LINEAS = 8


def texto_de_lista(c, destino, lista=None):
    """El mensaje de las 18:15 al jefe de terreno: una línea por problema, en el orden de impacto."""
    lista = lista or lista_priorizada(con=c)
    lineas = lineas_de_impacto(c)
    hoy = fecha_hoy(c)
    partes = ["Esto es lo que hay que mirar, ordenado por impacto: primero lo que vence antes; a igual plazo, lo que no "
              "tiene reserva; después menor holgura, más tareas detrás y más horas-hombre. El plazo es el corte de las "
              "19:30; lo que nadie responda te lo escalo a las 19:00."]
    if not lineas:
        partes.append("Para mañana y el resto de la semana: nada bloqueado ni en riesgo por una restricción propia.")
    for l in lineas[:MAX_LINEAS]:
        cuando = textos.cuando(l["fecha"], hoy)
        reserva = (f"reserva {l['reserva']}" if l["con_reserva"] and l["reserva"] else "sin reserva")
        partes.append(f"{l['posicion']}. {cuando[0].upper() + cuando[1:]}: {l['descripcion']} ({', '.join(l['tareas'])}): "
                      f"{l['motivo']}. {_plazo_texto(l)} · {reserva}.")
    if len(lineas) > MAX_LINEAS:
        partes.append(f"Y {len(lineas) - MAX_LINEAS} más en la lista completa.")
    # una tarea va una sola vez en el mensaje, y con su nombre de obra, no solo con el código (hallazgos R2)
    en_lineas = {t for l in lineas for t in l["tareas"]}          # también las del «Y N más en la lista completa»
    arrastre = [t for t in lista["en_riesgo_por_arrastre"] if t not in en_lineas]
    confirmar = [t for t in lista["por_confirmar"] if t not in en_lineas and t not in arrastre]
    if arrastre:
        partes.append("En riesgo por arrastre (su tarea previa tiene una restricción): "
                      + textos.unir([f"{avisos.descripcion(c, t)} ({t})" for t in arrastre]) + ".")
    if confirmar:
        partes.append("Por confirmar con el capataz (falta el cierre de su tarea previa): "
                      + textos.unir([f"{avisos.descripcion(c, t)} ({t})" for t in confirmar]) + ".")
    for r in lista.get("reprogramables") or []:
        if r.get("fecha_sugerida") or "fecha_sugerida" not in r:
            partes.append(f"Ya se puede reprogramar {r['descripcion']} ({r['tarea_id']}): llegó {r['material']} "
                          f"({r['origen']})" + (f"; el primer día en que pasa la receta es "
                                                f"{textos.cuando(r['fecha_sugerida'], hoy)}" if r.get("fecha_sugerida")
                                                else "") + ". La nueva fecha la decides tú.")
        else:
            # R7 last_planner menor 8 (STOCK): sin un día que pase la receta no se dice «ya se puede reprogramar»
            partes.append(f"Todavía no se puede reprogramar {r['descripcion']} ({r['tarea_id']}): llegó {r['material']} "
                          f"({r['origen']}), pero ningún día pasa la receta"
                          + (f" ({r['falta']})" if r.get("falta") else "") + ".")
    return "\n".join(partes)


def _plazo_texto(l):
    if l["vence"] == "venció":
        return "Plazo vencido"
    escala = l.get("escala_texto")
    if escala == "ya escalada":
        return f"Vence {l['vence']} (ya escalada)"
    if escala and escala != "venció":
        return f"Vence {l['vence']} (escala {escala})"
    return f"Vence {l['vence']}"


def enviar_lista(persona_id, con=None):
    from .herramientas import notificar
    from . import bitacora
    with abrir(con) as c:
        texto = texto_de_lista(c, persona_id)
        mid = notificar(persona_id, texto, clave=f"lista:{ahora(c)}", con=c)
        lineas = lineas_de_impacto(c)
        bitacora.anotar(c, "lista", f"Lista corta al {avisos.etiqueta(c, persona_id).lower()}: {len(lineas)} "
                                    f"problema{'s' if len(lineas) != 1 else ''} en orden de impacto",
                        ("Primero: " + lineas[0]["titulo"] + ". " + _plazo_texto(lineas[0]) + ".") if lineas else None,
                        personas=[persona_id])
    if con is None:
        from canal import despachar
        despachar()
    return mid


# ================================================================ estado para la vista (CONTRATO_VISTA v2)
CHEQUEOS = [("tarea_previa", "Tarea previa"), ("material", "Material"), ("cuadrilla", "Cuadrilla"), ("equipo", "Equipo"),
            ("subcontrato", "Subcontrato"), ("protocolo", "Protocolo")]
TIPO_DE_CHEQUEO = {"cuadrilla": "mano_obra"}
FICHA = {"ok": "✓", "pendiente": "⏳", "falla": "✗", "no_aplica": "—", "sin_dato": "⏳"}
ESTADO_VISTA = {"liberada": "liberada", "en_riesgo": "en_riesgo", "bloqueada": "bloqueada", "verificando": "por_confirmar",
                "pendiente": "por_confirmar"}


def _chequeos(c, t, ahora_dt, hoy, por_confirmar, arrastre, desglose=None):
    from .motor import es_definitiva
    from . import stock
    abiertas = _abiertas(c, t["id"])
    hora_planillas = f"{hoy} 17:30"
    salida = []
    for variable, nombre in CHEQUEOS:
        tipo = TIPO_DE_CHEQUEO.get(variable, variable)
        rs = [r for r in abiertas if r["tipo"] == tipo]
        ch = {"variable": variable, "nombre": nombre, "estado": "ok", "valor": "", "fuente": "", "hora": None,
              "responsable": None}
        if variable == "tarea_previa":
            previas = [r[0] for r in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (t["id"],))]
            ch.update(fuente="Programa y cierre de jornada", hora=ahora(c))
            if not previas:
                ch["estado"], ch["valor"] = "no_aplica", "Sin tarea previa en el plan"
            elif t["id"] in por_confirmar:
                ch["estado"], ch["valor"] = "sin_dato", "Falta que el capataz confirme la tarea previa"
            elif t["id"] in arrastre and not rs:
                ch["estado"], ch["valor"] = "pendiente", "Su tarea previa tiene un problema (arrastre)"
            else:
                ch["valor"] = "Tarea previa lista: " + textos.unir([avisos.descripcion(c, p) for p in previas])
        elif variable == "material":
            mats = c.execute("""SELECT m.* FROM receta_material rm JOIN materiales m ON m.id=rm.material_id
                                 WHERE rm.partida_id=?""", (t["partida_id"],)).fetchall()
            if not mats:          # falta el dato: nunca «no consume material» (eso liberaría sin saber)
                ch["estado"], ch["valor"] = "sin_dato", "Sin receta de materiales: por confirmar con oficina técnica"
                ch["responsable"] = "Oficina técnica"
            else:
                partes, fuentes = [], []
                for m in mats:
                    cant, fuente, hora = stock.disponible(c, m["id"])
                    partes.append(stock.cuantos(m, float(cant)))          # R8c: nunca «planchas de plancha»
                    fuentes.append((fuente, hora))
                ch["valor"] = "En bodega: " + textos.unir(partes)
                # ESPEC §17.1: lo que queda libre para esta tarea después de lo comprometido antes en el plan
                from .motor import desglose_texto
                for m in mats:
                    d = (desglose or {}).get(t["id"], {}).get(m["id"])
                    if d:
                        ch.setdefault("desglose", []).append({
                            "material_id": m["id"], "requiere": d["necesita"], "en_bodega": d["stock"],
                            "llegan": d["llegan"], "libres": d["libres"],
                            "comprometido": [{"tarea_id": x["tarea_id"], "fecha": x["fecha"], "cantidad": x["cantidad"],
                                              "bloqueada": x["bloqueada"]} for x in d["antes"] if x["cantidad"] > 0],
                            "texto": desglose_texto(d)})
                if ch.get("desglose"):
                    ch["valor"] = "Libres para esta tarea: " + "; ".join(x["texto"] for x in ch["desglose"])
                ch["stock_fuente"], ch["stock_hora"] = fuentes[0]
                ch["fuente"] = {"conteo": "Conteo físico de bodega",
                                "por_regularizar": "Kárdex semanal + llegadas por regularizar (WhatsApp)",
                                "erp": f"Kárdex del ERP ({stock.etiqueta_carga(fuentes[0][1])})"}.get(fuentes[0][0], "ERP")
                ch["hora"] = fuentes[0][1]
        elif variable == "cuadrilla":
            a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                          (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
            ch.update(fuente="Asistencia confirmada por el capataz", hora=hora_planillas)
            if a:
                ch["valor"] = f"{a['confirmados']} de {a['requeridos']} confirmados"
            else:
                ch["estado"], ch["valor"] = "sin_dato", "Sin dato de asistencia para ese día"
        elif variable == "equipo":
            eqs = c.execute("""SELECT e.* FROM receta_requisito rr JOIN equipos e ON e.id=rr.referencia
                                WHERE rr.partida_id=? AND rr.tipo='equipo'""", (t["partida_id"],)).fetchall()
            ch.update(fuente="Planilla de equipos", hora=hora_planillas)
            if not eqs:
                ch["estado"], ch["valor"] = "no_aplica", "La partida no usa equipo"
            else:
                partes = []
                for e in eqs:
                    d = c.execute("SELECT disponibles FROM disponibilidad_equipo WHERE equipo_id=? AND fecha=?",
                                  (e["id"], t["fecha_inicio"])).fetchone()
                    partes.append(f"{e['nombre'].lower()}: {d[0] if d else e['cantidad']} disponible"
                                  f"{'s' if (d[0] if d else e['cantidad']) != 1 else ''}")
                ch["valor"] = textos.unir(partes)
        elif variable == "subcontrato":
            emp = c.execute("""SELECT e.* FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id WHERE cu.id=?""",
                            (t["cuadrilla_id"],)).fetchone()
            ch.update(fuente="Confirmación del subcontrato", hora=hora_planillas)
            if emp["tipo"] != "subcontrato":
                ch["estado"], ch["valor"] = "no_aplica", "Cuadrilla propia"
            else:
                conf = c.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                                 (emp["id"], t["fecha_inicio"])).fetchone()
                ch["valor"] = {"confirmado": "Confirmó", "rechazado": "Avisó que no viene",
                               "sin_respuesta": "Sin confirmación"}.get(conf[0] if conf else "", "Sin confirmación")
                # R9 (INTERFAZ por CONVERSACION): la confirmación por tarea manda sobre la de empresa y día
                por_tarea = ajuste(c, f"subcontrato_tarea:{t['id']}:{t['fecha_inicio']}")
                if por_tarea in ("confirmado", "no"):
                    ch["valor"] = "Confirmó esta tarea" if por_tarea == "confirmado" else "Avisó que esta tarea no viene"
        elif variable == "protocolo":
            refs = [r[0] for r in c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='protocolo'",
                                            (t["partida_id"],))]
            carga = stock.ultima_carga(c, "protocolos")          # ESPEC §19: planilla semanal + WhatsApp de la OT
            ch.update(fuente=f"Planilla de protocolos ({stock.etiqueta_carga(carga)}) + lo que confirma la oficina técnica "
                             "por WhatsApp", hora=carga or hora_planillas)
            if not refs:
                ch["estado"], ch["valor"] = "no_aplica", "La partida no pide protocolo"
            else:
                p = c.execute("SELECT * FROM protocolos WHERE recinto_id=? AND tipo=?", (t["recinto_id"], refs[0])).fetchone()
                ch["valor"] = f"Protocolo {p['id']}: {p['estado']}" if p else "Sin registro del protocolo"
        if rs:
            r = rs[0]
            ch["estado"] = "falla" if (t["estado"] == "bloqueada" and es_definitiva(c, r, ahora_dt)) else "pendiente"
            ch["valor"] = (r["detalle"] or ch["valor"]).strip()
            ch["responsable"] = avisos.etiqueta(c, r["responsable_id"]) if r["responsable_id"] else None
            ch["restriccion_id"] = r["id"]
        ch["ficha"] = FICHA[ch["estado"]]
        salida.append(ch)
    return salida


def tablero(c, lista=None):
    hoy = fecha_hoy(c)
    ahora_dt = _dt(ahora(c))
    manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
    lista = lista or lista_priorizada(con=c)
    por_confirmar, arrastre = set(lista["por_confirmar"]), set(lista["en_riesgo_por_arrastre"])
    from .motor import revisar_recetas
    desglose = revisar_recetas(con=c).get("desglose") or {}
    columnas = {"liberada": [], "en_riesgo": [], "bloqueada": [], "por_confirmar": []}
    tareas = []
    for t in c.execute("""SELECT t.*, cu.nombre AS cuadrilla, cu.capataz_id, cu.trabajadores, p.nombre AS partida_nombre
                           FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id JOIN partidas p ON p.id=t.partida_id
                           WHERE t.fecha_inicio=? ORDER BY t.id""", (manana,)).fetchall():
        t = dict(t)
        vista = ESTADO_VISTA.get(t["estado"], "por_confirmar")
        if t["id"] in por_confirmar and vista == "liberada":
            vista = "por_confirmar"
        columnas[vista].append(t["id"])
        tareas.append({"id": t["id"], "descripcion": avisos.descripcion(c, t["id"]), "recinto": t["recinto_id"],
                       "partida": t["partida_id"], "partida_nombre": t["partida_nombre"], "cuadrilla": t["cuadrilla"],
                       "capataz": avisos.etiqueta(c, t["capataz_id"]), "fecha": t["fecha_inicio"],
                       "fecha_fin": t["fecha_fin"], "estado": t["estado"], "estado_vista": vista,
                       "holgura": t["holgura_dias"], "sucesoras": t["sucesoras"], "trabajadores": t["trabajadores"],
                       "hh": horas_hombre(c, t),
                       "chequeos": _chequeos(c, t, ahora_dt, hoy, por_confirmar, arrastre, desglose),
                       "restricciones": [r["id"] for r in _abiertas(c, t["id"])],
                       "reserva": _reserva_activa(c, t["id"]),
                       "arrastre": t["id"] in arrastre})
    return {"fecha": manana, "dia": textos.nombre_dia(manana), "columnas": columnas, "tareas": tareas}


def persecucion(c):
    """Cada restricción abierta, agrupada como se le preguntó a su responsable: qué se preguntó, qué respondió,
    hasta cuándo hay plazo y cuál es el próximo toque."""
    ahora_dt = _dt(ahora(c))
    grupos = {}
    for r in c.execute("""SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                           ORDER BY r.id""").fetchall():
        r = dict(r)
        clave = (r["tipo"], r["responsable_id"], "semana" if r["tipo"] == "material" else r["fecha_inicio"], r["estado"] in ("liberada", "vencida"))
        grupos.setdefault(clave, []).append(r)
    salida = []
    for (tipo, resp, _, _), rs in grupos.items():
        r = rs[0]
        ids = [x["id"] for x in rs]
        m = c.execute(f"""SELECT * FROM mensajes WHERE direccion='saliente' AND persona_id=? AND canal!='cola' AND
                           (restriccion_id IN ({','.join('?' * len(ids))}) OR tarea_id IN ({','.join('?' * len(ids))}))
                           ORDER BY fecha_hora DESC, id DESC LIMIT 1""",
                      (resp, *ids, *[x["tarea_id"] for x in rs])).fetchone() if resp else None
        resp_m = c.execute("""SELECT * FROM mensajes WHERE direccion='entrante' AND persona_id=? AND fecha_hora>=?
                               ORDER BY fecha_hora DESC, id DESC LIMIT 1""", (resp, m["fecha_hora"])).fetchone() if m else None
        recordatorios = c.execute(f"""SELECT count(DISTINCT clave) FROM mensajes WHERE persona_id=? AND clave LIKE 'reintento:%'
                                       AND (restriccion_id IN ({','.join('?' * len(ids))}))""", (resp, *ids)).fetchone()[0] if resp else 0
        plazo = min((agenda.plazo(c, x, x["fecha_inicio"]) for x in rs), default=None)
        toque = agenda.proximo_toque(c, r, ahora_dt) if r["estado"] not in ("liberada", "vencida") else None
        estado = r["estado"]
        salida.append({
            "restriccion_id": r["id"], "restricciones": ids, "tarea_id": r["tarea_id"],
            "tareas": sorted({x["tarea_id"] for x in rs}), "tipo": tipo, "variable": VARIABLE.get(tipo, tipo),
            "responsable_id": resp, "responsable": avisos.etiqueta(c, resp) if resp else None,
            "detalle": r["detalle"], "origen": r["origen"],
            "pregunta": m["texto"] if m else None, "preguntado": m["fecha_hora"] if m else None,
            "respuesta": (resp_m["boton"] or resp_m["texto"]) if resp_m else None,
            "respondido": resp_m["fecha_hora"] if resp_m else None,
            "plazo": plazo.strftime(FORMATO) if plazo else None, "vence": agenda.vence_texto(plazo, ahora_dt),
            "reaccion": agenda.texto_reaccion(c, r), "creada": r["creada"],
            "estado": estado, "estado_vista": {"en_seguimiento": "en seguimiento"}.get(estado, estado),
            "recordatorios": recordatorios,
            "proximo_toque": ({"fecha_hora": toque[0].strftime(FORMATO), "hora": toque[0].strftime("%H:%M"),
                               "accion": toque[1]} if toque else None),
        })
    orden = {"escalada": 0, "abierta": 1, "en_seguimiento": 2, "liberada": 3, "vencida": 4}
    salida.sort(key=lambda x: (orden.get(x["estado"], 9), x["plazo"] or "", x["restriccion_id"]))
    return salida


def proximo_toque(c, perse=None, agenda_hoy=None):
    """El próximo mensaje programado del agente: el próximo hito de la agenda o el próximo toque de una restricción."""
    ahora_dt = _dt(ahora(c))
    candidatos = []
    for h in agenda_hoy or agenda.agenda_del_dia(c, ahora_dt):
        if h["estado"] in ("proximo", "pendiente") and h["clave"] != "silencio":
            candidatos.append({"fecha_hora": h["fecha_hora"], "hora": h["hora"], "que": h["que"], "a_quien": h["a_quien"],
                               "restriccion_id": None, "regla": h["regla"]})
            break
    for p in perse if perse is not None else persecucion(c):
        if p["proximo_toque"]:
            candidatos.append({"fecha_hora": p["proximo_toque"]["fecha_hora"], "hora": p["proximo_toque"]["hora"],
                               "que": p["proximo_toque"]["accion"].replace("_", " ").capitalize(),
                               "a_quien": p["responsable"], "restriccion_id": p["restriccion_id"], "regla": "plazo"})
    if not candidatos:
        d = agenda.dia_habil(ahora_dt.date(), 1)
        momento = agenda.hito(d, "plan_dia")
        return {"fecha_hora": momento.strftime(FORMATO), "hora": momento.strftime("%H:%M"), "que": "Plan del día",
                "a_quien": "Cada capataz", "restriccion_id": None, "regla": "reloj"}
    return min(candidatos, key=lambda x: x["fecha_hora"])


def receta(c):
    salida = []
    for p in c.execute("SELECT * FROM partidas ORDER BY id").fetchall():
        p = dict(p)
        salida.append({
            "partida_id": p["id"], "nombre": p["nombre"], "unidad": p.get("unidad"), "rendimiento_dia": p.get("rendimiento_dia"),
            "materiales": [{"material_id": m["id"], "nombre": m["nombre"], "por_unidad": m["cantidad_por_unidad"],
                            "unidad": m["unidad"], "plazo_entrega_dias": m["plazo_entrega_dias"], "critico": bool(m["critico"])}
                           for m in c.execute("""SELECT m.*, rm.cantidad_por_unidad FROM receta_material rm
                                                  JOIN materiales m ON m.id=rm.material_id WHERE rm.partida_id=?""", (p["id"],))],
            "equipos": [e[0] for e in c.execute("""SELECT e.nombre FROM receta_requisito rr JOIN equipos e ON e.id=rr.referencia
                                                    WHERE rr.partida_id=? AND rr.tipo='equipo'""", (p["id"],))],
            "protocolos": [r[0] for r in c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='protocolo'",
                                                   (p["id"],))],
        })
    return salida


ESCENARIOS_RAPIDOS = [
    {"id": "bodega_no", "titulo": "Bodega responde «No hay nada pedido»", "persona": "PER-BOD"},
    {"id": "bodega_no_sabe", "titulo": "Bodega responde «No sé» (escala al tiro, sin decir que no hay)", "persona": "PER-BOD"},
    {"id": "llega_a_las_10", "titulo": "Bodega responde «Llega mañana a las 10» (pregunta solo cuántos)", "persona": "PER-BOD"},
    {"id": "salida_sin_registrar", "titulo": "A bodega le falta un vale de salida (después de las 17:00)", "persona": "PER-BOD"},
    {"id": "conteo_no", "titulo": "Bodega cuenta menos de lo que dice el ERP («No, hay 20»)", "persona": "PER-BOD"},
    {"id": "llegada", "titulo": "Bodega avisa «Llegaron 40 sacos de pasta muro» (ERP sin regularizar)", "persona": "PER-BOD"},
    {"id": "stock_repone", "titulo": "Bodega repone pasta muro en el ERP (60 sacos)", "persona": "PER-BOD"},
    {"id": "oc_atrasada", "titulo": "El proveedor atrasa la orden de yeso cartón dos días", "persona": "PER-BOD"},
    {"id": "falta_cuadrilla", "titulo": "La cuadrilla de cielos de mañana llega con 1 persona menos", "persona": "PER-CAP-CIE"},
    {"id": "subcontrato_si", "titulo": "El subcontrato de carpintería confirma «Sí, vamos»", "persona": "PER-SUB-CAR"},
    {"id": "subcontrato_no", "titulo": "El subcontrato de carpintería dice «No vamos»", "persona": "PER-SUB-CAR"},
    {"id": "protocolo_ok", "titulo": "Oficina técnica aprueba el protocolo del dormitorio 401", "persona": "PER-OT"},
    {"id": "cierre_todo", "titulo": "Un capataz cierra la jornada: «todo listo»", "persona": "PER-CAP-ELE"},
]


def _hook(modulo, con):
    try:
        import importlib
        m = importlib.import_module(f"agente.{modulo}")
        return m.para_la_vista(con) if hasattr(m, "para_la_vista") else None
    except Exception as exc:          # un módulo que falla no tumba la vista
        return {"error": str(exc)[:200]}


def _regla_de(tipo):
    from .agenda import NOMBRES
    if tipo in NOMBRES:
        return NOMBRES[tipo][3]
    return {"semana": "reloj", "ppc": "reloj"}.get(tipo, "evento")


def linea_de_tiempo(c):
    from . import bitacora
    salida = []
    for a in bitacora.linea_de_tiempo(c):
        personas = a.get("personas") or []
        mids = [m[0] for m in c.execute(
            f"SELECT id FROM mensajes WHERE direccion='saliente' AND fecha_hora=? AND persona_id IN ({','.join('?' * len(personas))}) "
            "ORDER BY id", (a["fecha_hora"], *personas))] if personas else []
        salida.append({**a, "regla": _regla_de(a["tipo"]), "mensajes": mids,
                       "personas_id": personas, "personas": [avisos.etiqueta(c, p) for p in personas]})
    return salida


def _estado_modelo():
    """«Modelo: encendido» o «Modelo: apagado (reglas)», para la vista. Nunca la clave."""
    try:
        from ia import estado
        return estado()
    except Exception:
        return {"encendido": False, "texto": "Modelo: apagado (reglas)", "modo": "Reglas."}


def estado_para_la_vista(con):
    """Lo que lee la vista (CONTRATO_VISTA v2). Cada mensaje dice por qué canal salió: bandeja o teléfono real."""
    nombre = {r["id"]: r["nombre"] for r in con.execute("SELECT id, nombre FROM personas")}
    lista = lista_priorizada(con=con)
    cifras = dias_cuadrilla_protegidos(con)
    ahora_dt = _dt(ahora(con))
    from . import cierre, stock
    agenda_hoy = agenda.agenda_del_dia(con, ahora_dt)
    perse = persecucion(con)
    estado = {
        "contrato": 2,
        "ahora": ahora(con),
        "paso": (con.execute("SELECT valor FROM ajustes WHERE clave='paso'").fetchone() or [""])[0],
        "contadores": {"tareas_revisadas": con.execute("SELECT count(*) FROM tareas WHERE fecha_inicio>?", (fecha_hoy(con),)).fetchone()[0],
                       "restricciones": con.execute("SELECT count(*) FROM restricciones WHERE estado NOT IN ('liberada','vencida')").fetchone()[0]},
        "tareas": [{"id": t["id"], "recinto": t["recinto_id"], "partida": t["partida_id"], "estado": t["estado"],
                    "estado_vista": ESTADO_VISTA.get(t["estado"], t["estado"]),
                    "descripcion": avisos.descripcion(con, t["id"]), "fecha": t["fecha_inicio"],
                    "etiqueta": ("arrastre" if t["id"] in lista["en_riesgo_por_arrastre"] else "")}
                   for t in con.execute("SELECT * FROM tareas WHERE estado IN ('bloqueada','verificando','en_riesgo') "
                                        "OR id IN (%s) ORDER BY fecha_inicio, id" % ",".join(
                                            "'%s'" % i for i in lista["en_riesgo_por_arrastre"] + lista["por_confirmar"] or ["-"]))],
        "restricciones": [{"id": r["id"], "tarea_id": r["tarea_id"], "tipo": r["tipo"], "origen": r["origen"],
                           "estado": r["estado"], "responsable": r["responsable_id"], "detalle": r["detalle"],
                           "creada": r["creada"]}
                          for r in con.execute("SELECT * FROM restricciones ORDER BY id")],
        "personas": [{"id": r["id"], "nombre": r["nombre"], "etiqueta": r["nombre"], "rol": r["rol"]}
                     for r in con.execute("SELECT id, nombre, rol FROM personas ORDER BY nombre")],
        "mensajes": [{"id": m["id"], "persona_id": m["persona_id"], "hora": m["fecha_hora"][11:16],
                      "fecha_hora": m["fecha_hora"], "direccion": m["direccion"],
                      "persona": nombre[m["persona_id"]], "canal": m["canal"], "texto": m["texto"],
                      "botones": json.loads(m["botones"] or "[]"), "boton": m["boton"], "clave": m["clave"],
                      "tarea_id": m["tarea_id"], "restriccion_id": m["restriccion_id"],
                      "respondida": bool(con.execute("SELECT 1 FROM mensajes r WHERE r.clave=?", ("resp:" + m["id"],)).fetchone())}
                     for m in con.execute("SELECT * FROM mensajes WHERE canal!='cola' ORDER BY id")],
        "verificaciones": [{"tarea_id": v["tarea_id"], "estado": v["estado"], "fuente": v["fuente"],
                            "imagen": (con.execute("SELECT archivo FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone() or [None])[0],
                            "recorte": v["recorte_archivo"], "replica": v["replica"]}
                           for v in con.execute("SELECT * FROM verificaciones ORDER BY id")],
        "lista": lista, "cifras": cifras,
        "jornada": agenda.jornada(ahora_dt),
        "agenda": agenda_hoy,
        "proximo_toque": proximo_toque(con, perse, agenda_hoy),
        "tablero": tablero(con, lista),
        "lista_corta": lineas_de_impacto(con, ahora_dt),
        "criterios_impacto": CRITERIOS,
        "modelo": _estado_modelo(),
        "persecucion": perse,
        "cierre": cierre.para_la_vista(con),
        "causas": cierre.causas(),
        "linea_de_tiempo": linea_de_tiempo(con),
        "receta": receta(con),
        "reglas_tiempo": agenda.reglas_tiempo(),
        "stock": stock.para_la_vista(con),
        "reservas": _hook("reserva", con),
        "cambios_programa": _hook("cambios", con),
        "semana": _hook("semana", con),
        "fuentes": _hook("fuentes", con),
        "escenarios_rapidos": ESCENARIOS_RAPIDOS,
    }
    return estado
