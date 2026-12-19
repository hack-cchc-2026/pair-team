"""Cruce del checklist vigente, la evidencia y los compromisos de cada jornada."""
from .plan import CAPATACES, ESTADOS, PLAN, TAREAS, del_dia, etiqueta, nombre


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
                 bloqueada=any(b["tarea"]==t["id"] and not b["hasta"] for b in bloqueos))
            for t in del_dia(dia)]


def desviar(filas, bloqueos, dia=None, cierre=False):
    alertas = []

    def incluir(tarea, tipo, motivo, medida, orden):
        t = TAREAS[tarea]
        sucesoras = [s for s in TAREAS.values() if s.get("depende")==tarea]
        siguiente = min(sucesoras, key=lambda s:s["dia"], default=None)
        impacto = (f"{siguiente['nombre']} · día {siguiente['dia']}" if siguiente
                   else f"Compromiso del día {t['dia']}")
        alertas.append(dict(tarea=tarea, dia=t["dia"], recinto=t["recinto"], tipo=tipo,
                            motivo=motivo, medida=medida, impacto=impacto, orden=orden,
                            prioridad=siguiente["dia"] if siguiente else 99))

    for b in bloqueos:
        if b["hasta"]:
            continue
        destino = "bodega" if b["causa"]=="materiales" else "jefatura"
        incluir(b["tarea"], "Bloqueo", b["recurso"],
                f"Confirmar con {destino} la solución del bloqueo #{b['id']} y la fecha de reanudación.", 0)

    for r in filas:
        t = TAREAS[r["tarea"]]
        estado = r["estado"]
        if estado=="con_diferencia":
            medida = f"Revisar la captura {r['evidencia']} con {r['autor']} antes de validar el avance." if r["evidencia"] else "Verificar el avance en terreno."
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 1)
        elif r["declarado"] != t["meta"]:
            motivo = f"{r['autor']} informó «{r['avance']}». La meta era «{etiqueta(t,t['meta'])}»."
            incluir(t["id"], "Meta pendiente", motivo,
                    f"Acordar con {r['autor']} cómo completar la tarea y confirmar la nueva fecha.", 2)
        elif estado=="no_verificable_por_imagen":
            medida = ("Solicitar al inspector una toma del recinto." if not r["evidencia"]
                      else "Confirmar con la oficina técnica en terreno antes de validar.")
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 3)
        elif estado=="pendiente":
            medida = ("Comprobar el análisis pendiente." if r["evidencia"] else
                      "Solicitar al inspector el recorrido de este piso.")
            incluir(t["id"], ESTADOS[estado], r["motivo"], medida, 4)
    if cierre:
        registradas = {r["tarea"] for r in filas}
        for t in del_dia(dia):
            if t["id"] not in registradas:
                incluir(t["id"], "Sin reporte", "Falta la declaración de avance.",
                        f"Pedir a {CAPATACES[t['capataz']]} que confirme lo ejecutado.", 5)
    return sorted(alertas, key=lambda a:(a["prioridad"],a["orden"],a["dia"],a["tarea"]))


def informe(dia, tareas, filas, alertas, cierre=False):
    faltan = [t for t in tareas if t["plan"]=="Sin reporte"]
    cumplidas = sum(t["plan"]=="Cumplida" for t in tareas)
    cabecera = "Cierre diario" if cierre else "Informe de avance"
    lineas = [f"{PLAN['obra']} · Día {dia} · {cabecera}",
              f"{len(filas)}/{len(tareas)} tareas reportadas. {cumplidas} con meta verificada."]
    por_tarea = {r["tarea"]:r for r in filas}
    vistos = set()
    for a in alertas:
        t = TAREAS[a["tarea"]]
        r = por_tarea.get(t["id"])
        lineas.append(f"\n{nombre(t['recinto'])} · {t['nombre']} · {a['tipo']}")
        if r and t["id"] not in vistos:
            observado = r["vista_texto"] or "Sin confirmación"
            origen = "Cámara"
            ref = f" (#{r['evidencia']})" if r["evidencia"] else ""
            lineas.append(f"Meta: {etiqueta(t,t['meta'])}. {r['autor']}: {r['avance']}. {origen}: {observado}{ref}.")
            if r["version"]:
                lineas.append(f"Revisión humana: {ESTADOS[r['estado']]}.")
            vistos.add(t["id"])
        if a["tipo"]!="Meta pendiente":
            lineas.append(a["motivo"][:180])
        lineas.append(f"Impacto: {a['impacto']}. {a['medida']}")
    if not alertas:
        lineas.append("Sin desviaciones detectadas entre las tareas reportadas." if filas else "A la espera de los reportes.")
    conformes = [t for t in tareas if t["plan"]=="Cumplida"]
    if conformes:
        lineas.append("\nMetas verificadas: "+", ".join(f"{t['lugar']} ({t['objetivo']})" for t in conformes)+".")
    if faltan and not cierre:
        lineas.append("\nSin reporte: "+", ".join(f"{t['lugar']} ({t['autor']})" for t in faltan)+".")
    return "\n".join(lineas)
