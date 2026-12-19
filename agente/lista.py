"""Lista priorizada para la jefa de terreno y la jefa de obra. La ordena el código, nunca el modelo.

Orden: holgura_dias ascendente, sucesoras descendente, fecha_inicio y, si siguen empatadas, id.
"""
import json
from collections import defaultdict

from . import avisos, textos
from .db import abrir, ahora, fecha_hoy, sumar_dias


def _orden(t):
    return (t["holgura_dias"], -t["sucesoras"], t["fecha_inicio"], t["id"])


def lista_priorizada(fecha=None, con=None):
    """Dos tramos (mañana y resto de la semana) y, aparte, lo que está en riesgo por arrastre o por confirmar."""
    from .motor import revisar_recetas
    with abrir(con) as c:
        hoy = fecha or fecha_hoy(c)
        manana = sumar_dias(hoy, 1)
        bloqueadas = [dict(t) for t in c.execute(
            "SELECT * FROM tareas WHERE estado='bloqueada' AND fecha_inicio>? ", (hoy,))]
        bloqueadas.sort(key=_orden)
        arrastre = []
        for t in c.execute("SELECT * FROM tareas WHERE fecha_inicio>? AND estado NOT IN ('cumplida','desviada','en_ejecucion')",
                           (hoy,)).fetchall():
            for (previa,) in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (t["id"],)).fetchall():
                p = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (previa,)).fetchone()
                if p["fecha_inicio"] > hoy and c.execute(
                        "SELECT 1 FROM restricciones WHERE tarea_id=? AND estado!='liberada'", (previa,)).fetchone():
                    arrastre.append(dict(t))
                    break
        arrastre.sort(key=lambda t: (t["fecha_inicio"], t["id"]))
        rev = revisar_recetas(con=c)
        por_confirmar = sorted(t for t, _ in rev["por_confirmar"])
        return {"manana": [t["id"] for t in bloqueadas if t["fecha_inicio"] == manana],
                "resto_semana": [t["id"] for t in bloqueadas if t["fecha_inicio"] != manana],
                "en_riesgo_por_arrastre": [t["id"] for t in arrastre],
                "por_confirmar": por_confirmar}


def dias_cuadrilla_protegidos(con=None):
    """Tareas cuya restricción se encontró la tarde anterior, y los días de cuadrilla que habrían perdido."""
    with abrir(con) as c:
        filas = c.execute(
            """SELECT DISTINCT t.id, t.cantidad, p.rendimiento_dia FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                 JOIN partidas p ON p.id=t.partida_id WHERE r.origen IN ('revision_plan','verificacion')""").fetchall()
        dias = sum(f["cantidad"] / f["rendimiento_dia"] for f in filas)
        return {"tareas_protegidas": len(filas), "dias_cuadrilla": round(dias, 1)}


def _motivo(c, t):
    r = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado!='liberada' ORDER BY id LIMIT 1",
                  (t["id"],)).fetchone()
    if not r:
        return ""
    tipo = r["tipo"]
    base = {"material": "falta material", "subcontrato": "subcontrato sin confirmar", "mano_obra": "faltan trabajadores",
            "equipo": "sin equipo", "protocolo": "protocolo pendiente", "tarea_previa": "su tarea previa no está lista"}[tipo]
    reserva = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (t["id"],)).fetchone()
    return base + (f"; reserva {reserva[0]}" if reserva else "; sin reserva")


