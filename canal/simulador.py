"""Las personas simuladas (bodega, subcontratos, capataces sin teléfono) contestan desde datos/respuestas_simuladas.csv.

Columnas: persona_id,clave,orden,texto,boton,intencion,demora_min.  Claves: tipo:detalle, por ejemplo
restriccion:material:MAT-PASTA · restriccion:subcontrato:EMP-CAR · consulta:T-009 · replica:T-010 · repregunta:REP-002.
Solo contestan personas sin teléfono registrado: a un teléfono real nunca se le contesta por él.
"""
import csv
import os
from datetime import timedelta
from pathlib import Path

from agente.db import RAIZ, abrir, ahora, ahora_dt, FORMATO

RUTA = Path(RAIZ) / "datos" / "respuestas_simuladas.csv"


def cargar(ruta=None, con=None):
    """Carga las respuestas simuladas. RESPUESTAS_SIMULADAS=<ruta> cambia el archivo; vacío las apaga (así lo hacen las pruebas)."""
    if ruta is None and "RESPUESTAS_SIMULADAS" in os.environ:
        ruta = os.environ["RESPUESTAS_SIMULADAS"] or None
        if ruta is None:
            with abrir(con) as c:
                c.execute("DELETE FROM respuestas_simuladas")
            return 0
    ruta = Path(ruta or RUTA)
    if not ruta.exists():
        return 0
    with abrir(con) as c:
        c.execute("DELETE FROM respuestas_simuladas")
        n = 0
        for f in csv.DictReader(ruta.open(encoding="utf-8")):
            c.execute("INSERT INTO respuestas_simuladas VALUES(?,?,?,?,?,?,?)",
                      (f["persona_id"], f["clave"], int(f.get("orden") or 1), f.get("texto") or None,
                       f.get("boton") or None, f.get("intencion") or None, int(f.get("demora_min") or 0)))
            n += 1
    return n


def clave_de_contrato(c, m):
    """La clave de contrato de un mensaje saliente (la que usa el CSV)."""
    clave = m["clave"] or ""
    if clave.startswith("previa:"):
        return f"consulta:{clave.split(':')[1]}"
    if clave.startswith("replica:"):
        v = c.execute("SELECT tarea_id FROM verificaciones WHERE id=?", (clave.split(":")[1],)).fetchone()
        return f"replica:{v[0]}" if v else None
    if clave.startswith("repregunta:"):
        return f"repregunta:{clave.split(':')[1]}"
    if m["restriccion_id"]:
        r = c.execute("SELECT r.tipo, r.detalle, t.* FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE r.id=?",
                      (m["restriccion_id"],)).fetchone()
        if not r:
            return None
        if r["tipo"] == "material":
            mat = c.execute("SELECT id FROM materiales WHERE ?||'' LIKE nombre||'%'", (r["detalle"],)).fetchone()
            return f"restriccion:material:{mat[0] if mat else ''}"
        if r["tipo"] == "subcontrato":
            e = c.execute("SELECT empresa_id FROM cuadrillas WHERE id=?", (r["cuadrilla_id"],)).fetchone()
            return f"restriccion:subcontrato:{e[0]}"
        return f"restriccion:{r['tipo']}:{r['id']}"
    return None


def responder_simulado(persona_id, clave, orden=1, con=None):
    with abrir(con) as c:
        f = c.execute("SELECT * FROM respuestas_simuladas WHERE persona_id=? AND clave=? AND orden=?",
                      (persona_id, clave, orden)).fetchone()
        return dict(f) if f else None


# Caso en vivo (demo.preparar_caso): la persona que en el escenario contesta el presentador (o el operador desde el
# panel) no la contesta el simulador, aunque no tenga teléfono real en esta base.
EN_VIVO = " AND NOT EXISTS (SELECT 1 FROM ajustes a WHERE a.clave='en_vivo:'||p.id AND a.valor!='')"


def _registrar(persona_id, texto, boton, mensaje_id, intencion, con):
    """registrar_entrante, dejando ligado a la respuesta simulada lo que salió por ella (mensajes.causa_id)."""
    from agente.herramientas import ligar_desde, ultimo_rowid
    from canal.entrantes import registrar_entrante
    with abrir(con) as c:
        desde = ultimo_rowid(c)
    r = registrar_entrante(persona_id, texto, boton, mensaje_id, intencion, con=con)
    if isinstance(r, dict) and r.get("mensaje_id"):
        with abrir(con) as c:
            ligar_desde(c, desde, r["mensaje_id"])
    return r


