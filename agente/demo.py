"""Mando de la demo. Ejemplos:

    python -m agente.demo reiniciar demo        # martes 15, 12:35, sin nada del futuro
    python -m agente.demo avanzar 18:00         # corre la revisión y la verificación con imagen
    python -m agente.demo saltar 19:30          # avanza pasando por cada hito (17:00, 17:45, 18:00, 18:15…)
    python -m agente.demo saltar manana_07:00   # el plan del día siguiente
    python -m agente.demo entrante PER-CAP-TAB --boton "Quedó en estructura"
    python -m agente.demo entrante PER-BOD "No hay nada pedido"
    python -m agente.demo stock MAT-PASTA 60    # cambio en vivo: bodega repone, el agente vuelve a revisar
    python -m agente.demo escenario bodega_no   # escenario rápido (lista en agente.lista.ESCENARIOS_RAPIDOS)
    python -m agente.demo vista                 # escribe demo/estado.json y resume

La vista usa una sola puerta: `ejecutar(accion, datos)` (CONTRATO_VISTA §4).
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta

import config

from . import db, lista, seguimiento
from .db import abrir, ahora, FORMATO


def reiniciar(modo="demo"):
    db.reiniciar(modo)
    return vista()


def _destino(hasta, actual):
    """«18:15» (hoy, o mañana si ya pasó), «manana_07:00», «2026-12-16 07:00»."""
    from . import agenda
    texto = str(hasta).strip().lower().replace("mañana", "manana")
    m = re.fullmatch(r"(manana[_ ])?(\d{1,2}):(\d{2})", texto)
    if m:
        dia = actual.date()
        if m[1]:
            dia = agenda.dia_habil(dia, 1)
        destino = datetime.combine(dia, datetime.min.time()).replace(hour=int(m[2]), minute=int(m[3]))
        if destino < actual and not m[1]:
            destino = datetime.combine(agenda.dia_habil(dia, 1), destino.time())
        return destino
    return datetime.strptime(texto[:16], FORMATO)


def avanzar(hasta):
    db.avanzar_reloj(hasta)
    acciones = seguimiento.al_pasar_el_tiempo()
    db.exportar_estado()
    return acciones


def saltar(hasta):
    """Avanza el reloj pasando por cada hito de la agenda que hay en el camino (no se salta la revisión, el corte
    ni el plan del día). Si la hora ya pasó hoy, va a la de mañana."""
    from . import agenda
    with abrir() as c:
        actual = datetime.strptime(ahora(c), FORMATO)
    destino = _destino(hasta, actual)
    if destino < actual:
        raise ValueError("El reloj no retrocede. Para volver al inicio usa reiniciar.")
    acciones = []
    from canal import simulador
    hitos = list(agenda.hitos_entre(actual, destino))
    i, vuelta = 0, 0
    while vuelta < 500:
        vuelta += 1
        # una respuesta simulada que vence antes del próximo hito se procesa a su hora (18:03, 18:12), como en el
        # ensayo: así la lista de las 18:15 en pantalla y la de WhatsApp son la misma (hallazgo ui_ux R2)
        reloj = datetime.strptime(ahora_texto(), FORMATO)
        sim = simulador.proxima()
        # un reporte del guion (13:05 cielos, 16:30 pintura, 16:45 sanitario) también llega a su hora (MOTOR-C R8)
        from . import guion
        gui = guion.proxima()
        if gui and (sim is None or gui < sim):
            sim = gui
        sig = hitos[i][0] if i < len(hitos) else None
        if sim and reloj < sim <= destino and (sig is None or sim < sig):
            db.avanzar_reloj(sim.strftime(FORMATO))
            acciones.append(("reloj", seguimiento.al_pasar_el_tiempo()))
            continue
        if sig is None:
            break
        db.avanzar_reloj(sig.strftime(FORMATO))
        acciones.append((hitos[i][1], seguimiento.al_pasar_el_tiempo()))
        i += 1
    if destino.strftime(FORMATO) != ahora_texto():
        db.avanzar_reloj(destino.strftime(FORMATO))
        acciones.append(("reloj", seguimiento.al_pasar_el_tiempo()))
    db.exportar_estado()
    return {"ahora": ahora_texto(), "hitos": [a[0] for a in acciones if a[0] != "reloj"]}


def ahora_texto():
    with abrir() as c:
        return ahora(c)


def correr():
    acciones = seguimiento.al_pasar_el_tiempo()
    db.exportar_estado()
    return acciones


def _reevaluar_por_dato(c, persona_id):
    """R4 ui_ux #2 (ESPEC §16.2, §17.2 y §17.8): un dato de stock que entra por el simulador (ERP corregido, conteo
    del operador) no es una respuesta de nadie. Lo que destrabe queda liberado «por dato» (`liberada_como='dato'`),
    no suma «Liberadas por WhatsApp» y el aviso al jefe de terreno dice «cambió un dato», nunca «el bodeguero
    respondió». Después se revisa lo demás (lo que el dato deja corto) y se refresca el desglose (§17.1)."""
    from . import motor
    por_dato = motor.liberar_por_dato(c, actor=persona_id)
    resultado = motor.reevaluar(persona_id, con=c)
    resultado["liberadas"] = list(dict.fromkeys(por_dato + list(resultado.get("liberadas") or [])))
    seguimiento.refrescar_detalles(c)
    return resultado


def stock(material_id, cantidad, persona_id="PER-BOD"):
    """Cambio en vivo: alguien de bodega corrige el stock del ERP. El agente vuelve a correr los chequeos; lo que se
    libere es «por dato» (ver `_reevaluar_por_dato`)."""
    with abrir() as c:
        _material(c, material_id)
        c.execute("UPDATE materiales SET stock=? WHERE id=?", (float(cantidad), material_id))
        db.guardar_ajuste(c, f"erp_base:{material_id}", db.ahora(c))     # el ERP corregido ya trae los consumos
        resultado = _reevaluar_por_dato(c, persona_id)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return resultado


def _material(c, material_id):
    if not c.execute("SELECT 1 FROM materiales WHERE id=?", (material_id,)).fetchone():
        raise ValueError(f"No existe el material {material_id}.")


def conteo(material_id, cantidad, persona_id="PER-BOD"):
    """Conteo físico confirmado por bodega: manda sobre el ERP por 24 horas (ESPEC §3.1)."""
    from . import bitacora, motor, stock as st
    with abrir() as c:
        _material(c, material_id)
        st.registrar_conteo(c, material_id, cantidad, persona_id)
        bitacora.anotar(c, "conteo", f"Conteo físico: {cantidad} de {material_id}", "Manda sobre el ERP por 24 horas.",
                        personas=[persona_id])
        resultado = _reevaluar_por_dato(c, persona_id)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return resultado


def recepcion(material_id, cantidad, persona_id="PER-BOD"):
    """«Llegaron 40 sacos»: cuenta para la revisión aunque el ERP todavía no lo registre."""
    from . import bitacora, motor, stock as st
    with abrir() as c:
        _material(c, material_id)
        st.registrar_recepcion(c, material_id, cantidad, persona_id)
        bitacora.anotar(c, "conteo", f"Llegada por regularizar: {cantidad} de {material_id}",
                        "Cuenta para la revisión de hoy aunque el ERP todavía no la tenga.", personas=[persona_id])
        resultado = motor.reevaluar(persona_id, con=c)
        seguimiento.refrescar_detalles(c)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return resultado


def entrante(persona_id, texto=None, boton=None, mensaje_id=None):
    from canal.entrantes import registrar_entrante
    from .herramientas import ligar_desde, ultimo_rowid
    with abrir() as c:
        desde = ultimo_rowid(c)
    r = registrar_entrante(persona_id, texto, boton, mensaje_id)
    if isinstance(r, dict) and r.get("mensaje_id"):
        with abrir() as c:          # lo que salió por este mensaje queda ligado a él (mensajes.causa_id)
            ligar_desde(c, desde, r["mensaje_id"])
    db.exportar_estado()
    return r


def vista():
    ruta = db.exportar_estado()
    with abrir() as c:
        return {"ahora": ahora(c), "restricciones_abiertas": c.execute(
            "SELECT count(*) FROM restricciones WHERE estado NOT IN ('liberada','vencida')").fetchone()[0],
                "mensajes": c.execute("SELECT count(*) FROM mensajes").fetchone()[0], "archivo": str(ruta)}


def bandeja():
    with abrir() as c:
        nombres = {r[0]: r[1] for r in c.execute("SELECT id, nombre FROM personas")}
        return [f"{m['fecha_hora'][11:16]} {'→' if m['direccion'] == 'saliente' else '←'} {nombres[m['persona_id']]}"
                f" [{m['canal']}] {m['texto']}" + (f"  {json.loads(m['botones'])}" if m["botones"] else "")
                for m in c.execute("SELECT * FROM mensajes ORDER BY id")]


# ---------------------------------------------------------------- reservas y cambios al programa
def _capataz_de(c, tarea_id):
    f = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                  (tarea_id,)).fetchone()
    if not f:
        raise ValueError(f"No existe la tarea {tarea_id}.")
    return f[0]


def _jefe_terreno(c):
    return c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()[0]


def _con_despacho(fn):
    from canal import despachar
    with abrir() as c:
        r = fn(c)
    despachar()
    db.exportar_estado()
    if isinstance(r, dict) and r.get("accion") == "sin_permiso":
        raise PermissionError(r["mensaje"])        # la vista lo muestra como 403; en el plan no quedó nada escrito
    return r


def aceptar_reserva(tarea_id, persona=None, reserva_id=None):
    from . import rondas
    return _con_despacho(lambda c: rondas.aceptar_reserva(c, tarea_id, persona or _capataz_de(c, tarea_id), reserva_id))


def ver_otra_reserva(tarea_id, persona=None):
    from . import rondas
    return _con_despacho(lambda c: rondas.ver_otra(c, tarea_id, persona or _capataz_de(c, tarea_id)))


def rechazar_reserva(tarea_id, persona=None):
    from . import rondas
    return _con_despacho(lambda c: rondas.rechazar_reserva(c, tarea_id, persona or _capataz_de(c, tarea_id)))


def cambiar_reserva(tarea_id, reserva_id, persona=None):
    """El jefe de terreno elige otra reserva, también una ya aceptada (ESPEC §8, §20 y §23.5). Lo hace
    `cambios.cambiar_reserva` (MOTOR-B): la aceptada antes queda sin efecto (nunca dos reservas para la misma cuadrilla
    y día ni dos tareas movidas en el CSV/XML), la nueva queda a nombre del jefe de terreno y el capataz recibe UN aviso.
    R7 menor: si no lo pide el jefe de terreno es un PermissionError (la vista responde 403, no 400)."""
    def hacer(c):
        quien = persona or _jefe_terreno(c)
        rol = c.execute("SELECT rol FROM personas WHERE id=?", (quien,)).fetchone()
        if not rol or rol[0] != "jefe_terreno":   # §21.8: el jefe de obra no acepta ni cambia reservas
            raise PermissionError("Cambiar la reserva lo hace el jefe de terreno.")
        return _cambios().cambiar_reserva(c, tarea_id, reserva_id, quien, avisar=True)
    return _con_despacho(hacer)


def _cambios():
    from . import cambios
    return cambios


def reprogramar(tarea_id, fecha, persona=None, motivo=None):
    return _con_despacho(lambda c: _cambios().reprogramar(c, tarea_id, fecha, persona, motivo))


def aceptar_cambio(cambio_id, persona=None):
    return _con_despacho(lambda c: _cambios().aceptar_cambio(c, cambio_id, persona))


def rechazar_cambio(cambio_id, persona=None):
    return _con_despacho(lambda c: _cambios().rechazar_cambio(c, cambio_id, persona))


def exportar_cambios(formato="csv"):
    with abrir() as c:
        return _cambios().exportar_cambios(c, formato)


# ---------------------------------------------------------------- escenarios rápidos
def _oc_atrasada():
    from . import motor, agenda
    with abrir() as c:
        hoy = c.execute("SELECT substr(ahora_simulado,1,10) FROM obra").fetchone()[0]
        manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
        p = c.execute("SELECT * FROM pedidos WHERE estado!='recibido' ORDER BY fecha_llegada, id LIMIT 1").fetchone()
        if not p:
            raise ValueError("No hay órdenes de compra por llegar.")
        base = datetime.strptime(max(p["fecha_llegada"], manana), "%Y-%m-%d").date()
        nueva = agenda.dia_habil(base, 2).strftime("%Y-%m-%d")
        c.execute("UPDATE pedidos SET fecha_llegada=?, estado='atrasado' WHERE id=?", (nueva, p["id"]))
        from . import bitacora
        from . import avisos, textos
        mat = c.execute("SELECT nombre FROM materiales WHERE id=?", (p["material_id"],)).fetchone()[0]
        bitacora.anotar(c, "reevaluacion", f"El proveedor atrasa la orden de {avisos.material_corto(mat)}: llega el "
                                           f"{textos.nombre_dia(nueva)} {int(nueva[-2:])}",
                        "Lo confirma el bodeguero por WhatsApp (entre una carga semanal de órdenes de compra y la "
                        "siguiente, el cambio llega por quien lo sabe).")
        r = motor.reevaluar("agente", con=c)        # un dato de la orden de compra: libera «por dato», no por respuesta
    from canal import despachar
    despachar()
    db.exportar_estado()
    return {"pedido": p["id"], "nueva_fecha": nueva, **r}


def _falta_cuadrilla():
    from . import motor, agenda
    with abrir() as c:
        hoy = c.execute("SELECT substr(ahora_simulado,1,10) FROM obra").fetchone()[0]
        manana = agenda.dia_habil(hoy, 1).strftime("%Y-%m-%d")
        t = c.execute("""SELECT t.cuadrilla_id, t.fecha_inicio, cu.capataz_id, cu.trabajadores FROM tareas t
                          JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                          WHERE t.fecha_inicio=? AND t.estado NOT IN ('bloqueada','cumplida') AND cu.capataz_id='PER-CAP-CIE'
                          ORDER BY t.holgura_dias, t.id LIMIT 1""", (manana,)).fetchone() or c.execute(
            """SELECT t.cuadrilla_id, t.fecha_inicio, cu.capataz_id, cu.trabajadores FROM tareas t
                JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.fecha_inicio=? AND t.estado NOT IN ('bloqueada','cumplida')
                ORDER BY t.holgura_dias, t.id LIMIT 1""", (manana,)).fetchone()
        if not t:
            raise ValueError("No hay cuadrillas programadas para mañana.")
        c.execute("INSERT OR REPLACE INTO asistencia_cuadrilla(cuadrilla_id, fecha, requeridos, confirmados) VALUES(?,?,?,?)",
                  (t["cuadrilla_id"], t["fecha_inicio"], t["trabajadores"], max(t["trabajadores"] - 1, 0)))
        r = motor.reevaluar(t["capataz_id"], con=c)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return {"cuadrilla": t["cuadrilla_id"], **r}


def _salida_sin_registrar():
    """A bodega le falta un vale de salida (simulación de MOTOR-B). Después de las 18:00 se avisa al tiro; antes,
    la alerta va dentro del mensaje de las 18:00."""
    from . import fuentes
    from canal import despachar
    with abrir() as c:
        r = fuentes.escenario_salida_sin_registrar(c)
        if c.execute("SELECT substr(ahora_simulado,12,5) FROM obra").fetchone()[0] >= config.HORA_REVISION:
            fuentes.avisar_stock_sospechoso(c)
            # R5 datos #1: el aviso pide contar ese material: queda como conteo pedido (antes de las 18:00 lo deja
            # seguimiento._sumar_a_la_revision), así «hay 10 artefactos» se anota a los artefactos
            if (r or {}).get("alerta") and r.get("material_id"):
                clave = f"conteo_pedido:{db.ahora(c)[:10]}:{r['material_id']}"
                if not db.ajuste(c, clave):
                    db.guardar_ajuste(c, clave, "stock sospechoso")
    despachar()
    db.exportar_estado()
    return r


ESCENARIOS = {
    "bodega_no": lambda: entrante("PER-BOD", "No hay nada pedido"),
    "bodega_no_sabe": lambda: entrante("PER-BOD", "No sé"),
    "llega_a_las_10": lambda: entrante("PER-BOD", "Llega mañana a las 10"),
    "salida_sin_registrar": _salida_sin_registrar,
    "conteo_no": lambda: entrante("PER-BOD", "No, hay 20") if _conteo_pendiente() else conteo("MAT-PASTA", 20),
    "llegada": lambda: entrante("PER-BOD", "Llegaron 40 sacos de pasta muro"),
    "stock_repone": lambda: stock("MAT-PASTA", 60),
    "oc_atrasada": _oc_atrasada,
    "falta_cuadrilla": _falta_cuadrilla,
    "subcontrato_si": lambda: entrante("PER-SUB-CAR", "Sí, mañana vamos con la cuadrilla completa"),
    "subcontrato_no": lambda: entrante("PER-SUB-CAR", "No, mañana no vamos"),
    "protocolo_ok": lambda: entrante("PER-OT", "Sí, el protocolo del dormitorio 401 quedó aprobado"),
    "cierre_todo": lambda: entrante("PER-CAP-ELE", "todo listo"),
}


def _conteo_pendiente():
    with abrir() as c:
        return bool(c.execute("SELECT 1 FROM ajustes WHERE clave LIKE ?", (f"conteo_pedido:{ahora(c)[:10]}:%",)).fetchone())


def escenario(id_):
    if id_ not in ESCENARIOS:
        raise ValueError(f"No conozco el escenario «{id_}». Hay: {', '.join(ESCENARIOS)}.")
    return {"escenario": id_, "resultado": ESCENARIOS[id_]()}


# ---------------------------------------------------------------- casos en vivo (ESPEC §22, demo/CASOS_EN_VIVO.md)
# La historia del escenario: el tabique del dormitorio 302 no se terminó (faltó yeso cartón) → mañana no parte el cielo
# del dormitorio 302 (T-017) → reserva TR-05 (cielo del pasillo del piso 4) para la cuadrilla de cielos. Las personas
# «en vivo» las contesta el presentador desde su teléfono (o el operador desde el panel); el simulador no las contesta.
# Todo lo demás (bodega, oficina técnica, subcontratos, otras cuadrillas) sale del mismo guion del ensayo.
MARTES, MIERCOLES = "2026-12-15", "2026-12-16"
HISTORIA = ("PER-CAP-TAB", "PER-JT", "PER-CAP-CIE")
FRASE_CIERRE = "Terminamos el dormitorio 301 y el baño 302, el dormitorio 302 no por falta de yeso cartón."
HITOS_HISTORIA = [
    {"hora": "17:00", "titulo": "Cierre por audio: el capataz de tabiquería cuenta cómo quedó el día",
     "persona": "PER-CAP-TAB", "decir": [FRASE_CIERRE, "Sí, correcto"]},
    {"hora": "18:30", "titulo": "Revisión de las 18:00: bodega y los demás contestan solos", "persona": None,
     "decir": []},
    {"hora": "19:05", "titulo": "El jefe de terreno decide: acepta la reserva para la cuadrilla de cielos",
     "persona": "PER-JT", "decir": ["¿Qué no parte mañana?", "Acepta la reserva del cielo del dormitorio 302"]},
    {"hora": "manana_07:00", "titulo": "Plan de las 07:00: la cuadrilla de cielos parte con la reserva",
     "persona": "PER-CAP-CIE", "decir": ["Partimos"]},
]
CASOS = {
    # el capataz de cielos queda en vivo desde las 19:05 (antes, el guion lo contesta como en el ensayo)
    "historia": {"titulo": "La historia completa", "personas": ("PER-CAP-TAB", "PER-JT"), "hasta": "16:58"},
    "1": {"titulo": "Cierre por audio (17:00)", "personas": ("PER-CAP-TAB",), "hasta": "17:00"},
    "2": {"titulo": "El jefe de terreno decide (19:05)", "personas": ("PER-JT",), "hasta": "19:05"},
    "3": {"titulo": "Respaldo: una de las cinco preguntas", "personas": ("PER-CAP-TAB", "PER-JT"), "hasta": "17:00"},
}
ALIAS_CASO = {"estrella": "historia", "principal": "historia", "cierre": "1", "jt": "2", "jefe_terreno": "2",
              "respaldo": "3", "preguntas": "3"}
# pasos del guion del ensayo que no son parte de la historia del escenario (ruido en otros teléfonos o solo fotos)
FUERA_DE_LA_HISTORIA = ("reiniciar", "foto_restricciones", "foto_embudos", "escenario_stock")
# lo que en la historia contestan solos, además del guion del ensayo: bodega confirma el pedido de yeso cartón
EXTRA_HISTORIA = [(MARTES, "18:13", "Bodega confirma el pedido de yeso cartón", "responder",
                   {"persona": "PER-BOD", "si_dice": "yeso cartón", "desde": "17:00", "boton": "Sí, se mantiene",
                    "texto": "Sí, se mantiene"}, True)]


def _destino_hito(hora):
    return f"{MIERCOLES} {hora.split('_')[1]}" if hora.startswith("manana_") else f"{MARTES} {hora}"


def en_vivo(con=None):
    """Las personas que en el caso preparado contesta una persona de verdad (teléfono o panel), no el simulador."""
    with abrir(con) as c:
        # También se excluyen del guion los teléfonos vinculados, aunque el caso no los exija.
        return [r[0] for r in c.execute("""
            SELECT substr(clave, 9) FROM ajustes WHERE clave LIKE 'en_vivo:%' AND valor!=''
            UNION SELECT id FROM personas WHERE trim(coalesce(chat_id, ''))!=''
            ORDER BY 1""")]


def _con_boton(c, persona_id, patron):
    """(mensaje, botón) del último mensaje visible de la persona, si trae un botón que calce con el patrón."""
    m = c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' AND COALESCE(canal,'') "
                  "NOT IN ('cola','noche') ORDER BY rowid DESC LIMIT 1", (persona_id,)).fetchone()
    if not m or not m["botones"]:
        return None, None
    boton = next((b for b in json.loads(m["botones"]) if re.match(patron, b, re.I)), None)
    return (m["id"], boton) if boton else (None, None)


def _paso_del_guion(ens, fecha, hora, tipo, args, vivos):
    """Un paso del guion del ensayo (agente/ensayo.py), sin contestar por las personas en vivo."""
    if args.get("persona") in vivos:
        return
    if tipo in ("aceptar_reservas", "partimos", "tomar_bolsa"):
        ens._ir(fecha, hora)
        patron = {"aceptar_reservas": r"(acepto|tomo la reserva)", "partimos": r"partimos$",
                  "tomar_bolsa": r"s[ií], la tomo"}[tipo]
        with abrir() as c:
            caps = [r[0] for r in c.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id")]
        for cap in caps:
            if cap in vivos or cap in args.get("excepto", ()):
                continue
            with abrir() as c:
                mid, boton = _con_boton(c, cap, patron)
            if boton:
                entrante(cap, boton=boton, mensaje_id=mid)
        return
    getattr(ens, tipo)(fecha, hora, args)


def _correr_guion_hasta(destino):
    """Corre el guion del ensayo desde el reloj actual hasta `destino` («2026-12-15 18:30»), como en el ensayo
    (cada hito a su hora, cada respuesta simulada a la suya), sin contestar por las personas en vivo."""
    from . import ensayo
    vivos = set(en_vivo())
    ens = ensayo.Ensayo(db.RAIZ / ".local")
    pasos = list(ensayo._pasos()) + EXTRA_HISTORIA
    pasos.sort(key=lambda x: (x[0], x[1]))                  # orden estable: a igual hora, el guion primero
    inicio = ahora_texto()                                  # lo de esta hora o antes ya corrió
    for (fecha, hora, _titulo, tipo, args, _detalle) in pasos:
        momento = f"{fecha} {hora}"
        if tipo in FUERA_DE_LA_HISTORIA or momento <= inicio:
            continue
        if momento > destino:
            break
        _paso_del_guion(ens, fecha, hora, tipo, dict(args), vivos)
    if ahora_texto() < destino:
        saltar(destino)
    db.exportar_estado()


def preparar_caso(nombre="historia"):
    """Deja la base lista para un caso del escenario. Idempotente: parte siempre de cero (reiniciar demo).

    historia: martes 16:58, sin cierre todavía; en vivo el capataz de tabiquería y el jefe de terreno (sus teléfonos) y
      el capataz de cielos (lo contesta el operador desde el panel). Se avanza con avanzar_momento():
      17:00 → 18:30 → 19:05 → 07:00 del miércoles.
    1: martes 17:00, con la pregunta del cierre abierta en el teléfono del capataz de tabiquería.
    2: martes 19:05: el cierre de tabiquería ya contado («…el del dormitorio 302 no, faltó yeso cartón») y confirmado;
      el jefe de terreno ya recibió la lista corta y decide.
    3: martes 17:00, para una de las cinco preguntas por voz (se contestan igual a cualquier hora)."""
    nombre = ALIAS_CASO.get(str(nombre).strip().lower(), str(nombre).strip().lower())
    if nombre not in CASOS:
        raise ValueError(f"No conozco el caso «{nombre}». Hay: {', '.join(CASOS)}.")
    caso = CASOS[nombre]
    reiniciar("demo")
    from .db import guardar_ajuste
    with abrir() as c:
        for p in caso["personas"]:
            guardar_ajuste(c, f"en_vivo:{p}", "1")
        guardar_ajuste(c, "caso_en_vivo", nombre)
    if nombre == "2":
        _correr_guion_hasta(f"{MARTES} 17:00")
        entrante("PER-CAP-TAB", FRASE_CIERRE)
        with abrir() as c:
            mid, boton = _con_boton(c, "PER-CAP-TAB", r"s[ií], correcto")
        if boton:
            entrante("PER-CAP-TAB", boton=boton, mensaje_id=mid)
    _correr_guion_hasta(f"{MARTES} {caso['hasta']}")
    return estado_caso()


def avanzar_momento():
    """Pasa al hito siguiente de la historia (17:00 → 18:30 → 19:05 → 07:00 del miércoles), con lo que pasa entre
    medio: la revisión de las 18:00, la lista corta, las respuestas simuladas de bodega y los demás, el escalamiento
    y el corte de las 19:30."""
    reloj = ahora_texto()
    siguiente = next((h for h in HITOS_HISTORIA if _destino_hito(h["hora"]) > reloj), None)
    if siguiente is None:
        return {**estado_caso(), "fin": True}
    _correr_guion_hasta(_destino_hito(siguiente["hora"]))
    if siguiente["hora"] == "19:05":
        from .db import ajuste, guardar_ajuste
        with abrir() as c:         # desde aquí la cuadrilla de cielos la contesta el operador desde el panel
            if ajuste(c, "caso_en_vivo") == "historia":
                guardar_ajuste(c, "en_vivo:PER-CAP-CIE", "1")
    return estado_caso()


def estado_caso():
    """Lo que el escenario necesita: el caso, el momento (último hito alcanzado), las personas en vivo y qué decir."""
    from .db import ajuste
    with abrir() as c:
        nombre = ajuste(c, "caso_en_vivo") or None
        reloj = ahora(c)
    hitos, momento, decir = [], None, []
    for h in HITOS_HISTORIA:
        hecho = _destino_hito(h["hora"]) <= reloj
        if hecho:
            momento, decir = h["hora"].replace("manana_", ""), h["decir"]
        hitos.append({**h, "hora": h["hora"].replace("manana_", ""), "alcanzado": hecho})
    sig = next((h for h in hitos if not h["alcanzado"]), None)
    return {"caso": nombre, "titulo": CASOS.get(nombre, {}).get("titulo") if nombre else None,
            "momento": momento or reloj[11:16], "ahora": reloj,
            "personas": list(HISTORIA) if nombre == "historia" else list(CASOS.get(nombre, {}).get("personas", ())),
            "en_vivo": en_vivo(),
            "hitos": hitos, "siguiente": sig["hora"] if sig else None, "decir": decir}


def causa_de(c, mensaje_id):
    """El entrante (MSG-…) o el hito («hito:18:00») que provocó este mensaje saliente (mensajes.causa_id)."""
    f = c.execute("SELECT causa_id FROM mensajes WHERE id=?", (mensaje_id,)).fetchone()
    return f[0] if f else None


def ramas(entrante_id):
    """Todo lo que salió por un mensaje entrante, a cualquier persona: las ramas del pulpo en /escenario."""
    from . import avisos
    with abrir() as c:
        return [{"id": m["id"], "hora": m["fecha_hora"][11:16], "persona_id": m["persona_id"],
                 "rol": avisos.etiqueta(c, m["persona_id"]), "texto": m["texto"],
                 "botones": json.loads(m["botones"]) if m["botones"] else [],
                 "tarea_id": m["tarea_id"], "clave": m["clave"], "canal": m["canal"]}
                for m in c.execute("SELECT * FROM mensajes WHERE causa_id=? AND direccion='saliente' ORDER BY rowid",
                                   (entrante_id,))]


# ---------------------------------------------------------------- una sola puerta para la vista
def ejecutar(accion, datos=None):
    """CONTRATO_VISTA §4. Devuelve un dict JSON-serializable; ValueError con un texto para la persona si no sirve."""
    d = dict(datos or {})

    def dato(*nombres, obligatorio=True):
        for n in nombres:
            if d.get(n) not in (None, ""):
                return d[n]
        if obligatorio:
            raise ValueError(f"Falta el dato «{nombres[0]}».")
        return None

    persona = dato("persona", "persona_id", obligatorio=False)
    if accion == "reiniciar":
        r = reiniciar(dato("modo", obligatorio=False) or "demo")
    elif accion == "avanzar":
        # desde la vista, avanzar nunca se salta un hito: pasa por la revisión, el corte y el plan del día
        r = saltar(dato("hasta", "hito"))
    elif accion == "saltar":
        r = saltar(dato("hito", "hasta"))
    elif accion == "entrante":
        r = entrante(dato("persona", "persona_id"), dato("texto", obligatorio=False), dato("boton", obligatorio=False),
                     dato("mensaje", "mensaje_id", obligatorio=False))
    elif accion == "stock":
        r = stock(dato("material", "material_id"), dato("cantidad"), persona or "PER-BOD")
    elif accion == "conteo":
        r = conteo(dato("material", "material_id"), dato("cantidad"), persona or "PER-BOD")
    elif accion == "recepcion":
        r = recepcion(dato("material", "material_id"), dato("cantidad"), persona or "PER-BOD")
    elif accion == "aceptar_reserva":
        r = aceptar_reserva(dato("tarea_id"), persona, dato("reserva_id", obligatorio=False))
    elif accion == "ver_otra_reserva":
        r = ver_otra_reserva(dato("tarea_id"), persona)
    elif accion == "cambiar_reserva":
        r = cambiar_reserva(dato("tarea_id"), dato("reserva_id"), persona)
    elif accion == "rechazar_reserva":
        r = rechazar_reserva(dato("tarea_id"), persona)
    elif accion == "reprogramar":
        r = reprogramar(dato("tarea_id"), dato("fecha"), persona, dato("motivo", obligatorio=False))
    elif accion == "aceptar_cambio":
        r = aceptar_cambio(dato("cambio_id"), persona)
    elif accion == "rechazar_cambio":
        r = rechazar_cambio(dato("cambio_id"), persona)
    elif accion == "exportar_cambios":
        r = exportar_cambios(dato("formato", obligatorio=False) or "csv")
    elif accion == "escenario":
        r = escenario(dato("id"))
    elif accion == "vista":
        r = vista()
    elif accion == "preparar_caso":
        r = preparar_caso(dato("caso", "nombre", obligatorio=False) or "historia")
    elif accion == "avanzar_momento":
        r = avanzar_momento()
    elif accion == "estado_caso":
        r = estado_caso()
    elif accion == "ramas":
        r = {"ramas": ramas(dato("mensaje", "mensaje_id"))}
    else:
        raise ValueError(f"No conozco la acción «{accion}».")
    return json.loads(json.dumps(r if isinstance(r, dict) else {"resultado": r}, ensure_ascii=False, default=str))


def main(argv=None):
    p = argparse.ArgumentParser(prog="agente.demo", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("reiniciar").add_argument("modo", choices=["demo", "semilla"])
    s.add_parser("avanzar").add_argument("hasta")
    s.add_parser("saltar").add_argument("hasta")
    s.add_parser("correr")
    for nombre in ("stock", "conteo", "recepcion"):
        q = s.add_parser(nombre)
        q.add_argument("material")
        q.add_argument("cantidad")
        q.add_argument("--persona", default="PER-BOD")
    e = s.add_parser("entrante")
    e.add_argument("persona")
    e.add_argument("texto", nargs="?")
    e.add_argument("--boton")
    e.add_argument("--mensaje")
    s.add_parser("escenario").add_argument("id")
    s.add_parser("vista")
    s.add_parser("bandeja")
    s.add_parser("caso", help="prepara un caso del escenario: historia, 1, 2 o 3").add_argument("nombre", nargs="?",
                                                                                               default="historia")
    s.add_parser("momento", help="pasa al hito siguiente de la historia")
    s.add_parser("estado_caso")
    a = p.parse_args(argv)
    if a.cmd == "caso":
        salida = preparar_caso(a.nombre)
    elif a.cmd == "momento":
        salida = avanzar_momento()
    elif a.cmd == "estado_caso":
        salida = estado_caso()
    elif a.cmd == "reiniciar":
        salida = reiniciar(a.modo)
    elif a.cmd == "avanzar":
        salida = avanzar(a.hasta)
    elif a.cmd == "saltar":
        salida = saltar(a.hasta)
    elif a.cmd == "correr":
        salida = correr()
    elif a.cmd in ("stock", "conteo", "recepcion"):
        salida = {"stock": stock, "conteo": conteo, "recepcion": recepcion}[a.cmd](a.material, a.cantidad, a.persona)
    elif a.cmd == "entrante":
        salida = entrante(a.persona, a.texto, a.boton, a.mensaje)
    elif a.cmd == "escenario":
        salida = escenario(a.id)
    elif a.cmd == "bandeja":
        print("\n".join(bandeja()))
        return 0
    else:
        salida = vista()
    print(json.dumps(salida, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
