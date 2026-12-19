"""Herramientas del agente: lo que el motor y el canal pueden hacer con la base.

Tabla por tabla, quién escribe qué (plan del equipo, 8.2): restricciones y eventos_tarea los escribe
el motor; mensajes salen con notificar y entran con registrar_entrante; reportes con registrar_reporte;
verificaciones con verificar_con_imagen y registrar_replica. itemizado no lo toca nadie en la demo.
"""
import json
import re

import config
from . import textos
from .db import abrir, ahora, fecha_hoy, siguiente_id
from .estados import cambiar_estado

ABIERTAS = ("abierta", "en_seguimiento", "escalada")
RESPONDIENDO_A = None        # la persona que acaba de escribir: de noche solo a ella se le contesta


def _persona(con, persona_id):
    fila = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not fila:
        raise ValueError(f"No existe la persona {persona_id}.")
    return dict(fila)


def nombre_corto(con, persona_id):
    """Cómo se le habla a la persona: su rol, nunca un nombre propio."""
    from .avisos import _nombre
    return _nombre(con, persona_id)


# ---------------------------------------------------------------- mensajes
def pregunta_abierta(con, persona_id):
    """Una pregunta con botones que la persona todavía no contestó."""
    return con.execute(
        """SELECT m.id FROM mensajes m WHERE m.persona_id=? AND m.direccion='saliente' AND m.botones IS NOT NULL
              AND m.canal NOT IN ('cola','noche') AND COALESCE(m.clave,'') NOT LIKE 'corregir:%'
              AND NOT ((COALESCE(m.clave,'') LIKE 'cierre:%' OR COALESCE(m.clave,'') LIKE 'confirmar:%')
                       AND EXISTS (SELECT 1 FROM ajustes a WHERE a.clave='revision:'||substr(m.fecha_hora,1,10)))
              AND NOT (COALESCE(m.clave,'') LIKE 'replica:%' AND EXISTS (SELECT 1 FROM verificaciones v
                       WHERE 'replica:'||v.id=m.clave AND v.replica IS NOT NULL))
              -- una pregunta con botones vence: la de reserva a las 14 horas, las demás al cambiar el día
              AND (substr(m.fecha_hora,1,10)=(SELECT substr(ahora_simulado,1,10) FROM obra)
                   OR (COALESCE(m.clave,'') LIKE 'decision_reserva:%'
                       AND m.fecha_hora >= strftime('%Y-%m-%d %H:%M', (SELECT ahora_simulado FROM obra), '-14 hours')))
              AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
              AND NOT EXISTS (SELECT 1 FROM ajustes a WHERE a.clave='vencida:'||m.id)
            ORDER BY m.id LIMIT 1""", (persona_id,)).fetchone()


def vencer_preguntas(con, persona_id):
    """Un mensaje de reloj (plan de las 07:00, «¿partió?» de las 08:30, cierre de las 17:00) vence las preguntas con
    botones que la persona dejó abiertas: ya no se toman como respuesta (ESPEC §15.4)."""
    vencidas = []
    while True:
        abierta = pregunta_abierta(con, persona_id)
        if not abierta:
            return vencidas
        con.execute("INSERT OR REPLACE INTO ajustes(clave, valor) VALUES(?,?)", (f"vencida:{abierta[0]}", ahora(con)))
        vencidas.append(abierta[0])