def avanzar(con=None):
    """Contesta lo que ya venció: se llama cada vez que corre el reloj simulado."""
    from canal.entrantes import registrar_entrante
    contestadas = []
    with abrir(con) as c:
        if not c.execute("SELECT 1 FROM respuestas_simuladas LIMIT 1").fetchone():
            return contestadas
        pendientes = [dict(m) for m in c.execute(
            f"""SELECT m.*, p.chat_id FROM mensajes m JOIN personas p ON p.id=m.persona_id
                WHERE m.direccion='saliente' AND m.canal IN ('bandeja') AND p.chat_id IS NULL{EN_VIVO}
                  AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
                ORDER BY m.id""")]
        listos = []
        for m in pendientes:
            clave = clave_de_contrato(c, m)
            if not clave:
                continue
            previas = c.execute("SELECT count(*) FROM mensajes WHERE persona_id=? AND direccion='entrante' AND clave LIKE 'resp:%' "
                                "AND tarea_id IS ? AND restriccion_id IS ?", (m["persona_id"], m["tarea_id"], m["restriccion_id"])).fetchone()[0]
            fila = responder_simulado(m["persona_id"], clave, previas + 1, c)
            if fila and ahora_dt(c) >= ahora_dt_de(m["fecha_hora"]) + timedelta(minutes=fila["demora_min"]):
                listos.append((m, fila))
    for m, fila in listos:
        _registrar(m["persona_id"], fila["texto"], fila["boton"], m["id"], fila["intencion"], con)
        contestadas.append((m["id"], fila["texto"] or fila["boton"]))
    contestadas += _confirmar_lecturas(con)
    return contestadas


def _lecturas_sin_contestar(c):
    """Las lecturas de vuelta que la persona simulada confirma en el mismo paso. Una lectura que quedó vieja (el reloj
    pasó y a esa persona ya le llegó otro mensaje después, p. ej. la pregunta del cierre) no se confirma sola: en el chat
    no aparece un «Sí, correcto» que nadie tocó (PRESENTACION, plan B, 15:59)."""
    return [dict(m) for m in c.execute(
        f"""SELECT m.* FROM mensajes m JOIN personas p ON p.id=m.persona_id
            WHERE m.direccion='saliente' AND m.canal IN ('bandeja') AND p.chat_id IS NULL{EN_VIVO} AND m.clave LIKE 'confirmar:%'
              AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
              AND NOT EXISTS (SELECT 1 FROM mensajes s WHERE s.persona_id=m.persona_id AND s.direccion='saliente'
                                AND s.canal!='cola' AND s.rowid>m.rowid
                                AND substr(s.fecha_hora,1,16)>substr(m.fecha_hora,1,16))
            ORDER BY m.id""")]


def _confirmar_lecturas(con=None):
    """ESPEC §20 (D1): una persona simulada confirma su propia lectura de vuelta («Entendí: … ¿Correcto?») en el
    mismo paso: lo que dijo es lo que se leyó. Una persona con teléfono real la contesta ella."""
    from canal.entrantes import registrar_entrante
    hechas = []
    for _ in range(3):                      # una confirmación puede traer otra lectura (otro reporte en cola)
        with abrir(con) as c:
            if not c.execute("SELECT 1 FROM respuestas_simuladas LIMIT 1").fetchone():
                return hechas
            lecturas = _lecturas_sin_contestar(c)
        if not lecturas:
            break
        for m in lecturas:
            _registrar(m["persona_id"], None, "Sí, correcto", m["id"], None, con)
            hechas.append((m["id"], "Sí, correcto"))
    return hechas


def proxima(con=None):
    """La hora de la próxima respuesta simulada que vence (mensaje + demora), o None. La usa demo.saltar para no
    llegar a un hito (18:15) con respuestas de las 18:03 o 18:12 todavía sin procesar."""
    mejor = None
    with abrir(con) as c:
        if not c.execute("SELECT 1 FROM respuestas_simuladas LIMIT 1").fetchone():
            return None
        if _lecturas_sin_contestar(c):
            return ahora_dt(c)
        for m in c.execute(f"""SELECT m.* FROM mensajes m JOIN personas p ON p.id=m.persona_id
                               WHERE m.direccion='saliente' AND m.canal IN ('bandeja') AND p.chat_id IS NULL{EN_VIVO}
                                 AND NOT EXISTS (SELECT 1 FROM mensajes r WHERE r.direccion='entrante' AND r.clave='resp:'||m.id)
                               ORDER BY m.id""").fetchall():
            m = dict(m)
            clave = clave_de_contrato(c, m)
            if not clave:
                continue
            previas = c.execute("SELECT count(*) FROM mensajes WHERE persona_id=? AND direccion='entrante' AND clave LIKE 'resp:%' "
                                "AND tarea_id IS ? AND restriccion_id IS ?", (m["persona_id"], m["tarea_id"], m["restriccion_id"])).fetchone()[0]
            fila = responder_simulado(m["persona_id"], clave, previas + 1, c)
            if fila:
                vence = ahora_dt_de(m["fecha_hora"]) + timedelta(minutes=fila["demora_min"])
                mejor = vence if mejor is None or vence < mejor else mejor
    return mejor


def ahora_dt_de(texto):
    from datetime import datetime
    return datetime.strptime(texto[:16], FORMATO)
