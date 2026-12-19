"""Lo que pasa después del primer aviso: respuestas, imagen, réplica del capataz, reintentos y escalamiento.

Levantar un bloqueo lo decide una persona. Un dato que falta se convierte en pregunta, no en tarea liberada.
Con una respuesta ambigua el agente repregunta; nunca libera.
"""
import json
import re
from collections import defaultdict
from datetime import timedelta

import config
from . import avisos, textos
from .db import abrir, ahora, ahora_dt, ajuste, fecha_hoy, guardar_ajuste, sumar_dias, FORMATO
from .estados import cambiar_estado
from .herramientas import (actualizar_restriccion, crear_restriccion, describir_reserva, liberar_cola, notificar)
from .motor import (_aviso_de_grupo, _persona_rol, _preguntar_previa, liberar_por_dato, reevaluar, revisar_recetas,
                    revision_de_la_tarde, sincronizar_reportes)

BOTONES_REPLICA = {"TAB-PLA": ("Quedó en estructura", "Ya está cerrado"), "TAB-EST": ("Quedó en estructura", "Ya está cerrado")}
BOTONES_DEFECTO = ("Quedó así", "Ya está hecho")


def botones_de_replica(partida_id):
    return BOTONES_REPLICA.get(partida_id, BOTONES_DEFECTO)


def _grupo(c, r):
    """Las restricciones abiertas del mismo tipo y responsable (y del mismo día, salvo el material). Una restricción
    que viene de un reporte o de la imagen va sola: es de esa tarea."""
    if r.get("origen") not in (None, "revision_plan"):
        return [dict(r)]
    t = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()
    filas = c.execute("""SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                          WHERE r.origen='revision_plan' AND r.estado NOT IN ('liberada','vencida') AND r.tipo=? AND r.responsable_id=?
                          ORDER BY t.fecha_inicio, r.id""", (r["tipo"], r["responsable_id"])).fetchall()
    return [dict(f) for f in filas if r["tipo"] == "material" or f["fecha_inicio"] == t["fecha_inicio"]]


def texto_de_aviso(c, r, reintento=False):
    hoy = fecha_hoy(c)
    rev = revisar_recetas(con=c) if r["tipo"] == "material" else {"material": {}}
    return _aviso_de_grupo(c, hoy, r["tipo"], r["responsable_id"], _grupo(c, r) or [r], rev, reintento)


def _reservas_de(c, tareas):
    return {t: (c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (t,)).fetchone() or [None])[0]
            for t in tareas}


def destino_de_escalamiento(c, r):
    """Siempre el jefe de terreno (ESPEC §15.1): al jefe de obra no se le escribe «por encima» de él. Si la
    restricción es del propio jefe de terreno, no se escala: queda en su lista (ver `es_del_jefe_de_terreno`)."""
    return _persona_rol(c, "jefe_terreno")


def es_del_jefe_de_terreno(c, r, persona=None):
    jt = _persona_rol(c, "jefe_terreno")
    return r["responsable_id"] == jt or persona == jt


def _sin_reserva(c, tarea_id):
    """El mismo resultado de reserva que recibió el capataz (B10): por qué no hay, y si hay tareas chicas que juntas alcanzan."""
    from . import reserva          # dentro de la función: reserva importa de seguimiento
    try:
        # «o si no viene» se leería como si alguien hubiera dicho que no viene: es una opción del jefe de terreno
        texto = reserva.linea_sin_reserva(c, tarea_id).replace("o si no viene.", "o si le avisas que no venga.")
        from . import rondas          # MOTOR-C R8: «si las juntas» solo si cabe algo, con la jornada que le queda
        return rondas.oferta_juntar(c, tarea_id, _sin_no_venga_si_parte(c, tarea_id, texto))
    except Exception:
        return "No hay tarea de reserva para esa cuadrilla."


def _sin_no_venga_si_parte(c, tarea_id, texto):
    """D5 (jefe_terreno R5 #1): no se ofrece «que no venga» si la cuadrilla tiene ese día otra tarea que sí parte."""
    from .reserva import carga_de_cuadrilla
    t = c.execute("SELECT cuadrilla_id, fecha_inicio FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    if not t:
        return texto
    otras = [x for x in carga_de_cuadrilla(c, t[0], t[1])["tareas"] if x["id"] != tarea_id]
    if not otras:
        return texto
    texto = re.sub(r", si reasignas la cuadrilla o si le avisas que no venga\.", " o si reasignas la cuadrilla.", texto)
    return re.sub(r" o si le avisas que no venga\.", ".", texto)


def _sin_opcion_no_venga(texto, tipo, n=1):
    """«Tú decides si la reasignas o si le avisas que no venga.» → sin la opción de avisarle que no venga, que no tiene
    sentido cuando la cuadrilla o el subcontrato acaba de decir que no viene."""
    tarea = "las tareas" if n > 1 else "la tarea"
    opciones = (f"Tú decides si reprogramas {tarea}." if tipo == "subcontrato" else
                f"Tú decides si reasignas a los que van o si reprogramas {tarea}.")
    return re.sub(r"Tú decides si [^.]*?o si le avisas que no venga\.", opciones, texto)


def texto_de_escalamiento(c, r, motivo="sin_respuesta"):
    hoy = fecha_hoy(c)
    jt = destino_de_escalamiento(c, r)
    grupo = _grupo(c, r) or [r]
    nombre_jt = avisos._nombre(c, jt)
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()) for g in grupo]
    reservas = _reservas_de(c, [t["id"] for t in tareas])
    hay = [(t, reservas[t["id"]]) for t in tareas if reservas[t["id"]]]
    reserva_txt = ("De reserva: " + "; ".join(f"para {avisos.descripcion(c, t['id'])}, {avisos.reserva_descripcion(c, rid)}"
                                              for t, rid in hay) + "."
                   if hay else _sin_reserva(c, tareas[0]["id"]))
    if motivo == "niega" and r["tipo"] in ("subcontrato", "mano_obra"):
        # PRESENTACION R5: quien acaba de avisar que no viene no se «avisa que no venga»; quedan las opciones con sentido
        reserva_txt = _sin_opcion_no_venga(reserva_txt, r["tipo"], len(tareas))
    if r["tipo"] == "material" and r.get("origen") == "reporte":
        return _escalamiento_de_reporte(c, r, nombre_jt, motivo, hoy)
    if r["tipo"] == "material":
        from .motor import desglose_texto, materiales_negados
        rev = revisar_recetas(con=c)
        partes = []
        propios = _materiales_de(c, grupo)
        negados = materiales_negados(c, r["responsable_id"])
        # el «no» de bodega vale solo para el material que se le preguntó (hallazgo en vivo B10): el motivo va por material
        propio_r = _materiales_de(c, [r])
        for m, resumen in rev["material"].items():
            if resumen["faltan"] and (not propios or m in propios):
                rango = (f"de {textos.nombre_dia(resumen['desde'])} a {textos.nombre_dia(resumen['hasta'])}"
                         if resumen["desde"] != resumen["hasta"] else f"el {textos.nombre_dia(resumen['desde'])}")
                # en_vivo R4 M6: lo que bodega contestó ahora manda sobre un «no» de otro día
                if motivo == "no_sabe" and m in propio_r:
                    origen = "bodega no sabe si viene algo en camino"
                elif m in negados or (motivo == "niega" and m in propio_r):
                    origen = "bodega confirma que no hay pedido"
                elif motivo in ("niega", "no_sabe"):
                    origen = "a bodega se lo estoy preguntando"
                else:
                    origen = "bodega no respondió"
                partes.append(f"faltan {_cuantos(resumen, resumen['faltan'])} {rango} ({origen})")
        detalle = ""
        primera = min(grupo, key=lambda g: (c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (g["tarea_id"],))
                                            .fetchone()[0], g["tarea_id"]))
        for m in (propio_r or propios):
            d = (rev.get("desglose") or {}).get(primera["tarea_id"], {}).get(m)
            if d and (primera["tarea_id"], "material") in {(h["tarea_id"], h["tipo"]) for h in rev["restricciones"]}:
                unidad = c.execute("SELECT unidad FROM materiales WHERE id=?", (m,)).fetchone()[0]
                detalle = " " + desglose_texto(d, avisos.plural_unidad(unidad), "frase")
                break
        return (f"{nombre_jt}: {'; '.join(partes) or 'falta material'}.{detalle} Yo no compro: queda en tus manos.")
    responsable = avisos.quien(c, r["responsable_id"])
    if r["tipo"] == "subcontrato":
        # en_vivo R4 M7: al jefe de terreno se le nombra el subcontrato por su rol («el subcontrato de carpintería»)
        empresa = avisos.quien(c, r["responsable_id"])
        if motivo == "niega":
            return (f"{nombre_jt}: {empresa} avisa que {textos.para(tareas[0]['fecha_inicio'], hoy)} no viene: "
                    f"{avisos.trabajos(c, tareas)}. {reserva_txt}")
        if motivo == "no_sabe":
            return (f"{nombre_jt}: {empresa} no sabe si viene {textos.para(tareas[0]['fecha_inicio'], hoy)}: "
                    f"{avisos.trabajos(c, tareas)}. Sigue en riesgo hasta las 19:30. {reserva_txt}")
        return (f"{nombre_jt}: {responsable} no confirmó {textos.para(tareas[0]['fecha_inicio'], hoy)}: "
                f"{avisos.trabajos(c, tareas)}. {reserva_txt}")
    if motivo == "no_sabe":
        return (f"{nombre_jt}: {responsable} no sabe si se resuelve a tiempo "
                + avisos.de(f"lo de {avisos.descripcion(c, r['tarea_id'])}") + f": {_razon(c, r)}. "
                f"Sigue en riesgo hasta las 19:30. {reserva_txt}")
    if r["responsable_id"] == jt:          # es suyo: no se le dice que «no respondió», se le recuerda qué vence
        return (f"{nombre_jt}: lo tuyo sigue abierto, {avisos.descripcion(c, r['tarea_id'])} "
                f"{textos.para(tareas[0]['fecha_inicio'], hoy)}: {_razon(c, r)}. Vence hoy a las 19:30. {reserva_txt}")
    if motivo == "sin_respuesta":
        return (f"{nombre_jt}: {responsable} no respondió sobre {avisos.descripcion(c, r['tarea_id'])}: {_razon(c, r)}. "
                f"{reserva_txt}")
    return (f"{nombre_jt}: {responsable} respondió que no. {avisos.descripcion(c, r['tarea_id']).capitalize()} "
            f"{textos.para(tareas[0]['fecha_inicio'], hoy)}: {_razon(c, r)}. {reserva_txt}")


def _cuantos(m, n):
    """«120 planchas de yeso cartón», nunca «120 planchas de plancha de yeso cartón» (stock.cuantos, R8c)."""
    from .stock import cuantos
    return cuantos(m, float(n))


def _materiales_de(c, grupo):
    """Los materiales de estas restricciones (no todos los que faltan en la obra)."""
    salida = set()
    for g in grupo:
        for m in c.execute("SELECT id, nombre FROM materiales").fetchall():
            if (g["detalle"] or "").startswith(m["nombre"]) or f"de {m['nombre']}:" in (g["detalle"] or ""):
                salida.add(m["id"])
    return salida


def _dia_y_hora_escritos(c, persona, hoy):
    """(fecha, hora) del último mensaje escrito por la persona, si dijo una hora («llega mañana a las 10»)."""
    f = c.execute("SELECT texto, botones FROM mensajes WHERE persona_id=? AND direccion='entrante' "
                  "ORDER BY id DESC LIMIT 1", (persona,)).fetchone()          # solo el mensaje que se está contestando
    if not f or not f[0] or f[1]:
        return None, None
    from canal.conversacion import interpretar_respuesta
    leido = interpretar_respuesta(f[0], None, hoy)
    if not leido.get("hora"):
        return None, None
    return fecha_escrita(f[0], hoy, leido.get("fecha")), leido.get("hora")


def _ultimo_escrito(c, persona):
    """El texto del último mensaje escrito (no botón) de la persona, o ""."""
    f = c.execute("SELECT texto, botones FROM mensajes WHERE persona_id=? AND direccion='entrante' "
                  "ORDER BY id DESC LIMIT 1", (persona,)).fetchone()
    return f[0] if f and f[0] and not f[1] else ""


def fecha_escrita(texto, hoy, leida=None):
    """R5 en_vivo #11: «pasado mañana» es hoy + 2 días, no mañana (el lector general lo tomaba como «mañana»)."""
    from voz.extraer import plano
    if re.search(r"\bpasado\s+manana\b", plano(texto or "")):
        return sumar_dias(hoy, 2)
    return leida


