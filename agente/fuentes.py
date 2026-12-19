"""Fuentes de datos: frescura por fuente, la foto de las 17:30, homologación de códigos y stock sospechoso.

ESPEC §19 (supuesto de datos: carga semanal; manda sobre §5) y §3.1 (tres obstáculos):
- Programa, receta, stock de bodega, órdenes de compra y protocolos son **bases semanales**: archivos que la obra ya
  tiene (nivel 1). Lo que cambia en la semana llega por WhatsApp, de quien lo sabe (llegadas, conteos, protocolos
  liberados, cierre de jornada). No se necesita una exportación diaria ni integración con el ERP.
- Cada carga guarda su fuente, su origen, su hora y cuántas filas quedaron en cuarentena (tabla `cargas`).
- Semáforo por fuente: al día, atrasada o falta. Programa, stock, órdenes de compra y protocolos están al día si la
  última carga tiene 8 días o menos. Avance, cuadrillas y subcontratos siguen su regla diaria (llegan por WhatsApp).
- 17:30 = foto del día: la base semanal más lo que llegó hoy por WhatsApp. Si una base semanal está atrasada, se pide
  a su responsable dentro de su mensaje de las 18:00 (no en un mensaje aparte).
- Los códigos no calzan: el agente propone la equivalencia APU ↔ ERP ↔ bodega por similitud de nombre y unidad (una
  regla determinista, sin modelo de lenguaje), con su conversión de unidades, y la oficina técnica la confirma una sola
  vez (tabla `homologacion`). Un código nuevo se le pregunta una vez, en su mensaje de las 18:00, con botones.
- Stock sospechoso: consumo teórico (avance confirmado × receta) contra salidas registradas en bodega. Si la
  diferencia pasa el 15 %, avisa al bodeguero y a la oficina técnica.
Nada de esto escribe en el ERP.
"""
import difflib
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta

from . import textos
from .db import FORMATO, abrir, ahora, fecha_hoy, siguiente_id, sumar_dias

FUENTES = ("programa", "receta", "stock", "ordenes_compra", "protocolos", "avance", "cuadrillas", "subcontratos")
NOMBRE_FUENTE = {"programa": "Programa (MS Project, Primavera o Excel)", "receta": "Receta (APU del presupuesto)",
                 "stock": "Stock de bodega", "ordenes_compra": "Órdenes de compra", "protocolos": "Protocolos de calidad",
                 "avance": "Avance (cierre de jornada)", "cuadrillas": "Cuadrillas (asistencia)",
                 "subcontratos": "Subcontratos (confirmación)"}
CUANDO = {"programa": "Carga semanal, después de la reunión semanal (obra simulada: sábado 12, 13:05), y cada vez que "
                      "planificación sube una versión. En la semana: los cambios que acepta el jefe de terreno.",
          "receta": "Una vez al partir, y cuando cambia el presupuesto.",
          "stock": "Carga semanal del kárdex (obra simulada: martes 17:30). En la semana: llegadas y conteos por "
                   "WhatsApp. Si la obra exporta a diario o tiene API, se aprovecha, pero no es requisito.",
          "ordenes_compra": "Carga semanal, junto con el kárdex. En la semana: el bodeguero confirma lo que llegó.",
          "protocolos": "Planilla semanal de calidad (obra simulada: lunes 17:30). En la semana: la oficina técnica "
                        "confirma o libera al responder la revisión de las 18:00.",
          "avance": "Cierre de jornada, de 17:00 a 17:45.",
          "cuadrillas": "Confirmación del capataz en el cierre, y otra vez a las 07:00.",
          "subcontratos": "Se pregunta en la revisión de las 18:00."}
SI_NO_LLEGA = {"programa": "Si tiene más de 8 días, sigue con la versión vigente y se la pide a oficina técnica en su "
                           "mensaje de las 18:00.",
               "receta": "Sin receta no hay chequeo de material: se pide a oficina técnica.",
               "stock": "Si la carga tiene más de 8 días, se la pide al bodeguero en su mensaje de las 18:00. Mientras, "
                        "sigue con la última carga más las llegadas y conteos por WhatsApp.",
               "ordenes_compra": "Si la carga tiene más de 8 días, se la pide al bodeguero en su mensaje de las 18:00.",
               "protocolos": "Si la planilla tiene más de 8 días, se la pide a oficina técnica en su mensaje de las "
                             "18:00.",
               "avance": "La tarea previa queda «por confirmar» y se le pregunta al capataz en la revisión.",
               "cuadrillas": "Pregunta al capataz.",
               "subcontratos": "Escala al jefe de terreno."}
HORA_FOTO = "17:30"            # foto del día: base semanal + lo que llegó hoy por WhatsApp (ESPEC §19.2)
HORA_DIARIA = HORA_FOTO        # nombre antiguo
SEMANALES = ("programa", "stock", "ordenes_compra", "protocolos")
DIAS_VIGENCIA = 8              # una base semanal está al día si la última carga tiene 8 días o menos
UMBRAL_STOCK = 0.15


def _existe(con, tabla):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone())


def _dt(texto):
    return datetime.strptime(texto[:16], FORMATO)


def _dia_habil_anterior(fecha):
    f = sumar_dias(fecha, -1)
    while textos.nombre_dia(f) == "domingo":
        f = sumar_dias(f, -1)
    return f


