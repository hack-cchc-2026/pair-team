"""Lo que pasa después del primer aviso: respuestas, imagen, réplica del capataz, reintentos y escalamiento.

Levantar un bloqueo lo decide una persona. Un dato que falta se convierte en pregunta, no en tarea liberada.
Con una respuesta ambigua el agente repregunta; nunca libera.
"""
from collections import defaultdict
from datetime import timedelta

import config
from . import avisos, textos
from .db import abrir, ahora, ahora_dt, ajuste, fecha_hoy, guardar_ajuste, sumar_dias, FORMATO
from .estados import cambiar_estado
from .herramientas import (actualizar_restriccion, crear_restriccion, describir_reserva, liberar_cola, notificar)
from .motor import (_aviso_de_grupo, _persona_rol, _preguntar_previa, reevaluar, revisar_recetas, revision_de_la_tarde,
                    sincronizar_reportes)

BOTONES_REPLICA = {"TAB-PLA": ("Quedó en estructura", "Ya está cerrado"), "TAB-EST": ("Quedó en estructura", "Ya está cerrado")}
BOTONES_DEFECTO = ("Quedó así", "Ya está hecho")


def botones_de_replica(partida_id):
    return BOTONES_REPLICA.get(partida_id, BOTONES_DEFECTO)


def _grupo(c, r):
    """Las restricciones abiertas del mismo tipo y responsable (y del mismo día, salvo el material)."""
    t = c.execute("SELECT fecha_inicio FROM tareas WHERE id=?", (r["tarea_id"],)).fetchone()
    filas = c.execute("""SELECT r.*, t.fecha_inicio FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                          WHERE r.origen='revision_plan' AND r.estado!='liberada' AND r.tipo=? AND r.responsable_id=?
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
    """La jefa de terreno; si el responsable es ella misma, se sube a la jefa de obra."""
    jt = _persona_rol(c, "jefe_terreno")
    return jt if r["responsable_id"] != jt else _persona_rol(c, "jefe_obra")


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
                   if hay else "No hay tarea de reserva para esa cuadrilla.")
    if r["tipo"] == "material":
        rev = revisar_recetas(con=c)
        partes = []
        for m, resumen in rev["material"].items():
            if resumen["faltan"]:
                rango = (f"de {textos.nombre_dia(resumen['desde'])} a {textos.nombre_dia(resumen['hasta'])}"
                         if resumen["desde"] != resumen["hasta"] else f"el {textos.nombre_dia(resumen['desde'])}")
                partes.append(f"faltan {textos.numero(resumen['faltan'])} {avisos.plural_unidad(resumen['unidad'])} de "
                              f"{avisos.material_corto(resumen['nombre'])} {rango}")
        origen = "bodega confirma que no hay pedido" if motivo == "niega" else "bodega no respondió"
        return f"{nombre_jt}: {' y '.join(partes) or 'falta material'} y {origen}. Yo no compro: queda en tus manos."
    responsable = avisos._nombre(c, r["responsable_id"])
    if r["tipo"] == "subcontrato":
        empresa = c.execute("SELECT e.nombre FROM personas p JOIN empresas e ON e.id=p.empresa_id WHERE p.id=?",
                            (r["responsable_id"],)).fetchone()[0]
        if motivo == "niega":
            return (f"{nombre_jt}: {empresa} avisa que {textos.para(tareas[0]['fecha_inicio'], hoy)} no viene: "
                    f"{avisos.trabajos(c, tareas)}. {reserva_txt}")
        return (f"{nombre_jt}: {responsable} ({empresa}) no confirmó {textos.para(tareas[0]['fecha_inicio'], hoy)}: "
                f"{avisos.trabajos(c, tareas)}. {reserva_txt}")
    verbo = "no respondió" if motivo == "sin_respuesta" else "dice que no"
    return (f"{nombre_jt}: {responsable} {verbo} sobre {avisos.descripcion(c, r['tarea_id'])} ({r['detalle'].rstrip('.')}). "
            f"{reserva_txt}")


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
                          f"de reserva tienes {avisos.reserva_descripcion(c, rid[0])}")
        if partes:
            notificar(cap, f"{avisos._nombre(c, cap)}: " + "; ".join(partes) + ". Tú decides si las tomas.",
                      tarea_id=ts[0]["id"], clave=f"reservas:{cap}:{'-'.join(t['id'] for t in ts)}", con=c)


def _material_de(c, tarea):
    fila = c.execute("SELECT detalle FROM restricciones WHERE tarea_id=? AND tipo='material' AND estado!='liberada'",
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
CON_FECHA = ("mano_obra", "subcontrato", "equipo")
CUENTAN = {1: "uno", 2: "los dos", 3: "los tres", 4: "los cuatro", 5: "los cinco"}


def _tarea_de(c, r):
    return dict(c.execute("SELECT t.*, cu.empresa_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                          (r["tarea_id"],)).fetchone())


def _aplicar_dato(c, r, respuesta):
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
        c.execute("INSERT INTO pedidos(id, material_id, cantidad, fecha_llegada, estado) VALUES(?,?,?,?,'solicitado')",
                  (siguiente_id(c, "pedidos", "PED-", 2), m[0], float(cantidad), fecha))
        return True
    if tipo == "subcontrato":
        c.execute("UPDATE confirmacion_subcontrato SET estado='confirmado' WHERE empresa_id=? AND fecha=?",
                  (t["empresa_id"], t["fecha_inicio"]))
        return True
    if tipo == "mano_obra":
        a = c.execute("SELECT * FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
        nuevo = int(cantidad) if cantidad else a["requeridos"]
        c.execute("UPDATE asistencia_cuadrilla SET confirmados=? WHERE cuadrilla_id=? AND fecha=?",
                  (nuevo, t["cuadrilla_id"], t["fecha_inicio"]))
        return True
    if tipo == "equipo":
        req = c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='equipo'",
                        (t["partida_id"],)).fetchone()
        c.execute("UPDATE disponibilidad_equipo SET disponibles=? WHERE equipo_id=? AND fecha=?",
                  (int(cantidad) if cantidad else 1, req[0], t["fecha_inicio"]))
        return True
    if tipo == "protocolo":
        req = c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='protocolo'",
                        (t["partida_id"],)).fetchone()
        c.execute("UPDATE protocolos SET estado='aprobado', fecha=? WHERE recinto_id=? AND tipo=?",
                  (hoy, t["recinto_id"], req[0]))
        return True
    return False


def _pedir_precision(c, r, persona, respuesta, grupo, hoy):
    """Lo que dijo no alcanza para decidir: se vuelve a preguntar, sin liberar nada."""
    t = _tarea_de(c, r)
    texto = REPREGUNTA.get(r["tipo"], "¿Puedes precisarlo?")
    fecha = respuesta.get("fecha")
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
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=f"aclarar:{r['id']}:{ahora(c)}", con=c)
    return {"accion": "repregunta", "liberadas": []}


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
    unidad = avisos.plural_unidad(m["unidad"])
    nombre = avisos.material_corto(m["nombre"])
    cuando = textos.cuando(respuesta["fecha"], hoy)
    cantidad = textos.numero(respuesta["cantidad"])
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
    notificar(jt, f"{avisos._nombre(c, jt)}: bodega ofrece {cantidad} {unidad} de {nombre} {cuando}. {efecto}.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=f"promesa:{r['id']}:{ahora(c)}", con=c)
    notificar(persona, f"Gracias, {avisos._nombre(c, persona)}: anoté {cantidad} {unidad} de {nombre} {cuando}. "
                       "Queda como promesa hasta que lleguen.",
              tarea_id=r["tarea_id"], restriccion_id=r["id"], clave=f"gracias_promesa:{r['id']}:{ahora(c)}", con=c)
    return {"accion": "promesa", "cubiertas": cubiertas, "liberadas": []}


def _acuse(c, r, persona, grupo, resultado, hoy):
    """«Gracias, Felipe. Anotado: mañana puertas en… ». Sale a quien contestó, con lo que quedó y lo que sigue pendiente."""
    nombre = avisos._nombre(c, persona)
    t = _tarea_de(c, r)
    tareas = [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone()) for g in grupo]
    cuando = textos.cuando(t["fecha_inicio"], hoy)
    tipo = r["tipo"]
    if tipo == "subcontrato":
        cuerpo = f"Gracias, {nombre}. Anotado: {cuando} {avisos.trabajos(c, tareas)}."
    elif tipo == "mano_obra":
        a = c.execute("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?",
                      (t["cuadrilla_id"], t["fecha_inicio"])).fetchone()
        cuerpo = f"Gracias, {nombre}: anotado, {cuando} van {CUENTAN.get(a[0], a[0])}."
        fecha = sumar_dias(t["fecha_inicio"], 1)
        while fecha <= t["fecha_fin"]:
            if not c.execute("SELECT 1 FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?", (t["cuadrilla_id"], fecha)).fetchone():
                cuerpo += (f" {avisos.descripcion(c, t['id']).capitalize()} sigue el {textos.nombre_dia(fecha)}: "
                           f"¿también van {CUENTAN.get(a[0], a[0])}?")
            fecha = sumar_dias(fecha, 1)
    elif tipo == "equipo":
        req = c.execute("SELECT e.nombre FROM receta_requisito rr JOIN equipos e ON e.id=rr.referencia WHERE rr.partida_id=? "
                        "AND rr.tipo='equipo'", (t["partida_id"],)).fetchone()
        cuerpo = f"Anotado el {req[0].lower().split(' de ')[0]} {cuando}."
    elif tipo == "protocolo":
        cuerpo = f"Gracias, {nombre}. Anotado: protocolo del {avisos.lugar(c, t['recinto_id'])} aprobado."
    else:
        cuerpo = f"Gracias, {nombre}. Anotado."
    esperas = [e for g in grupo if (e := avisos.espera(c, g["tarea_id"]))]
    notificar(persona, " ".join([cuerpo] + esperas[:1]), tarea_id=r["tarea_id"], restriccion_id=r["id"],
              clave=f"acuse:{r['id']}:{ahora(c)}", con=c)


def aplicar_respuesta(c, restriccion_id, respuesta, actor=None):
    r = c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone()
    if not r:
        raise ValueError(f"No existe la restricción {restriccion_id}.")
    r = dict(r)
    if r["estado"] == "liberada":
        return {"accion": "ninguna", "estado": "liberada"}
    hoy = fecha_hoy(c)
    persona = actor or r["responsable_id"]
    intencion = respuesta.get("intencion") or "ambigua"
    grupo = _grupo(c, r) or [r]
    if intencion in ("ambigua", "fuera_de_tema"):
        return _pedir_precision(c, r, persona, {**respuesta, "fecha": None} if intencion == "fuera_de_tema" else respuesta,
                                grupo, hoy)
    if intencion == "niega":
        jt = destino_de_escalamiento(c, r)
        for g in grupo:
            actualizar_restriccion(c, g["id"], "escalada")
        notificar(jt, texto_de_escalamiento(c, r, "niega"), tarea_id=r["tarea_id"], restriccion_id=r["id"],
                  clave=f"escalada:{r['tipo']}:{r['responsable_id']}:{hoy}", con=c)
        _aviso_reservas(c, [dict(c.execute("SELECT * FROM tareas WHERE id=?", (g["tarea_id"],)).fetchone())
                            for g in grupo], hoy)
        return {"accion": "escalada", "liberadas": []}
    t = _tarea_de(c, r)
    if r["tipo"] in CON_FECHA and respuesta.get("fecha") and respuesta["fecha"] != t["fecha_inicio"]:
        return _pedir_precision(c, r, persona, respuesta, grupo, hoy)
    if not _aplicar_dato(c, r, respuesta):
        return _pedir_precision(c, r, persona, {**respuesta, "fecha": None}, grupo, hoy)
    if r["tipo"] == "material":
        return _promesa_de_material(c, r, persona, respuesta, grupo, hoy)
    resultado = reevaluar(persona, con=c)
    _acuse(c, r, persona, grupo, resultado, hoy)
    return {"accion": "reevaluada", "liberadas": resultado["liberadas"]}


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


def aplicar_replica(c, verificacion_id, persona_id, boton):
    v = c.execute("SELECT * FROM verificaciones WHERE id=?", (verificacion_id,)).fetchone()
    if not v:
        raise ValueError(f"No existe la verificación {verificacion_id}.")
    if v["replica"]:
        return {"accion": "ya_respondida"}
    hoy = fecha_hoy(c)
    previa = v["tarea_id"]
    p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                       "WHERE t.id=?", (previa,)).fetchone())
    primero, segundo = botones_de_replica(p["partida_id"])
    from voz.extraer import plano
    boton = primero if "estructura" in plano(boton) and "cerrad" not in plano(boton) else (
        boton if boton in (primero, segundo) else segundo)
    c.execute("UPDATE verificaciones SET replica=?, replica_por=?, replica_hora=? WHERE id=?",
              (boton, persona_id, ahora(c), verificacion_id))
    jo = _persona_rol(c, "jefe_obra")
    if boton == primero:
        resultado = _bloquear_por_diferencia(c, v, p, persona_id, replica_txt=f"{avisos._nombre(c, persona_id)} confirma que quedó así")
    else:
        resultado = {"accion": "sin_confirmar"}
        hora_cap = _hora_captura(c, v)
        notificar(persona_id, f"Anotado, {avisos._nombre(c, persona_id)}: dices que está cerrado. La imagen que tengo es de hoy "
                              f"a las {hora_cap}. Le paso las dos versiones a {avisos._nombre(c, jo)}, que decide.",
                  tarea_id=previa, clave=f"replica:{verificacion_id}:capataz", con=c)
        notificar(jo, f"{avisos._nombre(c, jo)}: en la imagen de las {hora_cap} el {avisos.lugar(c, p['recinto_id'])} se ve en "
                      f"estructura, pero {avisos._nombre(c, persona_id)} dice que ya está cerrado. No bloqueé ni liberé "
                      "el cielo de mañana: necesito que alguien lo decida.",
                  tarea_id=previa, clave=f"replica:{verificacion_id}:jefe_obra", con=c)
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
    jo = _persona_rol(c, "jefe_obra")
    manana = sumar_dias(hoy, 1)
    sucesoras = [dict(r) for r in c.execute(
        "SELECT t.* FROM dependencias d JOIN tareas t ON t.id=d.tarea_id WHERE d.depende_de=? AND t.fecha_inicio=?",
        (previa, manana))]
    nuevas = []
    for s in sucesoras:
        if c.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND origen='verificacion' AND estado!='liberada'",
                     (s["id"],)).fetchone():
            continue
        rid = crear_restriccion(c, s["id"], "tarea_previa",
                                f"{previa} no está terminada: la imagen de las {_hora_captura(c, v)} muestra estructura.",
                                "verificacion", p["capataz_id"])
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
        notificar(jo, avisos.aviso_diferencia(c, jo, previa, s["id"], _hora_declaracion(c, previa),
                                              _hora_captura(c, v), "estructura", avisos._nombre(c, p["capataz_id"]),
                                              replica_txt, hoy, arrastradas),
                  tarea_id=s["id"], restriccion_id=rid, clave=f"diferencia:{v['id']}:{s['id']}", con=c)
        reserva = rev["reservas"].get(s["id"]) or (c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?",
                                                              (s["id"],)).fetchone() or [None])[0]
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (s["id"],)).fetchone()[0]
        if reserva:
            motivo = (f"{textos.cuando(s['fecha_inicio'], hoy)} no puede partir {avisos.descripcion(c, s['id'])}: "
                      f"{avisos.descripcion(c, previa)} sigue en estructura")
            notificar(cap, avisos.reserva(c, cap, s, reserva, motivo, hoy, describir_extra(c, reserva, s)),
                      tarea_id=s["id"], restriccion_id=rid, clave=f"reserva:{rid}", con=c)
    return {"accion": "bloqueada", "restricciones": [rid for _, rid in nuevas]}


def describir_extra(c, reserva, tarea):
    req = c.execute("SELECT 1 FROM receta_requisito rr JOIN tareas_reserva tr ON tr.partida_id=rr.partida_id "
                    "WHERE tr.id=? AND rr.tipo='equipo'", (reserva,)).fetchone()
    return ", que usa andamio y ese día hay disponible" if req else ""


# ---------------------------------------------------------------- el paso del tiempo
def al_pasar_el_tiempo():
    """Después de mover el reloj: reportes que ya existen, revisión de la tarde, réplicas vencidas, reintentos y escalamiento."""
    from canal import despachar
    acciones = []
    with abrir() as c:
        for rid in sincronizar_reportes(c):
            acciones.append(("reporte", rid))
        hoy = fecha_hoy(c)
        hora_revision = f"{hoy} {config.HORA_REVISION}"
        if ahora(c) >= hora_revision and not ajuste(c, f"revision:{hoy}"):
            r = revision_de_la_tarde(con=c)
            acciones.append(("revision", r["restricciones_abiertas"]))
        hora_lista = f"{hoy} {config.HORA_LISTA}"
        if ahora(c) >= hora_lista and ajuste(c, f"revision:{hoy}") and not ajuste(c, f"lista:{hoy}"):
            from .lista import enviar_lista
            enviar_lista(config.DESTINO_LISTA, con=c)
            guardar_ajuste(c, f"lista:{hoy}", ahora(c))
            acciones.append(("lista", config.DESTINO_LISTA))
        ahora_ = ahora_dt(c)
        # réplica vencida: se bloquea igual, y se dice que no respondió
        for v in c.execute("""SELECT * FROM verificaciones WHERE estado IN ('con_diferencia') AND replica IS NULL""").fetchall():
            if ahora_ - _a_dt(v["creada"]) >= timedelta(minutes=config.REPLICA_MIN):
                p = dict(c.execute("SELECT t.*, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                   "WHERE t.id=?", (v["tarea_id"],)).fetchone())
                c.execute("UPDATE verificaciones SET replica='sin respuesta', replica_por=NULL, replica_hora=? WHERE id=?",
                          (ahora(c), v["id"]))
                _bloquear_por_diferencia_sin_respuesta(c, v, p)
                acciones.append(("replica_vencida", v["id"]))
        # reintento y escalamiento de lo que nadie contestó
        abiertas = c.execute("SELECT * FROM restricciones WHERE origen='revision_plan' AND estado='abierta' "
                             "ORDER BY id").fetchall()
        vistos = set()
        for r in abiertas:
            clave = (r["tipo"], r["responsable_id"], c.execute("SELECT fecha_inicio FROM tareas WHERE id=?",
                                                               (r["tarea_id"],)).fetchone()[0] if r["tipo"] != "material" else "")
            if clave in vistos:
                continue
            vistos.add(clave)
            edad = ahora_ - _a_dt(r["creada"])
            if edad >= timedelta(minutes=config.ESCALAMIENTO_MIN):
                jt = destino_de_escalamiento(c, dict(r))
                grupo = _grupo(c, dict(r))
                texto = texto_de_escalamiento(c, dict(r))
                for g in grupo:
                    actualizar_restriccion(c, g["id"], "escalada")
                notificar(jt, texto, tarea_id=r["tarea_id"], restriccion_id=r["id"],
                          clave=f"escalada:{r['tipo']}:{r['responsable_id']}:{hoy}", con=c)
                acciones.append(("escalada", r["id"]))
            elif edad >= timedelta(minutes=config.REINTENTO_MIN):
                texto = texto_de_aviso(c, dict(r), reintento=True)
                antes = c.execute("SELECT count(*) FROM mensajes WHERE persona_id=? AND clave LIKE ?",
                                  (r["responsable_id"], f"reintento:{r['tipo']}:%")).fetchone()[0]
                notificar(r["responsable_id"], texto, tarea_id=r["tarea_id"], restriccion_id=r["id"],
                          clave=f"reintento:{r['tipo']}:{clave[2]}:{hoy}", con=c)
                acciones.append(("reintento", r["id"]))
    despachar()
    from canal import simulador
    acciones += [("simulado", m) for m, _ in simulador.avanzar()]
    if any(a[0] == "revision" for a in acciones):
        acciones.append(("verificacion", [v["verificacion_id"] for v in verificar_declaradas()]))
    return acciones


def previa_no_lista(c, persona_id, previa, sucesora):
    """El capataz dice que la tarea previa todavía no está: la sucesora se bloquea con su respuesta como causa."""
    hoy = fecha_hoy(c)
    s = dict(c.execute("SELECT * FROM tareas WHERE id=?", (sucesora,)).fetchone())
    rid = crear_restriccion(c, sucesora, "tarea_previa", f"{previa} no está lista según su capataz.", "revision_plan",
                            persona_id, "en_seguimiento")
    cambiar_estado(c, sucesora, "bloqueada", f"{previa} todavía no está lista", "agente")
    jt = _persona_rol(c, "jefe_terreno")
    notificar(jt, f"{avisos._nombre(c, jt)}: {avisos._nombre(c, persona_id)} dice que {avisos.descripcion(c, previa)} "
                  f"todavía no está lista, así que {avisos.descripcion(c, sucesora)} de {textos.cuando(s['fecha_inicio'], hoy)} "
                  f"no puede partir.", tarea_id=sucesora, restriccion_id=rid, clave=f"previa_no_lista:{rid}", con=c)
    return rid


def _a_dt(texto):
    from datetime import datetime
    return datetime.strptime(texto[:16], FORMATO)


def _bloquear_por_diferencia_sin_respuesta(c, v, p):
    resultado = _bloquear_por_diferencia(c, v, p, None, replica_txt="no respondió en 30 minutos")
    return resultado
