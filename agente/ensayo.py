"""Ensayo final por texto: un recorrido completo de la demo sobre una base propia, sin voz y sin WhatsApp real.

    python -m agente.ensayo                       # base .local/ensayo.db, escribe demo/ensayo_final.md y demo/cifras.json
    python -m agente.ensayo --db otra.db --carpeta salida/

Recorrido (todo por el mando de la demo, `agente.demo`):
    martes 15   12:35 inicio → 12:40 tabiquería declara → 17:00 cierre → 17:30 foto del día → 18:00 revisión →
                respuestas (simuladas) → 18:15 lista corta → 18:30 recordatorio → 19:00 escalamiento → 19:30 corte →
                los capataces aceptan su reserva
    miércoles 16 07:00 plan del día → 17:00 cierre (un capataz lo contesta con botones; el resto, simulado) →
                18:00 revisión → 19:30 corte y reservas del jueves
    jueves 17   (salto) plan del día, cierre simulado, revisión y corte
    viernes 18  07:00 plan → cierre simulado → 17:00 PPC de la semana al jefe de obra y al jefe de terreno

Es robusto a lo que esté integrado: si una acción no existe todavía, la salta y la anota en «omitidos».
No usa la clave del modelo de lenguaje (IA_APAGADA=1) y nunca toca la base de la demo en vivo.
"""
import argparse
import json
import os
import re
import traceback
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

DIAS = {"2026-12-15": "Martes 15 de diciembre", "2026-12-16": "Miércoles 16 de diciembre",
        "2026-12-17": "Jueves 17 de diciembre", "2026-12-18": "Viernes 18 de diciembre",
        "2026-12-19": "Sábado 19 de diciembre"}

# Por qué el agente habla a esa hora (resumen de la agenda; el detalle está en agente/agenda.py y bitacora.POR_QUE).
POR_QUE = {
    "inicio": "La demo parte el martes a mediodía: el agente ya revisó la mañana y espera reportes.",
    "declara": "El pilar 1: el capataz cuenta lo que hizo, por texto y sin formulario. El agente entiende, repregunta "
               "solo lo que falta y lo deja como «declarado».",
    "declara_guion": "Otro capataz cuenta lo suyo por WhatsApp (el reloj de la demo trae su mensaje). Pasa por el mismo "
                     "camino que cualquier texto: el agente lee y devuelve «Entendí: … ¿Correcto?»; la persona "
                     "simulada contesta «Sí, correcto» y recién ahí queda registrado, entra al PPC y se avisa a quien "
                     "corresponde (ESPEC §23.7).",
    "cierre": "Cierre de jornada (Tfin − 60): una hora antes del término, el capataz todavía está en la obra y recuerda "
              "lo que se hizo. Sin este dato no se sabe si mañana puede partir lo que depende de hoy.",
    "frescura": "17:30 (Tfin − 30): foto del día: base semanal + lo que llegó hoy por WhatsApp. Programa, stock, "
                "órdenes de compra y protocolos se cargan una vez por semana (ESPEC §19); solo si una base tiene más "
                "de 8 días se pide a su responsable, dentro de su mensaje de las 18:00.",
    "recordatorio_cierre": "17:45: un solo recordatorio del cierre a quien no contestó.",
    "revision": "18:00 (Tfin): revisión de la receta de las tareas de mañana a cinco días hábiles; un mensaje por "
                "persona, con todo lo suyo junto.",
    "respuestas": "Llegan las respuestas: el agente recalcula solo lo afectado.",
    "lista": "18:15: el jefe de terreno recibe la lista corta en orden de impacto (lo que se pierde primero).",
    "recordatorio": "18:30: un recordatorio, como máximo, a quien no respondió.",
    "escalamiento": "19:00: se acabó el plazo; lo no respondido va al jefe de terreno en un solo mensaje.",
    "corte": "19:30: corte. Cada capataz sabe si mañana parte y cuál es su reserva. Después, silencio hasta las 07:00.",
    "reserva": "El capataz decide la reserva con un botón. Lo aceptado se refleja en el plan, en el registro del Last "
               "Planner y en el paquete de cambios para el programa (CSV y XML de MS Project).",
    "plan_dia": "07:00 (Tini − 60): cada capataz recibe su plan del día, con la reserva si hace falta.",
    "partio": "08:30 (Tini + 30): solo a quien no contestó el plan del día.",
    "cierre_simulado": "Día saltado: el cierre de cada capataz se simula con una regla fija (sin azar): restricción "
                       "abierta o tarea previa sin terminar → no se hizo, con su causa; si no, terminada.",
    "viernes": "Viernes 17:00: PPC de la semana (Last Planner) al jefe de obra y al jefe de terreno, con las causas.",
    "homologacion": "El código nuevo del ERP (40-118) se le pregunta una sola vez a oficina técnica, en su mensaje de "
                    "las 18:00, con botones. Mientras no lo confirme, no se cuenta en el stock (ESPEC §15.11).",
    "escenario_stock": "Escenario rápido (simulación, se presenta como tal): a las salidas de bodega del martes les "
                       "falta un vale (las salidas llegan con la carga semanal del kárdex, ESPEC §19; aquí se simula "
                       "la del martes). El agente compara con el avance confirmado del cierre; si la diferencia pasa "
                       "el 15 % y es de al menos una unidad, pide revisar a bodega y a oficina técnica dentro del "
                       "mensaje de las 18:00. El lunes, con los vales reales, todo calzó y no hubo alerta.",
    "respuesta_positiva": "Cada restricción se le pregunta a quien la puede resolver. Si contesta que sí, la regla "
                          "libera la tarea y le avisa al capataz. Aquí contestan restricciones fuera del relato central: "
                          "la cuadrilla, el conteo de bodega y el andamio (este último lo libera el propio jefe de "
                          "terreno contestando su WhatsApp).",
    "bolsa_sin_carga": "Ninguna cuadrilla sin carga (ESPEC §17.7): en el corte de las 19:30, si una cuadrilla tiene "
                       "menos de media jornada mañana (por ejemplo, porque una tarea adelantada dejó un hueco), se le "
                       "propone trabajo de la bolsa con la misma regla de la reserva. Decide su capataz.",
    "tras_recordatorio": "Esto es «hinchar»: a las 18:00 el subcontrato no contestó; a las 18:30 recibió un solo "
                         "recordatorio y a las 18:40 confirma con su botón. La regla libera sus tareas y le avisa al "
                         "capataz. Sin el recordatorio, habría llegado al jefe de terreno en el mensaje de las 19:00.",
    "restricciones_dia": "Al corte de las 19:30: cada restricción en juego (detectada hoy o que venía sin resolver) "
                         "queda en una sola situación (liberada por respuesta, escalada, con reserva, vencida o en "
                         "seguimiento), y se suman las horas de cuadrilla que destrabaron las respuestas.",
    "exportar": "Paquete para el programa: solo lo aceptado por una persona. Cancha Lista no escribe en el ERP ni en "
                "el programa oficial: la oficina técnica lo importa.",
}


# ================================================================ pasos
# La repregunta del viernes a cerámica («¿también van los tres?» / «¿Cuántos vienen el viernes?»): arreglada por
# MOTOR-A a las 09:34. Con False, el ensayo no la contesta.
REPREGUNTA_VIERNES_CERAMICA = True


def _positivas(dia, ceramica=None, ceramica_viernes=None, conteo=None, andamio=None, detalle=True):
    """Respuestas positivas de quienes tienen restricciones fuera del relato central (en una obra real, la mayoría
    se resuelve con la pregunta de la tarde). Cada paso contesta solo si el agente hizo esa pregunta ese día."""
    pasos = []
    if not REPREGUNTA_VIERNES_CERAMICA:
        ceramica_viernes = None
        if dia != "2026-12-15":
            ceramica = None
    pq = {"por_que": "respuesta_positiva"}
    if ceramica:
        dos_dias = dia == "2026-12-15"
        pasos.append((dia, ceramica, "La cuadrilla de cerámica confirma cuántos van", "responder",
                      {**pq, "persona": "PER-CAP-CER", "si_dice": "¿Cuántos",
                       "texto": "El jueves y el viernes vamos los 3" if dos_dias else "Vamos los 3",
                       **({} if dos_dias else {"boton": "Van todos"})}, detalle))
    if ceramica_viernes:
        pasos.append((dia, ceramica_viernes, "Cerámica confirma también el viernes", "responder",
                      {**pq, "persona": "PER-CAP-CER", "si_dice": "también van", "boton": "Van todos",
                       "texto": "Van todos"}, detalle))
    if conteo:
        pasos.append((dia, conteo, "Bodega contesta el conteo", "responder",
                      {**pq, "persona": "PER-BOD", "si_dice": "pregunta de conteo", "texto": "Sí, están",
                       "aunque_haya_contestado": True}, detalle))
    if andamio:
        pasos.append((dia, andamio, "El jefe de terreno libera un andamio", "responder",
                      {**pq, "persona": "PER-JT", "si_dice": "¿Se puede liberar uno?",
                       "texto": "Sí, libero uno del piso 2"}, detalle))
    return pasos


