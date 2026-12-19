"""Cierre de jornada (pilar 1, ESPEC_FINAL §1 y §4): «¿Qué se hizo hoy?».

A las 17:00 (Tfin − 60) el agente le pregunta a cada capataz por sus tareas de hoy que no tienen reporte. Va tarea por
tarea, con tres botones (Terminada / Avance parcial / No se hizo), o acepta todo en un mensaje libre. Si no se hizo,
pregunta la causa con las variables de la receta (más clima y otra). Al final le lee de vuelta lo que entendió
(«Entendí: … ¿Correcto?») para que lo confirme o lo corrija. A las 17:45 recuerda una vez. Si a las 18:00 no hay
cierre, la tarea previa queda «por confirmar» y se pregunta en la revisión.

Lo que dice el capataz queda por confirmar (`cierre_borrador`) hasta su «Sí, correcto» o la regla de las 18:00; recién
ahí pasa a declarado (`cierre_tarea` y `reporte_tarea`), que es el dato de entrada del chequeo
«tarea previa» de mañana. Nunca toca el control de avance (itemizado).
"""
import json
import re

from . import avisos, bitacora, textos
from .db import ahora, ajuste, fecha_hoy, guardar_ajuste, siguiente_id
from .herramientas import notificar

BOTONES_RESULTADO = ["Terminada", "Avance parcial", "No se hizo"]
BOTONES_PARCIAL = ["25 %", "50 %", "75 %"]
BOTONES_CAUSA = ["Material", "Tarea previa", "Otra causa"]
BOTONES_LECTURA = ["Sí, correcto", "Corregir"]
CAUSAS = [("tarea_previa", "Tarea previa"), ("material", "Material"), ("mano_obra", "Cuadrilla"), ("equipo", "Equipo"),
          ("subcontrato", "Subcontrato"), ("protocolo", "Protocolo"), ("clima", "Clima"), ("otra", "Otra")]
NOMBRE_CAUSA = dict(CAUSAS)
PALABRAS_CAUSA = [
    ("clima", r"lluvi|llovi|viento|temporal|helad|clima|calor|nieve|tormenta"),
    ("protocolo", r"protocolo|inspecci|\bito\b|oficina tecnica|aprobaci|no aprob|recepci"),
    ("tarea_previa", r"tarea previa|no estaba (listo|lista|terminad)|no termin(aron|o) (el|la|los|las)|faltaba (el|la) "
                     r"(tabique|cielo|estructura|canaliz|red)|ocupado|otra cuadrilla|no estaba cerrad|tabique abierto|"
                     r"previa"),
    # en vivo R5 #2: las personas («no llegó el electricista», «no llegaron los maestros») son mano de obra, no material
    ("mano_obra", r"electricista|gasfiter|maestros?\b|ayudantes?\b|jornal|gente|personal|trabajador|faltaron|"
                  r"falto (un|el) maestro|enferm|licencia|ausen|cuadrilla incompleta"),
    ("material", r"material|yeso|carton|plancha|pasta|perfil|pintura|latex|ceramica|adhesivo|saco|tornillo|bodega|"
                 r"no lleg(o|aron) (el|la|los|las) "),
    ("equipo", r"andamio|equipo|herramienta|maquina|elevador|taladro|esmeril|generador|luz\b|electricidad"),
    ("mano_obra", r"gente|personal|trabajador|cuadrilla|faltaron|falto (un|el) maestro|enferm|licencia|ausen|maestro"),
    ("subcontrato", r"subcontrat|contratista|no vinieron|no llegaron"),
]


def _plano(texto):
    from voz.extraer import numeros_hablados, plano
    return numeros_hablados(plano(texto or ""))


def clasificar_causa(texto):
    """La causa de no cumplimiento a partir de lo que escribió el capataz (las seis variables, clima u otra)."""
    t = _plano(texto)
    if t == "otra causa":
        return None
    for causa, nombre in CAUSAS:
        if t == _plano(nombre):
            return causa
    for causa, patron in PALABRAS_CAUSA:
        if re.search(patron, t):
            return causa
    return None


# ---------------------------------------------------------------- qué hay que preguntar
def tareas_de_hoy(con, capataz_id, hoy=None):
    hoy = hoy or fecha_hoy(con)
    # R9: una tarea que el cierre de HOY dejó «cumplida» sigue siendo de hoy (para corregirla y para la vista).
    return [dict(t) for t in con.execute(
        """SELECT t.* FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
            WHERE cu.capataz_id=? AND t.fecha_inicio<=? AND t.fecha_fin>=?
              AND (t.estado NOT IN ('cumplida','desviada')
                   OR EXISTS (SELECT 1 FROM cierre_tarea ct WHERE ct.tarea_id=t.id AND ct.fecha=?))
            ORDER BY t.id""", (capataz_id, hoy, hoy, hoy))]


def _declarada_hoy(con, tarea_id, hoy):
    return con.execute("""SELECT 1 FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                           WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?""",
                       (tarea_id, hoy, ahora(con))).fetchone()


def _en_cierre(con, tarea_id, hoy):
    """La línea del cierre de hoy de la tarea: la que espera su «Sí, correcto» (borrador) o la ya registrada."""
    return ((_hay_borrador(con) and
             con.execute("SELECT * FROM cierre_borrador WHERE fecha=? AND tarea_id=?", (hoy, tarea_id)).fetchone())
            or con.execute("SELECT * FROM cierre_tarea WHERE fecha=? AND tarea_id=?", (hoy, tarea_id)).fetchone())


def _hay_borrador(con):
    """¿Existe la tabla del borrador? Solo consulta sqlite_master: la vista abre la base en solo lectura y una base
    anterior a la tabla no la tiene (la crea db.py al abrirse con escritura). Sin tabla, no hay nada por confirmar."""
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cierre_borrador'").fetchone())


def _borrador_listo(con):
    """Para escribir en el borrador (conexión de escritura): la crea si la base es anterior a ella."""
    if _hay_borrador(con):
        return
    con.execute("""CREATE TABLE IF NOT EXISTS cierre_borrador (
      fecha TEXT NOT NULL, tarea_id TEXT NOT NULL, persona_id TEXT NOT NULL, resultado TEXT NOT NULL,
      avance_pct INTEGER NOT NULL, cantidad REAL, causa TEXT, causa_texto TEXT, hora TEXT NOT NULL,
      confirmado INTEGER NOT NULL DEFAULT 0, reporte_id TEXT, PRIMARY KEY (fecha, tarea_id))""")


def filas_de_hoy(con, persona_id, hoy):
    """Lo del cierre de hoy de la persona, registrado y por confirmar (lo por confirmar manda), por tarea."""
    filas = {f["tarea_id"]: dict(f, por_confirmar=False) for f in con.execute(
        "SELECT * FROM cierre_tarea WHERE fecha=? AND persona_id=?", (hoy, persona_id))}
    borrador = con.execute("SELECT * FROM cierre_borrador WHERE fecha=? AND persona_id=?",
                           (hoy, persona_id)).fetchall() if _hay_borrador(con) else []
    for f in borrador:
        filas[f["tarea_id"]] = dict(f, por_confirmar=True)
    return [filas[k] for k in sorted(filas)]


def por_confirmar(con, hoy=None):
    """ESPEC §21.1, para la vista: {tarea_id: fila} del cierre leído que todavía espera el «Sí, correcto». Nada de esto
    está en cierre_tarea, reporte_tarea, compromisos ni en el PPC."""
    if not _hay_borrador(con):
        return {}
    hoy = hoy or fecha_hoy(con)
    return {f["tarea_id"]: dict(f) for f in con.execute("SELECT * FROM cierre_borrador WHERE fecha=?", (hoy,))}


