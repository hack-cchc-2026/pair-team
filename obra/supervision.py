"""Contraste del programa, la declaración del capataz y el registro 360° de cada jornada."""
from .plan import CAPATACES, ESTADOS, PLAN, TAREAS, del_dia, etiqueta, nombre

CAUSA_TEXTO = {"materiales": "Materiales", "mano_de_obra": "Mano de obra",
               "equipos": "Equipos", "subcontrato": "Subcontrato"}
REVISOR = {"oficina": "la oficina técnica", "jefe": "la jefatura de obra"}
VEREDICTOS = {
    "conforme": "Conforme",
    "avance_inferior": "Avance inferior al programa",
    "discrepancia": "Discrepancia declarado / observado",
    "sin_verificacion": "Cumplimiento sin verificación visual",
    "evidencia_pendiente": "Evidencia 360° pendiente",
    "sin_reporte": "Sin reporte",
}
# 0 conforme · 1 requiere verificación · 2 desviación del programa · 3 discrepancia o restricción
NIVELES = {"conforme": 0, "sin_verificacion": 1, "evidencia_pendiente": 1,
           "avance_inferior": 2, "sin_reporte": 2, "discrepancia": 3}


def observado(t, r):
    """Lo que acredita el registro 360°. Una revisión humana prevalece sobre la lectura del modelo."""
    if r.get("version") and r.get("observado") in t["estados"]:
        return etiqueta(t, r["observado"])
    return r.get("vista_texto")


def cruce(t, r):
    """Contrasta las tres fuentes de una tarea: programa, capataz y cámara."""
    meta = etiqueta(t, t["meta"])
    if not r:
        return dict(codigo="sin_reporte", etiqueta=VEREDICTOS["sin_reporte"], nivel=NIVELES["sin_reporte"],
                    programa=meta, declarado=None, observado=None,
                    lectura="No hay declaración del capataz para esta tarea. No es posible contrastarla "
                            "con el programa ni con el registro 360°.")
    declarado = etiqueta(t, r["declarado"])
    visto = observado(t, r)
    estado = r["estado"]
    cumple = r["declarado"] == t["meta"]
    if estado == "con_diferencia":
        codigo = "discrepancia"
        lectura = (f"El capataz declara «{declarado}» y el registro 360° acredita «{visto or 'un estado distinto'}». "
                   f"La meta programada es «{meta}». El avance no se valida hasta contrastarlo en terreno.")
    elif estado == "pendiente":
        codigo = "evidencia_pendiente"
        lectura = (f"Se declara «{declarado}». Falta el registro 360° del recinto o su lectura "
                   f"para contrastar la meta programada («{meta}»).")
    elif cumple:
        if estado == "verificada":
            codigo = "conforme"
            lectura = f"Lo declarado («{declarado}») cumple la meta programada y está respaldado por el registro 360°."
        else:
            codigo = "sin_verificacion"
            lectura = (f"Se declara cumplida la meta («{meta}»), pero el registro 360° no permite acreditarla. "
                       "Requiere inspección en terreno.")
    else:
        codigo = "avance_inferior"
        respaldo = ("está respaldado por el registro 360°" if estado == "verificada"
                    else "no puede verificarse con el registro 360°")
        lectura = (f"El avance declarado («{declarado}») {respaldo} y es inferior "
                   f"a la meta programada («{meta}»).")
    if r.get("version") and r.get("revisiones"):
        lectura += f" Estado fijado por revisión de {REVISOR.get(r['revisiones'][-1]['rol'], 'un revisor')}."
    return dict(codigo=codigo, etiqueta=VEREDICTOS[codigo], nivel=NIVELES[codigo], programa=meta,
                declarado=declarado, observado=visto, lectura=lectura)