def _pasos():
    """(dia, hora, título, tipo, argumentos, detalle). detalle=False: el paso sale resumido en el guion."""
    M, X, J, V = "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"
    pasos = [
        (M, "12:35", "Inicio de la demo", "reiniciar", {}, True),
        (M, "12:40", "Tabiquería cuenta lo que hizo", "entrante",
         {"persona": "PER-CAP-TAB", "texto": "Terminamos los tabiques del 301 y del 302."}, True),
        (M, "12:45", "Respuesta a la repregunta (simulada)", "avanzar", {}, True),
        (M, "13:05", "Cielos cuenta que no partió (llega por WhatsApp)", "avanzar", {"por_que": "declara_guion"}, True),
        (M, "16:30", "Pintura cuenta lo que hizo", "avanzar", {"por_que": "declara_guion"}, True),
        (M, "16:45", "Sanitario cuenta lo que hizo", "avanzar", {"por_que": "declara_guion"}, True),
        (M, "17:00", "Cierre de jornada: «¿Qué se hizo hoy?»", "avanzar", {"por_que": "cierre"}, True),
        (M, "17:30", "Foto del día: base semanal + lo que llegó hoy por WhatsApp", "avanzar", {"por_que": "frescura"}, True),
        (M, "17:45", "Recordatorio del cierre", "avanzar", {"por_que": "recordatorio_cierre"}, True),
        (M, "17:50", "Escenario rápido: a bodega le falta un vale de salida", "escenario_stock",
         {"por_que": "escenario_stock"}, True),
        (M, "18:00", "Revisión de la tarde", "avanzar", {"por_que": "revision"}, True),
    ]
    # Respuestas simuladas con demora (tabiquería 18:03, consultas 18:06 y 18:10, bodega 18:12): se procesan
    # antes de la lista corta, como en la vida real.
    for h in ("18:03", "18:06"):
        pasos.append((M, h, "Llegan respuestas", "avanzar", {"por_que": "respuestas"}, True))
    pasos += _positivas(M, ceramica="18:08", ceramica_viernes="18:09", detalle=True)
    for h in ("18:10", "18:12"):
        pasos.append((M, h, "Llegan respuestas", "avanzar", {"por_que": "respuestas"}, True))
    pasos.append((M, "18:13", "Oficina técnica confirma el código nuevo del ERP", "homologacion",
                  {"persona": "PER-OT", "boton": "Sí, es el mismo", "por_que": "homologacion"}, True))
    pasos += _positivas(M, conteo="18:14", detalle=True)
    pasos += [
        (M, "18:15", "Lista corta al jefe de terreno", "avanzar", {"por_que": "lista"}, True),
    ]
    pasos += _positivas(M, andamio="18:20", detalle=True)
    pasos += [
        (M, "18:30", "Recordatorio", "avanzar", {"por_que": "recordatorio"}, True),
        (M, "18:40", "El subcontrato de puertas y ventanas contesta después del recordatorio", "responder",
         {"por_que": "tras_recordatorio", "persona": "PER-SUB-CAR", "si_dice": "No tengo su confirmación",
          "boton": "Sí, vienen", "texto": "Sí, vienen"}, True),
        (M, "19:00", "Escalamiento", "avanzar", {"por_que": "escalamiento"}, True),
        (M, "19:30", "Corte de la tarde", "avanzar", {"por_que": "corte"}, True),
        (M, "19:30", "Restricciones del día al corte", "foto_restricciones", {"por_que": "restricciones_dia"}, True),
        (M, "19:30", "Embudos de reserva (foto antes de decidir)", "foto_embudos", {}, True),
        (M, "19:31", "Cuadrillas sin carga mañana: trabajo de la bolsa", "bolsa_sin_carga",
         {"por_que": "bolsa_sin_carga"}, True),
        (M, "19:32", "Los capataces deciden su reserva", "aceptar_reservas", {}, True),
        (M, "19:33", "Quien tenía el día libre toma la bolsa", "tomar_bolsa", {}, True),
        (X, "07:00", "Plan del día", "avanzar", {"por_que": "plan_dia"}, True),
        (X, "07:05", "Los capataces contestan el plan", "partimos", {"excepto": ("PER-CAP-CAR",)}, True),
        (X, "08:30", "¿Partió la cuadrilla?", "avanzar", {"por_que": "partio"}, True),
        (X, "17:00", "Cierre de jornada", "avanzar", {"por_que": "cierre"}, True),
        (X, "17:02", "El capataz de cielos cierra el día con botones", "cierre_botones",
         {"persona": "PER-CAP-CIE"}, True),
        (X, "17:10", "Cierre del resto de las cuadrillas (simulado)", "simular_cierre", {}, True),
        (X, "17:30", "Foto del día: base semanal + lo que llegó hoy por WhatsApp", "avanzar", {"por_que": "frescura"}, False),
        (X, "18:00", "Revisión de la tarde", "avanzar", {"por_que": "revision"}, True),
    ]
    pasos += _positivas(X, ceramica="18:08", ceramica_viernes="18:09", conteo="18:10", detalle=True)
    pasos += [
        (X, "18:15", "Lista corta", "avanzar", {"por_que": "lista"}, False),
    ]
    pasos += _positivas(X, andamio="18:20", detalle=True)
    pasos += [
        (X, "18:30", "Recordatorio", "avanzar", {"por_que": "recordatorio"}, False),
        (X, "19:00", "Escalamiento", "avanzar", {"por_que": "escalamiento"}, False),
        (X, "19:30", "Corte de la tarde", "avanzar", {"por_que": "corte"}, False),
        (X, "19:30", "Restricciones del día al corte", "foto_restricciones", {"por_que": "restricciones_dia"}, True),
        (X, "19:31", "Cuadrillas sin carga mañana: trabajo de la bolsa", "bolsa_sin_carga",
         {"por_que": "bolsa_sin_carga"}, True),
        (X, "19:32", "Reservas del jueves", "aceptar_reservas", {}, True),
        (X, "19:33", "Quien tenía el día libre toma la bolsa", "tomar_bolsa", {}, True),
    ]
    for dia, nombre in ((J, "jueves"), (V, "viernes")):
        pasos += [
            (dia, "07:00", "Plan del día", "avanzar", {"por_que": "plan_dia"}, False),
            (dia, "16:50", "Cierre de las cuadrillas (simulado)", "simular_cierre", {}, False),
        ]
        if nombre == "jueves":
            pasos += [
                (dia, "17:00", "Cierre de jornada", "avanzar", {"por_que": "cierre"}, False),
                (dia, "18:00", "Revisión de la tarde", "avanzar", {"por_que": "revision"}, False),
            ]
            pasos += _positivas(dia, ceramica="18:08", ceramica_viernes="18:09", conteo="18:10", detalle=False)
            pasos += [(dia, "18:15", "Lista corta", "avanzar", {"por_que": "lista"}, False)]
            pasos += _positivas(dia, andamio="18:20", detalle=False)
            pasos += [
                (dia, "19:00", "Escalamiento", "avanzar", {"por_que": "escalamiento"}, False),
                (dia, "19:30", "Corte de la tarde", "avanzar", {"por_que": "corte"}, False),
                (dia, "19:30", "Restricciones del día al corte", "foto_restricciones",
                 {"por_que": "restricciones_dia"}, False),
                (dia, "19:31", "Cuadrillas sin carga mañana: trabajo de la bolsa", "bolsa_sin_carga",
                 {"por_que": "bolsa_sin_carga"}, True),
                (dia, "19:32", "Reservas del viernes", "aceptar_reservas", {}, False),
                (dia, "19:33", "Quien tenía el día libre toma la bolsa", "tomar_bolsa", {}, True),
            ]
    pasos += [
        (V, "17:00", "PPC de la semana", "viernes", {"por_que": "viernes"}, True),
        (V, "17:05", "Paquete de cambios para el programa", "exportar", {"por_que": "exportar"}, True),
    ]
    return pasos