def texto_de_lista(c, destino, lista=None):
    """El mensaje de la tarde para la jefa: lo de mañana primero, luego el resto de la semana."""
    lista = lista or lista_priorizada(con=c)
    hoy = fecha_hoy(c)

    def linea(tid):
        t = dict(c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone())
        return f"• {tid} {avisos.descripcion(c, tid)} ({textos.nombre_dia(t['fecha_inicio'])}): {_motivo(c, t)}"

    partes = [f"{avisos._nombre(c, destino)}: esto es lo que hay que mirar, ordenado por impacto en el plan."]
    partes.append("Para mañana:" if lista["manana"] else "Para mañana: nada bloqueado.")
    partes += [linea(t) for t in lista["manana"]]
    if lista["resto_semana"]:
        partes.append("Resto de la semana:")
        partes += [linea(t) for t in lista["resto_semana"]]
    if lista["en_riesgo_por_arrastre"]:
        partes.append("En riesgo por arrastre (su tarea previa tiene una restricción): "
                      + ", ".join(lista["en_riesgo_por_arrastre"]) + ".")
    if lista["por_confirmar"]:
        partes.append("Por confirmar con el capataz: " + ", ".join(lista["por_confirmar"]) + ".")
    return "\n".join(partes)


def enviar_lista(persona_id, con=None):
    from .herramientas import notificar
    with abrir(con) as c:
        texto = texto_de_lista(c, persona_id)
        mid = notificar(persona_id, texto, clave=f"lista:{ahora(c)}", con=c)
    if con is None:
        from canal import despachar
        despachar()
    return mid


def estado_para_la_vista(con):
    """Lo que lee la vista (demo/estado.json). Cada mensaje dice por qué canal salió: bandeja o teléfono real."""
    nombre = {r["id"]: r["nombre"] for r in con.execute("SELECT id, nombre FROM personas")}
    rev = None
    lista = lista_priorizada(con=con)
    cifras = dias_cuadrilla_protegidos(con)
    return {
        "ahora": ahora(con),
        "paso": (con.execute("SELECT valor FROM ajustes WHERE clave='paso'").fetchone() or [""])[0],
        "contadores": {"tareas_revisadas": con.execute("SELECT count(*) FROM tareas WHERE fecha_inicio>?", (fecha_hoy(con),)).fetchone()[0],
                       "restricciones": con.execute("SELECT count(*) FROM restricciones WHERE estado!='liberada'").fetchone()[0]},
        "tareas": [{"id": t["id"], "recinto": t["recinto_id"], "partida": t["partida_id"], "estado": t["estado"],
                    "descripcion": avisos.descripcion(con, t["id"]), "fecha": t["fecha_inicio"],
                    "etiqueta": ("arrastre" if t["id"] in lista["en_riesgo_por_arrastre"] else "")}
                   for t in con.execute("SELECT * FROM tareas WHERE estado IN ('bloqueada','verificando') "
                                        "OR id IN (%s) ORDER BY fecha_inicio, id" % ",".join(
                                            "'%s'" % i for i in lista["en_riesgo_por_arrastre"] + lista["por_confirmar"] or ["-"]))],
        "restricciones": [{"id": r["id"], "tarea_id": r["tarea_id"], "tipo": r["tipo"], "origen": r["origen"],
                           "estado": r["estado"], "responsable": r["responsable_id"]}
                          for r in con.execute("SELECT * FROM restricciones ORDER BY id")],
        "personas": [{"id": r["id"], "nombre": r["nombre"], "rol": r["rol"]} for r in con.execute("SELECT id, nombre, rol FROM personas ORDER BY nombre")],
        "mensajes": [{"id": m["id"], "persona_id": m["persona_id"], "hora": m["fecha_hora"][11:16], "direccion": m["direccion"],
                      "persona": nombre[m["persona_id"]], "canal": m["canal"], "texto": m["texto"],
                      "botones": json.loads(m["botones"] or "[]"), "boton": m["boton"],
                      "respondida": bool(con.execute("SELECT 1 FROM mensajes r WHERE r.clave=?", ("resp:" + m["id"],)).fetchone())}
                     for m in con.execute("SELECT * FROM mensajes ORDER BY id")],
        "verificaciones": [{"tarea_id": v["tarea_id"], "estado": v["estado"], "fuente": v["fuente"],
                            "imagen": (con.execute("SELECT archivo FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone() or [None])[0],
                            "recorte": v["recorte_archivo"], "replica": v["replica"]}
                           for v in con.execute("SELECT * FROM verificaciones ORDER BY id")],
        "lista": lista, "cifras": cifras,
    }