def _pedido_de_reporte(c, r):
    """El material y el pedido de los que habla una restricción de reporte («faltó yeso cartón… PED-01»)."""
    for m in c.execute("SELECT * FROM materiales").fetchall():
        if f"de {m['nombre']}:" in (r["detalle"] or ""):
            ped = c.execute("SELECT * FROM pedidos WHERE material_id=? AND estado!='recibido' ORDER BY fecha_llegada LIMIT 1",
                            (m["id"],)).fetchone()
            return dict(m), (dict(ped) if ped else None)
    return None, None


def _escalamiento_de_reporte(c, r, nombre_jt, motivo, hoy):
    m, ped = _pedido_de_reporte(c, r)
    desc = avisos.descripcion(c, r["tarea_id"])
    if not m:
        return f"{nombre_jt}: {desc} sigue sin material y bodega no lo resuelve. Yo no compro: queda en tus manos."
    nombre = avisos.material_corto(m["nombre"])
    if ped and motivo == "niega":
        return (f"{nombre_jt}: bodega dice que el pedido {ped['id']} ({_cuantos(m, ped['cantidad'])} "
                f"para {textos.cuando(ped['fecha_llegada'], hoy)}) no se mantiene. {desc[:1].upper() + desc[1:]} sigue sin "
                f"{nombre}. Yo no compro: queda en tus manos.")
    if motivo == "niega":
        return (f"{nombre_jt}: bodega confirma que no viene {nombre} en camino; {desc} sigue sin material. "
                "Yo no compro: queda en tus manos.")
    if motivo == "no_sabe":
        return (f"{nombre_jt}: bodega no sabe si se mantiene lo de {nombre} para {desc}. Sigue en riesgo hasta las 19:30.")
    return f"{nombre_jt}: bodega no respondió sobre {nombre} para {desc}."


def _razon(c, r):
    """El detalle de la restricción en palabras de obra: «depende del tabique del baño 302 (T-009), declarado al 50 %»."""
    detalle = (r["detalle"] or "").strip().rstrip(".").replace(": ", ", ")
    if r["tipo"] == "tarea_previa":
        m = re.search(r"\b(T-\d+)\b", detalle)
        previa = c.execute("SELECT estado FROM tareas WHERE id=?", (m.group(1),)).fetchone() if m else None
        if previa:
            pid = m.group(1)
            pct = re.search(r"declarada al (\d+) %", detalle)
            que = avisos.descripcion(c, pid)
            # R9 menor: el estado real de la tarea previa, concordado («el tabique… que está bloqueado»); antes decía
            # «que está bloqueada» aunque la previa estuviera en ejecución
            o = "a" if re.match(r"las? ", que.lower()) else "o"
            estado = f"que se declaró al {pct.group(1)} %" if pct else {
                "bloqueada": f"que está bloquead{o}", "en_riesgo": "que está en riesgo",
                "en_ejecucion": "que está en ejecución", "cumplida": f"que ya está terminad{o}",
                "desviada": "que no se terminó"}.get(previa["estado"], "que todavía no se termina")
            return avisos.de(f"depende de {que} ({pid}), {estado}")
    return detalle[:1].lower() + detalle[1:] if detalle[:2] != detalle[:2].upper() else detalle


def _aviso_reservas(c, tareas_con_reserva, hoy):
    """Un mensaje por capataz con las reservas de sus tareas frenadas."""
    por_capataz = defaultdict(list)
    for t in tareas_con_reserva:
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (t["id"],)).fetchone()[0]
        por_capataz[cap].append(t)
    for cap, ts in por_capataz.items():
        partes = []
        for t in ts:
            rid = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (t["id"],)).fetchone()
            if not rid:
                continue
            falta = _material_de(c, t)
            partes.append(f"{textos.cuando(t['fecha_inicio'], hoy)} no hay {falta} para {avisos.descripcion(c, t['id'])}: "
                          f"{avisos.de_reserva(c, rid[0])}")
        if partes:
            notificar(cap, f"{avisos._nombre(c, cap)}: " + "; ".join(partes) + ". A las 19:30 te confirmo qué parte "
                                                                               "y ahí decides con un botón.",
                      tarea_id=ts[0]["id"], clave=f"reservas:{cap}:{'-'.join(t['id'] for t in ts)}", con=c)


def _material_de(c, tarea):
    fila = c.execute("SELECT detalle FROM restricciones WHERE tarea_id=? AND tipo='material' AND estado NOT IN ('liberada','vencida')",
                     (tarea["id"],)).fetchone()
    if not fila:
        return "lo que se necesita"
    m = c.execute("SELECT nombre FROM materiales WHERE ?||'' LIKE nombre||'%'", (fila[0],)).fetchone()
    return avisos.material_corto(m[0]) if m else "el material"


# ---------------------------------------------------------------- respuestas de los responsables
REPREGUNTA = {
    "material": "¿Cuántos llegan y para qué día? Con esos dos datos lo reviso.",
    "subcontrato": "¿Confirman la asistencia? Respóndeme sí o no.",
    "mano_obra": "¿Cuántos trabajadores quedan confirmados?",
    "equipo": "¿Hay uno disponible ese día? Respóndeme sí o no.",
    "protocolo": "¿Quedó aprobado el protocolo? Respóndeme sí o no.",
    "tarea_previa": "¿Cuándo se destraba la tarea previa?",
}
BOTONES_REPREGUNTA = {          # si no se entiende el texto, se repregunta con botones (ESPEC §8, texto libre)
    "material": ["No hay", "No sé"],
    "subcontrato": ["Sí, vienen", "No vienen", "No sé"],
    "mano_obra": ["Van todos", "No sé"],
    "equipo": ["Sí, hay", "No hay", "No sé"],
    "protocolo": ["Sí, aprobado", "No todavía", "No sé"],
    "tarea_previa": ["Sí, la terminamos", "No alcanza", "No sé"],
}
CON_FECHA = ("mano_obra", "subcontrato", "equipo")
CUENTAN = {1: "uno", 2: "los dos", 3: "los tres", 4: "los cuatro", 5: "los cinco"}


def _tarea_de(c, r):
    return dict(c.execute("SELECT t.*, cu.empresa_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                          (r["tarea_id"],)).fetchone())


_LUGAR = re.compile(r"\b(piso|pisos|depto|dpto|departamento|dormitorio|bano|recinto|torre|nivel|block|eje|casa|"
                    r"numero|nro|n)\s*\d+\b")
_UNO = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4}


def cantidad_de_equipo(texto, cantidad=None):
    """R4 en_vivo #7: en «Sí, libero uno del piso 2» se libera 1 andamio, no 2. La cantidad es el número pegado al
    verbo («libero uno», «conseguí 2») o al equipo («2 andamios»); los números después de «piso», «depto» o
    «dormitorio» son lugares, no cantidades. Sin número, 1."""
    if not texto:
        return int(cantidad) if cantidad else 1
    from voz.extraer import plano
    from canal.conversacion import numeros_en_palabras
    t = _LUGAR.sub(" ", numeros_en_palabras(plano(texto)))
    numero = r"(\d+|un|uno|una|dos|tres|cuatro)"
    m = re.search(rf"\b(?:libero|liberamos|libere|liberar|presto|prestamos|paso|pasamos|consegui|conseguimos|"
                  rf"hay|tengo|tenemos|queda|quedan|son|van)\s+(?:los\s+|las\s+|el\s+|la\s+)?{numero}\b", t) or \
        re.search(rf"\b{numero}\s+(?:andamios?|alzaprimas?|equipos?)\b", t)
    if m:
        g = m.group(1)
        return _UNO.get(g) or int(g)
    resto = re.findall(r"\b\d+\b", t)
    return int(resto[0]) if resto else 1


def _texto_de_la_respuesta(c, persona, respuesta):
    """El texto que trajo la respuesta (botón o el último mensaje entrante de esa persona a esta hora)."""
    if respuesta.get("boton"):
        return respuesta["boton"]
    if not persona:
        return None
    f = c.execute("SELECT texto FROM mensajes WHERE direccion='entrante' AND persona_id=? AND fecha_hora=? "
                  "ORDER BY rowid DESC LIMIT 1", (persona, ahora(c))).fetchone()
    return f[0] if f and f[0] else None


def _aplicar_dato(c, r, respuesta, persona=None):
    """Escribe el dato que dio la persona. Devuelve True si había un dato que escribir.

    Una promesa de material («llegan 20 sacos el jueves») queda como pedido «solicitado»: no cuenta hasta que
    bodega lo confirme o llegue. Lo demás (asistencia, protocolo, subcontrato) lo declara quien responde.
    """
    t = _tarea_de(c, r)
    hoy = fecha_hoy(c)
    cantidad, fecha = respuesta.get("cantidad"), respuesta.get("fecha")
    tipo = r["tipo"]
    if tipo == "material":
        if not cantidad or not fecha:
            return False
        m = c.execute("SELECT id FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
        if not m:
            return False
        from .db import siguiente_id
        c.execute("INSERT INTO pedidos(id, material_id, cantidad, fecha_llegada, estado, hora_llegada) "
                  "VALUES(?,?,?,?,'solicitado',?)",
                  (siguiente_id(c, "pedidos", "PED-", 2), m[0], float(cantidad), fecha, respuesta.get("hora")))
        return True
    if tipo == "subcontrato":
        c.execute("UPDATE confirmacion_subcontrato SET estado='confirmado' WHERE empresa_id=? AND fecha=?",
                  (t["empresa_id"], t["fecha_inicio"]))
        return True
    if tipo == "mano_obra":
        a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
        por_dia = {f: n for f, n in (respuesta.get("por_dia") or {}).items() if t["fecha_inicio"] <= f <= t["fecha_fin"]}
        por_dia.setdefault(t["fecha_inicio"], int(cantidad) if cantidad else a["requeridos"])
        if respuesta.get("todos_los_dias"):          # «los dos días vamos los 3»: se anota cada día hábil de la tarea
            from .agenda import es_habil
            f = t["fecha_inicio"]
            while f <= t["fecha_fin"]:
                if es_habil(f):
                    por_dia.setdefault(f, por_dia[t["fecha_inicio"]])
                f = sumar_dias(f, 1)
        for f, n in por_dia.items():          # «van 3 el jueves y 3 el viernes»: se anotan los dos días
            c.execute("INSERT INTO asistencia_cuadrilla(cuadrilla_id, fecha, requeridos, confirmados) VALUES(?,?,?,?) "
                      "ON CONFLICT(cuadrilla_id, fecha) DO UPDATE SET confirmados=excluded.confirmados",
                      (t["cuadrilla_id"], f, a["requeridos"], int(n)))
        respuesta["_fechas_asistencia"] = sorted(por_dia)
        return True
    if tipo == "equipo":
        req = c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='equipo'",
                        (t["partida_id"],)).fetchone()
        texto = _texto_de_la_respuesta(c, persona, respuesta)
        n = cantidad_de_equipo(texto, cantidad)
        c.execute("UPDATE disponibilidad_equipo SET disponibles=? WHERE equipo_id=? AND fecha=?",
                  (n, req[0], t["fecha_inicio"]))
        if texto and persona:
            # la nota de la base ya no dice «los dos están ocupados»: dice lo que respondió quien lo liberó
            c.execute("UPDATE disponibilidad_equipo SET nota=? WHERE equipo_id=? AND fecha=?",
                      (f"{avisos.etiqueta(c, persona)} respondió «{texto.strip()}» ({ahora(c)[11:16]}): "
                       f"{n} disponible{'s' if n != 1 else ''}.", req[0], t["fecha_inicio"]))
        return True
    if tipo == "protocolo":
        req = c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='protocolo'",
                        (t["partida_id"],)).fetchone()
        c.execute("UPDATE protocolos SET estado='aprobado', fecha=? WHERE recinto_id=? AND tipo=?",
                  (hoy, t["recinto_id"], req[0]))
        return True
    return False


def _clave(c, base):
    """Clave de un mensaje que responde a otro: única aunque el reloj simulado no avance entre dos respuestas."""
    return f"{base}:{ahora(c)}:{c.execute('SELECT count(*) FROM mensajes').fetchone()[0]}"