# ================================================================ ejecución
class Ensayo:
    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        self.registro = []        # un dict por paso
        self.omitidos = []
        self.fotos = {}
        self._ult_msg = 0
        self._vistos = set()      # ids de mensajes ya mostrados (los de la cola se muestran cuando salen)
        self._ult_acc = ""

    # ---------------------------------------------------------------- utilidades
    def _con(self):
        from .db import abrir
        return abrir()

    def _rol(self, c, persona_id):
        try:
            from .cambios import rol_de
            return rol_de(c, persona_id)
        except Exception:
            f = c.execute("SELECT nombre FROM personas WHERE id=?", (persona_id,)).fetchone()
            return f[0] if f else persona_id

    def _nuevos(self, c):
        """Mensajes y acciones del agente desde el paso anterior.

        Solo lo que la persona ya puede ver: una pregunta que espera en la cola (canal «cola», sin hora) o un mensaje
        retenido por la noche (canal «noche») no se muestra hasta que sale, con su hora real.
        """
        from .db import ahora
        cols = {r[1] for r in c.execute("PRAGMA table_info(mensajes)")}
        reloj = ahora(c)
        filas = c.execute("""SELECT rowid AS n, * FROM mensajes WHERE COALESCE(canal,'') NOT IN ('cola','noche')
                              AND fecha_hora<=? ORDER BY rowid""", (reloj,)).fetchall()
        msgs = []
        for m in filas:
            if m["id"] in self._vistos:
                continue
            self._vistos.add(m["id"])
            self._ult_msg = max(self._ult_msg, m["n"])
            rol = self._rol(c, m["persona_id"])
            sal = m["direccion"] == "saliente"
            botones = json.loads(m["botones"]) if "botones" in cols and m["botones"] else []
            texto = m["texto"]
            if not sal and "boton" in cols and m["boton"] and m["boton"] != texto:
                texto = f"[{m['boton']}] {texto}" if texto else f"[{m['boton']}]"
            msgs.append({"id": m["id"], "hora": m["fecha_hora"][11:16], "fecha": m["fecha_hora"][:10],
                         "direccion": m["direccion"], "persona_id": m["persona_id"], "rol": rol,
                         "de": "Cancha Lista" if sal else rol, "a": rol if sal else "Cancha Lista",
                         "texto": texto, "botones": botones, "tarea_id": m["tarea_id"],
                         "clave": m["clave"] if "clave" in cols else None})
        acciones = []
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='acciones_agente'").fetchone():
            for a in c.execute("SELECT * FROM acciones_agente WHERE id>? ORDER BY id", (self._ult_acc,)):
                self._ult_acc = max(self._ult_acc, a["id"])
                acciones.append({"hora": a["fecha_hora"][11:16], "tipo": a["tipo"], "titulo": a["titulo"],
                                 "detalle": a["detalle"], "por_que": a["por_que"]})
        return msgs, acciones

    def _ultimo_con_botones(self, c, persona_id):
        m = c.execute("""SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' ORDER BY rowid DESC LIMIT 1""",
                      (persona_id,)).fetchone()
        if not m or not m["botones"]:
            return None, []
        return m, json.loads(m["botones"])

    def _ir(self, fecha, hora):
        """Mueve el reloj y corre lo que toca (el mismo `avanzar` de la demo)."""
        from . import demo
        from .db import ahora
        with self._con() as c:
            actual = ahora(c)
        destino = f"{fecha} {hora}"
        if destino > actual:
            return demo.avanzar(destino)
        return []

    # ---------------------------------------------------------------- pasos
    def reiniciar(self, fecha, hora, args):
        from . import demo
        demo.reiniciar("demo")
        return "Base reiniciada en modo demo (martes 15, 12:35)."

    def avanzar(self, fecha, hora, args):
        acciones = self._ir(fecha, hora)
        tipos = Counter(a[0] if isinstance(a, (list, tuple)) else str(a) for a in acciones or [])
        return ", ".join(f"{k} {v}" if v > 1 else k for k, v in tipos.items()) or "sin acciones"

    def entrante(self, fecha, hora, args):
        from . import demo
        self._ir(fecha, hora)
        demo.entrante(args["persona"], args.get("texto"), args.get("boton"))
        return f"{args['persona']} escribe."

    def foto_embudos(self, fecha, hora, args):
        from . import reserva, semana
        with self._con() as c:
            if "ppc_martes_1930" not in self.fotos:
                # lo que muestra la pantalla Semana el martes a las 19:30 (el momento del guion de la demo)
                p = semana.ppc(c)
                d = next(x for x in p["por_dia"] if x["fecha"] == fecha)
                self.fotos["ppc_martes_1930"] = {"hora": f"{fecha} {hora}", "dia": {k: d[k] for k in (
                    "fecha", "comprometidas", "cumplidas", "no_cumplidas", "ppc")}, "semana": p["semana"],
                    "no_cumplidas": [(x["tarea_id"], x["causa"], x["origen_causa"]) for x in p["no_cumplidas"]]}
            ids = reserva.tareas_sin_partir(c)
            fotos = {}
            for tid in ids + [t for t in ("T-017", "T-020", "T-023") if t not in ids]:
                try:
                    fotos[tid] = reserva.embudo(c, tid)
                except Exception as exc:
                    self.omitidos.append(f"embudo {tid}: {exc}")
            self.fotos["embudos"] = fotos
            self.fotos["bolsa"] = reserva.resumen_bolsa(c)
            self.fotos["reparto"] = reserva.elegir_reservas(c, ids) if ids else {}
            self.fotos["martes"] = self._foto_dia(c)
        return f"{len(fotos)} embudos guardados."

    def bolsa_sin_carga(self, fecha, hora, args):
        """§17.7: lo que propone el corte de las 19:30 a las cuadrillas con menos de media jornada mañana. Si el corte ya
        lo mandó, no se repite (la función es idempotente)."""
        from . import cambios, textos
        from .agenda import dia_habil
        self._ir(fecha, hora)
        manana = str(dia_habil(fecha, 1))[:10]
        with self._con() as c:
            hechos = cambios.proponer_bolsa_sin_carga(c, manana)
            self.fotos.setdefault("bolsa_sin_carga", {})[manana] = [
                {"cuadrilla": x["cuadrilla_id"], "cuadrilla_nombre": (x.get("bolsa") or {}).get("cuadrilla"),
                 "carga_jornadas": x["jornadas"], "tareas": [t["id"] for t in x["tareas"]],
                 "propuesta": x.get("propuesta"), "cambio": x.get("cambio"),
                 "pasan": (x.get("bolsa") or {}).get("pasan", [])} for x in hechos]
            # verif R7 datos_simulados menor 9: «se propone» solo cuando hay propuesta (y su mensaje); si ninguna tarea
            # de la bolsa pasa la receta, se dice que no se propone nada
            propuestas = [f"{x['propuesta']} de la bolsa a {self._rol(c, (x.get('bolsa') or {}).get('capataz_id') or '')} "
                          f"({x['cambio']})" for x in hechos if x.get("propuesta")]
            sin = [f"{self._rol(c, (x.get('bolsa') or {}).get('capataz_id') or '')} "
                   f"({str(x['jornadas']).replace('.', ',')} jornada)" for x in hechos if not x.get("propuesta")]
        if not hechos:
            self._noop = True
            return "Ninguna cuadrilla queda con menos de media jornada mañana."
        partes = (["Se propone " + "; ".join(propuestas) + "."] if propuestas else []) + (
            [textos.unir(sin) + (" tienen" if len(sin) != 1 else " tiene") + " menos de media jornada, pero ninguna tarea "
             "de la bolsa pasa la receta: no se le" + ("s" if len(sin) != 1 else "") + " propone nada."] if sin else [])
        return " ".join(partes)

    def tomar_bolsa(self, fecha, hora, args):
        """El capataz toma la bolsa con su botón «Sí, la tomo». Si el botón no tiene ruta en el canal, se usa
        cambios.responder_bolsa (la misma regla) y queda anotado en omitidos."""
        from . import cambios, demo
        self._ir(fecha, hora)
        with self._con() as c:
            pend = [dict(r) for r in c.execute(
                """SELECT m.id AS mensaje, m.persona_id, m.clave, cp.id AS cambio FROM mensajes m
                     JOIN cambios_programa cp ON m.clave LIKE 'bolsa:' || cp.id || ':%'
                    WHERE cp.estado='propuesto' AND cp.tarea_reemplazada IS NULL AND m.direccion='saliente'
                    ORDER BY m.rowid""")]
        hechas = []
        for p in pend:
            try:
                demo.entrante(p["persona_id"], boton="Sí, la tomo", mensaje_id=p["mensaje"])
            except Exception as exc:
                self.omitidos.append(f"{fecha} {hora} botón «Sí, la tomo» de {p['persona_id']}: {exc}")
            with self._con() as c:
                estado = c.execute("SELECT estado FROM cambios_programa WHERE id=?", (p["cambio"],)).fetchone()[0]
                if estado == "propuesto":
                    cambios.responder_bolsa(c, p["persona_id"], {"clave": p["clave"]}, boton="Sí, la tomo")
                    self.omitidos.append(f"{fecha} {hora}: el botón de la bolsa ({p['cambio']}) no tiene ruta en el "
                                         "canal; se aceptó con cambios.responder_bolsa")
                hechas.append(f"{self._rol(c, p['persona_id'])}: «Sí, la tomo» ({p['cambio']})")
        if not hechas:
            self._noop = True
            return "No había propuestas de la bolsa por decidir."
        return "; ".join(hechas) + "."

    def aceptar_reservas(self, fecha, hora, args):
        """Cada capataz con una reserva por decidir la acepta con su botón. Si el botón no existe, se usa
        cambios.aceptar_reserva (la misma regla, sin conversación)."""
        from . import demo
        self._ir(fecha, hora)
        hechas = []
        with self._con() as c:
            capataces = [r[0] for r in c.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id")]
        for cap in capataces:
            with self._con() as c:
                m, botones = self._ultimo_con_botones(c, cap)
            boton = next((b for b in botones if re.match(r"(acepto|sí, la tomo|si, la tomo|tomo la reserva)", b, re.I)),
                         None)
            if boton:
                try:
                    demo.entrante(cap, boton=boton, mensaje_id=m["id"])
                    with self._con() as c:
                        hechas.append(f"{self._rol(c, cap)}: «{boton}»")
                except Exception as exc:
                    self.omitidos.append(f"{fecha} {hora} botón de reserva de {cap}: {exc}")
        if not hechas:
            # Respaldo: aceptar lo propuesto para mañana directamente con cambios.aceptar_reserva.
            try:
                from . import cambios
                with self._con() as c:
                    pend = [r["tarea_reemplazada"] for r in c.execute(
                        "SELECT tarea_reemplazada FROM cambios_programa WHERE origen='reserva' AND estado='propuesto' "
                        "AND fecha_objetivo=(SELECT date(ahora_simulado, '+1 day') FROM obra)")]
                for tid in pend:
                    with self._con() as c:
                        cambios.aceptar_reserva(c, tid)
                    hechas.append(f"{tid}: cambios.aceptar_reserva")
                if pend:
                    self.omitidos.append(f"{fecha} {hora}: no había botón de reserva; se aceptó con cambios.aceptar_reserva")
            except Exception as exc:
                self.omitidos.append(f"{fecha} {hora} aceptar reservas: {exc}")
        return "; ".join(hechas) or "ninguna reserva por decidir"

    def cierre_botones(self, fecha, hora, args):
        """El capataz contesta el cierre con botones, tarea por tarea: «Terminada» si la tarea pudo hacerse,
        «No se hizo» + la causa si estaba bloqueada, y «Sí, correcto» cuando el agente le lee de vuelta lo que entendió."""
        from . import demo
        self._ir(fecha, hora)
        cap, toques = args["persona"], []
        for _ in range(14):
            with self._con() as c:
                m, botones = self._ultimo_con_botones(c, cap)
                estado = None
                if m is not None and m["tarea_id"]:
                    f = c.execute("SELECT estado FROM tareas WHERE id=?", (m["tarea_id"],)).fetchone()
                    estado = f[0] if f else None
            if "Sí, correcto" in botones:
                elegido = "Sí, correcto"
            elif "Terminada" in botones:
                elegido = "No se hizo" if estado == "bloqueada" else "Terminada"
            elif "Tarea previa" in botones:
                elegido = "Tarea previa"
            else:
                break
            demo.entrante(cap, boton=elegido, mensaje_id=m["id"])
            toques.append(elegido)
            if elegido == "Sí, correcto":
                break
        if not toques:
            self.omitidos.append(f"{fecha} {hora}: {cap} no tenía preguntas de cierre con botones")
        return " → ".join(toques) if toques else "sin preguntas de cierre"

    def homologacion(self, fecha, hora, args):
        """Oficina técnica contesta la pregunta del código nuevo con su botón (la misma que vería en WhatsApp)."""
        from . import demo
        self._ir(fecha, hora)
        with self._con() as c:
            # La pregunta va dentro del mensaje de las 18:00 de oficina técnica; el vínculo
            # mensaje → homologación queda en ajustes (homologacion_msg:{mensaje_id} = HOM-xxx).
            m, hom = None, None
            try:
                m = c.execute("""SELECT m.*, a.valor AS hom FROM mensajes m
                                   JOIN ajustes a ON a.clave = 'homologacion_msg:' || m.id
                                  WHERE m.persona_id=? AND COALESCE(m.canal,'') NOT IN ('cola','noche')
                                  ORDER BY m.rowid DESC LIMIT 1""", (args["persona"],)).fetchone()
                hom = m["hom"] if m else None
            except Exception:
                m = None
            if m is None:  # si oficina técnica no tenía mensaje de revisión, la pregunta sale aparte
                m = c.execute("""SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente'
                                  AND clave LIKE 'homologacion:%'
                                  AND COALESCE(canal,'') NOT IN ('cola','noche') ORDER BY rowid DESC LIMIT 1""",
                              (args["persona"],)).fetchone()
                hom = m["clave"].split(":")[1] if m else None
            en_cola = c.execute("""SELECT count(*) FROM mensajes WHERE persona_id=? AND clave LIKE 'homologacion:%'
                                    AND canal='cola'""", (args["persona"],)).fetchone()[0]
        if m is None:
            self.omitidos.append(f"{fecha} {hora}: la pregunta de homologación no le llegó a oficina técnica"
                                 + (" (quedó en la cola)" if en_cola else " (no salió a las 18:00)"))
            return "sin pregunta de homologación"
        demo.entrante(args["persona"], boton=args["boton"], mensaje_id=m["id"])
        with self._con() as c:
            h = c.execute("SELECT id, codigo_erp, estado FROM homologacion WHERE id=?", (hom,)).fetchone()
        return f"{h['id']} ({h['codigo_erp']}): {h['estado']}" if h else "respondida"

    def responder(self, fecha, hora, args):
        """Una persona contesta su pregunta abierta, si el agente se la hizo hoy (desde las 17:59).

        Solo contesta si el último mensaje del agente a esa persona trae `si_dice` y ella todavía no contestó después:
        si una ronda anterior ya resolvió el problema, el paso no hace nada (no hay pregunta que contestar)."""
        from . import demo
        self._ir(fecha, hora)
        p = args["persona"]
        with self._con() as c:
            m = c.execute("""SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente'
                              AND COALESCE(canal,'') NOT IN ('cola','noche') AND fecha_hora>=? AND fecha_hora<=?
                              AND texto LIKE ? ORDER BY rowid DESC LIMIT 1""",
                          (p, f"{fecha} {args.get('desde', '17:59')}", f"{fecha} {hora}",
                           f"%{args['si_dice']}%")).fetchone()
            ya = m is not None and not args.get("aunque_haya_contestado") and c.execute(
                "SELECT 1 FROM mensajes WHERE persona_id=? AND direccion='entrante' AND rowid>? LIMIT 1",
                (p, c.execute("SELECT rowid FROM mensajes WHERE id=?", (m["id"],)).fetchone()[0])).fetchone()
            rol = self._rol(c, p)
            botones = json.loads(m["botones"]) if m is not None and m["botones"] else []
        if m is None or ya:
            self._noop = True
            return f"{rol}: no tenía esa pregunta abierta (ya estaba resuelta)."
        if args.get("boton") and args["boton"] in botones:          # con botón si el mensaje lo trae
            demo.entrante(p, boton=args["boton"], mensaje_id=m["id"])
            return f"{rol}: [{args['boton']}]."
        demo.entrante(p, args.get("texto"))
        return f"{rol}: «{args.get('texto')}»."

    def foto_restricciones(self, fecha, hora, args):
        """Al corte de las 19:30: qué pasó hoy con las restricciones (detectadas, liberadas por respuesta, escaladas,
        con reserva, vencidas) y las horas de cuadrilla que destrabaron las respuestas."""
        with self._con() as c:
            self.fotos.setdefault("restricciones_por_dia", {})[fecha] = _restricciones_del_dia(c, fecha, self._rol)
        d = self.fotos["restricciones_por_dia"][fecha]
        return _frase_restricciones(d) + "."

    def partimos(self, fecha, hora, args):
        """Los capataces con tareas que parten contestan «Partimos» al plan del día; los que no, no contestan
        (así se ve que a las 08:30 solo se pregunta a quien no respondió)."""
        from . import demo
        self._ir(fecha, hora)
        hechos = []
        with self._con() as c:
            capataces = [r[0] for r in c.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id")]
        for cap in capataces:
            if cap in args.get("excepto", ()):
                continue
            with self._con() as c:
                m, botones = self._ultimo_con_botones(c, cap)
                rol = self._rol(c, cap)
            if "Partimos" in botones:
                demo.entrante(cap, boton="Partimos", mensaje_id=m["id"])
                hechos.append(rol)
        return ("Contestan «Partimos»: " + ", ".join(hechos) + ".") if hechos else "nadie tenía el plan por contestar"

    def escenario_stock(self, fecha, hora, args):
        """Escenario «Salida sin registrar»: por el mando de la demo si ya está; si no, directo con fuentes."""
        from . import demo, fuentes
        self._ir(fecha, hora)
        if "salida_sin_registrar" in getattr(demo, "ESCENARIOS", {}):
            demo.escenario("salida_sin_registrar")
            with self._con() as c:
                a = fuentes.alertas_stock(c, desde=fecha, hasta=fecha)
            alerta = a["alertas"][0]["texto"] if a["alertas"] else None
        else:
            with self._con() as c:
                alerta = fuentes.escenario_salida_sin_registrar(c)["alerta"]
        self.fotos["stock_sospechoso"] = [alerta] if alerta else []
        return alerta or "sin alerta"

    def simular_cierre(self, fecha, hora, args):
        from . import semana
        self._ir(fecha, hora)
        with self._con() as c:
            hechos = semana.simular_cierre(c, fecha, f"{fecha} {hora}")
        n = Counter(h[1] for h in hechos)
        causas = Counter(h[2] for h in hechos if h[2])
        return (f"{n.get('terminada', 0)} terminadas, {n.get('no_se_hizo', 0)} no se hicieron"
                + (f" ({', '.join(f'{k} {v}' for k, v in causas.items())})" if causas else ""))

    def viernes(self, fecha, hora, args):
        from . import semana
        self._ir(fecha, hora)
        with self._con() as c:
            ya = c.execute("SELECT count(*) FROM mensajes WHERE clave LIKE 'ppc:%'").fetchone()[0]
        if not ya:
            with self._con() as c:
                semana.enviar_mensaje_viernes(c)
            self.omitidos.append("viernes 17:00: la agenda no mandó el PPC; se envió con semana.enviar_mensaje_viernes")
        with self._con() as c:
            self.fotos["viernes"] = self._foto_dia(c)
        return "PPC enviado al jefe de obra y al jefe de terreno."

    def exportar(self, fecha, hora, args):
        from . import cambios
        self._ir(fecha, hora)
        with self._con() as c:
            rutas = cambios.exportar(c, self.carpeta)
        self.fotos["archivos_cambios"] = list(rutas.values()) if isinstance(rutas, dict) else [str(r) for r in rutas]
        return "CSV y XML (MS Project) escritos."

    # ---------------------------------------------------------------- fotos
    def _foto_dia(self, c):
        """Estado de las tareas de mañana a cinco días hábiles, restricciones y mensajes del día."""
        from .db import fecha_hoy
        hoy = fecha_hoy(c)
        try:
            from .agenda import dia_habil
            hasta = str(dia_habil(hoy, 5))[:10]
        except Exception:
            from .db import sumar_dias
            hasta = sumar_dias(hoy, 7)
        tareas = c.execute("SELECT estado, count(*) FROM tareas WHERE fecha_inicio>? AND fecha_inicio<=? GROUP BY estado",
                           (hoy, hasta)).fetchall()
        estados = {e: n for e, n in tareas}
        # §16.3: una restricción de una tarea cuyo día ya llegó sin resolverse es vencida aunque el reloj todavía no la
        # haya cerrado (lo hace en el primer paso del día siguiente): así coincide con «Restricciones del día al corte».
        restr = c.execute("""SELECT r.tipo, CASE WHEN r.estado NOT IN ('liberada','vencida') AND t.fecha_inicio<=?
                                               THEN 'vencida' ELSE r.estado END
                               FROM restricciones r JOIN tareas t ON t.id=r.tarea_id""", (hoy,)).fetchall()
        por_persona = Counter()
        for m in c.execute("""SELECT persona_id FROM mensajes WHERE direccion='saliente' AND fecha_hora LIKE ?
                               AND COALESCE(canal,'') NOT IN ('cola','noche')""", (hoy + "%",)):
            por_persona[self._rol(c, m[0])] += 1
        return {"fecha": hoy, "ventana": [hoy, hasta], "tareas_revisadas": sum(estados.values()),
                "por_estado": estados, "liberadas": estados.get("liberada", 0),
                "en_riesgo": estados.get("en_riesgo", 0), "bloqueadas": estados.get("bloqueada", 0),
                "por_confirmar": estados.get("verificando", 0),
                "restricciones": {"total": len(restr),
                                  "abiertas": sum(r[1] not in ("liberada", "vencida") for r in restr),
                                  "liberadas": sum(r[1] == "liberada" for r in restr),
                                  "vencidas": sum(r[1] == "vencida" for r in restr),
                                  "por_variable": dict(Counter(r[0] for r in restr))},
                "mensajes_del_dia": sum(por_persona.values()), "mensajes_por_persona": dict(por_persona.most_common())}

    # ---------------------------------------------------------------- correr
    def correr(self):
        for dia, hora, titulo, tipo, args, detalle in _pasos():
            paso = {"dia": dia, "hora": hora, "titulo": titulo, "tipo": tipo, "detalle": detalle,
                    "por_que": POR_QUE.get(args.get("por_que") or tipo, ""), "resultado": None, "error": None}
            try:
                self._noop = False
                paso["resultado"] = getattr(self, tipo)(dia, hora, args)
                if self._noop:      # la pregunta no se hizo (ya estaba resuelta): el paso no se muestra como respuesta
                    paso.update(noop=True, titulo="Llegan respuestas", por_que=POR_QUE["respuestas"])
            except Exception as exc:
                paso["error"] = f"{type(exc).__name__}: {exc}"
                self.omitidos.append(f"{dia} {hora} {titulo}: {paso['error']}")
                traceback.print_exc()
            try:
                with self._con() as c:
                    paso["mensajes"], paso["acciones"] = self._nuevos(c)
            except Exception as exc:
                paso["mensajes"], paso["acciones"] = [], []
                self.omitidos.append(f"{dia} {hora} lectura de mensajes: {exc}")
            self.registro.append(paso)
        return self


# ================================================================ cifras
def _relato_martes(d):
    """El relato del martes, listo para copiar, con los números calculados de la foto de las 19:30."""
    det = d["al_corte_detalle"]
    todas = [x for v in det.values() for x in v]
    origen = Counter(x["origen"] for x in todas)
    partes_origen = [f"{origen['revision_plan']} en la revisión de las 18:00"] if origen.get("revision_plan") else []
    if origen.get("verificacion"):
        partes_origen.append(f"{origen['verificacion']} por la imagen del recinto")
    if origen.get("reporte"):
        partes_origen.append(f"{origen['reporte']} por un reporte del capataz")
    lib = det["liberada_por_respuesta"]
    k = sum(1 for x in lib if x["tras_recordatorio"])
    res = det["con_reserva"]
    res_esc = sum(1 for x in res if x["escalada"])
    esc = det["escalada"]
    esc_19 = [x for x in esc if not x["escalada_al_tiro"]]
    esc_tiro = [x for x in esc if x["escalada_al_tiro"]]
    ven = det["vencida"]
    seg = det["en_seguimiento"] + det.get("liberada_por_dato", []) + det.get("liberada_por_orden", [])

    def n(x, s, p):
        return f"{x} {s if x == 1 else p}"

    texto = (f"De {n(d['en_juego'], 'restricción detectada', 'restricciones detectadas')} el martes"
             + (f" ({', '.join(partes_origen[:-1]) + ' y ' + partes_origen[-1] if len(partes_origen) > 1 else partes_origen[0]})"
                if partes_origen else "") + ", "
             + f"{len(lib)} se liberaron por WhatsApp antes de las 19:30"
             + (f" ({k} después del recordatorio de las 18:30)" if k else "") + ", "
             + f"{n(len(res), 'quedó con reserva', 'quedaron con reserva')} para su cuadrilla"
             + (f" ({res_esc} de ellas también escalada)" if res_esc else ""))
    llegaron = []
    if esc_19:
        llegaron.append(f"{len(esc_19)} en el único mensaje de las 19:00")
    if esc_tiro:
        llegaron.append(f"{len(esc_tiro)} al tiro, cuando bodega dijo que no había pedido"
                        if all(x["tipo"] == "material" for x in esc_tiro) else f"{len(esc_tiro)} al tiro, con la respuesta negativa")
    if llegaron:
        texto += f" y {len(esc_19) + len(esc_tiro)} llegaron al jefe de terreno ({' y '.join(llegaron)})"
    if ven:
        texto += (f". {n(len(ven), 'era', 'eran')} de una tarea del mismo martes que ya no partió "
                  f"({', '.join(x['tarea_id'] for x in ven)})")
    if seg:
        texto += f". {len(seg)} {'sigue' if len(seg) == 1 else 'siguen'} en seguimiento"
    texto += "."
    return {"texto": texto, "detectadas": d["en_juego"], "por_origen": dict(origen),
            "liberadas_por_respuesta": len(lib), "despues_del_recordatorio": k,
            "con_reserva": len(res), "con_reserva_y_escaladas": res_esc,
            "escaladas_19": len(esc_19), "escaladas_al_tiro": len(esc_tiro), "vencidas": len(ven),
            "en_seguimiento": len(seg), "tareas_liberadas_por_respuesta": d["tareas_liberadas_por_respuesta"],
            "hh_destrabadas": d["hh_destrabadas"]}


def _frase_restricciones(d):
    a = d["al_corte"]
    partes = [f"{a['liberada_por_respuesta']} liberada{'s' if a['liberada_por_respuesta'] != 1 else ''} por respuesta"]
    if a.get("liberada_por_dato"):
        partes.append(f"{a['liberada_por_dato']} por dato")
    if a.get("liberada_por_orden"):
        partes.append(f"{a['liberada_por_orden']} por orden del jefe de terreno")
    partes.append(f"{a['escalada']} escalada{'s' if a['escalada'] != 1 else ''}")
    partes.append(f"{a['con_reserva']} con reserva"
                  + (f" ({d['con_reserva_y_escaladas']} también escalada{'s' if d['con_reserva_y_escaladas'] != 1 else ''})"
                     if d.get("con_reserva_y_escaladas") else ""))
    partes.append(f"{a['vencida']} vencida{'s' if a['vencida'] != 1 else ''}")
    if a.get("en_seguimiento"):
        partes.append(f"{a['en_seguimiento']} en seguimiento")
    n = d["tareas_liberadas_por_respuesta"]
    return (f"{d['en_juego']} en juego ({d['detectadas']} detectadas hoy"
            + (f", {d['de_dias_anteriores']} de días anteriores" if d["de_dias_anteriores"] else "") + "): "
            + ", ".join(partes) + f" · {n} tarea{'s' if n != 1 else ''} liberada{'s' if n != 1 else ''} por una "
            f"respuesta ({str(d['hh_destrabadas']).replace('.', ',')} HH destrabadas)")


def _restricciones_del_dia(c, fecha, rol):
    """Las restricciones en juego en un día, vistas al corte de las 19:30 (ver `foto_restricciones`).

    En juego = detectadas hoy (por un reporte, por la revisión de las 18:00 o por la imagen) + las que venían de días
    anteriores sin resolver y cuya tarea todavía no pasaba. Cada una queda en una sola situación al corte, así que las
    situaciones suman las en juego:
    - liberada por respuesta: la persona que correspondía contestó y la regla la liberó (con hora y quién);
    - vencida: llegó el día de la tarea sin resolverse (no partió; queda en el PPC como no cumplida);
    - con reserva: la tarea no parte, pero su cuadrilla tiene una reserva propuesta o aceptada;
    - escalada: sigue escalada al jefe de terreno;
    - en seguimiento: el resto (por ejemplo, una tarea previa que se resuelve sola cuando se resuelva la otra).
    Tareas liberadas por una respuesta y HH destrabadas: ver `semana.liberadas_por_respuesta`.
    """
    from . import semana
    inicio, corte = f"{fecha} 00:00", f"{fecha} 19:30"
    base = "SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id "
    det = [dict(r) for r in c.execute(base + "WHERE r.creada BETWEEN ? AND ? ORDER BY r.id", (inicio, corte))]
    previas = [dict(r) for r in c.execute(
        base + "WHERE r.creada < ? AND t.fecha_inicio >= ? AND (r.estado != 'liberada' OR r.actualizada >= ?) "
               "ORDER BY r.id", (inicio, fecha, inicio))]
    con_reserva_ids = {r[0] for r in c.execute(
        "SELECT tarea_id FROM propuestas_reserva WHERE estado!='rechazada' AND propuesta<=?", (corte,))} \
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='propuestas_reserva'").fetchone() else set()

    def actor_de(r):
        """Quién contestó para liberar la restricción. Con las columnas de MOTOR-A (ronda 3): `liberada_como`
        = respuesta y `liberada_por`. Si no están: el registro de estados o un mensaje entrante a esa hora."""
        if r.get("liberada_como") is not None:
            return r.get("liberada_por") if r["liberada_como"] == "respuesta" else None
        e = c.execute("SELECT actor FROM eventos_tarea WHERE tarea_id=? AND fecha_hora=? AND estado_nuevo='liberada' "
                      "AND actor IN (SELECT id FROM personas) LIMIT 1", (r["tarea_id"], r["actualizada"])).fetchone()
        if e:
            return e[0]
        m = c.execute("SELECT persona_id FROM mensajes WHERE direccion='entrante' AND fecha_hora=? "
                      "ORDER BY (persona_id=?) DESC LIMIT 1", (r["actualizada"], r["responsable_id"])).fetchone()
        return m[0] if m else None

    def situacion(r):
        if r["estado"] == "liberada":
            if r.get("liberada_como") == "orden":
                return "liberada_por_orden"
            return "liberada_por_respuesta" if actor_de(r) else "liberada_por_dato"
        if r["estado"] == "vencida" or r["fecha_inicio"] <= fecha:
            return "vencida"
        if r["tarea_id"] in con_reserva_ids:
            return "con_reserva"
        if r["estado"] == "escalada":
            return "escalada"
        return "en_seguimiento"

    def fila(r):
        a = actor_de(r) if r["estado"] == "liberada" else None
        hora = (r.get("liberada_en") or r.get("vencida_en") or r["actualizada"]) if r["estado"] in ("liberada", "vencida") \
            else r["actualizada"]
        tras = bool(a) and bool(c.execute(
            "SELECT 1 FROM mensajes WHERE persona_id=? AND direccion='saliente' AND clave LIKE 'reintento:%' "
            "AND fecha_hora>=? AND fecha_hora<? LIMIT 1", (a, f"{fecha} 18:00", hora)).fetchone())
        al_tiro = r["estado"] == "escalada" and bool(c.execute(
            "SELECT 1 FROM mensajes WHERE direccion='saliente' AND clave LIKE ? AND fecha_hora<? LIMIT 1",
            (f"escalada:{r['tipo']}:{r['responsable_id']}:%", f"{fecha} 19:00")).fetchone())
        return {"restriccion": r["id"], "tarea_id": r["tarea_id"], "tipo": r["tipo"], "hora": (hora or "")[11:16],
                "origen": r["origen"], "tras_recordatorio": tras, "escalada_al_tiro": al_tiro,
                "escalada": r["estado"] == "escalada", "detectada": r["creada"][:16],
                **({"respondio": rol(c, a)} if a else {})}

    sits = ("liberada_por_respuesta", "liberada_por_dato", "liberada_por_orden", "escalada", "con_reserva", "vencida",
            "en_seguimiento")
    por_sit = {k: [] for k in sits}
    for r in det + previas:
        por_sit[situacion(r)].append(r)
    tareas = semana.liberadas_por_respuesta(c, inicio, corte)
    hh = [{"tarea_id": t["tarea_id"], "hora": t["hora"][11:16], "respondio": rol(c, t["actor"]), "como": t["como"],
           "hh": semana._hh(c, t["tarea_id"])} for t in tareas]
    return {
        "corte": corte,
        "detectadas": len(det),
        "detectadas_por_tipo": dict(Counter(r["tipo"] for r in det)),
        "de_dias_anteriores": len(previas),
        "en_juego": len(det) + len(previas),
        "al_corte": {k: len(v) for k, v in por_sit.items()},
        "al_corte_detalle": {k: [fila(r) for r in v] for k, v in por_sit.items()},
        "liberadas_por_respuesta": len(por_sit["liberada_por_respuesta"]),
        "escaladas": len(por_sit["escalada"]),
        "con_reserva": len(por_sit["con_reserva"]),
        "con_reserva_y_escaladas": sum(1 for r in por_sit["con_reserva"] if r["estado"] == "escalada"),
        "vencidas": len(por_sit["vencida"]),
        "tareas_liberadas_por_respuesta": len(hh), "tareas_liberadas_detalle": hh,
        "hh_destrabadas": semana.redondear(sum(semana._hh(c, x["tarea_id"], exactas=True) for x in hh), 1),
        "regla_hh": "trabajadores × 8 h × jornadas del primer día (máximo 1) de cada tarea que una respuesta liberó "
                    "antes de partir y que no volvió a bloquearse",
    }


def textos_dia(fecha):
    from . import textos
    return f"{textos.nombre_dia(fecha)} {int(fecha[8:10])}"


def _cifras(ens):
    from . import cambios, fuentes, reserva, semana
    salida = {"generado": datetime.now().strftime("%Y-%m-%d %H:%M"), "base": os.environ.get("OBRA_DB"),
              "martes": ens.fotos.get("martes"), "viernes": ens.fotos.get("viernes")}
    with ens._con() as c:
        todos = [m for p in ens.registro for m in p.get("mensajes", [])]
        sal = [m for m in todos if m["direccion"] == "saliente"]
        salida["mensajes"] = {"nota": "Solo mensajes que la persona ya vio: una pregunta en espera (cola) o retenida "
                                      "por la noche cuenta cuando sale, con su hora real.",
                              "salientes": len(sal), "entrantes": len(todos) - len(sal),
                              "por_persona": dict(Counter(m["rol"] for m in sal).most_common()),
                              "por_dia": dict(sorted(Counter(m["fecha"] for m in sal).items()))}
        martes = [m for m in sal if m["fecha"] == "2026-12-15"]
        salida["mensajes"]["martes"] = len(martes)
        if salida.get("martes"):        # un solo conteo de mensajes del martes (datos M2): el del día completo
            salida["martes"]["mensajes_hasta_las_19_30"] = salida["martes"].pop("mensajes_del_dia", None)
            salida["martes"]["mensajes_del_dia"] = len(martes)
            salida["martes"]["mensajes_por_persona"] = dict(Counter(m["rol"] for m in martes).most_common())
        salida["mensajes"]["martes_ultima_hora"] = max((m["hora"] for m in martes), default=None)
        salida["mensajes"]["martes_por_persona"] = dict(Counter(m["rol"] for m in martes).most_common())
        acc = Counter(a["tipo"] for p in ens.registro for a in p.get("acciones", []))
        salida["acciones_agente"] = dict(acc)
        salida["escalamientos"] = acc.get("escalamiento", 0)
        salida["escalamientos_nota"] = ("Mensajes de escalamiento al jefe de terreno en la semana (el de las 19:00 y "
                                        "los «al tiro»). Un mensaje puede llevar varias restricciones: cuántas "
                                        "restricciones llegaron al jefe de terreno está en restricciones_por_dia.")
        cambios.vencer_propuestas(c)
        cps = cambios.listar(c)
        res = [f for f in cps if f["origen"] == "reserva"]

        def _vencida(f):
            return f["estado"] == "rechazado" and (f.get("nota_decision") or "").startswith(cambios.VENCIDA)
        salida["reservas"] = {
            "propuestas": len(res), "aceptadas": sum(f["estado"] == "aceptado" for f in res),
            "rechazadas": sum(f["estado"] == "rechazado" and not _vencida(f) for f in res),
            "sin_efecto": sum(_vencida(f) for f in res),
            "nota": ("rechazadas = las que una persona dijo que no; sin_efecto = las que el agente cerró porque la tarea "
                     "que cubrían quedó liberada o porque su día pasó sin decisión."),
            "detalle": [{"cambio": f["id"], "cubre": f["tarea_reemplazada"], "reserva": f["tarea_id"],
                         "fecha": f["fecha_objetivo"], "estado": "sin efecto" if _vencida(f) else f["estado"],
                         "decidio": f["decidido_por_rol"],
                         **({"nota": f["nota_decision"][len(cambios.VENCIDA):]} if _vencida(f) else {})}
                        for f in res]}
        hh = semana.hh_protegidas(c)
        salida["hh_protegidas"] = hh
        salida["hh_destrabadas"] = semana.hh_destrabadas(c)
        rpd = ens.fotos.get("restricciones_por_dia", {})
        salida["restricciones_por_dia"] = rpd
        # situación final (al cierre del ensayo) de cada restricción detectada en la semana
        final = Counter()
        reloj = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
        res_ids = {r[0] for r in c.execute("SELECT tarea_id FROM propuestas_reserva WHERE estado!='rechazada'")}
        for r in c.execute("SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id "
                           "WHERE r.creada >= '2026-12-15 00:00'"):
            if r["estado"] == "liberada":
                como = r["liberada_como"] if "liberada_como" in r.keys() else None
                if como is None:
                    como = "respuesta" if c.execute("SELECT 1 FROM mensajes WHERE direccion='entrante' AND fecha_hora=? "
                                                    "LIMIT 1", (r["actualizada"],)).fetchone() else "dato"
                final[f"liberada_por_{como}"] += 1
            elif r["estado"] == "vencida" or r["fecha_inicio"] <= reloj[:10]:
                final["vencida_con_reserva" if r["tarea_id"] in res_ids else "vencida"] += 1
            elif r["tarea_id"] in res_ids:
                final["con_reserva"] += 1
            elif r["estado"] == "escalada":
                final["escalada"] += 1
            else:
                final["en_seguimiento"] += 1
        salida["restricciones_semana"] = {
            "nota": "Fotos al corte de las 19:30, de martes a jueves. Cada día, cada restricción en juego (detectada ese "
                    "día o que venía sin resolver) queda en una sola situación; una que sigue abierta aparece también "
                    "al día siguiente. `situacion_final` es cómo terminó cada restricción detectada en la semana, al "
                    "cierre del ensayo (viernes 17:05); «vencida_con_reserva» = la tarea no partió, pero su cuadrilla "
                    "trabajó en la reserva. Las tareas liberadas por respuesta incluyen las que estaban por "
                    "confirmar: su capataz confirmó la tarea previa.",
            "situacion_final": dict(final), "total": sum(final.values()),
            "detectadas": sum(d["detectadas"] for d in rpd.values()),
            "liberadas_por_respuesta": final.get("liberada_por_respuesta", 0),
            "tareas_liberadas_por_respuesta": sum(d["tareas_liberadas_por_respuesta"] for d in rpd.values()),
            "hh_destrabadas_al_corte": semana.redondear(sum(d["hh_destrabadas"] for d in rpd.values()), 1),
        }
        # last_planner R4 menor 10: por qué la cifra al corte no es la de la semana
        from . import textos
        al_corte_ids = [x["tarea_id"] for d in rpd.values() for x in d["tareas_liberadas_detalle"]]
        partieron = {x["tarea_id"] for x in (salida.get("hh_destrabadas") or {}).get("detalle", [])}
        no_partieron = [t for t in dict.fromkeys(al_corte_ids) if t not in partieron]
        hd_ = salida.get("hh_destrabadas") or {}
        salida["restricciones_semana"]["diferencia_con_hh_destrabadas"] = (
            f"Al corte de las 19:30 se cuentan {len(set(al_corte_ids))} tareas que una respuesta dejó liberadas "
            f"({textos.numero(salida['restricciones_semana']['hh_destrabadas_al_corte'])} HH). `hh_destrabadas` "
            f"({textos.numero(hd_.get('hh', 0))} HH en {hd_.get('tareas', 0)} tareas) cuenta solo las que partieron "
            "en la semana" + (f"; no partieron en la semana: {textos.unir(no_partieron)}." if no_partieron else ".")
            + " La que vale para el jurado es `hh_destrabadas`.")
        if "2026-12-15" in rpd:
            salida["relato_martes"] = _relato_martes(rpd["2026-12-15"])
        p = semana.ppc(c, "2026-12-14", "2026-12-19")
        ant = semana.anteriores(c)
        s_ = p["semana"]
        tr = p["trabajo_de_reserva"]
        ref = p["si_se_contaran_las_reservas_de_la_bolsa"]
        salida["ppc"] = {"regla": p["regla"], "semana": s_, "por_dia": p["por_dia"], "pareto": p["pareto"],
                         "pareto_raiz": p["pareto_raiz"], "pareto_raiz_nota": p["pareto_raiz_nota"],
                         "causas_por_origen": p["causas_por_origen"], "no_cumplidas": p["no_cumplidas"],
                         "trabajo_de_reserva": tr, "anteriores": ant,
                         # §16.6: factual, sin «sube» ni «puntos»: la cifra de la semana anterior, no la variación
                         "semana_anterior_ppc": ant[-1]["ppc"] if ant else None,
                         "martes_1930": ens.fotos.get("ppc_martes_1930"),
                         "referencia_no_es_ppc": {**ref, "nota": "Si se contaran las reservas de la bolsa como "
                                                  "compromisos. NO es el PPC: es la cifra que se publicaba antes de la "
                                                  "decisión de ESPEC §15.7."}}
        salida["ppc"]["trazabilidad"] = traz_ = semana.trazabilidad(c, "2026-12-14", "2026-12-19")
        n_r_ = sum(x["partio_por"] == "respuesta" for x in traz_)
        n_s_ = sum(x["partio_por"] == "reserva" for x in traz_)
        salida["ppc"]["que_cifra_es_cual"] = {
            # ESPEC §16.6 (corregida): solo las tareas con traza tienen «nombre y código»; los números son calculados.
            "encuadre": f"Semana simulada para mostrar los mecanismos; no es un resultado ni una promesa. De las "
                        f"{s_['cumplidas']} tareas cumplidas, {len(traz_)} tienen nombre y código de por qué partieron "
                        f"({n_r_} por una respuesta, {n_s_} por una reserva). El piloto lo mide contra la línea base de "
                        "la obra (semana 1 solo con cierre).",
            "ppc_semana": f"{s_['ppc']} % = {s_['cumplidas']} de {s_['comprometidas']} compromisos del plan semanal "
                          "cumplidos (lunes a viernes). Es el PPC.",
            "ppc_martes_1930": (lambda f: f"{f['dia']['ppc']} % el martes ({f['dia']['cumplidas']} de "
                                f"{f['dia']['comprometidas']}) y {f['semana']['ppc']} % la semana hasta ese momento "
                                f"({f['semana']['cumplidas']} de {f['semana']['comprometidas']}): lo que muestra la "
                                "pantalla Semana a las 19:30 del martes en la demo.")(ens.fotos["ppc_martes_1930"])
                               if ens.fotos.get("ppc_martes_1930") else None,
            "semanas_anteriores": " · ".join(f"{a['ppc']} %" for a in ant) + ": misma regla (plan semanal; esas "
                                  "semanas no tenían reservas de la bolsa).",
            "trabajo_de_reserva": f"{tr['bolsa']['ejecutadas']} tareas de la bolsa ejecutadas como reserva "
                                  f"({', '.join(x['tarea_id'] for x in tr['bolsa']['tareas'] if x['estado'] == 'cumplida')}): "
                                  "fuera del PPC. " + (lambda n: f"{n} tarea{'s' if n != 1 else ''} del plan "
                                                       f"adelantada{'s' if n != 1 else ''}")(tr['adelantadas']['n'])
                                  + f" ({', '.join(x['tarea_id'] for x in tr['adelantadas']['tareas'])}): "
                                  + ("sí cuenta" if tr['adelantadas']['n'] == 1 else "sí cuentan") + " en el PPC.",
            "hh_protegidas": f"{str(hh['hh']).replace('.', ',')} horas de cuadrilla protegidas por "
                             f"las {hh.get('cubrieron_bloqueada', hh['reservas_aceptadas'])} reservas aceptadas que "
                             "cubrieron una tarea bloqueada (trabajadores × 8 h × min(1, jornadas cubiertas), la misma "
                             "fórmula de horas-hombre de todo el producto, ESPEC §17.6). Reservas aceptadas en total: "
                             f"{hh['reservas_aceptadas']}"
                             + (f" ({', '.join(hh.get('sin_carga') or [])} llenó un día sin carga y no suma horas "
                                "protegidas)" if hh.get("sin_carga") else "") + ".",
            "adelantadas": "Una tarea del plan adelantada como reserva reordena la semana, no suma trabajo: sus horas "
                           "protegidas cuentan el día que la cuadrilla habría perdido, y el hueco que deja en su día "
                           "original se llena con la bolsa de reservas en el corte de las 19:30 (ESPEC §17.7, ver "
                           "bolsa_sin_carga). En el PPC cuenta una sola vez, el día en que se hizo.",
        }
        traz = salida["ppc"]["trazabilidad"]
        n_resp = sum(x["partio_por"] == "respuesta" for x in traz)
        n_res = sum(x["partio_por"] == "reserva" for x in traz)
        salida["ppc"]["que_cifra_es_cual"]["trazabilidad"] = (
            f"De las {s_['cumplidas']} tareas cumplidas del plan, {len(traz)} partieron por una respuesta "
            f"({n_resp}) o una reserva ({n_res}); cada una con su código en ppc.trazabilidad.")
        abiertos = [d for d in p["por_dia"] if d.get("por_cerrar")]
        if abiertos:
            salida["ppc"]["que_cifra_es_cual"]["por_cerrar"] = (
                "; ".join(f"{d.get('dia') or d['fecha']}: {d['por_cerrar']} compromiso"
                          f"{'s' if d['por_cerrar'] != 1 else ''} del plan por cerrar" for d in abiertos)
                + ". El ensayo termina el viernes 18 a las 17:00, antes de ese día: por eso no están en los "
                  f"{s_['comprometidas']} y entran al PPC cuando se cierre esa jornada.")
        salida["causas"] = p["pareto"]
        salida["cambios_programa"] = {"aceptados": sum(f["estado"] == "aceptado" for f in cps),
                                      "propuestos": sum(f["estado"] == "propuesto" for f in cps),
                                      "rechazados": sum(f["estado"] == "rechazado" and not _vencida(f) for f in cps),
                                      "sin_efecto": sum(_vencida(f) for f in cps),
                                      "archivos": ens.fotos.get("archivos_cambios", [])}
        embudos = ens.fotos.get("embudos", {})
        salida["embudos"] = {tid: {"tarea": e["tarea"]["id"], "fecha": e["fecha"], "candidatas": len(e["candidatas"]),
                                   "pasan": e["pasan"], "propuesta": e["propuesta_id"], "siguiente": e["siguiente_id"],
                                   "explicacion": e["explicacion"], "hh_protegidas": e.get("hh_protegidas"),
                                   "descartadas": {c2["id"]: c2["descarte"]["nombre"] + ": " + c2["descarte"]["valor"]
                                                   for c2 in e["candidatas"] if not c2["pasa"]}}
                             for tid, e in embudos.items() if tid in ("T-017", "T-020", "T-023")}
        bolsa = ens.fotos.get("bolsa") or {}
        salida["bolsa"] = {"fecha": bolsa.get("fecha"), "total": bolsa.get("total"), "pasan": bolsa.get("pasan")}
        salida["reparto_martes"] = ens.fotos.get("reparto")
        # §17.7: cuadrillas con menos de media jornada de carga al día siguiente y lo que se les propuso de la bolsa
        bsc = ens.fotos.get("bolsa_sin_carga") or {}
        estado_cp = {f["id"]: f["estado"] for f in cps}
        for dia_, filas_ in bsc.items():
            for x in filas_:
                x["estado"] = estado_cp.get(x.get("cambio")) if x.get("cambio") else None
        salida["bolsa_sin_carga"] = {
            "regla": "En el corte de las 19:30, a la cuadrilla que el plan semanal esperaba en obra y que tiene menos de "
                     "media jornada de carga al día siguiente se le propone trabajo de la bolsa, con la misma regla de la "
                     "reserva. Decide su capataz. Es trabajo de reserva: no entra al PPC.",
            "por_dia": bsc,
            "aceptadas": sum(1 for f_ in bsc.values() for x in f_ if x.get("estado") == "aceptado"),
        }
        try:
            salida["fuentes"] = [{"fuente": f["fuente"], "estado": f["estado"], "ultima": f["ultima"],
                                  "frecuencia": ("semanal" if f["fuente"] in fuentes.SEMANALES else
                                                 "al partir" if f["fuente"] == "receta" else "diaria, por WhatsApp")}
                                 for f in fuentes.frescura(c)]
            salida["stock_sospechoso"] = ens.fotos.get("stock_sospechoso") or [
                a["texto"] for a in fuentes.alertas_stock(c)["alertas"]]
            h = fuentes.homologacion(c)
            salida["homologacion"] = {k: h[k] for k in ("confirmadas", "propuestas", "rechazadas") if k in h}
        except Exception as exc:
            ens.omitidos.append(f"cifras de fuentes: {exc}")
    salida["omitidos"] = ens.omitidos
    return salida


# ================================================================ guion
def _celda(texto):
    return (texto or "").replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def _tabla_mensajes(msgs, corto=False):
    if not msgs:
        return ["_(sin mensajes)_", ""]
    filas = ["| Hora | De | A | Mensaje | Botones |", "|---|---|---|---|---|"]
    for m in msgs:
        texto = m["texto"] or ""
        if corto and len(texto) > 160:
            texto = texto[:157].rstrip() + "…"
        filas.append(f"| {m['hora']} | {_celda(m['de'])} | {_celda(m['a'])} | {_celda(texto)} | "
                     f"{_celda(' · '.join(m['botones']))} |")
    return filas + [""]


def _guion(ens, cifras):
    from . import reserva
    L = ["# Ensayo final por texto · Cancha Lista", "",
         f"Generado el {cifras['generado']} con `python -m agente.ensayo` sobre una base propia "
         "(nunca la de la demo en vivo). Todo es ficticio y se simula por texto: no hay voz ni WhatsApp real. "
         "Las respuestas de bodega y de los capataces sin teléfono salen de `datos/respuestas_simuladas.csv`.", "",
         "Cómo leerlo: cada bloque es un momento del día, con la hora, por qué el agente habla a esa hora y los "
         "mensajes exactos (de quién, a quién, texto y botones). Las personas se nombran por su rol.", ""]
    # cifras clave
    m, ppc = cifras.get("martes") or {}, cifras["ppc"]["semana"]
    L += ["## Cifras clave", "",
          "| Indicador | Valor |", "|---|---|"]
    if m:
        L += [f"| Tareas revisadas el martes (mañana a 5 días hábiles) | {m['tareas_revisadas']} |",
              f"| Liberadas · en riesgo · bloqueadas · por confirmar (martes 19:30) | {m['liberadas']} · "
              f"{m['en_riesgo']} · {m['bloqueadas']} · {m['por_confirmar']} |",
              f"| Restricciones (abiertas / total, martes 19:30) | {m['restricciones']['abiertas']} / "
              f"{m['restricciones']['total']} |"]
    rpd = cifras.get("restricciones_por_dia") or {}
    if cifras.get("relato_martes"):
        L += [f"| El martes, en una frase | {cifras['relato_martes']['texto']} |"]
    for f, d in sorted(rpd.items()):
        L += [f"| Restricciones del {DIAS.get(f, f).split(' ')[0].lower()} (al corte de las 19:30) | "
              + _frase_restricciones(d) + " |"]
    hd = cifras.get("hh_destrabadas") or {}
    if hd:
        L += [f"| HH de cuadrilla destrabadas por respuestas (semana) | {str(hd.get('hh')).replace('.', ',')} "
              f"({hd.get('tareas')} tareas) |"]
    if m:
        L += [
              f"| Mensajes del agente el martes (hasta las {cifras['mensajes']['martes_ultima_hora']}, ya vistos por "
              f"la persona) | {cifras['mensajes']['martes']} |"]
    L += [f"| Escalamientos en la semana | {cifras['escalamientos']} |",
          f"| Reservas propuestas · aceptadas | {cifras['reservas']['propuestas']} · {cifras['reservas']['aceptadas']}"
          + (f" ({cifras['reservas']['sin_efecto']} sin efecto: la tarea que cubría quedó liberada o su día pasó)"
             if cifras['reservas'].get('sin_efecto') else "") + " |",
          f"| HH de cuadrilla protegidas por reservas | {str(cifras['hh_protegidas'].get('hh')).replace('.', ',')} |",
          "| Cuadrillas sin carga al día siguiente (§17.7) | " + (
              "; ".join(f"{x.get('cuadrilla_nombre') or x['cuadrilla']} el {textos_dia(d_)}: {x['propuesta']} "
                        f"({ {'aceptado': 'la tomó su capataz', 'rechazado': 'no la tomó'}.get(x['estado'], 'sin decidir') })"
                        for d_, xs in (cifras.get("bolsa_sin_carga") or {}).get("por_dia", {}).items()
                        for x in xs if x.get("propuesta")) or "ninguna con bolsa que pase") + " |",
          f"| PPC de la semana (compromisos del plan semanal) | {ppc['ppc']} % ({ppc['cumplidas']} de {ppc['comprometidas']}"
          + (f"; {ppc['por_cerrar']} por cerrar" if ppc.get("por_cerrar") else "") + ") |"]
    m1930 = cifras["ppc"].get("martes_1930")
    if m1930:
        L += [f"| PPC en la pantalla Semana, martes 19:30 | martes {m1930['dia']['ppc']} % ({m1930['dia']['cumplidas']} de "
              f"{m1930['dia']['comprometidas']}) · semana {m1930['semana']['ppc']} % ({m1930['semana']['cumplidas']} de "
              f"{m1930['semana']['comprometidas']}) |"]
    tr = cifras["ppc"]["trabajo_de_reserva"]
    L += [f"| PPC de las 3 semanas anteriores (misma regla) | " + " · ".join(f"{a['ppc']} %" for a in cifras['ppc']['anteriores'])
          # factual, sin «sube», «puntos» ni flechas (ESPEC §16.6)
          + (f". Esta semana: {ppc['ppc']} %" if ppc.get('ppc') is not None else "")
          + " |",
          f"| Trabajo de reserva, aparte del PPC | {tr['bolsa']['ejecutadas']} tareas de la bolsa ejecutadas · "
          f"{tr['adelantadas']['n']} tarea{'s' if tr['adelantadas']['n'] != 1 else ''} del plan "
          f"adelantada{'s' if tr['adelantadas']['n'] != 1 else ''} (cuenta{'n' if tr['adelantadas']['n'] != 1 else ''} en el PPC) |",
          f"| Causas de no cumplimiento | " + ", ".join(f"{x['nombre']} {x['n']}" for x in cifras["causas"]) + " |",
          f"| Causa raíz (sigue la cadena de tareas previas) | "
          + ", ".join(f"{x['nombre']} {x['n']}" for x in cifras["ppc"].get("pareto_raiz", [])) + " |",
          f"| De dónde sale cada causa | " + ", ".join(f"{o['texto'].lower()}: {o['n']}"
                                                      for o in cifras["ppc"]["causas_por_origen"]) + " |",
          ""]
    if m:
        L += ["Mensajes del martes por persona: " + ", ".join(f"{k} {v}" for k, v in
                                                              cifras["mensajes"]["martes_por_persona"].items()) + ".", ""]
    # recorrido
    dia_actual = None
    for p in ens.registro:
        if p.get("noop") and not p.get("mensajes"):
            continue                 # respuesta positiva que no hizo falta: no hubo pregunta ese día
        if p["dia"] != dia_actual:
            dia_actual = p["dia"]
            salto = " (salto: resumido)" if p["dia"] == "2026-12-17" else ""
            L += [f"## {DIAS.get(p['dia'], p['dia'])}{salto}", ""]
        L += [f"### {p['hora']} · {p['titulo']}", ""]
        if p["por_que"]:
            L += [f"**Por qué a esta hora:** {p['por_que']}", ""]
        if p.get("error"):
            L += [f"> Omitido: {p['error']}", ""]
        elif p.get("resultado") and not p.get("noop") and p["tipo"] not in ("avanzar", "reiniciar", "entrante"):
            L += [f"_Qué pasó:_ {p['resultado']}", ""]
        if p["tipo"] == "foto_embudos":
            L += ["Cómo se elige la reserva (la misma regla para todas las tareas, sin modelo de lenguaje): candidatas de "
                  f"la misma cuadrilla, primero de su propio plan (adelantables en {reserva.VENTANA_DIAS} días) y después "
                  "de la bolsa de reservas. **Filtros duros**, en orden: "
                  + "; ".join(n for k, n in reserva.FILTROS if k != "ya_asignada")
                  + ". **Orden entre las que pasan**: " + "; ".join(f"{i}) {n}" for i, (_, n) in
                                                                    enumerate(reserva.CRITERIOS, start=1)) + ".", ""]
            for tid in ("T-017", "T-020", "T-023"):
                e = ens.fotos.get("embudos", {}).get(tid)
                if e:
                    L += ["```", reserva.texto_embudo(e), "```", ""]
            b = ens.fotos.get("bolsa") or {}
            if b:
                L += [f"Bolsa de reservas para el {b['fecha']}: pasan {len(b['pasan'])} de {b['total']} "
                      f"({', '.join(b['pasan'])}).", ""]
            continue
        L += _tabla_mensajes(p.get("mensajes", []), corto=not p["detalle"])
        if p.get("acciones"):
            L += ["Línea de tiempo del agente: " + "; ".join(f"{a['hora']} {a['titulo']}" for a in p["acciones"]) + ".",
                  ""]
    # restricciones por día
    if rpd:
        L += ["## Restricciones: qué pasó con cada una al corte de las 19:30", "",
              "El software de planificación anota o detecta la restricción; Cancha Lista sale a buscar a quien la "
              "resuelve. Cada día cuentan las restricciones en juego: las detectadas ese día y las que venían sin "
              "resolver con la tarea todavía por delante. Cada una queda en una sola situación al corte, así que las "
              "situaciones suman las en juego.", "",
              "| Día | En juego (hoy + anteriores) | Liberadas por respuesta | Escaladas | Con reserva | Vencidas | "
              "En seguimiento | Tareas liberadas por una respuesta | HH destrabadas |",
              "|---|---|---|---|---|---|---|---|---|"]
        for f, d in sorted(rpd.items()):
            a = d["al_corte"]
            L += [f"| {DIAS.get(f, f).split(' ')[0]} | {d['en_juego']} ({d['detectadas']} + {d['de_dias_anteriores']}) | "
                  f"{a['liberada_por_respuesta']}"
                  + (f" (+{a['liberada_por_dato']} por dato)" if a.get("liberada_por_dato") else "")
                  + (f" (+{a['liberada_por_orden']} por orden)" if a.get("liberada_por_orden") else "")
                  + f" | {a['escalada']} | {a['con_reserva']} | {a['vencida']} | {a['en_seguimiento']} | "
                  f"{d['tareas_liberadas_por_respuesta']} | {str(d['hh_destrabadas']).replace('.', ',')} |"]
        L += [""]
        for f, d in sorted(rpd.items()):
            det = d["al_corte_detalle"]
            L += [f"**{DIAS.get(f, f)}.**"]
            L += [f"- {x['hora']} · {x['restriccion']} ({x['tipo']}, {x['tarea_id']}): la liberó la respuesta de "
                  f"{x.get('respondio', 'la persona responsable').lower()}." for x in det["liberada_por_respuesta"]]
            L += [f"- {x['hora']} · {x['tarea_id']} queda liberada ({x['como']}; contestó "
                  f"{x['respondio'].lower()}): {str(x['hh']).replace('.', ',')} HH." for x in d["tareas_liberadas_detalle"]]
            for clave, txt in (("con_reserva", "Con reserva"), ("escalada", "Escaladas al jefe de terreno"),
                               ("vencida", "Vencidas (llegó el día de la tarea sin resolverse)"),
                               ("en_seguimiento", "En seguimiento"), ("liberada_por_dato", "Liberadas por un dato"),
                               ("liberada_por_orden", "Liberadas por orden del jefe de terreno")):
                if det.get(clave):
                    L += [f"- {txt}: " + ", ".join(f"{x['tarea_id']} ({x['tipo']}"
                                                   + (", también escalada" if clave == "con_reserva" and x["escalada"]
                                                      else "") + ")" for x in det[clave]) + "."]
            L += [""]
        hd = cifras.get("hh_destrabadas") or {}
        L += [f"HH destrabadas: {next(iter(rpd.values()))['regla_hh']}. En la semana (pantalla Semana): "
              f"{str(hd.get('hh')).replace('.', ',')} HH en {hd.get('tareas')} tareas. {hd.get('redondeo') or ''}".rstrip(), ""]
    # PPC
    L += ["## Last Planner: PPC de la semana", "",
          f"**Regla (ESPEC §15.7):** {cifras['ppc']['regla']}", "",
          "| Día | Compromisos del plan | Cumplidos | No cumplidos | Por cerrar | PPC | Adelantadas (en el PPC) | "
          "Reservas de la bolsa hechas (fuera del PPC) |",
          "|---|---|---|---|---|---|---|---|"]
    for d in cifras["ppc"]["por_dia"]:
        L.append(f"| {d['dia']} | {d['comprometidas']} | {d['cumplidas']} | {d['no_cumplidas']} | "
                 f"{d['por_cerrar']} | {d['ppc'] if d['ppc'] is not None else '—'} | {d.get('adelantadas', 0)} | "
                 f"{d.get('reservas_bolsa_hechas', 0)} |")
    L += ["", "Pareto de causas: " + ", ".join(f"{x['nombre']} {x['n']} ({x['pct']} %)" for x in cifras["causas"])
          + ".", "",
          "Pareto por causa raíz: " + ", ".join(f"{x['nombre']} {x['n']} ({x['pct']} %)"
                                                for x in cifras["ppc"].get("pareto_raiz", [])) + ". "
          + cifras["ppc"].get("pareto_raiz_nota", ""), "",
          "| Tarea no cumplida | Día | Causa | Causa raíz | De dónde sale la causa | Detalle |",
          "|---|---|---|---|---|---|"]
    L += [f"| {x['tarea_id']} | {x['fecha'][8:10]}-12 | {x['causa']} | "
          f"{x.get('causa_raiz') or x['causa']}{' (vía ' + ' → '.join(x['cadena_raiz']) + ')' if x.get('cadena_raiz') else ''} | "
          f"{x['origen_causa_texto']} | {_celda(x['detalle'])} |"
          for x in cifras["ppc"]["no_cumplidas"]]
    L += ["", "En este ensayo, «la dio el capataz en su cierre de jornada» incluye cierres simulados. El miércoles, el "
          "capataz de cielos contesta con botones; los cierres del resto de las cuadrillas ese día, y los del jueves y el "
          "viernes, se simulan con una regla fija (la causa es la restricción abierta, la tarea previa o el chequeo de "
          "la receta que falla ese día), como si el capataz hubiera respondido.",
          "", "**Qué cifra es cuál:**", ""]
    L += [f"- {v}" for v in cifras["ppc"]["que_cifra_es_cual"].values() if v]
    L.append("")
    traz = cifras["ppc"].get("trazabilidad") or []
    if traz:
        L += ["### ¿De dónde salen esos puntos?", "",
              "Tareas del plan cumplidas que partieron gracias a una respuesta o a una reserva:", "",
              "| Día | Tarea | Partió por | Código | Cómo |", "|---|---|---|---|---|"]
        L += [f"| {x['fecha'][8:10]}-12 | {x['tarea_id']} | {x['partio_por']} | {x['codigo'] or '—'} | {_celda(x['como'])} |"
              for x in traz]
        L.append("")
    # cambios
    L += ["## Cambios al programa (propuestos por el agente, decididos por una persona)", ""]
    det = cifras["reservas"]["detalle"]
    if det:
        L += ["| Cambio | Cubre a | Reserva | Para el | Estado | Decidió |", "|---|---|---|---|---|---|"]
        L += [f"| {d['cambio']} | {d['cubre'] or '— (cuadrilla sin carga)'} | {d['reserva']} | {d['fecha']} | "
              f"{d['estado']}{' (' + d['nota'] + ')' if d.get('nota') else ''} | {d['decidio'] or '—'} |"
              for d in det]
        L.append("")
    if cifras["cambios_programa"]["archivos"]:
        L += ["Archivos para la oficina técnica: " + ", ".join(f"`{Path(a).name}`"
                                                               for a in cifras["cambios_programa"]["archivos"])
              + " (CSV para Excel y XML para MS Project). Cancha Lista no escribe en el ERP ni en el programa oficial.",
              ""]
    # fuentes
    if cifras.get("fuentes"):
        L += ["## Fuentes al cierre del ensayo", "",
              "Programa, stock, órdenes de compra y protocolos se cargan una vez por semana, con los archivos que la "
              "obra ya tiene, y están al día si la última carga tiene 8 días o menos (ESPEC §19). Lo que cambia en la "
              "semana llega por WhatsApp.", "",
              "| Fuente | Frecuencia | Estado | Última carga |", "|---|---|---|---|"]
        L += [f"| {f['fuente']} | {f.get('frecuencia', '—')} | {f['estado']} | {f['ultima'] or '—'} |"
              for f in cifras["fuentes"]]
        L.append("")
        if cifras.get("stock_sospechoso"):
            L += ["Stock sospechoso (escenario del martes 17:50): " + " ".join(cifras["stock_sospechoso"]), ""]
    L += ["## Lo que no se pudo ejecutar", ""]
    L += [f"- {o}" for o in ens.omitidos] or ["- Nada: todas las acciones existieron."]
    L.append("")
    return "\n".join(L)


# ================================================================ entrada
def correr(db=None, carpeta=None, simuladas=True):
    """Corre el ensayo y escribe ensayo_final.md y cifras.json en `carpeta` (por defecto demo/). Devuelve las cifras."""
    db = Path(db or RAIZ / ".local" / "ensayo.db")
    db.parent.mkdir(parents=True, exist_ok=True)
    carpeta = Path(carpeta or RAIZ / "demo")
    carpeta.mkdir(parents=True, exist_ok=True)
    os.environ["OBRA_DB"] = str(db)
    os.environ["IA_APAGADA"] = "1"
    if simuladas and os.environ.get("RESPUESTAS_SIMULADAS") == "":
        del os.environ["RESPUESTAS_SIMULADAS"]
    from . import db as dbmod
    original = dbmod.exportar_estado
    # La vista del ensayo va a su propia carpeta: no pisa demo/estado.json de la demo en vivo.
    dbmod.exportar_estado = lambda ruta=None: original(ruta or db.parent / f"{db.stem}_estado.json")
    try:
        ens = Ensayo(carpeta).correr()
        cifras = _cifras(ens)
        texto = _guion(ens, cifras)
    finally:
        dbmod.exportar_estado = original
    if "360" in texto:
        ens.omitidos.append("aviso: el guion contenía «360»; revisar el texto de origen")
    (carpeta / "ensayo_final.md").write_text(texto, encoding="utf-8")
    (carpeta / "cifras.json").write_text(json.dumps(cifras, ensure_ascii=False, indent=1, default=str),
                                         encoding="utf-8")
    return cifras


def main(argv=None):
    p = argparse.ArgumentParser(prog="agente.ensayo", description=__doc__,
                                formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--db", help="base propia del ensayo (por defecto .local/ensayo.db)")
    p.add_argument("--carpeta", help="dónde escribir ensayo_final.md y cifras.json (por defecto demo/)")
    a = p.parse_args(argv)
    cifras = correr(a.db, a.carpeta)
    s = cifras["ppc"]["semana"]
    print(f"Ensayo listo. PPC {s['ppc']} % ({s['cumplidas']}/{s['comprometidas']}). Reservas: "
          f"{cifras['reservas']['propuestas']} propuestas, {cifras['reservas']['aceptadas']} aceptadas. "
          f"HH protegidas: {cifras['hh_protegidas'].get('hh')}. Omitidos: {len(cifras['omitidos'])}.")
    for o in cifras["omitidos"]:
        print("  -", o)


if __name__ == "__main__":
    main()