def _edad(reloj, cuando):
    if not cuando:
        return None
    minutos = int((_dt(reloj) - _dt(cuando)).total_seconds() // 60)
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 48 * 60:
        return f"hace {minutos // 60} h"
    return f"hace {minutos // (24 * 60)} días"


# ================================================================ cargas
def registrar_carga(con, fuente, origen, filas, en_cuarentena=0, motivo=None, nivel=1, cargado_en=None):
    """Anota una carga (archivo, exportación, API o WhatsApp). La llama quien lee el archivo."""
    if fuente not in FUENTES:
        raise ValueError(f"Fuente desconocida: {fuente}")
    with abrir(con) as c:
        cid = siguiente_id(c, "cargas", "CAR-")
        c.execute("""INSERT INTO cargas(id, fuente, origen, nivel, cargado_en, filas, en_cuarentena, motivo)
                     VALUES(?,?,?,?,?,?,?,?)""", (cid, fuente, origen, nivel, cargado_en or ahora(c), filas, en_cuarentena, motivo))
        return cid


def _ultima(con, fuente):
    f = con.execute("SELECT * FROM cargas WHERE fuente=? AND cargado_en<=? ORDER BY cargado_en DESC, id DESC LIMIT 1",
                    (fuente, ahora(con))).fetchone()
    return dict(f) if f else None


def _vigente(reloj, cargado_en):
    """Base semanal: al día si la última carga tiene DIAS_VIGENCIA días o menos (ESPEC §19.2)."""
    return _dt(reloj) - _dt(cargado_en) <= timedelta(days=DIAS_VIGENCIA)


def _vence(cargado_en):
    return (_dt(cargado_en) + timedelta(days=DIAS_VIGENCIA)).strftime(FORMATO)


def _dia_txt(cuando):
    return f"{textos.nombre_dia(cuando[:10])} {int(cuando[8:10])}"


def _tareas_de_manana(con):
    manana = sumar_dias(fecha_hoy(con), 1)
    return manana, [dict(t) for t in con.execute(
        """SELECT t.*, cu.empresa_id, cu.capataz_id, e.tipo AS empresa_tipo FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id
             JOIN empresas e ON e.id=cu.empresa_id
            WHERE t.fecha_inicio<=? AND t.fecha_fin>=? AND t.estado NOT IN ('cumplida','desviada')""", (manana, manana))]


def frescura(con=None):
    """Semáforo por fuente: al_dia | atrasada | falta, con la última carga, su edad y qué se hace si no llega."""
    with abrir(con) as c:
        reloj = ahora(c)
        salida = []
        for fuente in FUENTES:
            u = _ultima(c, fuente) if _existe(c, "cargas") else None
            estado, regla, extra = "falta", "", {}
            ultima_hora = u["cargado_en"] if u else None
            if fuente in SEMANALES:
                regla = (f"carga semanal: al día si tiene {DIAS_VIGENCIA} días o menos"
                         + (f" (vence el {_dia_txt(_vence(u['cargado_en']))})" if u else ""))
                extra["frecuencia"] = "semanal"
                if u:
                    extra["vence"] = _vence(u["cargado_en"])
                    estado = "al_dia" if _vigente(reloj, u["cargado_en"]) else "atrasada"
            elif fuente == "receta":
                regla = "basta una carga vigente"
                estado = "al_dia" if u else "falta"
            elif fuente == "avance":
                desde = f"{reloj[:10]} 00:00" if reloj[11:16] >= "17:45" else f"{_dia_habil_anterior(reloj[:10])} 00:00"
                horas = [r[0] for r in c.execute("SELECT max(fecha_hora) FROM reportes WHERE fecha_hora<=?", (reloj,))]
                if _existe(c, "cierre_tarea"):
                    horas += [r[0] for r in c.execute("SELECT max(hora) FROM cierre_tarea WHERE hora<=?", (reloj,))]
                if u:
                    horas.append(u["cargado_en"])
                horas = [h for h in horas if h]
                ultima_hora = max(horas) if horas else None
                regla = "cierre de jornada del día (17:00 a 17:45)"
                estado = "falta" if not ultima_hora else ("al_dia" if ultima_hora >= desde else "atrasada")
            elif fuente in ("cuadrillas", "subcontratos"):
                manana, tareas = _tareas_de_manana(c)
                if fuente == "cuadrillas":
                    pedidas = sorted({t["cuadrilla_id"] for t in tareas})
                    con_dato = [q for q in pedidas if c.execute(
                        "SELECT 1 FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha=?", (q, manana)).fetchone()]
                else:
                    pedidas = sorted({t["empresa_id"] for t in tareas if t["empresa_tipo"] == "subcontrato"})
                    con_dato = [q for q in pedidas if c.execute(
                        "SELECT 1 FROM confirmacion_subcontrato WHERE empresa_id=? AND fecha=? AND estado='confirmado'",
                        (q, manana)).fetchone()]
                faltan = [q for q in pedidas if q not in con_dato]
                # verif R8 datos_simulados menor 7: esta fuente se actualiza por WhatsApp (la respuesta del subcontrato o
                # del capataz), no solo con la carga semanal: la última hora es la más reciente de las dos
                if fuente == "subcontratos":
                    resp = c.execute("""SELECT max(m.fecha_hora) FROM mensajes m JOIN personas p ON p.id=m.persona_id
                                         WHERE m.direccion='entrante' AND p.rol='contacto_subcontrato'
                                           AND m.fecha_hora<=?""", (reloj,)).fetchone()[0]
                else:
                    resp = c.execute("""SELECT max(liberada_en) FROM restricciones
                                         WHERE tipo='mano_obra' AND liberada_en<=?""",
                                     (reloj,)).fetchone()[0]
                if resp and (not ultima_hora or resp > ultima_hora):
                    ultima_hora = resp
                    extra["ultima_por_whatsapp"] = resp
                extra.update(manana=manana, con_dato=len(con_dato), pedidas=len(pedidas), faltan=faltan)
                regla = f"{len(con_dato)} de {len(pedidas)} con dato para mañana"
                estado = "al_dia" if not faltan else ("atrasada" if con_dato else "falta")
                if fuente == "subcontratos" and faltan:
                    hora = reloj[11:16]
                    if hora < "18:00":
                        estado, regla = "al_dia", regla + " (se pregunta a las 18:00)"
                    elif hora < "19:00":
                        estado, regla = "atrasada", regla + " (preguntado; escala a las 19:00)"
                    else:
                        estado, regla = "falta", regla + " (escalado al jefe de terreno)"
                if not pedidas:
                    estado = "al_dia"
            salida.append({"fuente": fuente, "nombre": NOMBRE_FUENTE[fuente], "estado": estado,
                           "ultima": ultima_hora, "edad": _edad(reloj, ultima_hora),
                           "origen": u["origen"] if u else None, "nivel": u["nivel"] if u else None,
                           "filas": u["filas"] if u else None, "en_cuarentena": u["en_cuarentena"] if u else 0,
                           "motivo_cuarentena": u["motivo"] if u else None,
                           "cuando_se_lee": CUANDO[fuente], "si_no_llega": SI_NO_LLEGA[fuente], "regla": regla, **extra})
        return salida


def preguntas_1730(con=None):
    """La foto de las 17:30 (ESPEC §19.2): lo que falta se agrega como pregunta a la revisión de las 18:00.

    - Una base semanal (stock, órdenes de compra, protocolos, programa) solo se pide si está atrasada: su última carga
      tiene más de 8 días, o no hay ninguna. Va dentro del mensaje de las 18:00 de su responsable (bodeguero u
      oficina técnica). Nunca «no me llegó la exportación de hoy»: no se espera un archivo diario.
    - Cuadrillas: a quien no dijo cuántos vienen mañana.

    Devuelve [{persona_id, fuente, texto}]. No envía nada: quien arma el mensaje de las 18:00 las suma al mensaje
    de esa persona (un solo mensaje por persona y por ronda).
    """
    with abrir(con) as c:
        if ahora(c)[11:16] < HORA_FOTO:
            return []
        estados = {f["fuente"]: f for f in frescura(c)}
        manana, tareas = _tareas_de_manana(c)
        dia = textos.nombre_dia(manana)
        preguntas = []

        def persona(rol):
            f = c.execute("SELECT id FROM personas WHERE rol=? ORDER BY id", (rol,)).fetchone()
            return f[0] if f else None

        def antiguedad(fuentes_):
            """«es del miércoles 2 (más de 8 días)» / «no tengo ninguna»."""
            ultimas = [estados[k]["ultima"] for k in fuentes_ if estados[k]["ultima"]]
            if not ultimas:
                return "todavía no tengo ninguna carga"
            return f"la última es del {_dia_txt(min(ultimas))} (tiene más de {DIAS_VIGENCIA} días)"

        atrasadas = [k for k in ("stock", "ordenes_compra") if estados[k]["estado"] != "al_dia"]
        if atrasadas:
            mats = defaultdict(float)
            for t in tareas:
                for r in c.execute("SELECT material_id, cantidad_por_unidad FROM receta_material WHERE partida_id=?",
                                   (t["partida_id"],)):
                    mats[r[0]] += t["cantidad"] * r[1]
            nombres = [c.execute("SELECT nombre FROM materiales WHERE id=?", (m,)).fetchone()[0] for m in sorted(mats)]
            que = " y ".join("el kárdex de bodega" if k == "stock" else "las órdenes de compra abiertas" for k in atrasadas)
            dos = len(atrasadas) > 1
            texto = (f"Para la carga semanal me falta{'n' if dos else ''} {que}: {antiguedad(atrasadas)}. "
                     f"¿Me {'los' if dos else 'lo'} mandas cuando puedas?")
            if nombres:
                texto += (f" Mientras, para el {dia} necesito confirmar: "
                          + textos.unir(re.sub(r'\s*\(.*?\)', '', n).lower() for n in nombres[:6]) + ".")
            preguntas.append({"persona_id": persona("bodega"), "fuente": atrasadas[0], "texto": texto})
        if estados["protocolos"]["estado"] != "al_dia":
            prot = []
            for t in tareas:
                for r in c.execute("SELECT referencia FROM receta_requisito WHERE partida_id=? AND tipo='protocolo'",
                                   (t["partida_id"],)):
                    p = c.execute("SELECT id, estado FROM protocolos WHERE recinto_id=? AND tipo=?",
                                  (t["recinto_id"], r[0])).fetchone()
                    rec = c.execute("SELECT * FROM recintos WHERE id=?", (t["recinto_id"],)).fetchone()
                    prot.append(f"{textos.lugar(rec)} ({p['id'] if p else 'sin registro'}: {p['estado'] if p else '¿?'})")
            texto = (f"La planilla semanal de protocolos está atrasada: {antiguedad(['protocolos'])}. "
                     "¿Me mandas la de esta semana?")
            if prot:
                texto += f" Para el {dia} se cierran tabiques en: {textos.unir(sorted(set(prot)))}. ¿Siguen así?"
            preguntas.append({"persona_id": persona("oficina_tecnica"), "fuente": "protocolos", "texto": texto})
        if estados["programa"]["estado"] != "al_dia":
            preguntas.append({"persona_id": persona("oficina_tecnica"), "fuente": "programa",
                              "texto": f"El programa vigente está atrasado: {antiguedad(['programa'])}. Sigo con esa "
                                       "versión; si hay una nueva, súbela y la reviso."})
        if estados["cuadrillas"]["estado"] != "al_dia":
            for q in estados["cuadrillas"]["faltan"]:
                cap = c.execute("SELECT capataz_id FROM cuadrillas WHERE id=?", (q,)).fetchone()[0]
                preguntas.append({"persona_id": cap, "fuente": "cuadrillas",
                                  "texto": f"¿Cuántos de tu cuadrilla vienen el {dia}?"})
        return [p for p in preguntas if p["persona_id"]]


# ================================================================ homologación de códigos (obstáculo 1)
_VACIAS = {"de", "del", "la", "el", "los", "las", "con", "para", "y", "x", "c", "un", "una", "en", "por", "s"}
_UNIDADES = {"kg": "kg", "kilo": "kg", "kilos": "kg", "gl": "gl", "gal": "gl", "galon": "gl", "galones": "gl",
             "lt": "l", "litro": "l", "litros": "l", "l": "l", "m2": "m2", "mt2": "m2", "un": "un", "und": "un", "u": "un",
             "unidad": "un", "unidades": "un", "pza": "un", "tira": "tira", "tiras": "tira", "saco": "saco",
             "sacos": "saco", "tineta": "tineta", "tinetas": "tineta", "caja": "caja", "cajas": "caja",
             "plancha": "plancha", "planchas": "plancha", "pto": "pto"}


def normalizar(texto):
    """Minúsculas, sin tildes ni signos, con «25 kg» → «25kg» y «4 galones» → «4gl». Determinista."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\d)\s*,\s*(\d)", r"\1.\2", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(kg|kilos?|gl|gal|galones|galon|lt|litros?)\b",
               lambda m: m[1] + _UNIDADES.get(m[2], m[2]), t)
    t = re.sub(r"[^a-z0-9.]+", " ", t)
    return " ".join(t.split())


def _fichas(texto):
    salida = set()
    for p in normalizar(texto).split():
        if p in _VACIAS or len(p) == 1:
            continue
        salida.add(p[:-1] if p.endswith("s") and not p[-2:].isdigit() and len(p) > 3 else p)
    return salida


def similitud(a, b):
    """0 a 1: 60 % fichas en común (Jaccard) y 40 % parecido de texto (difflib)."""
    fa, fb = _fichas(a), _fichas(b)
    jac = len(fa & fb) / len(fa | fb) if fa | fb else 0.0
    sec = difflib.SequenceMatcher(None, normalizar(a), normalizar(b)).ratio()
    return round(0.6 * jac + 0.4 * sec, 3)


def factor_de_conversion(nombre_externo, unidad_externa, unidad_apu):
    """Cuántas unidades externas hay en una unidad del APU. «PASTA ... 25KG» en kg contra saco → 25."""
    ue, ua = _UNIDADES.get((unidad_externa or "").lower(), (unidad_externa or "").lower()), \
        _UNIDADES.get((unidad_apu or "").lower(), (unidad_apu or "").lower())
    if not ue or ue == ua:
        return 1.0
    n = normalizar(nombre_externo)
    m = re.search(r"(\d+(?:\.\d+)?)(kg|gl|l)\b", n)
    if m and m[2] == ue:
        return float(m[1])
    d = re.search(r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", n)
    if d and ue == "m2" and ua == "plancha":
        return round(float(d[1]) * float(d[2]), 3)
    return 1.0


def proponer_equivalencia(con, tipo, codigo_externo, nombre_externo, unidad_externa=None, propuesto_por="regla"):
    """Propone la equivalencia de un código nuevo (material del ERP o línea del programa). Una sola vez por código.

    Devuelve la fila de homologación (nueva o la que ya existía). Sin modelo de lenguaje: similitud determinista.
    """
    if tipo not in ("material", "tarea"):
        raise ValueError("tipo: material o tarea")
    with abrir(con) as c:
        previa = c.execute("SELECT * FROM homologacion WHERE tipo=? AND codigo_erp=?", (tipo, codigo_externo)).fetchone()
        if previa:
            return dict(previa)
        if tipo == "material":
            opciones = [(m["id"], m["nombre"], m["unidad"]) for m in c.execute("SELECT * FROM materiales")]
        else:
            opciones = [(p["id"], p["nombre"], p["unidad"]) for p in c.execute("SELECT * FROM partidas")]
        mejor = max(opciones, key=lambda o: (similitud(nombre_externo, o[1]), o[0]))
        score = similitud(nombre_externo, mejor[1])
        factor = factor_de_conversion(nombre_externo, unidad_externa, mejor[2]) if tipo == "material" else 1.0
        hid = siguiente_id(c, "homologacion", "HOM-", 3)
        c.execute("""INSERT INTO homologacion(id, tipo, codigo_apu, codigo_erp, nombre_bodega, unidad_origen, unidad_destino,
                       factor, similitud, propuesto_por, propuesto_en, estado) VALUES(?,?,?,?,?,?,?,?,?,?,?,'propuesta')""",
                  (hid, tipo, mejor[0], codigo_externo, nombre_externo, unidad_externa, mejor[2], factor, score,
                   propuesto_por, ahora(c)))
        return dict(c.execute("SELECT * FROM homologacion WHERE id=?", (hid,)).fetchone())


def confirmar_equivalencia(con, homologacion_id, persona_id, aceptar=True, codigo_apu=None, factor=None):
    """La oficina técnica confirma (o corrige, o rechaza) una vez. Desde ahí el cruce es automático."""
    with abrir(con) as c:
        h = c.execute("SELECT * FROM homologacion WHERE id=?", (homologacion_id,)).fetchone()
        if not h:
            raise ValueError(f"No existe {homologacion_id}.")
        p = c.execute("SELECT rol FROM personas WHERE id=?", (persona_id,)).fetchone()
        if not p or p[0] != "oficina_tecnica":
            raise PermissionError("La homologación la confirma la oficina técnica.")
        estado = "confirmada" if aceptar else "rechazada"
        c.execute("""UPDATE homologacion SET estado=?, codigo_apu=?, factor=?, confirmado_por='Oficina técnica',
                       confirmado_en=? WHERE id=?""",
                  (estado, (codigo_apu or h["codigo_apu"]) if aceptar else None, factor if factor is not None else h["factor"],
                   ahora(c), homologacion_id))
        return dict(c.execute("SELECT * FROM homologacion WHERE id=?", (homologacion_id,)).fetchone())


def traducir(con, tipo, codigo_externo, cantidad):
    """(código APU, cantidad en la unidad del APU) si la equivalencia está confirmada; si no, None (cuarentena)."""
    h = con.execute("SELECT * FROM homologacion WHERE tipo=? AND codigo_erp=? AND estado='confirmada'",
                    (tipo, codigo_externo)).fetchone()
    if not h:
        return None
    return h["codigo_apu"], round(cantidad / (h["factor"] or 1), 3)


def por_preguntar(con=None):
    """Equivalencias propuestas que todavía no se le preguntan a la oficina técnica (se pregunta una vez)."""
    with abrir(con) as c:
        return [dict(h) for h in c.execute("""SELECT * FROM homologacion WHERE estado='propuesta' AND preguntado_en IS NULL
                                               AND propuesto_en<=? ORDER BY id""", (ahora(c),))]


BOTONES_HOMOLOGACION = ["Sí, es el mismo", "No"]


def pregunta_homologacion(con, h):
    """Texto y botones de la pregunta a oficina técnica por un código nuevo. Marca que ya se preguntó (una sola vez).

    La equivalencia la propone el agente por similitud de nombre y unidad (regla determinista); la confirma una persona
    de oficina técnica (ESPEC §15.9 y §15.11).
    """
    with abrir(con) as c:
        if h["tipo"] == "material":
            m = c.execute("SELECT nombre, unidad FROM materiales WHERE id=?", (h["codigo_apu"],)).fetchone()
            conv = (f" (1 {m['unidad']} = {textos.numero(h['factor'])} {h['unidad_origen']})" if h["factor"] and h["factor"] != 1
                    else "")
            texto = (f"En la carga semanal de existencias del ERP apareció un código nuevo: {h['codigo_erp']} "
                     f"«{h['nombre_bodega']}», en {h['unidad_origen'] or 'su unidad'}. Por el nombre y la unidad, creo que es "
                     f"«{m['nombre']}» del presupuesto{conv}. ¿Es el mismo? Mientras no me confirmes, no lo cuento en el "
                     "stock. Te lo pregunto una sola vez.")
        else:
            p = c.execute("SELECT nombre FROM partidas WHERE id=?", (h["codigo_apu"],)).fetchone()
            texto = (f"El programa trae una línea que no calza con el presupuesto: {h['codigo_erp']} «{h['nombre_bodega']}». "
                     f"Por el nombre, creo que corresponde a la partida «{p['nombre']}». ¿Es la misma? Te lo pregunto una "
                     "sola vez.")
        c.execute("UPDATE homologacion SET preguntado_en=? WHERE id=?", (ahora(c), h["id"]))
        return {"persona_id": (c.execute("SELECT id FROM personas WHERE rol='oficina_tecnica'").fetchone() or [None])[0],
                "texto": texto, "botones": list(BOTONES_HOMOLOGACION), "homologacion_id": h["id"],
                "clave": f"homologacion:{h['id']}",
                # datos R4 #4: va en un mensaje propio, con sus botones, para que un «sí» o un «no» escrito tenga un
                # solo destino (no se confunda con el protocolo de la misma revisión).
                "mensaje_propio": True}


def pregunta_homologacion_1800(con=None):
    """La pregunta del código nuevo para el mensaje de las 18:00 a oficina técnica (ESPEC §15.11), o None.

    Una por ronda (una pregunta con botones por mensaje): primero los materiales, que afectan el stock de mañana.
    Devuelve {persona_id, texto, botones: ["Sí, es el mismo", "No"], homologacion_id, clave: "homologacion:HOM-028"}
    y deja marcado `preguntado_en`: no se vuelve a preguntar.
    """
    with abrir(con) as c:
        pendientes = por_preguntar(c)
        if not pendientes:
            return None
        pendientes.sort(key=lambda h: (h["tipo"] != "material", h["propuesto_en"], h["id"]))
        return pregunta_homologacion(c, pendientes[0])


def enviar_pregunta_homologacion(con=None):
    """Atajo: arma la pregunta de las 18:00 y la envía a oficina técnica con sus botones. Devuelve el id del mensaje."""
    from .herramientas import notificar
    with abrir(con) as c:
        q = pregunta_homologacion_1800(c)
        if not q or not q["persona_id"]:
            return None
        return notificar(q["persona_id"], q["texto"], botones=q["botones"], clave=q["clave"], con=c)


def responder_homologacion(con, persona_id, pregunta, texto=None, boton=None):
    """La respuesta de oficina técnica a «¿Es el mismo?» (clave «homologacion:HOM-xxx»). Misma firma que
    `rondas.responder_reserva`. «Sí, es el mismo» → confirmada (el código sale de cuarentena y desde ahí el cruce es
    automático); «No» → rechazada (queda fuera del cruce); otra cosa → se repregunta con los dos botones.
    Escribe la respuesta a la persona y devuelve {accion, homologacion_id, estado, texto}."""
    from voz.extraer import plano
    from .herramientas import notificar
    clave = pregunta["clave"] if isinstance(pregunta, dict) or hasattr(pregunta, "keys") else str(pregunta)
    hid = clave.split(":")[1] if ":" in clave else clave        # la repregunta lleva la hora: «homologacion:HOM-028:…»
    t = plano(boton or texto or "")
    with abrir(con) as c:
        h = c.execute("SELECT * FROM homologacion WHERE id=?", (hid,)).fetchone()
        if not h:
            raise ValueError(f"No existe {hid}.")
        nombre_apu = None
        if h["tipo"] == "material":
            m = c.execute("SELECT nombre FROM materiales WHERE id=?", (h["codigo_apu"],)).fetchone()
            nombre_apu = m[0] if m else h["codigo_apu"]
        else:
            m = c.execute("SELECT nombre FROM partidas WHERE id=?", (h["codigo_apu"],)).fetchone()
            nombre_apu = m[0] if m else h["codigo_apu"]
        # Primero lo negativo: «No, no es el mismo» contiene «es el mismo» (antes se leía como sí). «No sé» no es un no.
        duda = bool(re.search(r"\bno (lo )?se\b|no estoy segur|no sabria|no tengo idea|\bverifico\b|\breviso\b", t))
        no = not duda and bool(re.match(r"no\b", t) or re.search(r"\bno (es|son|corresponde|calza)\b", t)
                               or "es otro" in t or "es otra" in t or "distint" in t)
        si = not duda and not no and bool(re.match(r"(si|ok|correcto|dale|confirmo|exacto)\b", t)
                                          or "es el mismo" in t or "es la misma" in t)
        if h["estado"] != "propuesta":
            respuesta = f"Ya estaba anotado: {h['codigo_erp']} quedó {h['estado']}. No te lo vuelvo a preguntar."
            accion = "ya_decidida"
        elif si:
            confirmar_equivalencia(c, hid, persona_id, True)
            conv = (f" (1 {h['unidad_destino']} = {textos.numero(h['factor'])} {h['unidad_origen']})"
                    if h["factor"] and h["factor"] != 1 and h["unidad_destino"] else "")
            respuesta = (f"Anotado: {h['codigo_erp']} es «{nombre_apu}»{conv}. Desde ahora lo cruzo solo en el stock; no te "
                         "lo vuelvo a preguntar.")
            _sacar_de_cuarentena(c, h["codigo_erp"], f"Código {h['codigo_erp']} confirmado por oficina técnica a las "
                                                     f"{ahora(c)[11:16]}: es «{nombre_apu}»{conv}.")
            accion = "homologacion_confirmada"
        elif no:
            confirmar_equivalencia(c, hid, persona_id, False)
            # ESPEC §17.9: decir lo que de verdad pasa (no hay acción para asignarlo desde la vista).
            respuesta = (f"Anotado: {h['codigo_erp']} no es «{nombre_apu}». Queda fuera del cruce de stock y no lo sumo "
                         "a ningún material; revísalo en el maestro de materiales del ERP. No te lo vuelvo a preguntar.")
            accion = "homologacion_rechazada"
        else:
            notificar(persona_id, f"¿{h['codigo_erp']} es «{nombre_apu}»? Toca «Sí, es el mismo» o «No».",
                      botones=list(BOTONES_HOMOLOGACION), clave=f"homologacion:{hid}:{ahora(c)}", con=c)
            return {"accion": "repregunta", "homologacion_id": hid, "estado": h["estado"], "texto": None}
        notificar(persona_id, respuesta, clave=f"homologacion_respuesta:{hid}", con=c)
        estado = c.execute("SELECT estado FROM homologacion WHERE id=?", (hid,)).fetchone()[0]
        return {"accion": accion, "homologacion_id": hid, "estado": estado, "texto": respuesta}


def _sacar_de_cuarentena(c, codigo, motivo):
    """La carga que tenía la fila en cuarentena por ese código la deja disponible (y dice quién y cuándo)."""
    for f in c.execute("SELECT id, en_cuarentena FROM cargas WHERE en_cuarentena>0 AND motivo LIKE ?", (f"%{codigo}%",)).fetchall():
        c.execute("UPDATE cargas SET en_cuarentena=?, motivo=? WHERE id=?", (max(0, f[1] - 1), motivo, f[0]))


def homologacion(con=None):
    with abrir(con) as c:
        filas = [dict(h) for h in c.execute("SELECT * FROM homologacion WHERE propuesto_en<=? ORDER BY tipo, id", (ahora(c),))]
        return {"filas": filas, "confirmadas": sum(f["estado"] == "confirmada" for f in filas),
                "propuestas": sum(f["estado"] == "propuesta" for f in filas),
                "rechazadas": sum(f["estado"] == "rechazada" for f in filas)}


# ================================================================ stock sospechoso (obstáculo 2)
def _avance_confirmado(con, tarea_id):
    """Fracción del avance confirmado: 1 si está cumplida o terminada sin diferencia; si no, lo del cierre."""
    from .reserva import terminada
    if terminada(con, tarea_id):
        return 1.0
    if _existe(con, "cierre_tarea"):
        f = con.execute("SELECT avance_pct FROM cierre_tarea WHERE tarea_id=? AND hora<=? ORDER BY hora DESC",
                        (tarea_id, ahora(con))).fetchone()
        if f:
            return (f[0] or 0) / 100
    return 0.0


def consumo_teorico(con, dias):
    """material -> consumo esperado según el avance confirmado × receta, de las tareas de esos días."""
    consumo, detalle = defaultdict(float), defaultdict(list)
    for d in sorted(dias):
        for t in con.execute("SELECT * FROM tareas WHERE fecha_inicio=? ORDER BY id", (d,)).fetchall():
            a = _avance_confirmado(con, t["id"])
            if a <= 0:
                continue
            for r in con.execute("SELECT material_id, cantidad_por_unidad FROM receta_material WHERE partida_id=?",
                                 (t["partida_id"],)):
                q = t["cantidad"] * a * r[1]
                consumo[r[0]] += q
                detalle[r[0]].append((t["id"], round(q, 2)))
    return consumo, detalle


def _ultimo_aviso_stock(con):
    """Último día anterior a hoy en que ya se avisó un descuadre de stock (cada descuadre se avisa una sola vez)."""
    hoy, dias = fecha_hoy(con), []
    if _existe(con, "ajustes"):
        dias += [r[0][len("stock_sospechoso:"):][:10] for r in con.execute(
            "SELECT clave FROM ajustes WHERE clave LIKE 'stock_sospechoso:%'")]
    dias += [r[0][:10] for r in con.execute(
        "SELECT fecha_hora FROM mensajes WHERE clave LIKE 'stock_sospechoso:%' AND direccion='saliente'")]
    dias = [d for d in dias if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and d < hoy]
    return max(dias) if dias else None


def _dias_comparables(con, desde, hasta):
    """Días (hasta hoy) con salidas de bodega registradas (vales), llegadas después del último aviso: un descuadre ya
    avisado no se vuelve a avisar al día siguiente. Las salidas vienen con la carga semanal del kárdex; si la obra las
    registra cada día, se comparan el mismo día, después del cierre de las 17:00 (el avance ya está confirmado)."""
    if not _existe(con, "salidas_bodega"):
        return []
    reloj = ahora(con)
    avisado = _ultimo_aviso_stock(con)
    despues_de = f"{avisado} 23:59" if avisado else ""
    return [r[0] for r in con.execute("""SELECT DISTINCT fecha FROM salidas_bodega WHERE fecha BETWEEN ? AND ?
                                          AND fecha<=? AND registrado_en<=? AND registrado_en>? ORDER BY fecha""",
                                      (desde, hasta, fecha_hoy(con), reloj, despues_de))]


def alertas_stock(con=None, umbral=UMBRAL_STOCK, desde=None, hasta=None):
    """Compara, día por día, el consumo teórico (avance confirmado × receta) con las salidas registradas en bodega
    para cada material que bodega exportó ese día. Alerta si la diferencia pasa el umbral (15 %) y además es de al
    menos una unidad (para no alertar por redondeo).

    Solo se comparan los días con salidas registradas (un día sin registro no es una alerta). Destinatarios:
    bodeguero y oficina técnica (un solo mensaje por persona, con todas las alertas).
    """
    with abrir(con) as c:
        lunes = c.execute("SELECT semana_inicio FROM obra").fetchone()[0]
        desde, hasta = desde or lunes, hasta or fecha_hoy(c)
        dias = _dias_comparables(c, desde, hasta)
        filas, alertas = [], []
        for d in dias:
            teorico, detalle = consumo_teorico(c, [d])
            salidas = defaultdict(float)
            for s in c.execute("SELECT material_id, sum(cantidad) FROM salidas_bodega WHERE fecha=? AND registrado_en<=? "
                               "GROUP BY material_id", (d, ahora(c))):
                salidas[s[0]] += s[1]
            for m in sorted(salidas):
                mat = c.execute("SELECT nombre, unidad FROM materiales WHERE id=?", (m,)).fetchone()
                t, s_ = teorico.get(m, 0.0), salidas.get(m, 0.0)
                dif = (s_ - t) / t if t else (1.0 if s_ else 0.0)
                alerta = abs(dif) > umbral and abs(s_ - t) >= 1
                unidad = (mat["unidad"] if round(t) == 1 else _plural(mat["unidad"]))
                fila = {"fecha": d, "material_id": m, "nombre": mat["nombre"], "unidad": mat["unidad"],
                        "teorico": round(t, 1), "salidas": round(s_, 1), "diferencia_pct": round(100 * dif),
                        "alerta": alerta, "tareas": detalle.get(m, [])}
                if alerta:
                    corto = re.sub(r"\s*\(.*?\)", "", mat["nombre"]).lower()
                    # «12 planchas de yeso cartón», no «12 planchas de plancha de yeso cartón»
                    if mat["unidad"] == "un":                 # «3 artefactos sanitarios», no «3 un de artefacto…»
                        unidad, cosa = "", _plural_nombre(corto, round(t))
                    else:
                        cosa = corto[len(mat["unidad"]) + 1:] if corto.startswith(mat["unidad"] + " de ") else f"de {corto}"
                    n_sal = round(s_)
                    fila["texto"] = (f"El {textos.nombre_dia(d)} {int(d[8:10])}, según el avance se debieron usar "
                                     f"{textos.numero(round(t))} {(unidad + ' ') if unidad else ''}{cosa} y bodega registra "
                                     f"{textos.numero(n_sal)} salida{'' if n_sal == 1 else 's'}: revisar.")
                    alertas.append(fila)
                filas.append(fila)
        destinatarios = [r[0] for r in c.execute("SELECT id FROM personas WHERE rol IN ('bodega','oficina_tecnica') ORDER BY rol")]
        return {"desde": desde, "hasta": hasta, "dias": dias, "umbral_pct": round(umbral * 100), "materiales": filas,
                "alertas": alertas, "destinatarios": destinatarios if alertas else []}


def escenario_salida_sin_registrar(con=None, material_id=None, proporcion=0.6):
    """Escenario rápido «Salida sin registrar» (simulación en vivo, se presenta como tal).

    Bodega exporta las salidas de hoy de un material y le falta un vale: registra solo el 60 % de lo que el avance
    confirmado justifica. Por defecto es el material con stock en el sistema y mayor consumo teórico de hoy (al menos
    3 unidades, para que la diferencia se vea). Se usa después del cierre de jornada (17:00), cuando el avance del
    día ya está confirmado.
    Devuelve {fecha, material_id, teorico, salidas, alerta}.
    """
    import math
    with abrir(con) as c:
        hoy = fecha_hoy(c)
        teorico, _ = consumo_teorico(c, [hoy])
        if material_id is None:
            stock = {r[0]: r[1] for r in c.execute("SELECT id, stock FROM materiales")}
            candidatos = sorted(((q, m) for m, q in teorico.items() if q >= 3 and (stock.get(m) or 0) > 0),
                                key=lambda x: (-x[0], x[1]))
            if not candidatos:
                raise ValueError("Todavía no hay avance confirmado hoy que alcance: usa este escenario después del "
                                 "cierre de jornada de las 17:00.")
            material_id = candidatos[0][1]
        elif teorico.get(material_id, 0) < 2:
            raise ValueError(f"Hoy no hay consumo confirmado de {material_id} para simular una salida sin registrar.")
        c.execute("DELETE FROM salidas_bodega WHERE fecha=? AND material_id=?", (hoy, material_id))
        for m, q in [(material_id, teorico[material_id])]:
            cant = math.floor(q * proporcion)
            erp = c.execute("SELECT codigo_erp FROM homologacion WHERE tipo='material' AND codigo_apu=? AND "
                            "codigo_erp LIKE '40-%' AND estado='confirmada' ORDER BY id LIMIT 1", (m,)).fetchone()
            sid = siguiente_id(c, "salidas_bodega", "SAL-")
            c.execute("INSERT INTO salidas_bodega(id, fecha, material_id, codigo_erp, cantidad, destino, registrado_en) "
                      "VALUES(?,?,?,?,?,?,?)", (sid, hoy, m, erp[0] if erp else None, cant,
                                                "Exportación del día (escenario: falta un vale)", ahora(c)))
        a = alertas_stock(c, desde=hoy, hasta=hoy)
        fila = next((x for x in a["alertas"] if x["material_id"] == material_id), None)
        return {"fecha": hoy, "material_id": material_id, "teorico": round(teorico[material_id], 1),
                "salidas": math.floor(teorico[material_id] * proporcion), "alerta": fila["texto"] if fila else None}


def _plural_nombre(nombre, n):
    """«artefacto sanitario» → «artefactos sanitarios»: pluraliza las palabras antes de la primera preposición."""
    if n == 1:
        return nombre
    palabras, salida, corte = nombre.split(), [], False
    for w in palabras:
        if w in ("de", "para", "con", "y", "en"):
            corte = True
        salida.append(w + "s" if not corte and w.isalpha() and w[-1] in "aeiou" else w)
    return " ".join(salida)


def _plural(u):
    return u if u in ("m2", "un") else u + "s"


def avisar_stock_sospechoso(con=None):
    """Un mensaje al bodeguero y otro a oficina técnica con las alertas del día (clave idempotente por día)."""
    from .herramientas import notificar
    with abrir(con) as c:
        a = alertas_stock(c)
        if not a["alertas"]:
            return []
        base = "Revisión de stock: " + " ".join(x["texto"][0].lower() + x["texto"][1:] for x in a["alertas"]) + \
               " Puede ser una salida sin vale o material que se perdió."
        ids = []
        for p in a["destinatarios"]:
            # R8 (pedido de STOCK, igual que seguimiento._sumar_a_la_revision): contar lo hace bodega; a oficina
            # técnica se le informa, no se le pide contar
            rol = (c.execute("SELECT rol FROM personas WHERE id=?", (p,)).fetchone() or [""])[0]
            texto = base + (" ¿Lo puedes contar y me dices cuántos hay?" if rol == "bodega" else
                            " Le pedí a bodega que lo cuente; te aviso lo que encuentre.")
            ids.append(notificar(p, texto, clave=f"stock_sospechoso:{fecha_hoy(c)}:{p}", con=c))
    if con is None:
        from canal import despachar
        despachar()
    return ids


# ================================================================ la vista
def para_la_vista(con):
    """Clave `fuentes` del estado de la vista (CONTRATO_VISTA §2.13): pantalla «Datos y receta»."""
    return {"frescura": frescura(con), "preguntas_1730": preguntas_1730(con), "homologacion": homologacion(con),
            "stock_sospechoso": alertas_stock(con),
            "escalera": [{"nivel": 0, "fuentes": "Solo WhatsApp", "etapa": "—"},
                         {"nivel": 1, "fuentes": "Archivos manuales", "etapa": "Piloto, semana 1"},
                         {"nivel": 2, "fuentes": "Exportaciones automáticas a correo o carpeta", "etapa": "Desde la semana 2"},
                         {"nivel": 3, "fuentes": "API de solo lectura", "etapa": "Escala"}]}


if __name__ == "__main__":
    import json
    with abrir() as _c:
        print(json.dumps(para_la_vista(_c), ensure_ascii=False, indent=1))