def _pedir_precision(c, r, persona, respuesta, grupo, hoy):
    """Lo que dijo no alcanza para decidir: se vuelve a preguntar, sin liberar nada."""
    t = _tarea_de(c, r)
    texto = REPREGUNTA.get(r["tipo"], "¿Puedes precisarlo?")
    if r["tipo"] == "equipo":          # R10-CONVERSA (m1): la repregunta nombra el equipo y el día, no «¿Hay uno…?»
        eq = c.execute("""SELECT e.nombre FROM receta_requisito rr JOIN equipos e ON e.id=rr.referencia
                           WHERE rr.partida_id=? AND rr.tipo='equipo'""", (t["partida_id"],)).fetchone()
        if eq and t.get("fecha_inicio"):
            texto = (f"¿Hay un {eq[0][:1].lower() + eq[0][1:]} disponible el {textos.nombre_dia(t['fecha_inicio'])}? "
                     "Respóndeme sí o no.")
    fecha = respuesta.get("fecha")
    if r["tipo"] == "material" and fecha and not respuesta.get("cantidad"):
        salida = _falta_cantidad(c, r, persona, respuesta, hoy)    # ya dijo el día: solo falta cuántos
        if salida:
            return salida
    if r["tipo"] == "mano_obra" and fecha and fecha != t["fecha_inicio"]:
        a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
        previo = (f"{textos.cuando(fecha, hoy).capitalize()} ya los tenía confirmados. " if fecha == sumar_dias(hoy, 1) else "")
        dia = textos.nombre_dia(t["fecha_inicio"])
        texto = (f"{previo}Lo que me falta es el {dia}: tengo {a['confirmados']} de {a['requeridos']}. "
                 f"¿Van {CUENTAN.get(a['requeridos'], a['requeridos'])} el {dia}?")
    elif r["tipo"] in CON_FECHA and fecha and fecha != t["fecha_inicio"]:
        texto = f"Lo que me falta es el {textos.nombre_dia(t['fecha_inicio'])}. {texto}"
    notificar(persona, f"{'Gracias, ' + avisos._nombre(c, persona) + '. ' if respuesta.get('fecha') else avisos._nombre(c, persona) + ': '}{texto}",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=BOTONES_REPREGUNTA.get(r["tipo"]),
              clave=_clave(c, f"aclarar:{r['id']}"), con=c)
    return {"accion": "repregunta", "liberadas": []}


def _falta_cantidad(c, r, persona, respuesta, hoy):
    """Bodega dice cuándo llega pero no cuánto («llega mañana a las 10»): se anota el día y la hora, y se pregunta
    solo lo que falta, con el faltante como botón. Nada se libera todavía."""
    m = c.execute("SELECT * FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
    if not m:
        return None
    guardar_ajuste(c, f"llegada_sin_cantidad:{r['id']}", json.dumps({"fecha": respuesta["fecha"], "hora": respuesta.get("hora")}))
    resumen = revisar_recetas(con=c)["material"].get(m["id"]) or {}
    faltan = resumen.get("faltan") or 0
    unidad, nombre = avisos.plural_unidad(m["unidad"]), avisos.material_corto(m["nombre"])
    cuando = textos.cuando(respuesta["fecha"], hoy) + (f" a las {respuesta['hora']}" if respuesta.get("hora") else "")
    sirve = ""
    if respuesta.get("hora") and respuesta["hora"] > config.HORA_LLEGADA_UTIL and resumen.get("desde") == respuesta["fecha"]:
        sirve = (f" Ojo: llegando a esa hora no alcanza para lo que parte el {textos.nombre_dia(respuesta['fecha'])} "
                 "a primera hora.")
    pregunta = f"¿Cuántos {unidad} llegan?" + (f" Faltan {textos.numero(faltan)}." if faltan else "")
    botones = ([f"Llegan los {textos.numero(faltan)}"] if faltan else []) + ["No sé"]
    notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anoté que llega {nombre} {cuando}.{sirve} {pregunta}",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=botones,
              clave=_clave(c, f"aclarar:{r['id']}"), con=c)
    return {"accion": "repregunta", "liberadas": [], "fecha": respuesta["fecha"], "hora": respuesta.get("hora")}


def _falta_fecha(c, r, persona, respuesta):
    """R9 menor (bodega): dice cuántos pero no cuándo («sí, pero llegan 100 no más»). Se anota la cantidad y se pregunta
    solo el día; antes repreguntaba «¿Cuántos llegan y para qué día?» como si no hubiera dicho la cantidad. Nada se
    libera todavía. Si el material ya tiene un pedido abierto, no se adivina: sigue la repregunta de siempre."""
    m = c.execute("SELECT * FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
    if not m or c.execute("SELECT 1 FROM pedidos WHERE material_id=? AND estado!='recibido'", (m["id"],)).fetchone():
        return None
    cantidad = float(respuesta["cantidad"])
    guardar_ajuste(c, f"llegada_sin_fecha:{r['id']}", str(cantidad))
    notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anoté que llegan {_cuantos(m, cantidad)}. "
                       "¿Qué día llegan? No lo cuento hasta saber el día.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=["No sé"],
              clave=_clave(c, f"aclarar:{r['id']}"), con=c)
    return {"accion": "repregunta", "liberadas": [], "cantidad": cantidad}