def notificar(persona_id, texto, tarea_id=None, restriccion_id=None, botones=None, clave=None, con=None, reloj=False,
              inmediato=False):
    """Escribe un mensaje saliente. Con la misma clave para la misma persona no se repite.

    `inmediato=True`: es la respuesta directa a lo que esa persona acaba de escribir (la lectura de una corrección):
    sale al tiro aunque tenga otra pregunta abierta, sin vencerla.
    Cada saliente queda ligado a su causa (`mensajes.causa_id`): el mensaje entrante que se está atendiendo, o el
    hito del reloj («hito:18:00») si no lo provocó nadie (ver causa_actual).

    Una persona recibe una sola pregunta con botones a la vez: las demás esperan en la cola
    hasta que conteste (WhatsApp no garantiza el orden de entrega y la gente no lee tres a la vez).
    Los mensajes de reloj (`reloj=True`: plan de las 07:00, cierre de las 17:00) nunca esperan: vencen la pregunta
    abierta anterior y salen a su hora (ESPEC §15.4).
    """
    from .avisos import saludar
    with abrir(con) as c:
        _persona(c, persona_id)
        if clave:
            previo = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND clave=? AND direccion='saliente'",
                               (persona_id, clave)).fetchone()
            if previo:
                return previo[0]
        from .avisos import de
        texto = de(saludar(c, persona_id, texto))          # «de el tabique» → «del tabique», en todo mensaje
        texto = sin_codigos(c, persona_id, texto)
        if reloj:
            vencer_preguntas(c, persona_id)
        mid = siguiente_id(c, "mensajes", "MSG-")
        # a quien acaba de escribir se le contesta al tiro (una repregunta no hace fila detrás de otra pregunta)
        respondiendo = persona_id == RESPONDIENDO_A
        espera = not reloj and not (inmediato and respondiendo) and bool(botones) and bool(pregunta_abierta(c, persona_id) or
                                                      (not respondiendo and
                                                       c.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND canal='cola'",
                                                                 (persona_id,)).fetchone()))
        from .agenda import en_silencio
        from .db import ahora_dt
        noche = en_silencio(ahora_dt(c)) and persona_id != RESPONDIENDO_A
        if espera and not noche:
            _avisar_que_hay_otra(c, persona_id)
        c.execute("""INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, tarea_id, restriccion_id,
                                          texto, botones, boton, clave, canal)
                     VALUES(?,?,?,?,?,?,?,?,NULL,?,?)""",
                  (mid, EN_COLA if espera and not noche else ahora(c), "saliente", persona_id, tarea_id, restriccion_id, texto,
                   json.dumps(botones, ensure_ascii=False) if botones else None, clave,
                   "noche" if noche else "cola" if espera else "pendiente"))
        _ligar_causa(c, mid)
    if con is None:
        from canal import despachar
        despachar()
    return mid


# Un capataz, bodega o un subcontrato no habla en códigos: «el cielo del pasillo del piso 4 (TR-05)» le llega como «el
# cielo del pasillo del piso 4». El jefe de terreno, el jefe de obra y oficina técnica sí los ven (cruzan con la lista,
# el programa y el paquete de cambios). Los ids de los botones y la vista no cambian.
SIN_CODIGOS = ("capataz", "bodega", "contacto_subcontrato")
_CODIGOS_ENTRE_PARENTESIS = re.compile(r"\s*\((?:T|TR)-\d+(?:\s*(?:,|y)\s*(?:T|TR)-\d+)*\)")


def sin_codigos(c, persona_id, texto):
    rol = c.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not texto or not rol or rol[0] not in SIN_CODIGOS:
        return texto
    return _CODIGOS_ENTRE_PARENTESIS.sub("", texto)


def causa_actual(c):
    """De dónde sale lo que el agente escribe ahora: el último mensaje entrante de la persona que se está atendiendo
    (RESPONDIENDO_A) o, si nadie escribió, el hito del reloj simulado («hito:18:00»)."""
    if RESPONDIENDO_A:
        f = c.execute("SELECT id FROM mensajes WHERE direccion='entrante' AND persona_id=? ORDER BY rowid DESC LIMIT 1",
                      (RESPONDIENDO_A,)).fetchone()
        if f:
            return f[0]
    return "hito:" + ahora(c)[11:16]


