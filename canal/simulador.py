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


def avanzar(con=None):
    """Contesta lo que ya venció: se llama cada vez que corre el reloj simulado."""
    from canal.entrantes import registrar_entrante
    contestadas = []
    with abrir(con) as c:
        if not c.execute("SELECT 1 FROM respuestas_simuladas LIMIT 1").fetchone():
            return contestadas
        pendientes = [dict(m) for m in c.execute(
            """SELECT m.*, p.chat_id FROM mensajes m JOIN personas p ON p.id=m.persona_id
                WHERE m.direccion='saliente' AND m.canal IN ('bandeja') AND p.chat_id IS NULL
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
        registrar_entrante(m["persona_id"], fila["texto"], fila["boton"], m["id"], fila["intencion"], con=con)
        contestadas.append((m["id"], fila["texto"] or fila["boton"]))
    return contestadas


def ahora_dt_de(texto):
    from datetime import datetime
    return datetime.strptime(texto[:16], FORMATO)