def _promesa_de_material(c, r, persona, respuesta, grupo, hoy):
    """Bodega promete una cantidad: se calcula cuánto faltaría si se cumple, pero no se libera hasta que llegue."""
    rev = revisar_recetas(con=c)
    prom = revisar_recetas(con=c, prometidos=True)
    m = c.execute("SELECT * FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
    antes, despues = rev["material"][m["id"]], prom["material"][m["id"]]
    pendientes = {(h["tarea_id"], h["tipo"]) for h in prom["restricciones"]}
    cubiertas = []
    for g in grupo:
        if (g["tarea_id"], "material") not in pendientes:
            actualizar_restriccion(c, g["id"], "en_seguimiento")
            cubiertas.append(g["tarea_id"])
    cuando = textos.cuando(respuesta["fecha"], hoy) + (f" a las {respuesta['hora']}" if respuesta.get("hora") else "")
    if cubiertas:
        dias = textos.unir(dict.fromkeys(textos.nombre_dia(c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (t,)).fetchone()[0])
                                         for t in cubiertas))
        resto = (f"; faltan {textos.numero(despues['faltan'])} para {textos.nombre_dia(despues['desde'])}"
                 + (f" y {textos.nombre_dia(despues['hasta'])}" if despues["hasta"] != despues["desde"] else "")
                 if despues["faltan"] else "")
        efecto = f"Con eso alcanza para el {dias}{resto}"
    else:
        efecto = (f"No alcanza para el {textos.nombre_dia(despues['desde'])}: faltan {textos.numero(despues['faltan'])} "
                  f"de {textos.nombre_dia(despues['desde'])} a {textos.nombre_dia(despues['hasta'])}")
    jt = destino_de_escalamiento(c, r)
    notificar(jt, f"{avisos._nombre(c, jt)}: bodega ofrece {_cuantos(m, respuesta['cantidad'])} {cuando}. {efecto}.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"promesa:{r['id']}"), con=c)
    notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anoté {_cuantos(m, respuesta['cantidad'])} {cuando}. "
                       "Queda como promesa hasta que lleguen.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"gracias_promesa:{r['id']}"), con=c)
    return {"accion": "promesa", "cubiertas": cubiertas, "liberadas": []}


def _acuse(c, r, persona, grupo, resultado, hoy):
    """«Gracias, subcontrato de carpintería. Anotado: mañana puertas en… ». Sale a quien contestó, con lo que quedó y lo que sigue pendiente."""
    nombre = avisos._nombre(c, persona)
    t = _tarea_de(c, r)
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()) for g in grupo]
    cuando = textos.cuando(t["fecha_inicio"], hoy)
    tipo = r["tipo"]
    pregunta, dia_abierto = "", None
    if tipo == "subcontrato":
        cuerpo = f"Gracias, {nombre}. Anotado: {cuando} {avisos.trabajos(c, tareas)}."
    elif tipo == "mano_obra":
        a = c.execute("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
        dias, fecha = [(t["fecha_inicio"], a[0])], sumar_dias(t["fecha_inicio"], 1)
        sin_dato = []
        while fecha <= t["fecha_fin"]:
            d = c.execute("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                          (t["cuadrilla_id"], fecha)).fetchone()
            (dias.append((fecha, d[0])) if d else sin_dato.append(fecha))
            fecha = sumar_dias(fecha, 1)
        if len(dias) > 1 and len({n for _, n in dias}) == 1:
            cuerpo = (f"Gracias, {nombre}: anotado, {textos.unir([f'el {textos.nombre_dia(f)}' for f, _ in dias])} "
                      f"van {CUENTAN.get(a[0], a[0])}.")
        elif len(dias) > 1:
            cuerpo = f"Gracias, {nombre}: anotado, " + textos.unir(
                [f"el {textos.nombre_dia(f)} van {CUENTAN.get(n, n) if i == 0 else n}" for i, (f, n) in enumerate(dias)]) + "."
        else:
            cuerpo = f"Gracias, {nombre}: anotado, {cuando} van {CUENTAN.get(a[0], a[0])}."
        for fecha in sin_dato[:1]:
            # queda como pregunta abierta (clave «dia:»): su respuesta anota ese día (ESPEC §15.4)
            pregunta += (f" {avisos.descripcion(c, t['id']).capitalize()} sigue el {textos.nombre_dia(fecha)}: "
                         f"¿también van {CUENTAN.get(a[0], a[0])}?")
            dia_abierto = (fecha, a[0])
    elif tipo == "equipo":
        req = c.execute("SELECT e.nombre FROM receta_requisito rr JOIN equipos e ON e.id=rr.referencia WHERE rr.partida_id=? "
                        "AND rr.tipo='equipo'", (t["partida_id"],)).fetchone()
        cuerpo = f"Anotado el {req[0].lower().split(' de ')[0]} {cuando}."
    elif tipo == "protocolo":
        cuerpo = f"Gracias, {nombre}. Anotado: protocolo del {avisos.lugar(c, t['recinto_id'])} aprobado."
    else:
        cuerpo = f"Gracias, {nombre}. Anotado."
    esperas = [e for g in grupo if (e := avisos.espera(c, g["tarea_id"]))]
    # si quien contestó es el capataz de la tarea, el «Quedó liberada» va en el mismo acuse (reevaluar no le escribe aparte)
    propias = []
    for rid in resultado.get("liberadas") or []:
        x = c.execute("""SELECT r.tarea_id, r.tipo, ta.estado, cu.capataz_id FROM restricciones r JOIN tareas ta ON ta.id=r.tarea_id
                          JOIN cuadrillas cu ON cu.id=ta.cuadrilla_id WHERE r.id=?""", (rid,)).fetchone()
        if x and x["capataz_id"] == persona and x["estado"] == "liberada":
            propias.append((x["tarea_id"], x["tipo"], None))
    libre = []
    if propias:
        texto_lib = avisos.liberacion(c, persona, propias, hoy)
        libre = [texto_lib.split(": ", 1)[1] if texto_lib.startswith(avisos._nombre(c, persona) + ": ") else texto_lib]
    if dia_abierto:
        from .herramientas import pregunta_abierta
        botones = None if pregunta_abierta(c, persona) else ["Van todos", "No sé"]
        notificar(persona, " ".join([cuerpo] + libre + esperas[:1]) + pregunta, tarea_id=r["tarea_id"], restriccion_id=r["id"],
                  botones=botones, clave=_clave(c, f"dia:{r['id']}:{dia_abierto[0]}:{dia_abierto[1]}"), con=c)
        return
    notificar(persona, " ".join([cuerpo] + libre + esperas[:1]) + pregunta, tarea_id=r["tarea_id"], restriccion_id=r["id"],
              clave=_clave(c, f"acuse:{r['id']}"), con=c)


def _subcontrato_por_asistencia(c, persona_id, cuadrilla_id, fechas):
    """Tareas de varios días: si el capataz de una cuadrilla de subcontrato (es gente de esa empresa) confirma que su
    cuadrilla va un día, eso confirma al subcontrato ese día. No se le pregunta aparte al contacto de la empresa.
    Solo llena lo que falta: no pisa un «confirmado» ni un «rechazado» que ya estaba."""
    q = c.execute("SELECT cu.empresa_id, e.tipo FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id WHERE cu.id=?",
                  (cuadrilla_id,)).fetchone()
    p = c.execute("SELECT empresa_id FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not q or q["tipo"] != "subcontrato" or not p or p["empresa_id"] != q["empresa_id"]:
        return []
    hechas = []
    for f in fechas:
        a = c.execute("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (cuadrilla_id, f)).fetchone()
        if not a or not a[0]:
            continue
        previo = c.execute("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=?",
                           (q["empresa_id"], f)).fetchone()
        if previo and previo[0] in ("confirmado", "rechazado"):
            continue
        c.execute("INSERT INTO confirmacion_subcontrato(empresa_id, fecha, estado) VALUES(?,?,'confirmado') "
                  "ON CONFLICT(empresa_id, fecha) DO UPDATE SET estado='confirmado'", (q["empresa_id"], f))
        hechas.append(f)
    return hechas


def responder_asistencia(c, persona_id, pregunta, resp):
    """La respuesta a «¿Cuántos de tu cuadrilla vienen el viernes?» (clave «asistencia:{cuadrilla}:{fecha}:{hoy}»)."""
    _, cua, fecha = (pregunta["clave"] or "").split(":")[:3]
    q = c.execute("SELECT trabajadores FROM cuadrillas WHERE id=?", (cua,)).fetchone()
    a = c.execute("SELECT requeridos FROM asistencia_cuadrilla WHERE cuadrilla_id=? ORDER BY fecha DESC LIMIT 1",
                  (cua,)).fetchone()
    requeridos = a[0] if a else (q[0] if q else 1)
    nombre, dia = avisos._nombre(c, persona_id), textos.nombre_dia(fecha)
    intencion, cantidad = resp.get("intencion"), resp.get("cantidad")
    if fecha in (resp.get("por_dia") or {}):
        cantidad = resp["por_dia"][fecha]
    if cantidad is not None or resp.get("boton") == "Van todos" or intencion == "confirma":
        k = int(cantidad) if cantidad is not None else requeridos
        c.execute("INSERT INTO asistencia_cuadrilla(cuadrilla_id, fecha, requeridos, confirmados) VALUES(?,?,?,?) "
                  "ON CONFLICT(cuadrilla_id, fecha) DO UPDATE SET confirmados=excluded.confirmados",
                  (cua, fecha, requeridos, k))
        _subcontrato_por_asistencia(c, persona_id, cua, [fecha])
        reevaluar(persona_id, con=c)
        texto = f"Gracias, {nombre}: anotado, el {dia} van {CUENTAN.get(k, k)}."
        if k < requeridos:
            texto += f" La cuadrilla pide {requeridos}: le aviso al jefe de terreno si eso frena una tarea."
        notificar(persona_id, texto, clave=_clave(c, f"acuse_asistencia:{cua}"), con=c)
        return {"accion": "anotada", "fecha": fecha, "confirmados": k}
    texto = (f"Anotado que todavía no sabes cuántos van el {dia}." if intencion == "no_sabe" else
             f"No te entendí: ¿cuántos de tu cuadrilla van el {dia}? Escríbeme el número o toca «Van todos».")
    notificar(persona_id, texto, botones=None if intencion == "no_sabe" else ["Van todos", "No sé"],
              clave=_clave(c, f"acuse_asistencia:{cua}" if intencion == "no_sabe" else f"asistencia:{cua}:{fecha}"), con=c)
    return {"accion": "no_sabe" if intencion == "no_sabe" else "repregunta", "fecha": fecha}


def responder_dia(c, persona_id, pregunta, resp):
    """La respuesta a «La cerámica del estar 201 sigue el viernes: ¿también van los tres?» (clave «dia:»).
    Anota ese día en la asistencia de la cuadrilla y vuelve a revisar. Nada se le atribuye a nadie (ESPEC §15.5)."""
    partes = (pregunta["clave"] or "").split(":")
    rid, fecha, base = partes[1], partes[2], int(partes[3]) if len(partes) > 3 and partes[3].isdigit() else None
    r = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (rid,)).fetchone())
    t = _tarea_de(c, r)
    a = c.execute("SELECT requeridos FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                  (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
    requeridos = a[0] if a else (base or 1)
    nombre, dia = avisos._nombre(c, persona_id), textos.nombre_dia(fecha)
    intencion, cantidad = resp.get("intencion"), resp.get("cantidad")
    por_dia = resp.get("por_dia") or {}
    if fecha in por_dia:
        cantidad = por_dia[fecha]
    if resp.get("boton") == "Van todos" or intencion in ("confirma", "parcial"):
        k = int(cantidad) if cantidad else (base or requeridos)
        c.execute("INSERT INTO asistencia_cuadrilla(cuadrilla_id, fecha, requeridos, confirmados) VALUES(?,?,?,?) "
                  "ON CONFLICT(cuadrilla_id, fecha) DO UPDATE SET confirmados=excluded.confirmados",
                  (t["cuadrilla_id"], fecha, requeridos, k))
        _subcontrato_por_asistencia(c, persona_id, t["cuadrilla_id"], [fecha])
        reevaluar(persona_id, con=c)
        texto = f"Gracias, {nombre}: anotado, el {dia} van {CUENTAN.get(k, k)}."
        if k < requeridos:
            texto += f" La cuadrilla pide {requeridos}: ese día queda en riesgo y lo reviso la tarde anterior."
        notificar(persona_id, texto, tarea_id=t["id"], restriccion_id=rid, clave=_clave(c, f"acuse_dia:{rid}"), con=c)
        return {"accion": "anotada", "fecha": fecha, "confirmados": k}
    if intencion == "no_sabe":
        notificar(persona_id, f"Anotado que todavía no sabes cuántos van el {dia}. Te lo pregunto de nuevo la tarde anterior.",
                  tarea_id=t["id"], restriccion_id=rid, clave=_clave(c, f"acuse_dia:{rid}"), con=c)
        return {"accion": "no_sabe", "fecha": fecha}
    texto = (f"Anotado que el {dia} no van todos. ¿Cuántos van? Escríbeme el número." if intencion == "niega" else
             f"No te entendí: ¿el {dia} van {CUENTAN.get(base, base) if base else 'todos'}? Toca «Van todos» o escríbeme cuántos van.")
    notificar(persona_id, texto, tarea_id=t["id"], restriccion_id=rid, botones=["Van todos", "No sé"],
              clave=_clave(c, f"dia:{rid}:{fecha}:{base or ''}"), con=c)
    return {"accion": "repregunta", "fecha": fecha}


def aplicar_respuesta(c, restriccion_id, respuesta, actor=None):
    r = c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone()
    if not r:
        raise ValueError(f"No existe la restricción {restriccion_id}.")
    r = dict(r)
    if r["estado"] in ("liberada", "vencida"):
        return {"accion": "ninguna", "estado": r["estado"]}
    hoy = fecha_hoy(c)
    persona = actor or r["responsable_id"]
    intencion = respuesta.get("intencion") or "ambigua"
    grupo = _grupo(c, r) or [r]
    if r["tipo"] == "material" and r["origen"] == "reporte" and intencion == "confirma" and not respuesta.get("cantidad") \
            and not respuesta.get("fecha"):
        m, ped = _pedido_de_reporte(c, r)
        if ped:          # «sí» a «¿Se mantiene el pedido?»: queda confirmado, sin repreguntar cantidades
            # en_vivo R4 B5: «llega mañana a las 10» o «sí, pero llegan a las 10»: la hora (y el día, si lo dijo)
            # quedan en el pedido. El botón no trae la hora; se lee del mensaje que acaba de escribir.
            fecha_n, hora_n = respuesta.get("fecha"), respuesta.get("hora")
            if not hora_n:
                fecha_n, hora_n = _dia_y_hora_escritos(c, persona, hoy)
            # R5 en_vivo #11: «llega pasado mañana a las 9» cambia también el día (antes solo la hora quedaba)
            fecha_n = fecha_escrita(_ultimo_escrito(c, persona), hoy, fecha_n)
            c.execute("UPDATE pedidos SET estado='confirmado', hora_llegada=COALESCE(?, hora_llegada), "
                      "fecha_llegada=COALESCE(?, fecha_llegada) WHERE id=?", (hora_n, fecha_n, ped["id"]))
            ped = dict(c.execute("SELECT * FROM pedidos WHERE id=?", (ped["id"],)).fetchone())
            actualizar_restriccion(c, r["id"], "en_seguimiento")
            a_las = f" a las {ped['hora_llegada']}" if hora_n and ped.get("hora_llegada") else ""
            notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anotado que se mantiene el pedido {ped['id']} "
                               f"({_cuantos(m, ped['cantidad'])} para {textos.cuando(ped['fecha_llegada'], hoy)}{a_las}). "
                               "Cuando llegue, avísame y lo cuento.",
                      tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse:{r['id']}"), con=c)
            return {"accion": "confirmada", "liberadas": []}
    if r["tipo"] == "material" and respuesta.get("fecha") and not respuesta.get("cantidad"):
        dicho = ajuste(c, f"llegada_sin_fecha:{r['id']}")          # «el jueves» después de «llegan 100 no más»
        if dicho:
            respuesta = {**respuesta, "cantidad": float(dicho)}
            c.execute("DELETE FROM ajustes WHERE clave=?", (f"llegada_sin_fecha:{r['id']}",))
            intencion = "confirma" if intencion == "ambigua" else intencion
    if r["tipo"] == "material" and intencion == "ambigua" and respuesta.get("cantidad") and respuesta.get("fecha"):
        intencion = "confirma"          # R9 menor: «sale el jueves 40» dice cuántos y qué día; no se repregunta
    if r["tipo"] == "material" and intencion in ("confirma", "parcial"):
        respuesta = {**respuesta, "intencion": intencion}
        guardado = ajuste(c, f"llegada_sin_cantidad:{r['id']}")
        if guardado and not respuesta.get("fecha"):          # contesta la cantidad de una llegada que ya tenía fecha
            respuesta = {**respuesta, **{k: v for k, v in json.loads(guardado).items() if v}}
        if respuesta.get("cantidad") and not respuesta.get("fecha"):
            salida = _falta_fecha(c, r, persona, respuesta)            # «sí, pero llegan 100 no más»
            if salida:
                return salida
        if respuesta.get("boton") and not respuesta.get("cantidad"):
            n = re.search(r"(\d+(?:[.,]\d+)?)", respuesta["boton"])
            if n:
                respuesta = {**respuesta, "cantidad": float(n.group(1).replace(",", "."))}
        if respuesta.get("fecha") and not respuesta.get("cantidad"):
            salida = _falta_cantidad(c, r, persona, respuesta, hoy)
            if salida:
                return salida
    if intencion in ("ambigua", "fuera_de_tema"):
        return _pedir_precision(c, r, persona, {**respuesta, "fecha": None} if intencion == "fuera_de_tema" else respuesta,
                                grupo, hoy)
    if intencion == "promesa":
        return _promesa(c, r, persona, hoy)
    if r["tipo"] == "subcontrato" and intencion in ("confirma", "parcial"):
        faltan = _faltan_maestros(c, r, respuesta, intencion)
        if faltan:
            return faltan
    if intencion == "no_sabe":
        return _no_sabe(c, r, persona, grupo, hoy)
    if intencion == "niega" and es_del_jefe_de_terreno(c, r, persona):
        return _niega_el_jefe_de_terreno(c, r, persona, grupo, hoy)
    if intencion == "niega":
        jt = destino_de_escalamiento(c, r)
        from .motor import marcar_definitiva
        for g in grupo:
            actualizar_restriccion(c, g["id"], "escalada")
            marcar_definitiva(c, g["id"], f"{persona} respondió que no")
            if c.execute("SELECT estado FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()[0] != "bloqueada":
                cambiar_estado(c, g["tarea_id"], "bloqueada", f"{avisos.etiqueta(c, persona)} respondió que no", "agente")
        from . import bitacora
        bitacora.anotar(c, "escalamiento", f"Escalé al tiro: {avisos.etiqueta(c, persona).lower()} respondió que no",
                        f"{len(grupo)} tarea{'s' if len(grupo) != 1 else ''} quedan bloqueadas: "
                        + ", ".join(g["tarea_id"] for g in grupo),
                        "Un «no» o un «no sé» escala al tiro, sin esperar el plazo.", [persona, jt])
        notificar(jt, texto_de_escalamiento(c, r, "niega"), tarea_id=r["tarea_id"], restriccion_id=r["id"],
                  clave=f"escalada:{r['tipo']}:{r['responsable_id']}:{hoy}", con=c)
        _aviso_reservas(c, [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone())
                            for g in grupo], hoy)
        notificar(persona, "Gracias, queda anotado que no. Le avisé al jefe de terreno, que decide qué hacer.",
                  tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse_no:{r['id']}"), con=c)
        return {"accion": "escalada", "liberadas": []}
    t = _tarea_de(c, r)
    if t["fecha_inicio"] in (respuesta.get("por_dia") or {}):
        respuesta = {**respuesta, "fecha": t["fecha_inicio"], "cantidad": respuesta["por_dia"][t["fecha_inicio"]]}
    if r["tipo"] in CON_FECHA and respuesta.get("fecha") and respuesta["fecha"] != t["fecha_inicio"]:
        return _pedir_precision(c, r, persona, respuesta, grupo, hoy)
    if r["tipo"] == "tarea_previa" and intencion in ("confirma", "parcial"):
        # «sí, la terminamos»: es una promesa sobre otra tarea; no libera nada hasta que se reporte terminada
        notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anotado que lo terminan antes. Sigue en riesgo hasta "
                           "que me reportes que quedó listo; si no alcanza, va la reserva.",
                  tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse:{r['id']}"), con=c)
        return {"accion": "promesa", "liberadas": []}
    if not _aplicar_dato(c, r, respuesta, persona):
        return _pedir_precision(c, r, persona, {**respuesta, "fecha": None}, grupo, hoy)
    if r["tipo"] == "material":
        return _promesa_de_material(c, r, persona, respuesta, grupo, hoy)
    if r["tipo"] == "mano_obra":
        _subcontrato_por_asistencia(c, persona, _tarea_de(c, r)["cuadrilla_id"], respuesta.get("_fechas_asistencia") or [])
    resultado = reevaluar(persona, con=c)
    refrescar_detalles(c)               # el desglose que queda vigente después de la respuesta (§17.1)
    _acuse(c, r, persona, grupo, resultado, hoy)
    return {"accion": "reevaluada", "liberadas": resultado["liberadas"]}


def _niega_el_jefe_de_terreno(c, r, persona, grupo, hoy):
    """El «no» lo dice el propio jefe de terreno (ESPEC §15.1): no se escala a nadie. Se anota, la tarea no parte y
    queda en su lista."""
    from .motor import marcar_definitiva
    for g in grupo:
        # lo decidió él: no se escala a nadie, así que no queda «escalada» (hallazgo arquitectura R2 M7)
        actualizar_restriccion(c, g["id"], "en_seguimiento")
        marcar_definitiva(c, g["id"], f"{persona} respondió que no")
        if c.execute("SELECT estado FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()[0] != "bloqueada":
            cambiar_estado(c, g["tarea_id"], "bloqueada", f"{avisos.etiqueta(c, persona)} respondió que no", "agente")
    from . import bitacora
    bitacora.anotar(c, "respuesta", f"{avisos.etiqueta(c, persona)} respondió que no",
                    f"{len(grupo)} tarea{'s' if len(grupo) != 1 else ''} no parten: " + ", ".join(g["tarea_id"] for g in grupo),
                    "Lo decide el jefe de terreno: no se escala a nadie.", [persona])
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()) for g in grupo]
    descs = textos.unir([avisos.descripcion(c, t["id"]) for t in tareas])
    reservas = _reservas_de(c, [t["id"] for t in tareas])
    hay = [rid for rid in reservas.values() if rid]
    reserva_txt = (f" De reserva para esa cuadrilla: {textos.unir([avisos.reserva_descripcion(c, x) for x in hay])}."
                   if hay else "")
    que = {"equipo": "no hay equipo", "protocolo": "no se aprueba", "material": "no hay material",
           "subcontrato": "no viene", "mano_obra": "no se completa la cuadrilla"}.get(r["tipo"], "no se resuelve")
    notificar(persona, f"Anotado, {avisos._nombre(c, persona)}: {textos.para(tareas[0]['fecha_inicio'], hoy)} {que}. "
                       f"{descs[:1].upper() + descs[1:]} no {'parten' if len(tareas) > 1 or avisos.es_plural(descs) else 'parte'}; "
                       f"lo dejo en tu lista de lo que no parte.{reserva_txt}",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse_no:{r['id']}"), con=c)
    _aviso_reservas(c, tareas, hoy)
    return {"accion": "anotada", "liberadas": []}


def _promesa(c, r, persona, hoy):
    """«Sí», «se aprueba mañana», «alcanza»: es una promesa, no una aprobación (ESPEC §15.5). Se anota, la tarea sigue
    en riesgo y se pide la confirmación con botones. Si no llega antes del corte de las 19:30, no parte."""
    t = _tarea_de(c, r)
    guardar_ajuste(c, f"promesa:{r['id']}", ahora(c))
    actualizar_restriccion(c, r["id"], "en_seguimiento")
    desc = avisos.descripcion(c, t["id"])
    notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: lo anoto como promesa, todavía no como aprobado. "
                       f"{desc[:1].upper() + desc[1:]} no se cierra hasta que me confirmes que quedó aprobado; si no llega "
                       "antes de las 19:30, mañana no parte. ¿Me avisas cuando quede aprobado?",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=["Sí, aprobado", "No todavía"],
              clave=_clave(c, f"aclarar:{r['id']}"), con=c)
    from . import bitacora
    bitacora.anotar(c, "respuesta", f"{avisos.etiqueta(c, persona)} promete la aprobación",
                    f"{t['id']} sigue en riesgo hasta que confirme «aprobado» (plazo: 19:30).",
                    "Una promesa no es una aprobación: el agente no la da por hecha.", [persona])
    return {"accion": "promesa", "liberadas": []}


def _faltan_maestros(c, r, respuesta, intencion):
    """«Mañana va 1 maestro» cuando la cuadrilla es de 2: no se libera nada y se pregunta por el resto (ESPEC §15.5)."""
    t = _tarea_de(c, r)
    req = c.execute("SELECT trabajadores FROM cuadrillas WHERE id=?", (t["cuadrilla_id"],)).fetchone()[0]
    n = respuesta.get("cantidad")
    if intencion == "parcial" and not n:
        n = None
    elif n is None or n >= req:
        return None
    persona = r["responsable_id"]
    texto = (f"Gracias, {avisos._nombre(c, persona)}: anoto que {'va ' + textos.numero(n) if n else 'no van todos'}"
             f"{'' if not n else (' maestro' if n == 1 else ' maestros')} de {req}. Con menos gente no libero los trabajos. "
             f"¿Va el resto {textos.para(t['fecha_inicio'], fecha_hoy(c))}?")
    notificar(persona, texto, tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=["Sí, vienen", "No vienen", "No sé"],
              clave=_clave(c, f"aclarar:{r['id']}"), con=c)
    guardar_ajuste(c, f"parcial:{r['id']}", str(n or 0))
    return {"accion": "repregunta", "liberadas": []}


def _no_sabe(c, r, persona, grupo, hoy):
    """«No sé»: se escala al tiro al jefe de terreno, igual que un no (ESPEC §5), pero se le dice que no se sabe,
    no que no hay. La tarea queda «en riesgo» hasta el corte de las 19:30: si nadie lo resuelve, ahí se bloquea."""
    jt = destino_de_escalamiento(c, r)
    propio = es_del_jefe_de_terreno(c, r, persona)
    for g in grupo:
        actualizar_restriccion(c, g["id"], "escalada")
        if c.execute("SELECT estado FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()[0] in ("pendiente", "liberada"):
            cambiar_estado(c, g["tarea_id"], "en_riesgo", f"{avisos.etiqueta(c, persona)} no sabe", "agente")
    if propio:          # el jefe de terreno no sabe todavía: queda en su lista, en riesgo hasta el corte
        notificar(persona, f"Anotado, {avisos._nombre(c, persona)}: todavía no lo sabes. "
                           f"{avisos.descripcion(c, r['tarea_id']).capitalize()} queda en riesgo en tu lista hasta el corte "
                           "de las 19:30; si lo resuelves antes, escríbeme y lo actualizo.",
                  tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse_no_sabe:{r['id']}"), con=c)
        return {"accion": "anotada", "liberadas": [], "no_sabe": True}
    from . import bitacora
    bitacora.anotar(c, "escalamiento", f"Escalé al tiro: {avisos.etiqueta(c, persona).lower()} no sabe",
                    f"{len(grupo)} tarea{'s' if len(grupo) != 1 else ''} quedan en riesgo hasta el corte de las 19:30: "
                    + ", ".join(g["tarea_id"] for g in grupo),
                    "Un «no» o un «no sé» escala al tiro, sin esperar el plazo.", [persona, jt])
    notificar(jt, texto_de_escalamiento(c, r, "no_sabe"), tarea_id=r["tarea_id"], restriccion_id=r["id"],
              clave=f"escalada:{r['tipo']}:{r['responsable_id']}:{hoy}", con=c)
    notificar(persona, "Gracias, queda anotado que todavía no lo sabes. Le avisé al jefe de terreno. "
                       "Si te enteras antes de las 19:30, escríbeme y lo actualizo.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=_clave(c, f"acuse_no_sabe:{r['id']}"), con=c)
    return {"accion": "escalada", "liberadas": [], "no_sabe": True}


# ---------------------------------------------------------------- imagen y réplica
def _captura_visible(c, recinto_id):
    return c.execute("SELECT * FROM capturas_360 WHERE recinto_id=? AND fecha_hora<=? AND substr(fecha_hora,1,10)=? "
                     "ORDER BY fecha_hora DESC LIMIT 1", (recinto_id, ahora(c), fecha_hoy(c))).fetchone()


def verificar_declaradas(en_vivo=None):
    """Caso c de la regla de tarea previa: lo declarado hoy al 100 % con sucesora mañana se contrasta con la imagen.

    Con VISION=real (config.py) se llama al modelo con la captura; si no responde a tiempo, vale el resultado guardado."""
    from vision.verificar import verificar_con_imagen
    if en_vivo is None:
        en_vivo = config.VISION in ("real", "en_vivo")
    from canal import despachar
    with abrir() as c:
        rev = revisar_recetas(con=c)
        pares = [(s, p) for s, p in rev["a_verificar"]
                 if _captura_visible(c, c.execute("SELECT recinto_id FROM tareas WHERE id=?", (p,)).fetchone()[0])]
    resultados = []
    for sucesora, previa in pares:
        v = verificar_con_imagen(previa, en_vivo=en_vivo)
        with abrir() as c:
            _tras_verificacion(c, sucesora, previa, v)
        resultados.append(v)
    with abrir() as c:
        for clave, previa in c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'pregunta_diferida:%'").fetchall():
            tarea = clave.split(":", 1)[1]
            _preguntar_previa(c, tarea, previa, fecha_hoy(c))
            c.execute("DELETE FROM ajustes WHERE clave=?", (clave,))
    despachar()
    return resultados


def _tras_verificacion(c, sucesora, previa, v):
    if v["estado"] == "verificada" or (v["estado"] == "no_verificable" and v.get("fuente") != "en_vivo"):
        # la tarea previa quedó resuelta; la sucesora se libera solo si los otros chequeos también pasan
        from .motor import es_definitiva
        abiertas = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida')", (sucesora,)).fetchall()
        otra = bool(abiertas)
        if any(es_definitiva(c, dict(r)) for r in abiertas):
            cambiar_estado(c, sucesora, "bloqueada", f"{previa}: {v['estado']} con imagen; otro chequeo falló", "agente")
            return
        sin_receta = not c.execute("SELECT 1 FROM receta_material rm JOIN tareas t ON t.partida_id=rm.partida_id "
                                   "WHERE t.id=?", (sucesora,)).fetchone()
        if otra:
            cambiar_estado(c, sucesora, "en_riesgo", f"{previa}: {v['estado']} con imagen; queda otro chequeo abierto", "agente")
        elif sin_receta:
            cambiar_estado(c, sucesora, "verificando", f"{previa}: {v['estado']} con imagen; falta la receta de la partida",
                           "agente")
        else:
            cambiar_estado(c, sucesora, "liberada", f"{previa}: {v['estado']} con imagen", "agente")
        return
    p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                       "WHERE t.id=?", (previa,)).fetchone())
    captura = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()
    hora = captura[0][11:16] if captura else "—"
    botones = list(botones_de_replica(p["partida_id"]))
    notificar(p["capataz_id"], avisos.pregunta_imagen(c, p["capataz_id"], previa, hora, _que_se_ve(v)),
              tarea_id=previa, botones=botones, clave=f"replica:{v['verificacion_id']}", con=c)


def _que_se_ve(v):
    return (v.get("observado") or "solo_estructura").replace("_", " ")


_REPLICA_ABIERTA = re.compile(
    r"estructura|\bquedo asi\b|\basi (no mas|nomas|mismo|quedo|esta)\b|\btal cual\b|\babiert|\bfalt|\ba medias\b|"
    r"\bmitad\b|\bno alcan|\bno (lo |la |los |las )?(cerramos|cerraron|cerre|terminamos|terminaron|termine)\b|"
    r"\btodavia no\b|\baun no\b|\bsin (placa|cerrar|terminar)\b|\bincomplet|\bno (esta|estan|quedo|quedaron) "
    r"(cerrad|list|terminad)|^no\b|^(👎|❌)")
_REPLICA_CERRADA = re.compile(
    r"\bcerrad[oa]s?\b|\b(esta|estan|quedo|quedaron) (list|terminad|cerrad)|^(ya )?listo\b|\bterminad[oa]s?\b|"
    r"^ya esta\b|\blo cerramos\b|\bse cerro\b|\bcon placa\b")


def leer_replica(texto, primero, segundo):
    """Lo que el capataz contesta a la imagen (ESPEC §15.5): un botón vale tal cual; en texto libre, la negación o la
    falta («no», «faltó yeso», «a medias», «quedó así») es «en estructura», una afirmación clara de cerrado es
    «cerrado», y todo lo demás (incluido «sí» o «no sé») se repregunta. Nunca se le atribuye algo que no dijo."""
    if texto in (primero, segundo):
        return texto
    from voz.extraer import plano
    from canal.conversacion import NO_SABE
    t = plano(texto or "")
    if not t or any(re.search(p, t) for p in NO_SABE):
        return None
    if _REPLICA_ABIERTA.search(t):
        return primero
    if _REPLICA_CERRADA.search(t):
        return segundo
    return None


def aplicar_replica(c, verificacion_id, persona_id, boton):
    v = c.execute("SELECT * FROM verificaciones WHERE id=?", (verificacion_id,)).fetchone()
    if not v:
        raise ValueError(f"No existe la verificación {verificacion_id}.")
    if v["replica"]:
        return {"accion": "ya_respondida"}
    previa = v["tarea_id"]
    p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                       "WHERE t.id=?", (previa,)).fetchone())
    primero, segundo = botones_de_replica(p["partida_id"])
    leido = leer_replica(boton, primero, segundo)
    if leido is None:          # no queda claro: se repregunta con los dos botones; no se anota nada
        notificar(persona_id, f"{avisos._nombre(c, persona_id)}: no te entendí bien. El {avisos.lugar(c, p['recinto_id'])}, "
                              f"¿quedó en estructura o ya está cerrado?", tarea_id=previa, botones=[primero, segundo],
                  clave=_clave(c, f"replica:{verificacion_id}:aclarar"), con=c)
        guardar_ajuste(c, f"replica_aclarar:{verificacion_id}", ahora(c))
        return {"accion": "repregunta"}
    boton = leido
    c.execute("UPDATE verificaciones SET replica=?, replica_por=?, replica_hora=? WHERE id=?",
              (boton, persona_id, ahora(c), verificacion_id))
    jt = _persona_rol(c, "jefe_terreno")          # todo lo diario va al jefe de terreno (ESPEC §15.1)
    if boton == primero:
        resultado = _bloquear_por_diferencia(
            c, v, p, persona_id, replica_txt=f"lo confirmó {avisos.quien(c, persona_id)} a las {ahora(c)[11:16]}")
    else:
        resultado = {"accion": "sin_confirmar"}
        hora_cap = _hora_captura(c, v)
        notificar(persona_id, f"Anotado, {avisos._nombre(c, persona_id)}: dices que está cerrado. La imagen que tengo es de hoy "
                              f"a las {hora_cap}. Le paso las dos versiones {avisos.quien(c, jt, 'a')}, que decide.",
                  tarea_id=previa, clave=f"replica:{verificacion_id}:capataz", con=c)
        notificar(jt, f"{avisos._nombre(c, jt)}: en la imagen de las {hora_cap} el {avisos.lugar(c, p['recinto_id'])} se ve en "
                      f"estructura, y {avisos.quien(c, persona_id)} dice que ya está cerrado. No bloqueé ni liberé "
                      "lo que depende de eso: lo decides tú (puedes ir a mirar o pedir otra imagen).",
                  tarea_id=previa, clave=f"replica:{verificacion_id}:jefe_terreno", con=c)
    liberar_cola(persona_id, con=c)
    return resultado


def _hora_captura(c, v):
    fila = c.execute("SELECT fecha_hora FROM capturas_360 WHERE id=?", (v["captura_id"],)).fetchone()
    return fila[0][11:16] if fila else "—"


def _hora_declaracion(c, previa):
    fila = c.execute("""SELECT r.fecha_hora FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                         WHERE rt.tarea_id=? ORDER BY r.fecha_hora DESC LIMIT 1""", (previa,)).fetchone()
    return fila[0][11:16] if fila else "—"


def _bloquear_por_diferencia(c, v, p, persona_id, replica_txt):
    """El capataz confirmó la diferencia, o venció su derecho a réplica: se bloquea la tarea sucesora."""
    hoy = fecha_hoy(c)
    previa = p["id"]
    # R10 (pedido de MOTOR-A): si el cierre de hoy la dejó «cumplida», el tablero vuelve a «en ejecución»; el PPC ya la
    # cuenta no cumplida por la imagen (§15.7)
    from . import cierre
    cierre.reabrir_por_diferencia(c, previa)
    jt = _persona_rol(c, "jefe_terreno")          # ESPEC §15.1: la diferencia de imagen va al jefe de terreno
    manana = sumar_dias(hoy, 1)
    sucesoras = [dict(r) for r in c.execute(
        "SELECT t.* FROM dependencias d JOIN tareas t ON t.id=d.tarea_id WHERE d.depende_de=? AND t.fecha_inicio=?",
        (previa, manana))]
    nuevas = []
    for s in sucesoras:
        if c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND origen='verificacion' AND estado NOT IN ('liberada','vencida')",
                     (s["id"],)).fetchone():
            continue
        rid = crear_restriccion(c, s["id"], "tarea_previa",
                                f"{previa} no está terminada: la imagen de las {_hora_captura(c, v)} muestra estructura.",
                                "verificacion", p["capataz_id"], "en_seguimiento")   # ya se le preguntó (§17.3)
        cambiar_estado(c, s["id"], "bloqueada", f"{previa}: diferencia con la imagen", "agente")
        nuevas.append((s, rid))
    rev = revisar_recetas(con=c)
    for tarea, reserva in rev["reservas"].items():
        if reserva:
            c.execute("INSERT OR IGNORE INTO propuestas_reserva(tarea_id, reserva_id, propuesta) VALUES(?,?,?)",
                      (tarea, reserva, ahora(c)))
    for s, rid in nuevas:
        arrastradas = [dict(r) for r in c.execute(
            "SELECT t.* FROM dependencias d JOIN tareas t ON t.id=d.tarea_id WHERE d.depende_de=?", (s["id"],))]
        notificar(jt, avisos.aviso_diferencia(c, jt, previa, s["id"], _hora_declaracion(c, previa),
                                              _hora_captura(c, v), "estructura", avisos.quien(c, p["capataz_id"]),
                                              replica_txt, hoy, arrastradas),
                  tarea_id=s["id"], restriccion_id=rid, clave=f"diferencia:{v['id']}:{s['id']}", con=c)
        reserva = rev["reservas"].get(s["id"]) or (c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?",
                                                              (s["id"],)).fetchone() or [None])[0]
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (s["id"],)).fetchone()[0]
        if reserva:
            motivo = (f"{textos.cuando(s['fecha_inicio'], hoy)} {avisos.segun(avisos.descripcion(c, s['id']), 'no puede', 'no pueden')} partir {avisos.descripcion(c, s['id'])}: "
                      f"{avisos.descripcion(c, previa)} sigue en estructura")
            notificar(cap, avisos.reserva(c, cap, s, reserva, motivo, hoy, describir_extra(c, reserva, s)),
                      tarea_id=s["id"], restriccion_id=rid, clave=f"reserva:{rid}", con=c)
    return {"accion": "bloqueada", "restricciones": [rid for _, rid in nuevas]}