def _ligar_causa(c, mid):
    import sqlite3
    try:
        c.execute("UPDATE mensajes SET causa_id=? WHERE id=?", (causa_actual(c), mid))
    except sqlite3.OperationalError:          # una base sin la columna (la recibe al abrirse con conectar)
        pass


def ultimo_rowid(c):
    return c.execute("SELECT coalesce(max(rowid), 0) FROM mensajes").fetchone()[0]


def ligar_desde(c, desde_rowid, entrante_id):
    """Quien registró un entrante (demo.entrante, el simulador) deja ligado a él todo lo que salió mientras se atendía,
    a cualquier persona: la respuesta, el aviso a bodega, la pregunta al jefe de terreno (las «ramas»)."""
    import sqlite3
    if not entrante_id or not str(entrante_id).startswith("MSG-"):
        return 0
    try:
        persona = c.execute("SELECT persona_id FROM mensajes WHERE id=?", (entrante_id,)).fetchone()
        # solo corrige lo que quedó sin causa, con un hito o con un mensaje anterior de la misma persona; una pregunta
        # que salió de la cola conserva la causa que la creó (el aviso a bodega sigue siendo rama del cierre)
        return c.execute("""UPDATE mensajes SET causa_id=? WHERE rowid>? AND direccion='saliente'
                              AND (causa_id IS NULL OR causa_id LIKE 'hito:%' OR causa_id IN (
                                   SELECT id FROM mensajes WHERE direccion='entrante' AND persona_id=? AND rowid<=?))""",
                         (entrante_id, desde_rowid, persona[0] if persona else None, desde_rowid)).rowcount
    except sqlite3.OperationalError:
        return 0


EN_COLA = "9999-12-31 23:59"     # una pregunta en espera no tiene hora: la toma cuando sale (nadie la ve antes)
OTRA_PREGUNTA = "Cuando me contestes, te hago una pregunta más."


def _avisar_que_hay_otra(c, persona_id):
    """Un solo mensaje por persona y por ronda: la segunda pregunta con botones no sale junto con la primera; la
    primera avisa que viene otra, y la otra sale apenas la persona conteste."""
    abierta = pregunta_abierta(c, persona_id)
    if abierta:
        m = c.execute("SELECT texto, canal FROM mensajes WHERE id=?", (abierta[0],)).fetchone()
        if m["canal"] == "pendiente" and OTRA_PREGUNTA not in m["texto"]:
            c.execute("UPDATE mensajes SET texto=? WHERE id=?", (m["texto"] + "\n" + OTRA_PREGUNTA, abierta[0]))


def limpiar_cola(c, persona_id=None):
    """Una pregunta que esperaba en la cola y cuyo día ya pasó no sale nunca (VERIFICACION_R4, erp #7): la clave lleva
    la fecha de la ronda que la creó (decision_reserva:…:{día}, revision:{día}:…); si es anterior a hoy, el plan de
    las 07:00 ya la absorbió y sus botones serían viejos. Devuelve los ids descartados."""
    hoy = fecha_hoy(c)
    sql = "SELECT id, clave FROM mensajes WHERE canal='cola'" + (" AND persona_id=?" if persona_id else "")
    viejas = []
    for mid, clave in c.execute(sql, (persona_id,) if persona_id else ()).fetchall():
        fechas = re.findall(r"\d{4}-\d{2}-\d{2}", clave or "")
        if fechas and min(fechas) < hoy:
            viejas.append(mid)
    for mid in viejas:
        c.execute("DELETE FROM mensajes WHERE id=?", (mid,))
    return viejas