def indicadores(dia, filas, bloqueos):
    """PPC declarado y verificado (Last Planner) y conteo de veredictos de la jornada."""
    programadas = del_dia(dia)
    por_tarea = {r["tarea"]: r for r in filas}
    cruces = [cruce(t, por_tarea.get(t["id"])) for t in programadas]
    total = len(programadas)

    def cuenta(codigo):
        return sum(c["codigo"] == codigo for c in cruces)

    def porcentaje(n):
        return round(100*n/total) if total else None

    cumplen = sum(1 for t in programadas if t["id"] in por_tarea and por_tarea[t["id"]]["declarado"] == t["meta"])
    return dict(programadas=total, reportadas=len(por_tarea), cumplen_declarado=cumplen,
                ppc_declarado=porcentaje(cumplen), ppc_verificado=porcentaje(cuenta("conforme")),
                conformes=cuenta("conforme"), avance_inferior=cuenta("avance_inferior"),
                discrepancias=cuenta("discrepancia"), sin_verificacion=cuenta("sin_verificacion"),
                evidencia_pendiente=cuenta("evidencia_pendiente"), sin_reporte=cuenta("sin_reporte"),
                restricciones=sum(1 for b in bloqueos if not b["hasta"]))


def cumplimiento(t, r):
    # La foto puede confirmar un avance inferior al compromiso.
    if not r:
        return "Sin reporte"
    objetivo = t["meta"]
    if r["estado"] == "con_diferencia":
        return "En revisión"
    if r["declarado"] != objetivo:
        return "Meta pendiente"
    if r["estado"] == "verificada":
        return "Cumplida"
    return "Por confirmar"


def checklist(dia, filas, bloqueos):
    reportes = {r["tarea"]:r for r in filas}
    return [dict(t, lugar=nombre(t["recinto"]), autor=CAPATACES[t["capataz"]],
                 objetivo=etiqueta(t,t["meta"]), plan=cumplimiento(t,reportes.get(t["id"])),
                 cruce=cruce(t,reportes.get(t["id"])),
                 bloqueada=any(b["tarea"]==t["id"] and not b["hasta"] for b in bloqueos))
            for t in del_dia(dia)]


def desviar(filas, bloqueos, dia=None, cierre=False):
    alertas = []

    def incluir(tarea, tipo, motivo, medida, orden, **extra):
        t = TAREAS[tarea]
        sucesoras = [s for s in TAREAS.values() if s.get("depende")==tarea]
        siguiente = min(sucesoras, key=lambda s:s["dia"], default=None)
        impacto = (f"{siguiente['nombre']} · día {siguiente['dia']}" if siguiente
                   else f"Compromiso del día {t['dia']}")
        alertas.append(dict(tarea=tarea, dia=t["dia"], recinto=t["recinto"], tipo=tipo,
                            motivo=motivo, medida=medida, impacto=impacto, orden=orden,
                            prioridad=siguiente["dia"] if siguiente else 99, **extra))

    for b in bloqueos:
        if b["hasta"]:
            continue
        destino = "bodega" if b["causa"]=="materiales" else "jefatura"
        incluir(b["tarea"], "Bloqueo", b["recurso"],
                f"Confirmar con {destino} la solución del bloqueo #{b['id']} y la fecha de reanudación.", 0,
                causa=CAUSA_TEXTO.get(b["causa"], b["causa"]), responsable=destino.capitalize(), bloqueo=b["id"])

    for r in filas:
        t = TAREAS[r["tarea"]]
        estado = r["estado"]
        veredicto = r.get("cruce") or cruce(t, r)
        if estado=="con_diferencia":
            medida = f"Revisar la captura {r['evidencia']} con {r['autor']} antes de validar el avance." if r["evidencia"] else "Verificar el avance en terreno."
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 1, cruce=veredicto)
        elif r["declarado"] != t["meta"]:
            motivo = f"{r['autor']} informó «{r['avance']}». La meta era «{etiqueta(t,t['meta'])}»."
            incluir(t["id"], "Meta pendiente", motivo,
                    f"Acordar con {r['autor']} cómo completar la tarea y confirmar la nueva fecha.", 2, cruce=veredicto)
        elif estado=="no_verificable_por_imagen":
            medida = ("Solicitar al inspector una toma del recinto." if not r["evidencia"]
                      else "Confirmar con la oficina técnica en terreno antes de validar.")
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 3, cruce=veredicto)
        elif estado=="pendiente":
            medida = ("Comprobar el análisis pendiente." if r["evidencia"] else
                      "Solicitar al inspector el recorrido de este piso.")
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 4, cruce=veredicto)
    if cierre:
        registradas = {r["tarea"] for r in filas}
        for t in del_dia(dia):
            if t["id"] not in registradas:
                incluir(t["id"], "Sin reporte", "Falta la declaración de avance.",
                        f"Pedir a {CAPATACES[t['capataz']]} que confirme lo ejecutado.", 5, cruce=cruce(t, None))
    return sorted(alertas, key=lambda a:(a["prioridad"],a["orden"],a["dia"],a["tarea"]))