def describir_extra(c, reserva, tarea):
    req = c.execute("SELECT 1 FROM receta_requisito rr JOIN tareas_reserva tr ON tr.partida_id=rr.partida_id "
                    "WHERE tr.id=? AND rr.tipo='equipo'", (reserva,)).fetchone()
    return ", que usa andamio y ese día hay disponible" if req else ""


# ---------------------------------------------------------------- el paso del tiempo
def vencer_restricciones(c, hoy):
    """Cuando pasa el día de la tarea, lo que no se resolvió deja de estar abierto: queda «vencida» (la tarea no partió
    por esa causa), con la hora en `vencida_en`. La causa para el PPC ya quedó en el cierre de ese día (`agente.semana`).
    Si la tarea igual partió o se cumplió, la restricción queda liberada por el dato, no vencida."""
    esquema = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='restricciones'").fetchone()
    if not esquema or "vencida" not in esquema[0]:
        return []                       # base creada con el esquema anterior: se reinicia con el nuevo
    filas = c.execute("""SELECT r.id, r.tarea_id, r.tipo, t.estado AS tarea_estado, t.fecha_inicio
                          FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                          WHERE r.estado NOT IN ('liberada','vencida') AND t.fecha_inicio < ?
                          ORDER BY r.id""", (hoy,)).fetchall()
    vencidas, resueltas = [], []
    for f in filas:
        if f["tarea_estado"] in ("en_ejecucion", "cumplida"):
            actualizar_restriccion(c, f["id"], "liberada", por="agente", como="dato")
            resueltas.append(f["id"])
        else:
            actualizar_restriccion(c, f["id"], "vencida")
            vencidas.append(f["id"])
    if vencidas:
        from . import bitacora
        bitacora.anotar(c, "vencidas", f"{textos.contar(len(vencidas), 'restricción quedó vencida', 'restricciones quedaron vencidas')}: "
                        "pasó el día de la tarea sin resolverse",
                        "; ".join(f"{avisos.descripcion(c, f['tarea_id'])} ({f['tarea_id']}, { {'mano_obra': 'cuadrilla', 'tarea_previa': 'tarea previa'}.get(f['tipo'], f['tipo'])})"
                                  for f in filas if f["id"] in vencidas),
                        "La tarea no partió por esa causa. Deja de estar abierta y la causa queda en el PPC del día.")
    return vencidas + resueltas