def liberar_cola(persona_id, con=None):
    """Cuando la persona contesta, sale la siguiente pregunta que estaba esperando (si su día no pasó)."""
    with abrir(con) as c:
        limpiar_cola(c, persona_id)
        sig = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND canal='cola' ORDER BY id LIMIT 1",
                        (persona_id,)).fetchone()
        if sig:
            # sale ahora: toma la hora y un número nuevo, para quedar después de la respuesta que la destrabó
            nuevo = siguiente_id(c, "mensajes", "MSG-")
            cols = [r[1] for r in c.execute("PRAGMA table_info(mensajes)") if r[1] not in ("id", "fecha_hora", "canal")]
            c.execute(f"INSERT INTO mensajes(id, fecha_hora, canal, {', '.join(cols)}) "
                      f"SELECT ?, ?, 'pendiente', {', '.join(cols)} FROM mensajes WHERE id=?", (nuevo, ahora(c), sig[0]))
            c.execute("DELETE FROM mensajes WHERE id=?", (sig[0],))
            sig = (nuevo,)
    if con is None and sig:
        from canal import despachar
        despachar()
    return sig[0] if sig else None


# ---------------------------------------------------------------- consultas
def consultar_tarea(tarea_id, con=None):
    with abrir(con) as c:
        t = c.execute(
            """SELECT t.*, r.nombre AS recinto, p.nombre AS partida, p.eett, p.verificable_imagen,
                      cu.nombre AS cuadrilla, cu.capataz_id
                 FROM tareas t JOIN recintos r ON r.id=t.recinto_id JOIN partidas p ON p.id=t.partida_id
                 JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?""", (tarea_id,)).fetchone()
        if not t:
            raise ValueError(f"No existe la tarea {tarea_id}.")
        out = dict(t)
        out["restricciones"] = [dict(r) for r in c.execute(
            "SELECT * FROM restricciones WHERE tarea_id=? ORDER BY id", (tarea_id,))]
        out["depende_de"] = [r[0] for r in c.execute("SELECT depende_de FROM dependencias WHERE tarea_id=?", (tarea_id,))]
        out["reserva"] = (c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone() or [None])[0]
        return out


def sugerir_tarea_reserva(tarea_id, con=None):
    """La reserva que ya se propuso para la tarea, o None si no hay ninguna que pase la receta."""
    with abrir(con) as c:
        fila = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (tarea_id,)).fetchone()
        return fila[0] if fila else None


def describir_reserva(con, reserva_id):
    from .avisos import reserva_descripcion
    return reserva_descripcion(con, reserva_id)


# ---------------------------------------------------------------- restricciones
def crear_restriccion(con, tarea_id, tipo, detalle, origen, responsable_id, estado="abierta"):
    rid = siguiente_id(con, "restricciones", "RES-")
    con.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, origen, responsable_id, estado, creada, actualizada)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (rid, tarea_id, tipo, detalle, origen, responsable_id, estado, ahora(con), ahora(con)))
    return rid


CERRADAS = ("liberada", "vencida")      # ya no están abiertas: se resolvió, o pasó el día de la tarea sin resolverse


ESPERANDO_SQL = ("(r.estado='abierta' OR (r.estado='en_seguimiento' AND EXISTS (SELECT 1 FROM ajustes a "
                 "WHERE a.clave='esperando:'||r.id)))")
"""Restricciones (alias `r`) que esperan respuesta: recién detectadas, o ya preguntadas y sin contestar (ESPEC §17.3).
Una promesa o una previa bloqueada también están «en seguimiento», pero no esperan una respuesta."""


def marcar_preguntada(con, restriccion_id):
    """ESPEC §17.3: la restricción pasa a «en seguimiento» en cuanto sale la pregunta. Sigue esperando respuesta
    (recordatorio y escalamiento por silencio) hasta que alguien conteste o cambie su estado."""
    fila = con.execute("SELECT estado FROM restricciones WHERE id=?", (restriccion_id,)).fetchone()
    if not fila or fila[0] != "abierta":
        return False
    con.execute("UPDATE restricciones SET estado='en_seguimiento', actualizada=? WHERE id=?", (ahora(con), restriccion_id))
    con.execute("INSERT OR REPLACE INTO ajustes(clave, valor) VALUES(?,?)", (f"esperando:{restriccion_id}", ahora(con)))
    return True