def _registrar_borrador(con, persona_id, hoy, confirmado):
    """El «Sí, correcto» (confirmado=1) o la regla sin respuesta de las 18:00 (confirmado=0): lo leído pasa al
    registro (cierre_tarea y reporte_tarea) y desde ahí cuenta para el PPC y para el chequeo de mañana."""
    if not _hay_borrador(con):
        return []
    filas = [dict(f) for f in con.execute("SELECT * FROM cierre_borrador WHERE fecha=? AND persona_id=? ORDER BY tarea_id",
                                          (hoy, persona_id))]
    if not filas:
        return []
    rid = _reporte_del_cierre(con, persona_id, hoy)
    for f in filas:
        con.execute("""INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, cantidad, causa,
                                                          causa_texto, hora, confirmado, reporte_id)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (hoy, f["tarea_id"], persona_id, f["resultado"], f["avance_pct"], f["cantidad"], f["causa"],
                     f["causa_texto"], f["hora"], confirmado, rid))
        # Para el motor (chequeo «tarea previa»): lo declarado entra a reporte_tarea. Una causa que se puede levantar
        # (material, cuadrilla, equipo, subcontrato) abre su restricción y avisa al responsable en _abrir_causas.
        con.execute("INSERT OR REPLACE INTO reporte_tarea(reporte_id, tarea_id, avance_declarado_pct, causa) VALUES(?,?,?,?)",
                    (rid, f["tarea_id"], int(f["avance_pct"]), None))
        # R9: la causa de un avance parcial va al registro (PPC y Pareto), pero no abre restricción ni bloquea: la tarea
        # sí partió («no partió por falta de…» sería falso). Lo que falta para seguir lo ve la receta de mañana.
        if f["causa"] in CAUSAS_QUE_ABREN and f["resultado"] == "no_se_hizo":
            guardar_ajuste(con, f"cierre_causa:{rid}:{f['tarea_id']}", f["causa"])
    con.execute("DELETE FROM cierre_borrador WHERE fecha=? AND persona_id=?", (hoy, persona_id))
    return [f["tarea_id"] for f in filas]


def no_partieron(con, capataz_id, hoy=None):
    """Tareas de hoy que el propio agente dejó fuera: bloqueadas antes de partir o reemplazadas por una reserva
    aceptada. En el cierre no se pregunta por ellas: su causa ya está registrada (ESPEC §15.7)."""
    hoy = hoy or fecha_hoy(con)
    salida = []
    for t in tareas_de_hoy(con, capataz_id, hoy):
        reemplazada = con.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id=? AND estado='aceptada'",
                                  (t["id"],)).fetchone()
        if (t["estado"] == "bloqueada" or reemplazada) and not _declarada_hoy(con, t["id"], hoy):
            salida.append(t)
    return salida


def pendientes(con, capataz_id, hoy=None):
    """Tareas de hoy del capataz sin reporte ni cierre (sin las que no partieron por decisión del plan)."""
    hoy = hoy or fecha_hoy(con)
    fuera = {t["id"] for t in no_partieron(con, capataz_id, hoy)}
    return [t for t in tareas_de_hoy(con, capataz_id, hoy)
            if t["id"] not in fuera and not _declarada_hoy(con, t["id"], hoy) and not _en_cierre(con, t["id"], hoy)]


def capataces(con):
    return [r[0] for r in con.execute("SELECT id FROM personas WHERE rol='capataz' ORDER BY id")]


# ---------------------------------------------------------------- 17:00 y 17:45
def preguntar(con):
    """El cierre de las 17:00. Devuelve los capataces a los que se les preguntó."""
    hoy = fecha_hoy(con)
    preguntados = []
    from .herramientas import vencer_preguntas
    for cap in capataces(con):
        vencer_preguntas(con, cap)          # la pregunta de la mañana ya no se contesta a esta hora (ESPEC §15.4)
        guardar_ajuste(con, f"correccion:{hoy}:{cap}", "")      # el cierre pregunta por todo lo que falta
        del_dia = _borradores_al_cierre(con, cap, hoy)
        faltan = pendientes(con, cap, hoy)
        if not faltan:
            if del_dia:                  # lo que contó en el día y no confirmó se lee de vuelta, una sola vez
                guardar_ajuste(con, f"cierre_estado:{hoy}:{cap}", "preguntado")
                _siguiente(con, cap, hoy)        # R9: si algo quedó a medias, antes su causa
                preguntados.append(cap)
            continue
        lista = textos.unir([avisos.descripcion(con, t["id"]) for t in faltan])
        fuera = no_partieron(con, cap, hoy)
        nota = (avisos.de(f" De {textos.unir([avisos.descripcion(con, t['id']) for t in fuera])} no te pregunto: no "
                          f"{'partieron' if len(fuera) > 1 else 'partió'} y ya está anotado por qué.") if fuera else "")
        intro = avisos.de(f"¿Qué se hizo hoy? Me falta saber de {lista}. Puedes contármelo en un mensaje o ir una por "
                          "una con los botones.") + nota
        _preguntar_tarea(con, cap, faltan[0], hoy, intro=intro, n=1, total=len(faltan), reloj=True)
        guardar_ajuste(con, f"cierre_estado:{hoy}:{cap}", "preguntado")
        preguntados.append(cap)
    if preguntados:
        bitacora.anotar(con, "cierre", f"Cierre de jornada: pregunté a {textos.contar(len(preguntados), 'capataz', 'capataces')} "
                                       "«¿Qué se hizo hoy?»",
                        ", ".join(avisos.etiqueta(con, p) for p in preguntados), personas=preguntados)
    return preguntados


def _borradores_al_cierre(con, capataz_id, hoy):
    """D1: lo que el capataz contó en el día por texto o audio y todavía no confirmó entra al cierre como lectura por
    confirmar (no se le vuelve a preguntar «¿cómo quedó?»). Su «Sí, correcto» del cierre lo confirma junto con lo demás;
    sin respuesta, a las 18:00 queda como declarado sin confirmar (la misma regla)."""
    movidas = []
    for clave, valor in con.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'borrador:%' AND valor!=''").fetchall():
        rid = clave.split(":", 1)[1]
        rep = con.execute("SELECT persona_id, fecha_hora FROM reportes WHERE id=?", (rid,)).fetchone()
        if not rep or rep[0] != capataz_id or rep[1][:10] != hoy:
            continue
        for it in json.loads(valor):
            t = con.execute("SELECT * FROM tareas WHERE id=?", (it["tarea_id"],)).fetchone()
            if not t or _en_cierre(con, t["id"], hoy):
                continue
            pct = int(it["avance_pct"] or 0)
            resultado = "terminada" if pct >= 100 else "no_se_hizo" if pct == 0 else "parcial"
            _guardar(con, capataz_id, hoy, dict(t), resultado, pct, cantidad=it.get("cantidad"),
                     causa=it.get("causa") or (None if resultado != "no_se_hizo" else "otra"))
            movidas.append(t["id"])
        guardar_ajuste(con, clave, "")
        for (mid,) in con.execute("SELECT id FROM mensajes WHERE clave LIKE ?", (f"confirmar:{rid}%",)).fetchall():
            guardar_ajuste(con, f"vencida:{mid}", ahora(con))   # su lectura sale de nuevo, junto con lo demás
    return movidas


def recordar(con):
    """17:45: un solo recordatorio a quien no ha contestado el cierre."""
    hoy = fecha_hoy(con)
    recordados = []
    for cap in capataces(con):
        abierta = pregunta_de_cierre(con, cap, solo_abierta=True)
        if not abierta:
            continue
        if ":lectura" in (abierta["clave"] or ""):
            texto = ("¿Me confirmas lo de hoy? Toca «Sí, correcto» o «Corregir» en el mensaje anterior; con eso dejo lista "
                     "la revisión de las 18:00.")
        else:
            texto = ("¿Me cuentas cómo quedó lo de hoy? Con eso dejo lista la revisión de las 18:00 y sabes si mañana "
                     "parte lo tuyo.")
        notificar(cap, texto, clave=f"cierre_recordatorio:{hoy}:{cap}", con=con)
        guardar_ajuste(con, f"cierre_estado:{hoy}:{cap}", "recordado")
        recordados.append(cap)
    if recordados:
        bitacora.anotar(con, "recordatorio_cierre", f"Recordé el cierre a {textos.contar(len(recordados), 'capataz', 'capataces')}",
                        ", ".join(avisos.etiqueta(con, p) for p in recordados), personas=recordados)
    return recordados


def _preguntar_tarea(con, cap, tarea, hoy, intro="", n=None, total=None, reloj=False, inmediato=False):
    orden = f"{n}/{total} · " if n and total and total > 1 else ""
    desc = avisos.descripcion(con, tarea["id"])
    texto = f"{intro}\n{orden}{desc.capitalize()}: ¿cómo {avisos.segun(desc, 'quedó', 'quedaron')}?".strip()
    return _notificar_paso(con, cap, texto, f"cierre:{hoy}:{tarea['id']}:resultado", tarea_id=tarea["id"],
                           botones=BOTONES_RESULTADO, reloj=reloj, inmediato=inmediato)


def _notificar_paso(con, persona_id, texto, clave, **kw):
    """Una pregunta de un paso del cierre. Si ya se hizo antes (por ejemplo, después de «Corregir»), sale igual:
    notificar no repite una clave, así que va con una clave única y después se deja con la del paso, para que la
    respuesta llegue a su paso."""
    repetida = con.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND clave=? AND direccion='saliente'",
                           (persona_id, clave)).fetchone()
    mid = notificar(persona_id, texto, clave=clave + (f":{ahora(con)}:{_n_mensajes(con)}" if repetida else ""),
                    con=con, **kw)
    if repetida:
        _reetiquetar(con, persona_id, clave)
    return mid


def _n_mensajes(con):
    return con.execute("SELECT count(*) FROM mensajes").fetchone()[0]


def pregunta_de_cierre(con, persona_id, solo_abierta=False):
    """La última pregunta del cierre de hoy que la persona no contestó (aunque ya haya pasado la revisión)."""
    hoy = fecha_hoy(con)
    fila = con.execute(
        """SELECT m.* FROM mensajes m WHERE m.persona_id=? AND m.direccion='saliente' AND m.clave LIKE ?
              AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
            ORDER BY m.id DESC LIMIT 1""", (persona_id, f"cierre:{hoy}:%")).fetchone()
    if fila and solo_abierta and ajuste(con, f"revision:{hoy}"):
        return None
    return fila


# ---------------------------------------------------------------- respuestas
def responder(con, persona_id, pregunta, texto=None, boton=None):
    """Respuesta a una pregunta del cierre. Nunca se queda callado: si no entiende, repregunta con botones."""
    partes = pregunta["clave"].split(":")          # puede traer más partes (una hora «17:00» tiene «:»)
    hoy, objetivo, paso = partes[1], partes[2], partes[3]
    entrada = boton or texto or ""
    if paso == "lectura":
        return _lectura(con, persona_id, hoy, entrada)
    tarea = con.execute("SELECT * FROM tareas WHERE id=?", (objetivo,)).fetchone()
    if paso == "resultado":
        return _resultado(con, persona_id, hoy, dict(tarea), entrada, texto_libre=not boton)
    if paso == "cantidad":
        return _cantidad(con, persona_id, hoy, dict(tarea), entrada)
    if paso in ("causa", "causa_texto", "causa_parcial", "causa_parcial_texto"):
        return _causa(con, persona_id, hoy, dict(tarea), entrada, paso)
    return {"accion": "ninguna"}


def _resultado(con, persona_id, hoy, tarea, entrada, texto_libre):
    t = _plano(entrada)
    if t in ("terminada", "terminado", "lista", "listo"):
        return _guardar_y_seguir(con, persona_id, hoy, tarea, "terminada", 100)
    if t == "avance parcial":
        return _pedir_cantidad(con, persona_id, hoy, tarea)
    if t == "no se hizo":
        return _pedir_causa(con, persona_id, hoy, tarea)
    if texto_libre:
        # LECTURA R8: el texto o la nota de voz que nombra recintos se lee en voz/extraer.py (cada recinto con su estado)
        from voz import extraer
        por_recinto = extraer.cierre_libre(con, persona_id, hoy, tarea, entrada)
        if por_recinto:
            return por_recinto
        leido = _leer_mensaje(con, persona_id, hoy, entrada)
        if leido:
            return leido
        r = resultado_de_texto(entrada)
        if r:
            resultado, pct, causa = r
            if resultado == "no_terminada":
                return _no_terminada(con, persona_id, hoy, tarea)
            if resultado == "parcial" and pct is None:
                return _pedir_cantidad(con, persona_id, hoy, tarea)
            if resultado == "no_se_hizo" and causa is None:
                return _pedir_causa(con, persona_id, hoy, tarea)
            if resultado == "parcial":
                causa = causa or causa_dicha(entrada)      # R9: «al 50, faltó yeso» trae su causa
            return _guardar_y_seguir(con, persona_id, hoy, tarea, resultado, pct, causa=causa,
                                     causa_texto=entrada if resultado == "no_se_hizo" or causa else None)
    desc = avisos.descripcion(con, tarea["id"])
    notificar(persona_id, f"No te entendí. {desc.capitalize()}: ¿cómo {avisos.segun(desc, 'quedó', 'quedaron')}? "
                          "Toca un botón o escríbeme, por ejemplo, «terminada», «a la mitad» o «no, faltó material».",
              tarea_id=tarea["id"], botones=BOTONES_RESULTADO, clave=f"cierre:{hoy}:{tarea['id']}:resultado:{ahora(con)}",
              con=con)
    _reetiquetar(con, persona_id, f"cierre:{hoy}:{tarea['id']}:resultado")
    return {"accion": "repregunta"}


def _no_terminada(con, persona_id, hoy, tarea):
    """Dijo que no o que lo termina después: no se anota «terminada». Se pregunta lo que falta saber, con botones."""
    desc = avisos.descripcion(con, tarea["id"])
    clave = f"cierre:{hoy}:{tarea['id']}:resultado"
    notificar(persona_id, f"Entendí que {desc} no {avisos.segun(desc, 'quedó terminado', 'quedaron terminados')} hoy. "
                          f"¿{avisos.segun(desc, 'Quedó', 'Quedaron')} a medias o no se {avisos.segun(desc, 'hizo', 'hicieron')}?",
              tarea_id=tarea["id"], botones=["Avance parcial", "No se hizo"],
              clave=f"{clave}:{ahora(con)}:{_n_mensajes(con)}", con=con)
    _reetiquetar(con, persona_id, clave)
    return {"accion": "repregunta", "tarea": tarea["id"], "motivo": "no_terminada"}


TIPO_RECINTO = {"DOR": r"dormitorios?|dormi|dorm|pieza", "BAN": r"banos?", "EST": r"estar|living", "PAS": r"pasillos?"}


def _leer_por_recinto(con, persona_id, hoy, preguntada, entrada):
    """«el baño no», «solo el dormi, el baño no», «el baño quedó al 50»: lo dicho va a la tarea del recinto que se
    nombra, aunque se haya preguntado por otra (ESPEC §15.5: nunca se atribuye a una tarea lo que se dijo de otra).
    Solo actúa si se nombra al menos un recinto distinto del preguntado; si no, sigue el flujo normal."""
    t = _plano(entrada)
    tareas = pendientes(con, persona_id, hoy)
    if preguntada["id"] not in {x["id"] for x in tareas}:
        tareas = [preguntada] + tareas
    if len(tareas) < 2:
        return None
    info = {}
    for x in tareas:
        r = con.execute("SELECT tipo, depto FROM recintos WHERE id=?", (x["recinto_id"],)).fetchone()
        info[x["id"]] = (r["tipo"], str(r["depto"]))
    menciones = []
    for x in tareas:
        tipo, depto = info[x["id"]]
        patron_tipo = TIPO_RECINTO.get(tipo)
        unico = sum(1 for y in tareas if info[y["id"]][0] == tipo) == 1
        pos = None
        m = re.search(rf"\b({patron_tipo})\b(\s+(del?\s+)?)?{depto}\b", t) if patron_tipo else None
        if m:
            pos = m.start()
        elif re.search(rf"\b{depto}\b", t) and sum(1 for y in tareas if info[y["id"]][1] == depto) == 1:
            pos = re.search(rf"\b{depto}\b", t).start()
        elif patron_tipo and unico:
            m = re.search(rf"\b({patron_tipo})\b", t)
            pos = m.start() if m else None
        if pos is not None:
            menciones.append((pos, x))
    if not menciones or all(x["id"] == preguntada["id"] for _, x in menciones):
        return None
    menciones.sort(key=lambda p: p[0])
    prefijo = t[:menciones[0][0]]
    terminadas, no_terminadas, parciales = [], [], []
    for i, (pos, x) in enumerate(menciones):
        tramo = t[pos:menciones[i + 1][0] if i + 1 < len(menciones) else len(t)]
        r = resultado_de_texto(tramo)
        if r is None and re.search(r"\bsolo\b", prefijo):
            r = ("terminada", 100, None)               # «solo el dormi…»: lo nombrado sin negación quedó hecho
        if r is None:
            return None                                # no queda claro: el flujo normal repregunta
        if r[0] == "terminada":
            terminadas.append(x)
        elif r[0] == "parcial" and r[1]:
            parciales.append((x, r[1]))
        else:
            no_terminadas.append((x, r))
    for x in terminadas:
        _guardar(con, persona_id, hoy, x, "terminada", 100)
    for x, pct in parciales:
        _guardar(con, persona_id, hoy, x, "parcial", pct)
    if no_terminadas:
        x, r = no_terminadas[0]
        if r[0] == "no_se_hizo" and r[2]:
            _guardar(con, persona_id, hoy, x, "no_se_hizo", 0, causa=r[2], causa_texto=entrada)
            return _siguiente(con, persona_id, hoy)
        if r[0] == "parcial":
            return _pedir_cantidad(con, persona_id, hoy, x)
        return _no_terminada(con, persona_id, hoy, x)
    return _siguiente(con, persona_id, hoy)


def _reetiquetar(con, persona_id, clave):
    """La repregunta lleva una clave con hora (para no deduplicarse); se deja con la clave del paso para el reparto."""
    fila = con.execute("SELECT id FROM mensajes WHERE persona_id=? AND clave LIKE ? ORDER BY id DESC LIMIT 1",
                       (persona_id, clave + ":%")).fetchone()
    if fila:
        con.execute("UPDATE mensajes SET clave=? WHERE id=?", (clave, fila[0]))


def resultado_de_texto(texto):
    """(resultado, avance_pct, causa) desde un texto libre, o None."""
    t = _plano(texto)
    # una duda no es un resultado: «no sé», «ni idea», «creo que sí» se repreguntan (nunca terminada ni no_se_hizo)
    if re.search(r"\bno (lo )?se\b(?!\s+(hizo|hicieron|pudo|pudieron|alcanzo|alcanzaron|termino|terminaron|avanzo|empezo|hace))"
                 r"|\bni idea\b|\bno (estoy|toy) segur|\bcreo que\b|\ba lo mejor\b|\btal vez\b|\bquizas?\b", t):
        return None
    pct = None
    # «quedó al 50» sin «%» también es un porcentaje (no «al 302»: un recinto tiene tres cifras)
    m = re.search(r"\b(\d{1,3})\s*(%|por ?ciento)", t) or re.search(r"\bal\s+(\d{1,2}|100)\b(?!\s*(m2|m|metros|mts|ml)\b)", t)
    if m:
        pct = min(100, int(m.group(1)))
    elif re.search(r"\bla mitad\b|\ba medias\b|\bmitad\b", t):
        pct = 50
    elif re.search(r"\bcasi\b", t):
        pct = 80
    if pct is not None and pct >= 100:
        return "terminada", 100, None
    if pct is not None and pct > 0:
        return "parcial", pct, None
    if pct == 0:
        return "no_se_hizo", 0, clasificar_causa(t)
    hecho = re.search(r"\b(termin|list[oa]s?\b|quedo|cerramos|instalad|ya esta|hecho|hecha|completo|completa)", t)
    # «faltó poquito», «falta la caja», «terminamos pero falta…»: avance parcial (se pregunta cuánto), no «no se hizo»
    if re.search(r"\b(a medias|parcial|avanzamos|avance|quedo a medio|falta poco|falta un poco)\b", t) or \
            re.search(r"\bfalt(o|a|aron)\b\s+(un\s+)?(poco|poquito|poquitito|detalle|terminar|la caja|el remate|harto)", t) or \
            (hecho and re.search(r"\bfalt(o|a|an|aron)\b", t) and not clasificar_causa(t)):
        return "parcial", None, None
    no = re.search(r"\bno (se )?(hizo|hicimos|partimos|partio|alcanzamos|alcanzo|pudimos|pudo|se pudo|empezamos|empezo)\b|"
                   r"\bnada\b|\bfalt(o|aron|a)\b|\bsin (material|gente|andamio)\b|\bno$|^no\b", t)
    if no:
        return "no_se_hizo", 0, clasificar_causa(t)
    # ESPEC §15.5: un futuro no es un sí y una negación no es «terminado» («el baño no, mañana lo terminamos»,
    # «quedó pendiente», «todavía»): quien llama repregunta si quedó a medias o no se hizo
    if negacion_o_futuro(t):
        return "no_terminada", None, None
    if hecho or re.search(r"\b(si|ok)\b", t) \
            or re.fullmatch(r"(👍|✅|👌|💪|si+|sip|dale|ya)[!. ]*", (texto or "").strip().lower()):
        return "terminada", 100, None
    return None


def negacion_o_futuro(t):
    """«no», «pendiente», «mañana lo…», «todavía», «aún», «vamos a…»: lo dicho no es «terminado hoy»."""
    return bool(re.search(r"\bno\b|\bpendiente|\bmanana\b|\btodavia\b|\baun\b|\bvamos a\b|\bva a\b|\bvan a\b|"
                          r"\b(lo|la|los|las) (terminamos|cerramos|hacemos) (el lunes|el martes|el miercoles|el jueves|"
                          r"el viernes|el sabado|despues|luego)", t))


def _leer_mensaje(con, persona_id, hoy, entrada):
    """Un mensaje libre que cuenta varias tareas («todo listo», «el 301 listo y el baño a medias»)."""
    t = _plano(entrada)
    faltan = pendientes(con, persona_id, hoy)
    if not faltan:
        return None
    if re.search(r"\b(todo|todas|todos)\b.*\b(list|termin|hech|ok)|\b(termin|list)\w*\b.*\btodo\b", t) and \
            not re.search(r"\bno\b|\bmenos\b|\bexcepto\b|\bsalvo\b|\bpero\b", t):
        for tarea in faltan:
            _guardar(con, persona_id, hoy, tarea, "terminada", 100)
        return _siguiente(con, persona_id, hoy)
    from voz.extraer import leer
    cat = [dict(x, **dict(con.execute("SELECT tipo, piso, depto FROM recintos WHERE id=?", (x["recinto_id"],)).fetchone()))
           for x in faltan]
    leido = leer(con, persona_id, entrada, cat)
    if not leido["fijas"]:
        return None
    for item in leido["fijas"]:
        tarea = next(x for x in faltan if x["id"] == item["tarea_id"])
        pct = int(item["avance_pct"])
        resultado = "terminada" if pct >= 100 else "parcial" if pct > 0 else "no_se_hizo"
        causa = item.get("causa") or (clasificar_causa(entrada) if resultado == "no_se_hizo" else None)
        _guardar(con, persona_id, hoy, tarea, resultado, pct, cantidad=item.get("cantidad"), causa=causa,
                 causa_texto=entrada if resultado == "no_se_hizo" else None)
    return _siguiente(con, persona_id, hoy)


def _pedir_cantidad(con, persona_id, hoy, tarea, inmediato=False):
    p = con.execute("SELECT unidad FROM partidas WHERE id=?", (tarea["partida_id"],)).fetchone()[0].replace("m2", "m²")
    _notificar_paso(con, persona_id, f"¿Cuánto quedó de {avisos.descripcion(con, tarea['id'])}? Lo planificado son "
                                     f"{textos.numero(tarea['cantidad'])} {p}. Toca un porcentaje o escríbeme los metros.",
                    f"cierre:{hoy}:{tarea['id']}:cantidad", tarea_id=tarea["id"], botones=BOTONES_PARCIAL,
                    inmediato=inmediato)
    return {"accion": "pregunta_cantidad"}


def _cantidad(con, persona_id, hoy, tarea, entrada):
    t = _plano(entrada)
    # LECTURA R9: la causa que ya dijo en la nota («quedó a medias, faltó yeso cartón») no se vuelve a preguntar
    dicha = json.loads(ajuste(con, f"cierre_causa_dicha:{hoy}:{tarea['id']}") or "null") or {}
    if dicha:
        guardar_ajuste(con, f"cierre_causa_dicha:{hoy}:{tarea['id']}", "")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(%|por ?ciento|m2|m²|metros|mts|m\b|un|unidades)?", t)
    if not m and re.match(r"(nada|cero|ninguno|ninguna)\b", t):
        m = None
        r = ("no_se_hizo", 0, clasificar_causa(entrada))     # LECTURA R9: «nada» / «cero» a «¿Cuánto quedó?»
    else:
        r = None
    if not m:
        r = r or resultado_de_texto(entrada)
        if r and r[0] == "no_se_hizo":
            # LECTURA R9: «nada, no llegó el yeso cartón» → no se hizo, con su causa (antes se perdía la causa)
            causa = r[2] or clasificar_causa(entrada) or dicha.get("causa")
            if causa:
                return _guardar_y_seguir(con, persona_id, hoy, tarea, "no_se_hizo", 0, causa=causa,
                                         causa_texto=entrada if causa != dicha.get("causa") else dicha.get("texto"))
            return _pedir_causa(con, persona_id, hoy, tarea)
        if r and r[1] is not None:
            return _guardar_y_seguir(con, persona_id, hoy, tarea, r[0], r[1])
        notificar(persona_id, "Necesito un número: el porcentaje o los metros.", tarea_id=tarea["id"],
                  botones=BOTONES_PARCIAL, clave=f"cierre:{hoy}:{tarea['id']}:cantidad:{ahora(con)}", con=con)
        _reetiquetar(con, persona_id, f"cierre:{hoy}:{tarea['id']}:cantidad")
        return {"accion": "repregunta"}
    valor = float(m.group(1).replace(",", "."))
    if m.group(2) in ("%", "por ciento", "porciento") or (m.group(2) is None and valor <= 100 and "%" in entrada):
        pct, cantidad = int(valor), None
    elif m.group(2) is None and valor > tarea["cantidad"]:
        pct, cantidad = min(100, int(valor)), None
    else:
        pct, cantidad = min(100, int(round(100 * valor / tarea["cantidad"]))), valor
    resultado = "terminada" if pct >= 100 else "parcial" if pct > 0 else "no_se_hizo"
    if dicha and resultado != "terminada":
        return _guardar_y_seguir(con, persona_id, hoy, tarea, resultado, pct if resultado == "parcial" else 0,
                                 cantidad=cantidad if resultado == "parcial" else None,
                                 causa=dicha.get("causa"), causa_texto=dicha.get("texto"))
    if resultado == "no_se_hizo":
        return _pedir_causa(con, persona_id, hoy, tarea)
    return _guardar_y_seguir(con, persona_id, hoy, tarea, resultado, pct, cantidad=cantidad)


def _pedir_causa(con, persona_id, hoy, tarea):
    desc = avisos.descripcion(con, tarea["id"])
    _notificar_paso(con, persona_id,
                    f"¿Por qué {avisos.segun(desc, 'no se hizo', 'no se hicieron')} {desc}? Toca una causa o escríbemela "
                    "(material, tarea previa, cuadrilla, equipo, subcontrato, protocolo, clima u otra).",
                    f"cierre:{hoy}:{tarea['id']}:causa", tarea_id=tarea["id"], botones=BOTONES_CAUSA)
    return {"accion": "pregunta_causa"}


def _causa(con, persona_id, hoy, tarea, entrada, paso):
    # R9: la causa de un avance parcial va con su propio paso («causa_parcial»): la tarea ya no está pendiente (su
    # avance está leído) y el texto libre igual tiene que llegar aquí, también después de la revisión de las 18:00
    pregunta = "causa_parcial" if paso.startswith("causa_parcial") else "causa"
    t = _plano(entrada)
    if paso == pregunta and t == "otra causa":
        _notificar_paso(con, persona_id, "Cuéntame en una frase qué pasó.", f"cierre:{hoy}:{tarea['id']}:{pregunta}_texto",
                        tarea_id=tarea["id"])
        return {"accion": "pregunta_causa"}
    causa = clasificar_causa(entrada)
    if causa is None and paso == pregunta and len(t) < 4:
        notificar(persona_id, "No te entendí la causa. Toca un botón o escríbela en una frase.", tarea_id=tarea["id"],
                  botones=BOTONES_CAUSA, clave=f"cierre:{hoy}:{tarea['id']}:{pregunta}:{ahora(con)}", con=con)
        _reetiquetar(con, persona_id, f"cierre:{hoy}:{tarea['id']}:{pregunta}")
        return {"accion": "repregunta"}
    texto_causa = None if t in ("material", "tarea previa") else entrada
    parcial = _borrador_parcial(con, hoy, tarea["id"])
    if parcial:                      # R9: la causa de un avance parcial; el avance dicho se mantiene
        return _guardar_y_seguir(con, persona_id, hoy, tarea, "parcial", parcial["avance_pct"],
                                 cantidad=parcial["cantidad"], causa=causa or "otra", causa_texto=texto_causa)
    return _guardar_y_seguir(con, persona_id, hoy, tarea, "no_se_hizo", 0, causa=causa or "otra",
                             causa_texto=texto_causa)


# R9 (verif R8 last_planner #1): un avance parcial de una tarea que debía terminar hoy es un compromiso no cumplido y
# lleva su causa, igual que un «No se hizo» (Last Planner: toda tarea no cumplida tiene su causa, ESPEC §15.7). Una tarea
# de varios días que avanza antes de su último día va al día: no se le pregunta por qué.
_CAUSA_DICHA = re.compile(r"\b(porque|por que|ya que|debido a|por falta|por culpa|falt(o|aron|a)|no lleg(o|aron)|"
                          r"se acabo|se acabaron|no hab(ia|io)|sin)\b")


def causa_dicha(texto):
    """La causa que el capataz dijo junto con el avance («quedó a la mitad porque faltó yeso»), o None. Solo se lee lo
    que viene después de «porque / faltó / no llegó…»: el nombre de la tarea («la pasta del estar») no es una causa."""
    t = _plano(texto)
    m = _CAUSA_DICHA.search(t)
    return clasificar_causa(t[m.start():]) if m else None


def _borrador_parcial(con, hoy, tarea_id):
    if not _hay_borrador(con):
        return None
    f = con.execute("SELECT * FROM cierre_borrador WHERE fecha=? AND tarea_id=? AND resultado='parcial'",
                    (hoy, tarea_id)).fetchone()
    return dict(f) if f else None


def _ya_es_cierre(con, persona_id, hoy):
    """¿Ya pasó la hora del cierre (Tfin − 60)? Antes, un avance parcial es lo que va del día: no se pregunta «¿Por qué
    no se terminó hoy?» a mediodía."""
    if ajuste(con, f"cierre_estado:{hoy}:{persona_id}"):
        return True
    from . import agenda
    try:
        momento = agenda.hito(hoy, "cierre")
    except Exception:
        momento = None
    limite = momento.strftime("%H:%M") if momento else "17:00"
    return ahora(con)[11:16] >= limite


def _parcial_sin_causa(con, persona_id, hoy):
    """La primera tarea leída como avance parcial, que debía terminar hoy y todavía no tiene causa (o None). Solo desde
    la hora del cierre."""
    if not _hay_borrador(con) or not _ya_es_cierre(con, persona_id, hoy):
        return None
    solo = json.loads(ajuste(con, f"correccion:{hoy}:{persona_id}") or "null")
    for f in con.execute("""SELECT t.* FROM cierre_borrador b JOIN tareas t ON t.id=b.tarea_id
                             WHERE b.fecha=? AND b.persona_id=? AND b.resultado='parcial' AND b.causa IS NULL
                               AND t.fecha_fin<=? ORDER BY b.tarea_id""", (hoy, persona_id, hoy)).fetchall():
        if solo is None or f["id"] in solo:
            return dict(f)
    return None


def espera_causa(con, hoy, tarea_id):
    """Para canal/entrantes._cierre_cubierto: la tarea ya no está «pendiente» (su avance parcial está leído), pero el
    cierre todavía espera su causa («¿Por qué no se terminó hoy?» → «Otra causa» → «Cuéntame en una frase…»)."""
    try:
        return bool(con.execute("""SELECT 1 FROM cierre_borrador b JOIN tareas t ON t.id=b.tarea_id
                                    WHERE b.fecha=? AND b.tarea_id=? AND b.resultado='parcial' AND b.causa IS NULL
                                      AND t.fecha_fin<=?""", (hoy, tarea_id, hoy)).fetchone())
    except Exception:
        return False


def _pedir_causa_parcial(con, persona_id, hoy, tarea, inmediato=False, intro=""):
    b = _borrador_parcial(con, hoy, tarea["id"]) or {}
    pct = int(b.get("avance_pct") or 0)
    desc = avisos.descripcion(con, tarea["id"])
    cuanto = "a la mitad" if pct == 50 else f"al {pct} %"
    _notificar_paso(con, persona_id,
                    (f"{intro} " if intro else "") +
                    f"{desc.capitalize()} {avisos.segun(desc, 'quedó', 'quedaron')} {cuanto}. ¿Por qué no "
                    f"{avisos.segun(desc, 'se terminó', 'se terminaron')} hoy? Toca una causa o escríbemela "
                    "(material, tarea previa, cuadrilla, equipo, subcontrato, protocolo, clima u otra).",
                    f"cierre:{hoy}:{tarea['id']}:causa_parcial", tarea_id=tarea["id"], botones=BOTONES_CAUSA,
                    inmediato=inmediato)
    return {"accion": "pregunta_causa", "tarea": tarea["id"], "motivo": "avance_parcial"}


# ---------------------------------------------------------------- guardar, seguir y leer de vuelta
def _reporte_del_cierre(con, persona_id, hoy):
    rid = ajuste(con, f"cierre_reporte:{hoy}:{persona_id}")
    if rid:
        return rid
    rid = siguiente_id(con, "reportes", "REP-", 3, hueco=True)
    con.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,?)",
                (rid, ahora(con), persona_id, "Cierre de jornada (botones y texto)", f"cierre:{hoy}"))
    guardar_ajuste(con, f"cierre_reporte:{hoy}:{persona_id}", rid)
    return rid


CAUSAS_QUE_ABREN = ("material", "mano_obra", "equipo", "subcontrato")


def _guardar(con, persona_id, hoy, tarea, resultado, pct, cantidad=None, causa=None, causa_texto=None):
    """ESPEC §21.1 (R8): lo que el capataz contesta en el cierre (botón, texto o audio) queda en el borrador, por
    confirmar. No entra a cierre_tarea, reporte_tarea, compromisos ni al PPC, y no avisa a nadie, hasta su «Sí,
    correcto» (_registrar_borrador) o hasta la regla sin respuesta de las 18:00 (consolidar_cierres_sin_confirmar)."""
    _borrador_listo(con)
    con.execute("""INSERT OR REPLACE INTO cierre_borrador(fecha, tarea_id, persona_id, resultado, avance_pct, cantidad, causa,
                                                         causa_texto, hora, confirmado, reporte_id)
                   VALUES(?,?,?,?,?,?,?,?,?,0,NULL)""",
                (hoy, tarea["id"], persona_id, resultado, int(pct), cantidad, causa, causa_texto, ahora(con)))


def _abrir_causas(con, persona_id, hoy):
    """Con la lectura confirmada (o vencida a las 18:00), las causas del cierre abren su restricción y avisan."""
    rid = ajuste(con, f"cierre_reporte:{hoy}:{persona_id}")
    if not rid:
        return
    for clave, causa in con.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE ? AND valor!=''",
                                    (f"cierre_causa:{rid}:%",)).fetchall():
        tid = clave.split(":")[2]
        con.execute("UPDATE reporte_tarea SET causa=? WHERE reporte_id=? AND tarea_id=?", (causa, rid, tid))
        guardar_ajuste(con, clave, "")
    from .motor import sincronizar_reportes
    sincronizar_reportes(con)


def consolidar_cierres_sin_confirmar(con, hoy=None):
    """Regla sin respuesta: a las 18:00, el cierre leído y no confirmado se toma como declarado (confirmado=0) y sus
    causas abren su restricción."""
    hoy = hoy or fecha_hoy(con)
    personas = con.execute("SELECT DISTINCT persona_id FROM cierre_borrador WHERE fecha=?",
                           (hoy,)).fetchall() if _hay_borrador(con) else []
    for (persona,) in personas:
        if _registrar_borrador(con, persona, hoy, 0):
            bitacora.anotar(con, "reporte", f"Cierre sin confirmar: {avisos.etiqueta(con, persona)} no contestó la lectura",
                            "A las 18:00 lo leído queda como declarado sin confirmar (regla sin respuesta).",
                            personas=[persona])
    for (persona,) in con.execute("SELECT DISTINCT persona_id FROM cierre_tarea WHERE fecha=? AND confirmado=0",
                                  (hoy,)).fetchall():
        _abrir_causas(con, persona, hoy)


def _guardar_y_seguir(con, persona_id, hoy, tarea, resultado, pct, **kw):
    _guardar(con, persona_id, hoy, tarea, resultado, pct, **kw)
    return _siguiente(con, persona_id, hoy)


def _en_correccion(con, persona_id, hoy, faltan):
    """Mientras corre una corrección (corregir_por_texto), el paso a paso pregunta solo por las tareas corregidas."""
    solo = json.loads(ajuste(con, f"correccion:{hoy}:{persona_id}") or "null")
    return faltan if solo is None else [t for t in faltan if t["id"] in solo]


def _siguiente(con, persona_id, hoy):
    faltan = _en_correccion(con, persona_id, hoy, pendientes(con, persona_id, hoy))
    if faltan:
        hechas = len(filas_de_hoy(con, persona_id, hoy))
        _preguntar_tarea(con, persona_id, faltan[0], hoy, n=hechas + 1, total=hechas + len(faltan))
        return {"accion": "siguiente", "tarea": faltan[0]["id"]}
    sin_causa = _parcial_sin_causa(con, persona_id, hoy)
    if sin_causa:                    # R9: antes de leer de vuelta, la causa de lo que quedó a medias
        return _pedir_causa_parcial(con, persona_id, hoy, sin_causa)
    return _leer_de_vuelta(con, persona_id, hoy)


def texto_entendido(con, persona_id, hoy):
    partes = []
    for f in filas_de_hoy(con, persona_id, hoy):
        desc = avisos.descripcion(con, f["tarea_id"])
        if f["resultado"] == "terminada":
            partes.append(f"{desc}, {avisos.terminado(desc)}")
        elif f["resultado"] == "parcial":
            cant = ""
            if f["cantidad"]:
                u = con.execute("SELECT p.unidad FROM tareas t JOIN partidas p ON p.id=t.partida_id WHERE t.id=?",
                                (f["tarea_id"],)).fetchone()[0].replace("m2", "m²")
                cant = f" ({textos.numero(f['cantidad'])} {u})"
            causa = f" (causa: {NOMBRE_CAUSA.get(f['causa'], 'otra').lower()})" if f["causa"] else ""
            partes.append(f"{desc}, avance parcial al {f['avance_pct']} %{cant}{causa}")
        elif not f["causa"]:             # una corrección «no lo terminamos» sin causa dicha
            partes.append(f"{desc}, sin terminar")
        else:
            partes.append(f"{desc}, {avisos.segun(desc, 'no se hizo', 'no se hicieron')} "
                          f"(causa: {NOMBRE_CAUSA.get(f['causa'], 'otra').lower()})")
    return "; ".join(partes)


def _leer_de_vuelta(con, persona_id, hoy, inmediato=False):
    entendido = texto_entendido(con, persona_id, hoy)
    n = con.execute("SELECT count(*) FROM mensajes WHERE persona_id=? AND clave LIKE ?",
                    (persona_id, f"cierre:{hoy}:{persona_id}:lectura%")).fetchone()[0]
    notificar(persona_id, f"Entendí: {entendido}. ¿Correcto?", botones=BOTONES_LECTURA,
              clave=f"cierre:{hoy}:{persona_id}:lectura" + (f":{n}" if n else ""), con=con, inmediato=inmediato)
    if n:
        _reetiquetar(con, persona_id, f"cierre:{hoy}:{persona_id}:lectura")
    guardar_ajuste(con, f"cierre_estado:{hoy}:{persona_id}", "respondido")
    return {"accion": "lectura"}


def _lectura(con, persona_id, hoy, entrada):
    t = _plano(entrada)
    if t.startswith("corregir") or re.search(r"\b(no|mal|error|equivoc|cambi)", t):
        tareas = [r[0] for r in con.execute("SELECT tarea_id FROM cierre_borrador WHERE fecha=? AND persona_id=?",
                                           (hoy, persona_id))] if _hay_borrador(con) else []
        if not tareas and con.execute("SELECT 1 FROM cierre_tarea WHERE fecha=? AND persona_id=?",
                                      (hoy, persona_id)).fetchone():
            # «Corregir» después de «Sí, correcto» (o de la regla de las 18:00): se reabre (D2), deshaciendo lo que
            # eso liberó; no se contesta «ya estaba confirmado»
            r = corregir_por_texto(con, persona_id, entrada if _plano(entrada) != "corregir" else "Corregir")
            if r:
                return {**r, "accion_cierre": "corregir"}
        # lo leído y sin confirmar nunca entró al registro: basta con borrarlo del borrador
        for tid in tareas:
            con.execute("DELETE FROM cierre_borrador WHERE fecha=? AND tarea_id=?", (hoy, tid))
        # Después de «Corregir» siempre sale una pregunta nueva con botones; nunca un «queda anotado» sin anotar nada.
        faltan = _en_correccion(con, persona_id, hoy, pendientes(con, persona_id, hoy)) or [
            dict(con.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()) for tid in tareas]
        if not faltan:
            notificar(persona_id, "Lo de hoy ya estaba confirmado y no borré nada. Si algo cambió, escríbeme cómo quedó "
                                  "la tarea (por ejemplo, «el baño 302 quedó a la mitad») y lo corrijo.",
                      clave=f"cierre_sin_cambios:{hoy}:{persona_id}:{ahora(con)}:{_n_mensajes(con)}", con=con)
            return {"accion": "corregir", "borradas": []}
        _preguntar_tarea(con, persona_id, faltan[0], hoy,
                         intro="Borré lo que había anotado. Vamos de nuevo" + (", una por una." if len(faltan) > 1 else "."),
                         n=1, total=len(faltan))
        return {"accion": "corregir", "borradas": tareas}
    if re.search(r"\b(si|correcto|ok|dale|bien|exacto|perfecto|asi es|confirmo)\b", t) or \
            re.fullmatch(r"(👍|✅|👌)+", (entrada or "").strip()):
        _registrar_borrador(con, persona_id, hoy, 1)          # §21.1: recién ahora entra al registro y al PPC
        con.execute("UPDATE cierre_tarea SET confirmado=1 WHERE fecha=? AND persona_id=?", (hoy, persona_id))
        guardar_ajuste(con, f"cierre_estado:{hoy}:{persona_id}", "confirmado")
        guardar_ajuste(con, f"correccion:{hoy}:{persona_id}", "")
        desde = con.execute("SELECT COALESCE(MAX(rowid), 0) FROM mensajes").fetchone()[0]
        _abrir_causas(con, persona_id, hoy)
        _estado_por_cierre(con, persona_id, hoy)
        rid = ajuste(con, f"cierre_reporte:{hoy}:{persona_id}")
        acusado = rid and con.execute("SELECT 1 FROM mensajes WHERE clave=? AND persona_id=? AND rowid>?",
                                      (f"reporte:{rid}:capataz", persona_id, desde)).fetchone()
        if not acusado:       # con un «no» por material u otra causa, «Anoté que … no partió…» ya es el acuse (uno solo)
            ya = con.execute("SELECT count(*) FROM mensajes WHERE clave LIKE ?",
                             (f"cierre_gracias:{hoy}:{persona_id}%",)).fetchone()[0]
            notificar(persona_id, "Gracias, queda registrado." + (" A las 19:30 te confirmo si mañana parte lo tuyo."
                                                                  if ahora(con)[11:16] < "19:30" else ""),
                      clave=f"cierre_gracias:{hoy}:{persona_id}" + (f":{rid}" if rid else "") + (f":{ya}" if ya else ""),
                      con=con)
        if ajuste(con, f"revision:{hoy}"):
            from .motor import reevaluar
            reevaluar(persona_id, con=con)        # llegó después de la revisión: se recalcula lo que depende de esto
        return {"accion": "confirmado"}
    notificar(persona_id, f"¿Está bien lo que anoté? {texto_entendido(con, persona_id, hoy)}.", botones=BOTONES_LECTURA,
              clave=f"cierre:{hoy}:{persona_id}:lectura:{ahora(con)}", con=con)
    _reetiquetar(con, persona_id, f"cierre:{hoy}:{persona_id}:lectura")
    return {"accion": "repregunta"}


CIERRE_TERMINADA = "Cierre de jornada confirmado"          # + « (REP-…): terminada (100 %)»


def _motivo_cierre(rid, texto):
    """«Cierre de jornada confirmado (REP-006): terminada (100 %)». La referencia al reporte del cierre deja el cambio
    en la rama del «Sí, correcto» en /escenario (servidor._atribuir_efectos, regla 1)."""
    return f"{CIERRE_TERMINADA}{f' ({rid})' if rid else ''}: {texto}"


def _estado_por_cierre(con, persona_id, hoy):
    """ESPEC §3 (R9, escenario_vivo #6): con el cierre confirmado, el tablero dice lo que dijo el capataz.
    Terminada → «cumplida». Parcial o no hecha → su estado real (en ejecución, o bloqueada si la causa abrió una
    restricción), con el resultado en el evento. La imagen igual se revisa a las 18:00: motor.revisar_recetas no se
    salta una previa que quedó cumplida por el cierre de hoy (§17.4). «Corregir» la devuelve a en ejecución."""
    from .estados import anotar_evento, cambiar_estado
    rid = ajuste(con, f"cierre_reporte:{hoy}:{persona_id}")
    for f in con.execute("SELECT tarea_id, resultado, avance_pct, causa FROM cierre_tarea WHERE fecha=? AND persona_id=?",
                         (hoy, persona_id)).fetchall():
        tid, resultado, pct, causa = f[0], f[1], int(f[2] or 0), f[3]
        estado = (con.execute("SELECT estado FROM tareas WHERE id=?", (tid,)).fetchone() or [None])[0]
        if estado == "cumplida":
            continue                 # ya quedó así (un «Sí» anterior de hoy): no se repite el evento
        if resultado == "terminada" and pct >= 100:
            # un bloqueo no lo levanta el cierre: lo decide el jefe de terreno (estados.cambiar_estado, §17.2)
            if estado != "bloqueada" and cambiar_estado(con, tid, "cumplida", _motivo_cierre(rid, "terminada (100 %)"),
                                                        persona_id):
                continue
            texto = "terminada (100 %)"
        elif resultado == "parcial":
            texto = f"avance parcial al {pct} %" + (f" (causa: {NOMBRE_CAUSA.get(causa, causa).lower()})" if causa else "")
        else:
            texto = "no se hizo" + (f" (causa: {NOMBRE_CAUSA.get(causa, causa).lower()})" if causa else "")
        motivo = _motivo_cierre(rid, texto)
        if not con.execute("SELECT 1 FROM eventos_tarea WHERE tarea_id=? AND motivo=? AND substr(fecha_hora,1,10)=?",
                           (tid, motivo, hoy)).fetchone():
            anotar_evento(con, tid, "cierre", motivo, persona_id)


def _reabrir_estado(con, tarea_id, persona_id):
    """«Corregir» sobre una tarea que el cierre había dejado cumplida: vuelve a en ejecución hasta el nuevo «Sí,
    correcto»."""
    f = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    ultimo = con.execute("SELECT motivo, estado_anterior FROM eventos_tarea WHERE tarea_id=? AND estado_nuevo='cumplida' "
                         "ORDER BY rowid DESC LIMIT 1", (tarea_id,)).fetchone()
    if f and f[0] == "cumplida" and ultimo and (ultimo[0] or "").startswith(CIERRE_TERMINADA):
        from .estados import cambiar_estado
        cambiar_estado(con, tarea_id, "en_ejecucion", "Corrección del capataz: se reabre hasta que confirme", persona_id)


def reabrir_por_diferencia(con, tarea_id):
    """Para seguimiento._bloquear_por_diferencia (STOCK): si el cierre de hoy dejó la previa «cumplida» y la imagen
    confirma que no está terminada, el tablero vuelve a «en ejecución» (el PPC ya la cuenta no cumplida por la imagen,
    §15.7). Devuelve True si cambió."""
    f = con.execute("SELECT estado FROM tareas WHERE id=?", (tarea_id,)).fetchone()
    ultimo = con.execute("SELECT motivo, estado_anterior FROM eventos_tarea WHERE tarea_id=? AND estado_nuevo='cumplida' "
                         "ORDER BY rowid DESC LIMIT 1", (tarea_id,)).fetchone()
    if not (f and f[0] == "cumplida" and ultimo and (ultimo[0] or "").startswith(CIERRE_TERMINADA)):
        return False
    from .estados import cambiar_estado
    return cambiar_estado(con, tarea_id, "en_ejecucion",
                          "La imagen del recinto muestra una diferencia: vuelve a en ejecución hasta resolverla", "agente")


# ---------------------------------------------------------------- corregir después de confirmar (D2, ESPEC §20)
CORRECCION = re.compile(r"\b(me equivoque|nos equivocamos|equivoque|equivocado|equivocada|corrige|corrijo|corregir|"
                        r"correccion|perdon|en realidad|error)\b[:,.]?\s*")


def _registros_de_hoy(con, persona_id, hoy):
    """Lo que esta persona dejó anotado hoy, por tarea: {tarea: {"reportes": [...], "pct": n, "cierre": bool}}.
    Cuenta lo confirmado, lo declarado sin confirmar y lo que espera su «Sí, correcto»."""
    regs = {}
    for f in con.execute("""SELECT rt.tarea_id, rt.reporte_id, rt.avance_declarado_pct FROM reporte_tarea rt
                              JOIN reportes r ON r.id=rt.reporte_id
                             WHERE r.persona_id=? AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
                             ORDER BY r.fecha_hora, r.id""", (persona_id, hoy, ahora(con))):
        d = regs.setdefault(f[0], {"reportes": [], "pct": None, "cierre": False})
        d["reportes"].append(f[1])
        d["pct"] = f[2]
    for clave, valor in con.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'borrador:%' AND valor!=''").fetchall():
        rid = clave.split(":", 1)[1]
        rep = con.execute("SELECT persona_id, fecha_hora FROM reportes WHERE id=?", (rid,)).fetchone()
        if rep and rep[0] == persona_id and rep[1][:10] == hoy:
            for it in json.loads(valor):
                d = regs.setdefault(it["tarea_id"], {"reportes": [], "pct": None, "cierre": False})
                d["reportes"].append(rid)
                d["pct"] = it["avance_pct"]
    for f in filas_de_hoy(con, persona_id, hoy):
        d = regs.setdefault(f["tarea_id"], {"reportes": [], "pct": f["avance_pct"], "cierre": False})
        d["cierre"] = True
        if f["por_confirmar"]:
            d["pct"] = f["avance_pct"]
    return regs


def _deshacer(con, persona_id, hoy, tarea_id, reg, motivo):
    """Deja la tarea como antes de lo anotado: borra la declaración y el cierre de hoy, retira el borrador, cierra
    la restricción que ese reporte abrió (y le avisa a quien se le preguntó) y devuelve la tarea a su estado anterior.
    Queda en la bitácora con quién, cuándo y por qué."""
    from .estados import cambiar_estado
    from .herramientas import actualizar_restriccion
    desc = avisos.descripcion(con, tarea_id)
    antes = reg.get("pct")
    for rid in dict.fromkeys(reg["reportes"]):
        con.execute("DELETE FROM reporte_tarea WHERE reporte_id=? AND tarea_id=?", (rid, tarea_id))
        guardar_ajuste(con, f"cierre_causa:{rid}:{tarea_id}", "")
        borr = json.loads(ajuste(con, f"borrador:{rid}") or "null")
        if borr:
            quedan = [i for i in borr if i["tarea_id"] != tarea_id]
            guardar_ajuste(con, f"borrador:{rid}", json.dumps(quedan) if quedan else "")
        for r in con.execute("""SELECT * FROM restricciones WHERE tarea_id=? AND origen='reporte' AND detalle LIKE ?
                                   AND estado NOT IN ('liberada','vencida')""", (tarea_id, f"Reporte {rid}:%")).fetchall():
            actualizar_restriccion(con, r["id"], "liberada", por=persona_id, como="respuesta")
            if r["responsable_id"] and r["responsable_id"] != persona_id:
                notificar(r["responsable_id"], f"{avisos._nombre(con, r['responsable_id'])}: olvida mi aviso sobre {desc}. "
                                               f"{avisos.quien(con, persona_id).capitalize()} corrigió su reporte; "
                                               "por ahora no hay nada que revisar.",
                          tarea_id=tarea_id, clave=f"correccion_aviso:{r['id']}:{ahora(con)}", con=con)
        ev = con.execute("SELECT estado_anterior FROM eventos_tarea WHERE tarea_id=? AND motivo LIKE ? "
                         "ORDER BY fecha_hora, id LIMIT 1", (tarea_id, f"Reporte {rid}:%")).fetchone()
        if ev:
            cambiar_estado(con, tarea_id, ev[0], f"Corrección del capataz: {motivo[:80]}", persona_id)
    cierre_rid = ajuste(con, f"cierre_reporte:{hoy}:{persona_id}")
    if cierre_rid:                   # la línea del cierre ya registrada sale también de reporte_tarea
        con.execute("DELETE FROM reporte_tarea WHERE reporte_id=? AND tarea_id=?", (cierre_rid, tarea_id))
        guardar_ajuste(con, f"cierre_causa:{cierre_rid}:{tarea_id}", "")
    con.execute("DELETE FROM cierre_tarea WHERE fecha=? AND tarea_id=?", (hoy, tarea_id))
    if _hay_borrador(con):
        con.execute("DELETE FROM cierre_borrador WHERE fecha=? AND tarea_id=?", (hoy, tarea_id))
    _reabrir_estado(con, tarea_id, persona_id)      # R9: la «cumplida» que dejó el cierre vuelve a en ejecución
    # §21.2: el registro Last Planner vuelve a «comprometida»: el PPC deja de contarla hasta que se confirme de nuevo
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='compromisos'").fetchone():
        from .semana import asegurar_columnas
        asegurar_columnas(con)
        con.execute("""UPDATE compromisos SET estado='comprometida', causa=NULL, detalle=NULL, origen_causa=NULL,
                              causa_confirmada=NULL, cerrado_por=NULL, cerrado_en=NULL
                        WHERE tarea_id=? AND fecha=? AND estado IN ('cumplida','no_cumplida')""", (tarea_id, hoy))
    bitacora.anotar(con, "correccion", f"Corrección: {avisos.etiqueta(con, persona_id)} reabrió {desc}",
                    f"{tarea_id}: estaba anotada{f' al {antes} %' if antes is not None else ''}; queda por volver a "
                    f"confirmar. Lo que escribió: «{motivo[:160]}».", personas=[persona_id])


def _avisar_dependientes(con, persona_id, hoy, estados_antes, previas):
    """Si una tarea que dependía de lo corregido estaba liberada y ya no lo está, se le avisa a su capataz, siempre que
    ya se le hubiera dicho que partía."""
    for tid, antes in estados_antes.items():
        f = con.execute("SELECT t.estado, cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (tid,)).fetchone()
        if antes != "liberada" or f["estado"] == "liberada" or f["capataz_id"] == persona_id:
            continue
        desc = avisos.descripcion(con, tid)
        avisado = con.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND direccion='saliente' AND (tarea_id=? OR "
                              "lower(texto) LIKE ?)", (f["capataz_id"], tid, f"%{desc.lower()}%")).fetchone()
        if not avisado:
            continue
        previa = textos.unir([avisos.descripcion(con, p) for p in previas.get(tid, [])])
        nombre = avisos._nombre(con, f["capataz_id"])
        notificar(f["capataz_id"], f"{nombre + ': c' if nombre else 'C'}orrección: todavía no puedo confirmarte {desc}. "
                                   f"{avisos.quien(con, persona_id).capitalize()} corrigió cómo quedó {previa}. "
                                   "Te aviso apenas esté claro.",
                  tarea_id=tid, clave=f"correccion_dependiente:{tid}:{ahora(con)}", con=con)


def _por_lugar(con, regs, t):
    """Las tareas anotadas hoy cuyo recinto se nombra sin número («el baño», «el dormitorio»)."""
    salida = []
    for tid in regs:
        r = con.execute("SELECT r.tipo FROM tareas t JOIN recintos r ON r.id=t.recinto_id WHERE t.id=?", (tid,)).fetchone()
        patron = TIPO_RECINTO.get(r["tipo"]) if r else None
        if patron and re.search(rf"\b({patron})\b", t or ""):
            salida.append(tid)
    return salida


def _rebloquear(con, persona_id, hoy, estados_antes, previas, sigue_hecha):
    """§21.2 (R8): la sucesora que la tarea corregida había liberado vuelve a quedar bloqueada (restricción «tarea
    previa», como cuando la previa se declara a medias), salvo que la corrección diga que la previa sigue terminada.
    Solo después de la revisión de las 18:00: antes, la revisión la calcula con lo corregido."""
    if not ajuste(con, f"revision:{hoy}"):
        return []
    from .estados import cambiar_estado
    from .herramientas import crear_restriccion
    hechas = []
    for dep, antes in estados_antes.items():
        abiertas = [p for p in previas.get(dep, []) if p not in sigue_hecha]
        if antes != "liberada" or not abiertas:
            continue
        for pid in abiertas:
            cap = con.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                              (pid,)).fetchone()
            if not con.execute("SELECT 1 FROM restricciones WHERE tarea_id=? AND tipo='tarea_previa' "
                               "AND estado NOT IN ('liberada','vencida')", (dep,)).fetchone():
                crear_restriccion(con, dep, "tarea_previa",
                                  avisos.de(f"{avisos.descripcion(con, pid).capitalize()} ({pid}) se reabrió: su capataz "
                                            "corrigió el avance y falta que lo confirme."),
                                  "revision_plan", cap[0] if cap else persona_id, "abierta")
        cambiar_estado(con, dep, "bloqueada", "Su tarea previa se reabrió (el capataz corrigió su avance): no parte "
                                              "hasta que la confirme terminada", persona_id)
        hechas.append(dep)
    return hechas


def reabierta(con, tarea_id, hoy):
    """Para el motor (§21.2): la tarea está en una corrección de hoy que su capataz todavía no confirma, y lo leído no
    dice que quedó terminada. Mientras tanto, lo que depende de ella no se libera."""
    for (valor,) in con.execute("SELECT valor FROM ajustes WHERE clave LIKE ? AND valor!=''", (f"correccion:{hoy}:%",)):
        try:
            if tarea_id not in json.loads(valor):
                continue
        except (ValueError, TypeError):
            continue
        b = con.execute("SELECT avance_pct FROM cierre_borrador WHERE fecha=? AND tarea_id=?",
                        (hoy, tarea_id)).fetchone() if _hay_borrador(con) else None
        return not (b and b[0] >= 100)
    return False


def _estado_nuevo(t):
    """(resultado, pct, causa) de lo que dice la corrección para una tarea, o None si no lo dice."""
    from voz.extraer import HECHO, MEDIAS, NO_HECHO, _causa, _pct
    pct = _pct(t)
    if pct is not None:
        return ("terminada", 100, None) if pct >= 100 else (("no_se_hizo", 0, _causa(t)) if pct == 0 else ("parcial", pct, None))
    if re.search(MEDIAS, t) or "mitad" in t:
        return ("parcial", 50, None) if "mitad" in t else ("parcial", None, None)
    if re.search(NO_HECHO, t) or re.search(r"\bno\b", t):
        return ("no_se_hizo", 0, _causa(t))
    if re.search(HECHO, t) or re.search(r"\bsi\b|\bsolo\b", t):
        return ("terminada", 100, None)
    return None


def corregir_por_texto(con, persona_id, texto, tareas=None):
    """D2 (ESPEC §20 «¿Cómo se corrige?»): el capataz corrige algo de hoy, ya confirmado o no, escribiendo
    («me equivoqué, el 302 no lo terminamos», «corrige: quedó al 50», «solo el 301, el 302 no») o tocando «Corregir».

    Reabre lo anotado, deshace lo que eso liberó o abrió (y avisa a quien se le había dicho), lo deja en la bitácora y
    vuelve a leer: «Entendí: … ¿Correcto?» (o pregunta cómo quedó, con botones, si no lo dijo). Manda los mensajes.
    Devuelve {"accion": …} o None si la persona no tiene nada anotado hoy."""
    from voz import extraer
    hoy = fecha_hoy(con)
    regs = _registros_de_hoy(con, persona_id, hoy)
    if tareas:                       # «Corregir» sobre un reporte ya registrado: solo sus tareas
        regs = {k: v for k, v in regs.items() if k in tareas}
    if not regs:
        return None
    t = _plano(texto)
    limpio = CORRECCION.sub("", t).strip(" ,.:;")
    # «solo el 301, el 302 no» → cada recinto con su estado
    limpio = re.sub(r"\b([1-9]\d{2})\s+no\b(?!\s+(?:se|lo|la|los|las|parti|termin|hicimos|alcanz))", r"\1 no terminado", limpio)
    limpio = re.sub(r"\bsolo (?:el |la )?([1-9]\d{2})\b(?![^,]*(?:%|por ciento|\bal \d|medias|mitad))", r"terminado el \1",
                    limpio)
    # «era el baño del 302, no el dormitorio»: lo nombrado con «era/fue» quedó hecho y lo negado sin número es del
    # mismo departamento
    nums = re.findall(r"\b([1-9]\d{2})\b", limpio)
    if nums:
        limpio = re.sub(r"\bno (?:el|la|los|las) (dormitorio|bano|estar|pasillo|living|pieza)\b(?!\s+(?:del?\s+)?\d)",
                        lambda m: f"el {m.group(1)} del {nums[-1]} no terminado", limpio)
    limpio = re.sub(r"\b(?:era|eran|fue|fueron)\b", "terminado", limpio)
    # el catálogo: lo anotado hoy, más una tarea de hoy que se nombra con su recinto («el baño del 302»)
    explicitos = {(extraer.TIPOS[m.group(1)], m.group(2)) for m in extraer.MENCION.finditer(limpio)
                  if m.group(1) and m.group(1) in extraer.TIPOS}
    completo = extraer.catalogo(con, persona_id)
    vistos = {x["id"] for x in completo}
    for tid in regs:                 # R9: lo que el cierre de hoy dejó «cumplida» también se puede corregir
        if tid not in vistos:
            f = con.execute("""SELECT t.*, r.tipo, r.piso, r.depto FROM tareas t JOIN recintos r ON r.id=t.recinto_id
                                WHERE t.id=?""", (tid,)).fetchone()
            if f:
                completo.append(dict(f))
    cat = [x for x in completo if x["id"] in regs or (x["tipo"], x["depto"]) in explicitos]
    leido = extraer.leer(con, persona_id, limpio, cat=cat) if limpio else {"fijas": [], "pendientes": [], "parciales": []}
    nuevos = {i["tarea_id"]: i for i in leido["fijas"]}
    for tid in leido["parciales"]:
        nuevos.setdefault(tid, {"tarea_id": tid, "avance_pct": None, "causa": None})
    for p in leido["pendientes"]:                 # el recinto calza con más de una tarea anotada: se pregunta por todas
        for tid in p["candidatas"]:
            nuevos.setdefault(tid, None)
    # lo que se repite tal como estaba anotado («solo el 301» cuando el 301 ya estaba terminado) no se reabre
    iguales = [tid for tid, it in nuevos.items() if tid in regs and it and it.get("avance_pct") is not None
               and regs[tid]["pct"] is not None and int(it["avance_pct"]) == int(regs[tid]["pct"])]
    objetivos = [tid for tid in nuevos if tid not in iguales]
    if iguales and not objetivos:
        manana = extraer.de_mañana(con, persona_id, texto) if hasattr(extraer, "de_mañana") else ""   # LECTURA R8
        notificar(persona_id, f"{avisos._nombre(con, persona_id)}: eso ya estaba anotado así: "
                              f"{textos.unir([avisos.descripcion(con, x) for x in iguales])}. No cambié nada."
                              + (f" {manana}" if manana else ""),
                  clave=f"correccion_igual:{hoy}:{persona_id}:{ahora(con)}:{_n_mensajes(con)}", con=con)
        return {"accion": "sin_cambios", "tareas": iguales}
    nuevos = {k: v for k, v in nuevos.items() if k in objetivos}
    if not objetivos:
        # R8 (§21.2): «el baño quedó al 50» sin número reabre solo lo anotado de ese recinto, no todo el día
        por_lugar = _por_lugar(con, regs, limpio)
        if len(regs) == 1 or len(por_lugar) == 1:
            objetivos = list(regs) if len(regs) == 1 else por_lugar
            estado = _estado_nuevo(limpio) if limpio else None
            if estado:          # («quedó a medias» trae avance None: se pregunta cuánto)
                nuevos[objetivos[0]] = {"tarea_id": objetivos[0], "avance_pct": estado[1], "causa": estado[2],
                                        "resultado": estado[0]}
            else:
                nuevos[objetivos[0]] = None
        else:
            # varias tareas anotadas y no dice cuál (o nombra un lugar que calza con varias): se reabren esas y se
            # pregunta una por una
            objetivos = por_lugar or list(regs)
            nuevos = {tid: None for tid in objetivos}
    elif len(objetivos) == 1 and (nuevos.get(objetivos[0]) or {}).get("avance_pct") is None and limpio:
        estado = _estado_nuevo(limpio)          # una sola tarea nombrada: el porcentaje o el «no» dicho son de ella
        if estado:
            nuevos[objetivos[0]] = {"tarea_id": objetivos[0], "avance_pct": estado[1], "causa": estado[2],
                                    "resultado": estado[0]}
    # 1. deshacer lo anotado y lo que eso liberó o abrió
    previas, estados_antes = {}, {}
    for (dep, pre) in con.execute("SELECT tarea_id, depende_de FROM dependencias").fetchall():
        if pre in objetivos:
            previas.setdefault(dep, []).append(pre)
            estados_antes[dep] = con.execute("SELECT estado FROM tareas WHERE id=?", (dep,)).fetchone()[0]
    for tid in objetivos:
        _deshacer(con, persona_id, hoy, tid, regs.get(tid) or {"reportes": [], "pct": None, "cierre": False},
                  texto or "Corregir")
    # §21.2 (R8): lo que dependía de lo corregido y ya estaba liberado vuelve a bloquearse mientras la tarea previa no
    # quede confirmada terminada: no se le dice a las 19:30 que parte. Es la misma regla del motor para una previa a
    # medias (restricción «tarea previa», a cargo del capataz de la previa); con el «Sí, correcto» se recalcula
    # (reevaluar en _lectura): si quedó terminada, se libera y se le avisa a su capataz.
    guardar_ajuste(con, f"correccion:{hoy}:{persona_id}", json.dumps(objetivos))
    sigue_hecha = {tid for tid in objetivos if (nuevos.get(tid) or {}).get("avance_pct") is not None
                   and int(nuevos[tid]["avance_pct"]) >= 100}
    _rebloquear(con, persona_id, hoy, estados_antes, previas, sigue_hecha)
    _avisar_dependientes(con, persona_id, hoy, estados_antes, previas)
    # 2. volver a leer, con el mismo «Entendí… ¿Correcto?» del cierre
    sin_estado = []
    for tid in objetivos:
        it = nuevos.get(tid)
        tarea = dict(con.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone())
        if not it or it.get("avance_pct") is None:
            sin_estado.append(tarea)
            continue
        pct = int(it["avance_pct"])
        resultado = it.get("resultado") or ("terminada" if pct >= 100 else "no_se_hizo" if pct == 0 else "parcial")
        causa = ((it.get("causa") or clasificar_causa(limpio)) if resultado == "no_se_hizo" else
                 (it.get("causa") or causa_dicha(limpio)) if resultado == "parcial" else None)
        _guardar(con, persona_id, hoy, tarea, resultado, pct, cantidad=it.get("cantidad"), causa=causa,
                 causa_texto=texto if resultado in ("no_se_hizo", "parcial") and causa else None)
    # lo que esa persona contó hoy y todavía no confirmó se lee de vuelta junto con la corrección (una sola lectura)
    _borradores_al_cierre(con, persona_id, hoy)
    nombre = avisos._nombre(con, persona_id)
    desc = textos.unir([avisos.descripcion(con, x) for x in objetivos])
    if sin_estado:
        tarea = sin_estado[0]
        parcial = nuevos.get(tarea["id"]) and nuevos[tarea["id"]].get("avance_pct") is None
        if parcial:
            notificar(persona_id, f"{nombre}: dejé sin efecto lo que había anotado de {desc}.", clave=f"correccion:{hoy}:"
                      f"{persona_id}:{ahora(con)}:{_n_mensajes(con)}", con=con)
            _pedir_cantidad(con, persona_id, hoy, tarea, inmediato=True)
            return {"accion": "corrigiendo", "tareas": objetivos}
        _preguntar_tarea(con, persona_id, tarea, hoy, intro=f"{nombre}: dejé sin efecto lo que había anotado de {desc}.",
                         n=1 if len(sin_estado) > 1 else None, total=len(sin_estado), inmediato=True)
        return {"accion": "corrigiendo", "tareas": objetivos}
    sin_causa = _parcial_sin_causa(con, persona_id, hoy)
    if sin_causa:                    # R9: quedó a medias y no dijo por qué: se pregunta antes de leer de vuelta
        _pedir_causa_parcial(con, persona_id, hoy, sin_causa, inmediato=True,
                             intro=f"{nombre}: dejé sin efecto lo que había anotado de {desc}.")
        return {"accion": "corrigiendo", "tareas": objetivos}
    _leer_de_vuelta(con, persona_id, hoy, inmediato=True)
    return {"accion": "por_confirmar", "tareas": objetivos}


# ---------------------------------------------------------------- para la vista
def para_la_vista(con):
    hoy = fecha_hoy(con)
    reloj = ahora(con)
    revision = ajuste(con, f"revision:{hoy}")
    salida, resumen = [], {"tareas": 0, "terminadas": 0, "parciales": 0, "no_se_hizo": 0, "sin_dato": 0}
    for cap in capataces(con):
        tareas = tareas_de_hoy(con, cap, hoy)
        if not tareas:
            continue
        filas = []
        borrador = por_confirmar(con, hoy)
        for t in tareas:
            c = _en_cierre(con, t["id"], hoy)
            if c:
                # «por_confirmar»: leído y esperando el «Sí, correcto» (§21.1); todavía no cuenta para el PPC
                fila = {"resultado": c["resultado"], "avance_pct": c["avance_pct"], "causa": c["causa"],
                        "causa_nombre": NOMBRE_CAUSA.get(c["causa"]) if c["causa"] else None, "hora": c["hora"],
                        "fuente": "cierre", "confirmado": bool(c["confirmado"]) and t["id"] not in borrador,
                        "por_confirmar": t["id"] in borrador}
            else:
                d = con.execute("""SELECT rt.*, r.fecha_hora FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                                    WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? AND r.fecha_hora<=?
                                    ORDER BY r.fecha_hora DESC LIMIT 1""", (t["id"], hoy, reloj)).fetchone()
                if d:
                    pct = d["avance_declarado_pct"]
                    fila = {"resultado": "terminada" if pct >= 100 else "parcial" if pct > 0 else "no_se_hizo",
                            "avance_pct": pct, "causa": d["causa"],
                            "causa_nombre": NOMBRE_CAUSA.get(d["causa"]) if d["causa"] else None,
                            "hora": d["fecha_hora"], "fuente": "reporte", "confirmado": False, "por_confirmar": False}
                else:
                    fila = {"resultado": "sin_dato", "avance_pct": None, "causa": None, "causa_nombre": None,
                            "hora": None, "fuente": None, "confirmado": False, "por_confirmar": False}
            resumen["tareas"] += 1
            resumen[{"terminada": "terminadas", "parcial": "parciales", "no_se_hizo": "no_se_hizo",
                     "sin_dato": "sin_dato"}[fila["resultado"]]] += 1
            filas.append({"tarea_id": t["id"], "descripcion": avisos.descripcion(con, t["id"]), **fila})
        estado = ajuste(con, f"cierre_estado:{hoy}:{cap}")
        if not estado:
            if all(f["resultado"] != "sin_dato" for f in filas):
                estado = "reporto_antes"
            elif reloj[11:16] < "17:00":
                estado = "esperando_hora"
            else:
                estado = "sin_cierre" if revision else "esperando_hora"
        elif estado in ("preguntado", "recordado") and revision and any(f["resultado"] == "sin_dato" for f in filas):
            estado = "sin_cierre"
        salida.append({"persona_id": cap, "rol": avisos.etiqueta(con, cap), "estado": estado, "tareas": filas})
    from . import agenda
    return {"fecha": hoy, "hora_pregunta": agenda.hito(hoy, "cierre").strftime("%H:%M") if agenda.es_habil(hoy) else None,
            "hora_recordatorio": agenda.hito(hoy, "recordatorio_cierre").strftime("%H:%M") if agenda.es_habil(hoy) else None,
            "capataces": salida, "resumen": resumen}


def causas():
    return [{"id": i, "nombre": n} for i, n in CAUSAS]