RONDAS = ("plan_dia", "partio", "cierre", "frescura", "recordatorio_cierre", "revision", "lista", "corte")
# hasta qué hito tiene sentido correr cada ronda si el reloj saltó por encima (después ya no sirve)
VENTANA = {"plan_dia": ("i", 30), "partio": ("i", 240), "cierre": ("f", 0), "frescura": ("f", 1),
           "recordatorio_cierre": ("f", 0), "revision": ("f", 120), "lista": ("f", 120), "corte": ("f", 120)}
CLAVE_HECHO = {"revision": "revision", "lista": "lista"}


def _vigente(hoy, clave, ahora_):
    from . import agenda
    momento = agenda.hito(hoy, clave)
    if momento is None or ahora_ < momento:
        return False
    base, minutos = VENTANA[clave]
    from datetime import datetime as _dt, timedelta as _td
    ancla = _dt.combine(momento.date(), agenda.tini(hoy) if base == "i" else agenda.tfin(hoy)) + _td(minutes=minutos)
    return ahora_ < ancla or (clave == "revision")


def _ronda(c, clave, hoy, acciones):
    """Corre una ronda de reloj de la agenda (una vez por día)."""
    from . import bitacora, cierre, rondas
    if clave == "plan_dia":
        acciones.append(("plan_dia", rondas.plan_del_dia(c)))
    elif clave == "partio":
        acciones.append(("partio", rondas.partio(c)))
    elif clave == "cierre":
        acciones.append(("cierre", cierre.preguntar(c)))
    elif clave == "recordatorio_cierre":
        acciones.append(("recordatorio_cierre", cierre.recordar(c)))
    elif clave == "frescura":
        # Lo que no llegó a las 17:30 no se manda ahora: se suma como pregunta al mensaje de las 18:00 de esa persona.
        import json
        try:
            from . import fuentes
            r = fuentes.preguntas_1730(c)
        except Exception:
            r = []
        guardar_ajuste(c, f"frescura_preguntas:{hoy}", json.dumps(r, ensure_ascii=False))
        from .stock import etiqueta_carga, ultima_carga
        bases = "; ".join(f"{nombre}: {etiqueta_carga(ultima_carga(c, fuente)) if ultima_carga(c, fuente) else 'sin carga'}"
                          for fuente, nombre in (("programa", "programa"), ("stock", "kárdex de bodega"),
                                                 ("ordenes_compra", "órdenes de compra"), ("protocolos", "protocolos")))
        bitacora.anotar(c, "frescura", "Foto del día: base semanal + lo que llegó hoy por WhatsApp"
                        + (f" · {len(r)} pregunta{'s' if len(r) != 1 else ''} para las 18:00" if r else " · bases al día"),
                        f"Bases semanales ({bases}). En la semana: cierres, llegadas y conteos por WhatsApp."
                        + (" Lo que falta va dentro del mensaje de las 18:00 de su responsable, no en uno nuevo."
                           if r else ""),
                        personas=[x["persona_id"] for x in r])
        acciones.append(("frescura", r))
    elif clave == "revision":
        desde = bitacora.ultimo_mensaje(c)
        # las preguntas del cierre que nadie contestó dejan de bloquear la cola; su tarea previa queda «por confirmar»
        for cap in cierre.capataces(c):
            if cierre.pregunta_de_cierre(c, cap):
                guardar_ajuste(c, f"cierre_estado:{hoy}:{cap}", "sin_cierre")
        r = revision_de_la_tarde(con=c)
        _sumar_a_la_revision(c, hoy)
        for cap in cierre.capataces(c):
            liberar_cola(cap, con=c)
        n, personas = bitacora.mensajes_desde(c, desde)
        estados = dict(c.execute("SELECT estado, count(*) FROM tareas WHERE id IN (%s) GROUP BY estado" % ",".join(
            "?" * len(r["tareas"])), r["tareas"]).fetchall()) if r["tareas"] else {}
        k = textos.contar
        bitacora.anotar(c, "revision", f"Revisé {k(r['tareas_revisadas'], 'tarea', 'tareas')} · "
                                       f"{k(estados.get('liberada', 0), 'liberada', 'liberadas')} · "
                                       f"{estados.get('en_riesgo', 0)} en riesgo · "
                                       f"{k(estados.get('bloqueada', 0), 'bloqueada', 'bloqueadas')} · "
                                       f"{estados.get('verificando', 0)} por confirmar",
                        f"Escribí a {k(len(personas), 'persona', 'personas')} ({k(n, 'mensaje', 'mensajes')}): "
                        + ", ".join(avisos.etiqueta(c, p) for p in personas), personas=personas)
        acciones.append(("revision", r["restricciones_abiertas"]))
    elif clave == "lista":
        from .lista import enviar_lista
        enviar_lista(config.DESTINO_LISTA, con=c)
        acciones.append(("lista", config.DESTINO_LISTA))
    elif clave == "corte":
        acciones.append(("corte", rondas.corte(c)))