def esperando_respuesta(con, restriccion):
    r = restriccion
    if r["estado"] == "abierta":
        return True
    return r["estado"] == "en_seguimiento" and bool(
        con.execute("SELECT 1 FROM ajustes WHERE clave=?", (f"esperando:{r['id']}",)).fetchone())


def actualizar_restriccion(con, restriccion_id, estado, por=None, como=None):
    """Cambia el estado. Una liberación guarda quién y cuándo: `liberada_por` (la persona que respondió o dio la orden;
    «agente» si fue un dato de una fuente), `liberada_en` y `liberada_como` (respuesta, dato u orden).
    Una vencida guarda `vencida_en`. Cualquier cambio de estado deja de «esperar respuesta» (ESPEC §17.3)."""
    momento = ahora(con)
    con.execute("UPDATE restricciones SET estado=?, actualizada=? WHERE id=?", (estado, momento, restriccion_id))
    con.execute("DELETE FROM ajustes WHERE clave=?", (f"esperando:{restriccion_id}",))
    columnas = {f[1] for f in con.execute("PRAGMA table_info(restricciones)")}
    if estado == "liberada" and "liberada_por" in columnas:
        por = por or RESPONDIENDO_A or "agente"
        como = como or ("respuesta" if str(por).startswith("PER-") else "dato")
        con.execute("UPDATE restricciones SET liberada_por=?, liberada_en=?, liberada_como=? WHERE id=?",
                    (por, momento, como, restriccion_id))
    elif estado == "vencida" and "vencida_en" in columnas:
        con.execute("UPDATE restricciones SET vencida_en=? WHERE id=?", (momento, restriccion_id))


def abiertas_de(con, tarea_id):
    return [dict(r) for r in con.execute(
        "SELECT * FROM restricciones WHERE tarea_id=? AND estado NOT IN ('liberada','vencida') ORDER BY id", (tarea_id,))]


def preguntar_a(persona_id, restriccion_id, clave, con=None):
    """Repite la pregunta de una restricción abierta (reintento). Un solo mensaje por persona, día y tipo."""
    from .seguimiento import texto_de_aviso
    with abrir(con) as c:
        r = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone())
        texto = texto_de_aviso(c, r, reintento=True)
        mid = notificar(persona_id, texto, tarea_id=r["tarea_id"], restriccion_id=restriccion_id, clave=clave, con=c)
    _entregar(con)
    return mid


def escalar(restriccion_id, a, con=None):
    """Marca la restricción como escalada y avisa a la persona indicada (por lo general, el jefe de terreno)."""
    from .seguimiento import texto_de_escalamiento
    with abrir(con) as c:
        r = dict(c.execute("SELECT * FROM restricciones WHERE id=?", (restriccion_id,)).fetchone())
        if r["estado"] in CERRADAS:
            return None
        actualizar_restriccion(c, restriccion_id, "escalada")
        texto = texto_de_escalamiento(c, r)
        mid = notificar(a, texto, tarea_id=r["tarea_id"], restriccion_id=restriccion_id,
                        clave=f"escalada:{restriccion_id}:{a}", con=c)
    _entregar(con)
    return mid


def resolver_restriccion(restriccion_id, respuesta, actor=None, con=None):
    """Aplica la respuesta de una persona. Con ambigua o fuera de tema el agente repregunta: nunca libera."""
    from .seguimiento import aplicar_respuesta
    with abrir(con) as c:
        salida = aplicar_respuesta(c, restriccion_id, respuesta, actor)
    _entregar(con)
    return salida