def bloque(n, a, por_tarea):
    """Una desviación redactada para el supervisor."""
    t = TAREAS[a["tarea"]]
    r = por_tarea.get(t["id"])
    lineas = [f"\n{n}. {nombre(t['recinto'])} · {t['nombre']} · {a['tipo']}"]
    if a["tipo"] == "Bloqueo":
        lineas.append(f"Restricción: {a['motivo'][:160]} (causa: {a['causa']}).")
        lineas.append(f"Responsable del levantamiento: {a['responsable']}.")
    else:
        v = a["cruce"]
        lineas.append(f"Programa: {v['programa']}.")
        if r:
            ref = f" (#{r['evidencia']})" if r["evidencia"] else ""
            lineas.append(f"Capataz ({r['autor']}): {v['declarado']}.")
            sin_lectura = "no concluyente" if r["estado"]=="no_verificable_por_imagen" else "sin lectura disponible"
            lineas.append(f"Registro 360°{ref}: {v['observado'] or sin_lectura}.")
            lineas.append(f"Veredicto: {v['etiqueta']}. {v['lectura']}")
            if a["tipo"] != "Meta pendiente":
                lineas.append(f"Fundamento visual: {a['motivo'][:180]}")
        else:
            lineas.append(f"Capataz ({CAPATACES[t['capataz']]}): sin declaración.")
            lineas.append(a["motivo"])
    lineas.append(f"Impacto: {a['impacto']}.")
    lineas.append(f"Acción: {a['medida']}")
    return lineas


def informe(dia, tareas, filas, alertas, cierre=False, bloqueos=()):
    faltan = [t for t in tareas if t["plan"]=="Sin reporte"]
    cabecera = "Cierre de jornada" if cierre else "Informe de avance diario"
    ind = indicadores(dia, filas, list(bloqueos))
    por_tarea = {r["tarea"]:r for r in filas}
    ppc = lambda v: "s/d" if v is None else f"{v}%"
    lineas = [f"{PLAN['obra']} · Día {dia} · {cabecera}",
              "Programa semanal contrastado con la declaración del capataz y el registro 360°.",
              "\nResumen de la jornada",
              f"• Tareas reportadas: {ind['reportadas']} de {ind['programadas']}",
              f"• PPC declarado: {ppc(ind['ppc_declarado'])} · PPC verificado: {ppc(ind['ppc_verificado'])}",
              f"• Conformes: {ind['conformes']} · Discrepancias: {ind['discrepancias']} · "
              f"Sin verificación visual: {ind['sin_verificacion']}",
              f"• Restricciones abiertas: {ind['restricciones']}"]
    for n, a in enumerate(alertas, 1):
        lineas += bloque(n, a, por_tarea)
    if not alertas:
        lineas.append("\nSin desviaciones detectadas entre las tareas reportadas." if filas else "\nA la espera de los reportes.")
    conformes = [t for t in tareas if t["plan"]=="Cumplida"]
    if conformes:
        lineas.append("\nConformes (meta cumplida y verificada): "+", ".join(f"{t['lugar']} ({t['objetivo']})" for t in conformes)+".")
    if faltan and not cierre:
        lineas.append("\nSin reporte: "+", ".join(f"{t['lugar']} ({t['autor']})" for t in faltan)+".")
    lineas.append("\nDocumento de apoyo a la ITO y a la oficina técnica. No modifica el programa ni aprueba estados de pago.")
    return "\n".join(lineas)