def _sumar_a_la_revision(c, hoy):
    """Las preguntas de frescura (17:30) y la alerta de stock sospechoso van dentro del mensaje de las 18:00 de cada
    persona: un solo mensaje por persona y por ronda (ESPEC §4, antispam)."""
    import json
    lineas = defaultdict(list)
    cuadrilla_de = {}
    for x in json.loads(ajuste(c, f"frescura_preguntas:{hoy}") or "[]"):
        lineas[x["persona_id"]].append(x["texto"])
        if x.get("fuente") == "cuadrillas":
            q = c.execute("SELECT id FROM cuadrillas WHERE capataz_id=?", (x["persona_id"],)).fetchone()
            if q:
                from .agenda import dia_habil
                cuadrilla_de[x["persona_id"]] = (q[0], dia_habil(hoy, 1).strftime("%Y-%m-%d"))
    try:
        from . import fuentes
        a = fuentes.alertas_stock(c)
        if a.get("alertas"):
            cuerpo = " ".join(x["texto"] for x in a["alertas"])
            base = ("Revisión de stock: " + cuerpo[:1].lower() + cuerpo[1:]
                    + " Puede ser una salida sin vale o material que se perdió.")
            # R7 menor (jefe_terreno): contar lo hace bodega; a oficina técnica no se le pide contar, se le informa
            for pid in a.get("destinatarios", []):
                rol = (c.execute("SELECT rol FROM personas WHERE id=?", (pid,)).fetchone() or [""])[0]
                lineas[pid].append(base + (" ¿Lo puedes contar y me dices cuántos hay?" if rol == "bodega" else
                                           " Le pedí a bodega que lo cuente; te aviso lo que encuentre."))
            guardar_ajuste(c, f"stock_sospechoso:{hoy}", json.dumps([x.get("material_id") for x in a["alertas"]]))
            # R5 datos #1: el mensaje pide contar ese material («¿Lo pueden contar…?»): queda como conteo pedido, así
            # «hay 10 artefactos» se anota a los artefactos (no al conteo de pasta que también está pendiente)
            for x in a["alertas"]:
                if x.get("material_id") and not ajuste(c, f"conteo_pedido:{hoy}:{x['material_id']}"):
                    guardar_ajuste(c, f"conteo_pedido:{hoy}:{x['material_id']}", "stock sospechoso")
    except Exception:
        pass
    for pid, textos_ in lineas.items():
        m = c.execute("SELECT id, texto FROM mensajes WHERE persona_id=? AND direccion='saliente' AND canal='pendiente' "
                      "AND (clave LIKE ? OR clave LIKE ?) ORDER BY id DESC LIMIT 1",
                      (pid, f"revision:{hoy}:%", f"conteo:{hoy}")).fetchone()
        extra = "\n".join(textos_)
        if m:
            c.execute("UPDATE mensajes SET texto=? WHERE id=?", (m["texto"] + "\n" + extra, m["id"]))
        elif pid in cuadrilla_de and len(textos_) == 1:
            # «¿Cuántos de tu cuadrilla vienen el viernes?» queda como pregunta: su respuesta anota la asistencia
            cua, fecha = cuadrilla_de[pid]
            notificar(pid, extra, clave=f"asistencia:{cua}:{fecha}:{hoy}", con=c)
        else:
            notificar(pid, extra, clave=f"frescura:{hoy}:{pid}", con=c)
    _homologacion_en_la_revision(c, hoy)


HOMOLOGACION_APARTE = False   # coordinador 13:28: apagada; encendida, «no sabría decirte» de oficina técnica rechazaba el código


def _homologacion_en_la_revision(c, hoy):
    """ESPEC §15.11: un código nuevo del ERP se le pregunta una vez a oficina técnica, dentro de su mensaje de las 18:00,
    con los botones «Sí, es el mismo» / «No». La equivalencia la propone el agente (similitud de nombre y unidad);
    la confirma una persona."""
    try:
        from . import fuentes
        q = fuentes.pregunta_homologacion_1800(c)
    except Exception:
        return
    if not q or not q.get("persona_id"):
        return
    m = c.execute("SELECT id, texto, botones FROM mensajes WHERE persona_id=? AND direccion='saliente' AND canal='pendiente' "
                  "AND clave LIKE ? ORDER BY id DESC LIMIT 1", (q["persona_id"], f"revision:{hoy}:%")).fetchone()
    # R5 datos #4 (pedido de MOTOR-B, en espera): el mensaje propio de la homologación se activa con
    # HOMOLOGACION_APARTE = True cuando entrantes lleve «Aprobé el protocolo…» al protocolo y no al código (batería J09)
    if m and not m["botones"] and not (HOMOLOGACION_APARTE and q.get("mensaje_propio")):   # una línea más del mismo mensaje
        c.execute("UPDATE mensajes SET texto=?, botones=? WHERE id=?",
                  (m["texto"] + "\nY " + q["texto"][:1].lower() + q["texto"][1:], json.dumps(q["botones"], ensure_ascii=False),
                   m["id"]))
        guardar_ajuste(c, f"homologacion_msg:{m['id']}", q["homologacion_id"])
    else:
        mid = notificar(q["persona_id"], q["texto"], botones=q["botones"], clave=q["clave"], con=c)
        guardar_ajuste(c, f"homologacion_msg:{mid}", q["homologacion_id"])


def responder_homologacion(c, persona_id, homologacion_id, texto=None, boton=None):
    """La respuesta de oficina técnica al código nuevo. La procesa `fuentes.responder_homologacion` (MOTOR-B: confirma
    o rechaza, saca de cuarentena y contesta); aquí se deja en la bitácora y se recalcula lo afectado."""
    from . import bitacora, fuentes
    r = fuentes.responder_homologacion(c, persona_id, f"homologacion:{homologacion_id}", texto, boton)
    if r.get("accion") in ("homologacion_confirmada", "homologacion_rechazada"):
        aceptada = r["accion"] == "homologacion_confirmada"
        bitacora.anotar(c, "respuesta", f"Oficina técnica {'confirmó' if aceptada else 'rechazó'} la equivalencia "
                                        f"{homologacion_id}",
                        "La propone el agente (similitud de nombre y unidad); la confirma una persona, una sola vez.",
                        None, [persona_id])
        if aceptada and ajuste(c, f"revision:{fecha_hoy(c)}"):
            reevaluar(persona_id, con=c)
    return {"accion": r.get("accion", "homologacion"), "homologacion_id": homologacion_id}


def _semana_si_toca(c, hoy, ahora_, acciones):
    """Viernes 17:00: PPC de la semana a jefe de obra y jefe de terreno (Last Planner)."""
    from . import agenda
    momento = agenda.hito(hoy, "cierre")
    if momento is None or ahora_dt(c).weekday() != 4 or ahora_ < momento or ajuste(c, f"ronda_semana:{hoy}"):
        return
    guardar_ajuste(c, f"ronda_semana:{hoy}", ahora(c))
    try:
        from . import semana
        acciones.append(("semana", semana.enviar_mensaje_viernes(c)))
    except Exception as exc:          # el PPC es de MOTOR-B; si falla, la jornada sigue
        acciones.append(("semana_error", str(exc)))


def al_pasar_el_tiempo():
    """Después de mover el reloj: reportes que ya existen, las rondas de la agenda que tocan (una vez por día),
    réplicas vencidas, y los recordatorios y escalamientos según el plazo de cada restricción (ESPEC §4)."""
    from canal import despachar
    from . import agenda, bitacora
    acciones = []
    with abrir() as c:
        from . import guion          # MOTOR-C R8 (§23.7): los reportes del guion entran por «Entendí… ¿Correcto?»
        for rid in guion.inyectar(c):
            acciones.append(("reporte_guion", rid))
        for rid in sincronizar_reportes(c):
            acciones.append(("reporte", rid))
        hoy = fecha_hoy(c)
        ahora_ = ahora_dt(c)
        vencidas = vencer_restricciones(c, hoy)
        if vencidas:
            acciones.append(("vencidas", vencidas))
        if agenda.es_habil(hoy):
            for clave in RONDAS:
                hecho = f"{CLAVE_HECHO.get(clave, 'ronda_' + clave)}:{hoy}"
                if ajuste(c, hecho) and clave in ("revision",):
                    continue
                if ajuste(c, hecho):
                    continue
                if not _vigente(hoy, clave, ahora_):
                    continue
                if clave == "lista" and not ajuste(c, f"revision:{hoy}"):
                    continue
                if clave != "revision":
                    guardar_ajuste(c, hecho, ahora(c))
                _ronda(c, clave, hoy, acciones)
            _semana_si_toca(c, hoy, ahora_, acciones)
        # ESPEC §17.5 y §17.2: llegadas del reloj y reevaluación con los datos actuales en cada paso
        llegadas = avisar_llegadas(c)
        if llegadas:
            acciones.append(("llegadas", llegadas))
        por_dato = liberar_por_dato(c)
        if por_dato:
            acciones.append(("liberadas_por_dato", por_dato))
        refrescadas = refrescar_detalles(c)          # el desglose vigente, uno solo en vista y mensajes (§17.1)
        if refrescadas:
            acciones.append(("detalle_refrescado", refrescadas))
        # réplica vencida: se bloquea igual, y se dice que no respondió
        for v in c.execute("""SELECT * FROM verificaciones WHERE estado IN ('con_diferencia') AND replica IS NULL""").fetchall():
            if ahora_ - _a_dt(v["creada"]) >= timedelta(minutes=config.REPLICA_MIN):
                p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                   "WHERE t.id=?", (v["tarea_id"],)).fetchone())
                c.execute("UPDATE verificaciones SET replica='sin respuesta', replica_por=NULL, replica_hora=? WHERE id=?",
                          (ahora(c), v["id"]))
                _bloquear_por_diferencia_sin_respuesta(c, v, p)
                acciones.append(("replica_vencida", v["id"]))
        # recordatorio y escalamiento de lo que nadie contestó, según el plazo de cada restricción
        if not agenda.en_silencio(ahora_):
            acciones += _toques(c, hoy, ahora_)
    despachar()
    from canal import simulador
    acciones += [("simulado", m) for m, _ in simulador.avanzar()]
    if any(a[0] == "revision" for a in acciones):
        acciones.append(("verificacion", [v["verificacion_id"] for v in verificar_declaradas()]))
    return acciones


def recibir_pedido_por_dato(c, p, momento):
    """R4 datos_simulados #1: un pedido confirmado cuya hora de llegada ya pasó se da por llegado con una sola regla.
    Queda `recibido` y como recepción «por dato» (sin persona: nadie de bodega lo avisó) a su hora de llegada, así
    que entra al stock esperado desde esa hora y se le restan los consumos cerrados (ESPEC §17.1). Ya no se suma
    como «que llegan»."""
    from .db import siguiente_id
    rid = siguiente_id(c, "recepciones", "REC-")
    c.execute("INSERT INTO recepciones(id, material_id, cantidad, fecha_hora, persona_id, estado) "
              "VALUES(?,?,?,?,NULL,'por_regularizar')", (rid, p["material_id"], float(p["cantidad"]), momento[:16]))
    c.execute("UPDATE pedidos SET estado='recibido' WHERE id=?", (p["id"],))
    guardar_ajuste(c, f"llegada_avisada:{rid}", ahora(c))          # el aviso sale una vez, por el pedido
    guardar_ajuste(c, f"recepcion_por_dato:{rid}", p["id"])
    return rid