# ---------------------------------------------------------------- reportes
def registrar_reporte(reporte, con=None):
    """Guarda un reporte extraído de una nota de voz. El audio no toca el control de avance (itemizado)."""
    from .motor import sincronizar_reportes
    with abrir(con) as c:
        _persona(c, reporte["persona_id"])
        items = reporte.get("items") or []
        if not items:
            raise ValueError("El reporte no trae tareas.")
        rid = reporte.get("id") or siguiente_id(c, "reportes", "REP-", 3, hueco=True)
        c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion, audio_archivo) VALUES(?,?,?,?,?)",
                  (rid, reporte.get("fecha_hora") or ahora(c), reporte["persona_id"], reporte["transcripcion"],
                   reporte.get("audio_archivo")))
        for item in items:
            c.execute("""INSERT OR REPLACE INTO reporte_tarea(reporte_id, tarea_id, avance_declarado_pct, causa)
                         VALUES(?,?,?,?)""", (rid, item["tarea_id"], int(item["avance_pct"]), item.get("causa")))
        sincronizar_reportes(c)
    _entregar(con)
    return rid


# ---------------------------------------------------------------- réplica del capataz
def registrar_replica(verificacion_id, persona_id, boton, con=None):
    """El capataz responde a una diferencia con la imagen. Su respuesta se guarda y decide el paso siguiente."""
    from .seguimiento import aplicar_replica
    with abrir(con) as c:
        salida = aplicar_replica(c, verificacion_id, persona_id, boton)
        if salida.get("accion") == "bloqueada":
            _acusar_replica(c, verificacion_id, persona_id, salida, boton)
    _entregar(con)
    return salida


def _acusar_replica(c, verificacion_id, persona_id, salida, respuesta):
    """Quien contestó «quedó en estructura» recibe el acuse de lo que se hizo con su respuesta, no una repregunta ni un
    «queda anotado» genérico (VERIFICACION_R4, en vivo #8). Si en este turno ya le salió otro mensaje (la pregunta que
    esperaba en la cola), ese es la respuesta y no se agrega otro."""
    from . import avisos
    v = c.execute("SELECT tarea_id FROM verificaciones WHERE id=?", (verificacion_id,)).fetchone()
    if not v:
        return
    previa = v["tarea_id"]
    ultima_entrada = c.execute("SELECT max(id) FROM mensajes WHERE persona_id=? AND direccion='entrante'",
                               (persona_id,)).fetchone()[0]
    if ultima_entrada and c.execute("SELECT 1 FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? "
                                    "AND canal!='cola'", (persona_id, ultima_entrada)).fetchone():
        return
    recinto = c.execute("SELECT recinto_id FROM tareas WHERE id=?", (previa,)).fetchone()[0]
    frenadas = [r[0] for r in c.execute("SELECT tarea_id FROM restricciones WHERE id IN (%s)" % ",".join(
        "?" * len(salida.get("restricciones") or [])), salida.get("restricciones") or [])] if salida.get("restricciones") else []
    capataces = sorted({c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                  "WHERE t.id=?", (t,)).fetchone()[0] for t in frenadas} - {persona_id})
    jt = c.execute("SELECT id FROM personas WHERE rol='jefe_terreno'").fetchone()
    avisados = ([avisos.quien(c, jt[0], "a")] if jt else []) + [avisos.quien(c, p, "a") for p in capataces]
    texto = f"Anotado, {avisos._nombre(c, persona_id)}: el {avisos.lugar(c, recinto)} quedó en estructura."
    if frenadas:
        texto += (f" {avisos.descripcion(c, frenadas[0]).capitalize()} no parte mañana"
                  if len(frenadas) == 1 else " Lo que depende de eso no parte mañana")
        texto += f"; le avisé {' y '.join(avisados)}." if avisados else "."
    notificar(persona_id, avisos.de(texto), tarea_id=previa, clave=f"replica:{verificacion_id}:acuse", con=c)


def _entregar(con):
    """Con una transacción propia, los mensajes salen al confirmarla; si no, quien llama los despacha."""
    if con is None:
        from canal import despachar
        despachar()


def tiene_telefono(con, persona_id):
    return bool(_persona(con, persona_id)["chat_id"])