def refrescar_detalles(c, rev=None):
    """R4 last_planner #3 y datos_simulados #2 (ESPEC §17.1 y §17.2): el desglose de material es uno solo en la vista
    y en los mensajes. En cada paso del reloj, el detalle de cada restricción de material viva se reescribe con el
    desglose vigente, el mismo que calcula Mañana: así la Lista corta, Persecución, las consultas y las cifras dejan
    de citar el desglose del martes. Devuelve los ids que cambiaron."""
    vivas = c.execute("SELECT id, tarea_id, detalle FROM restricciones WHERE tipo='material' AND origen='revision_plan' "
                      "AND estado NOT IN ('liberada','vencida')").fetchall()
    if not vivas:
        return []
    rev = rev or revisar_recetas(con=c)
    nombres = {m["id"]: m["nombre"] for m in c.execute("SELECT id, nombre FROM materiales")}
    vigentes = defaultdict(list)
    for h in rev["restricciones"]:
        if h["tipo"] == "material" and h.get("material") in nombres:
            vigentes[h["tarea_id"]].append(h)
    cambiadas = []
    for r in vivas:
        for h in vigentes.get(r["tarea_id"], []):
            if (r["detalle"] or "").startswith(nombres[h["material"]] + ":") and h["detalle"] != r["detalle"]:
                c.execute("UPDATE restricciones SET detalle=? WHERE id=?", (h["detalle"], r["id"]))
                cambiadas.append(r["id"])
    return cambiadas


def avisar_llegadas(c):
    """ESPEC §17.5: al registrarse una llegada (pedido confirmado que ya llegó a su hora, o recepción avisada por bodega)
    se reevalúa todo y se avisa a los capataces afectados: así se cumple el «te cuento cuando llegue». Una tarea
    atrasada que ya tiene su material queda «ya se puede reprogramar» en la lista corta del jefe de terreno; reprogramar
    lo decide él."""
    from .motor import necesita
    from . import stock as stock_
    ahora_txt = ahora(c)
    eventos = []
    for p in c.execute("SELECT * FROM pedidos WHERE estado IN ('confirmado','atrasado','recibido')").fetchall():
        momento = f"{p['fecha_llegada']} {p['hora_llegada'] or '07:00'}"
        if momento <= ahora_txt and not ajuste(c, f"llegada_avisada:{p['id']}"):
            guardar_ajuste(c, f"llegada_avisada:{p['id']}", ahora_txt)
            if p["estado"] != "recibido":
                recibir_pedido_por_dato(c, dict(p), momento)
            eventos.append((p["id"], p["material_id"], p["cantidad"], f"pedido {p['id']}"))
    for r in c.execute("SELECT * FROM recepciones WHERE fecha_hora<=?", (ahora_txt,)).fetchall():
        if not ajuste(c, f"llegada_avisada:{r['id']}"):
            guardar_ajuste(c, f"llegada_avisada:{r['id']}", ahora_txt)
            eventos.append((r["id"], r["material_id"], r["cantidad"], "aviso de bodega"))
    if not eventos:
        return []
    hoy = fecha_hoy(c)
    avisadas = []
    for evento, material_id, cantidad, origen_txt in eventos:
        m = dict(c.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone())
        rm = {r["partida_id"]: r["cantidad_por_unidad"] for r in
              c.execute("SELECT * FROM receta_material WHERE material_id=?", (material_id,))}
        # lo que ya llegó está en el stock (recepción); solo se suman los pedidos de hoy que todavía no llegan
        hay = stock_.disponible(c, material_id)[0] + sum(
            q for f, q in [(x["fecha_llegada"], x["cantidad"]) for x in c.execute(
                "SELECT * FROM pedidos WHERE material_id=? AND estado IN ('confirmado','atrasado')", (material_id,))]
            if f <= hoy)
        # tareas atrasadas que se frenaron por este material (reporte, cierre o revisión) y que todavía no se hacen
        for t in c.execute("""SELECT DISTINCT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
                               JOIN restricciones r ON r.tarea_id=t.id
                              WHERE r.tipo='material' AND t.fecha_inicio<=? AND t.estado NOT IN ('cumplida','desviada')
                                AND instr(COALESCE(r.detalle,''), ?)>0 ORDER BY t.id""", (hoy, m["nombre"])).fetchall():
            t = dict(t)
            if t["partida_id"] not in rm or ajuste(c, f"reprogramable:{t['id']}"):
                continue
            if necesita(t["cantidad"], rm[t["partida_id"]]) > hay + 1e-9:
                continue
            guardar_ajuste(c, f"reprogramable:{t['id']}", json.dumps(
                {"material": m["id"], "evento": evento, "origen": origen_txt, "hora": ahora_txt}, ensure_ascii=False))
            for r in c.execute("SELECT id FROM restricciones WHERE tarea_id=? AND tipo='material' AND estado NOT IN "
                               "('liberada','vencida')", (t["id"],)).fetchall():
                actualizar_restriccion(c, r["id"], "liberada", por="agente", como="dato")
            desc = avisos.descripcion(c, t["id"])
            unidad = avisos.plural_unidad(m["unidad"])
            nombre = avisos.material_corto(m["nombre"])
            sing = (m["unidad"] or "").lower()
            de_que = nombre[len(sing) + 1:] if sing and nombre.lower().startswith(sing + " de ") else f"de {nombre}"
            llegaron = "llegó" if cantidad == 1 else "llegaron"
            # R7 last_planner menor 8: «se puede reprogramar» solo si algún día pasa la receta (cambios.sugerir_fecha)
            from .lista import _dia_para_reprogramar
            dia_ok, falta = _dia_para_reprogramar(c, t["id"])
            Desc = desc[:1].upper() + desc[1:]
            resto = (f"{Desc} ya tiene material y se puede reprogramar (el primer día en que pasa la receta es "
                     f"{textos.cuando(dia_ok, hoy)}); la nueva fecha la decide el jefe de terreno." if dia_ok else
                     f"{Desc} todavía no se puede reprogramar: ningún día pasa la receta"
                     + (f" ({falta})" if falta else "") + ". La nueva fecha la decide el jefe de terreno.")
            notificar(t["capataz_id"], f"{avisos._nombre(c, t['capataz_id'])}: te cuento que {llegaron} "
                                       f"{textos.numero(cantidad)} {unidad} {de_que} ({origen_txt}). " + resto,
                      tarea_id=t["id"], clave=f"llegada:{evento}:{t['id']}", con=c)
            avisadas.append(t["id"])
    if eventos:
        liberar_por_dato(c)
    return avisadas


def _toques(c, hoy, ahora_):
    """Un recordatorio como máximo y luego el escalamiento, por grupo (mismo responsable, tipo y día)."""
    from . import agenda, bitacora
    from .motor import marcar_definitiva
    acciones = []
    from .herramientas import ESPERANDO_SQL
    abiertas = c.execute(f"SELECT * FROM restricciones r WHERE r.origen='revision_plan' AND {ESPERANDO_SQL} "
                         "ORDER BY r.id").fetchall()
    vistos = set()
    escaladas, recordadas = [], []
    for r in abiertas:
        clave = (r["tipo"], r["responsable_id"], c.execute("SELECT fecha_inicio FROM tareas WHERE id=?",
                                                           (r["tarea_id"],)).fetchone()[0] if r["tipo"] != "material" else "")
        if clave in vistos:
            continue
        vistos.add(clave)
        grupo = _grupo(c, dict(r)) or [dict(r)]
        cals = [agenda.calendario(c, g) for g in grupo]
        # siempre a las 19:00 (ESPEC §15.2); lo que no alcanza a escalar (None) lo ve el corte de las 19:30
        escala = min((x["escalamiento"] for x in cals if x["escalamiento"]), default=None)
        recuerda = min((x["recordatorio"] for x in cals if x["recordatorio"]), default=None)
        if escala and ahora_ >= escala:
            jt = destino_de_escalamiento(c, dict(r))
            texto = texto_de_escalamiento(c, dict(r))
            for g in grupo:
                actualizar_restriccion(c, g["id"], "escalada")
                p = agenda.plazo(c, g)
                if p is not None and p <= ahora_:
                    marcar_definitiva(c, g["id"], "Venció el plazo sin respuesta")
                    if c.execute("SELECT estado FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()[0] != "bloqueada":
                        cambiar_estado(c, g["tarea_id"], "bloqueada", "Venció el plazo sin respuesta", "agente")
            acciones.append(("escalada", r["id"]))
            escaladas.append((r, jt, len(grupo), texto))
        elif recuerda and ahora_ >= recuerda and (escala is None or recuerda < escala):
            texto = texto_de_aviso(c, dict(r), reintento=True)
            clave_msg = f"reintento:{r['tipo']}:{clave[2]}:{r['responsable_id']}"
            if c.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND clave LIKE ?",
                         (r["responsable_id"], f"reintento:{r['tipo']}:{clave[2]}:%")).fetchone():
                continue                     # un solo recordatorio por grupo
            from .herramientas import pregunta_abierta
            from .motor import BOTONES_REVISION
            # si la pregunta original ya no tiene botones vigentes (era de ayer), el recordatorio los trae
            botones = BOTONES_REVISION.get(r["tipo"]) if not pregunta_abierta(c, r["responsable_id"]) else None
            notificar(r["responsable_id"], texto, tarea_id=r["tarea_id"], restriccion_id=r["id"], botones=botones,
                      clave=f"{clave_msg}:{hoy}", con=c)
            acciones.append(("reintento", r["id"]))
            recordadas.append(r)
    if recordadas:
        n_rec = len({r['responsable_id'] for r in recordadas})
        bitacora.anotar(c, "recordatorio", f"Recordatorio a {textos.contar(n_rec, 'persona que no respondió', 'personas que no respondieron')}",
                        ", ".join(sorted({avisos.etiqueta(c, r['responsable_id']) for r in recordadas})),
                        personas=[r["responsable_id"] for r in recordadas])
    if escaladas:
        jt = escaladas[0][1]
        _un_solo_escalamiento(c, jt, escaladas, hoy)
        bitacora.anotar(c, "escalamiento", f"Escalé {len(escaladas)} problema{'s' if len(escaladas) != 1 else ''} al "
                                           "jefe de terreno, en un solo mensaje",
                        "; ".join((f"{avisos.etiqueta(c, r['responsable_id'])} no respondió" if r["responsable_id"] != jt
                                   else "lo suyo sigue abierto") + f" ({n} tarea{'s' if n != 1 else ''})"
                                  for r, _, n, _ in escaladas), personas=[jt])
    return acciones


def _un_solo_escalamiento(c, jt, escaladas, hoy):
    """ESPEC §15.2: todo lo no respondido de la ronda va al jefe de terreno en un solo mensaje, numerado."""
    cabeza = f"{avisos._nombre(c, jt)}: "
    cuerpos = [t[len(cabeza):] if t.startswith(cabeza) else t for _, _, _, t in escaladas]
    if len(cuerpos) == 1:
        texto = cabeza + cuerpos[0]
    else:
        texto = (cabeza + f"a esta hora siguen sin respuesta {len(cuerpos)} cosas; lo decides tú.\n"
                 + "\n".join(f"{i}. {x[:1].upper() + x[1:]}" for i, x in enumerate(cuerpos, 1)))
    r0 = escaladas[0][0]
    notificar(jt, texto, tarea_id=r0["tarea_id"], restriccion_id=r0["id"],
              clave=f"escalada:{hoy}:{ahora(c)}:" + "-".join(r["id"] for r, _, _, _ in escaladas), con=c)


def previa_no_lista(c, persona_id, previa, sucesora):
    """El capataz dice que la tarea previa todavía no está: la sucesora se bloquea con su respuesta como causa."""
    hoy = fecha_hoy(c)
    s = dict(c.execute("SELECT * FROM tareas WHERE id=?", (sucesora,)).fetchone())
    rid = crear_restriccion(c, sucesora, "tarea_previa", f"{previa} no está lista según su capataz.", "revision_plan",
                            persona_id, "en_seguimiento")
    cambiar_estado(c, sucesora, "bloqueada", f"{previa} todavía no está lista", "agente")
    jt = _persona_rol(c, "jefe_terreno")
    dp = avisos.descripcion(c, previa)
    notificar(jt, f"{avisos._nombre(c, jt)}: {avisos.quien(c, persona_id)} dice que {dp} "
                  f"todavía no {avisos.segun(dp, 'está', 'están')} {avisos.listo(dp)}, así que {avisos.descripcion(c, sucesora)} de "
                  f"{textos.cuando(s['fecha_inicio'], hoy)} {avisos.segun(avisos.descripcion(c, sucesora), 'no puede', 'no pueden')} partir.", tarea_id=sucesora, restriccion_id=rid, clave=f"previa_no_lista:{rid}", con=c)
    return rid


def _a_dt(texto):
    from datetime import datetime
    return datetime.strptime(texto[:16], FORMATO)


def _bloquear_por_diferencia_sin_respuesta(c, v, p):
    txt = ("no lo aclaró en 30 minutos" if ajuste(c, f"replica_aclarar:{v['id']}")
           else f"{avisos.quien(c, p['capataz_id'])} no respondió en 30 minutos")
    resultado = _bloquear_por_diferencia(c, v, p, None, replica_txt=txt)
    return resultado
