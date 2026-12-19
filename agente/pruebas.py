"""Corre la batería de escenarios (escenarios_en_vivo/escenarios.json) contra el agente y dice cuáles pasan.

    python -m agente.pruebas ruta/escenarios.json          # todos
    python -m agente.pruebas ruta/escenarios.json G09 J06  # los que se pidan (con lo que necesitan antes)

Lo que se compara es la sustancia: estados de tareas, restricciones, reservas, quién recibe mensajes, los fragmentos que
tienen que aparecer y las palabras que no pueden aparecer. Los escenarios de falla técnica (modelo caído, token vencido,
reloj del computador) se marcan «no ejecutable» si necesitan un servicio real. Se informa cada uno: no se esconden fallos.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

from . import db, demo
from .db import abrir

NO_EJECUTABLES = {"evento_sistema"}


def _leer(ruta):
    d = json.loads(Path(ruta).read_text(encoding="utf-8"))
    return {e["id"]: e for e in d["escenarios"]}


def _orden(esc, id_):
    """Los escenarios que hay que correr antes, en orden, y luego el pedido."""
    vistos = []

    def visita(i):
        for previo in esc[i]["estado_previo"].get("despues_de") or []:
            visita(previo)
        if i not in vistos:
            vistos.append(i)
    visita(id_)
    return vistos


_DIRECTAS = []


def _hora(e):
    return e["hora_simulada"][11:16]


def _ejecutar(e):
    """Aplica la entrada de un escenario. Devuelve None si se pudo, o el motivo si no es ejecutable aquí."""
    en = e["entrada"]
    canal, quien, cont = en["canal"], en["persona_id"], en.get("contenido") or ""
    if canal in NO_EJECUTABLES or en.get("falla"):
        return "necesita un servicio real o simular una falla"
    with abrir() as c:
        antes = db.ahora(c)
    if _hora(e) > antes[11:16] or e["hora_simulada"][:10] > antes[:10]:
        db.avanzar_reloj(e["hora_simulada"][11:16] if e["hora_simulada"][:10] == antes[:10] else e["hora_simulada"])
    if canal == "reloj":
        from . import seguimiento
        seguimiento.al_pasar_el_tiempo()
        return None
    if canal == "operador":
        m = re.search(r"stock (MAT-\w+) (\d+)", cont)
        if m:
            demo.stock(m.group(1), m.group(2))
            return None
        if "reiniciar" in cont:
            return None
        return "orden del operador sin comando equivalente"
    global _DIRECTAS
    _DIRECTAS = []
    r = demo.entrante(quien, None, cont) if canal == "whatsapp_boton" else demo.entrante(quien, cont)
    if isinstance(r, dict) and r.get("accion") == "por_confirmar" and en.get("confirma", True):
        # D1 (ESPEC §20): lo leído de un texto o audio se registra con el «Sí, correcto» del capataz. La batería lo
        # contesta como lo haría el capataz del guion (el simulador hace lo mismo con las personas sin teléfono);
        # un escenario que quiera probar la lectura sin confirmar lo marca con "confirma": false.
        with abrir() as c:
            m = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND clave LIKE 'confirmar:%' "
                          "ORDER BY rowid DESC LIMIT 1", (quien,)).fetchone()
        demo.entrante(quien, None, "Sí, correcto", m[0] if m else None)
    if isinstance(r, dict) and r.get("respuesta"):
        _DIRECTAS.append((quien, r["respuesta"].lower()))      # un número desconocido no tiene bandeja: se responde directo
    return None


def _nuevos(c, desde):
    return [dict(m) for m in c.execute("SELECT * FROM mensajes WHERE direccion='saliente' AND id>? ORDER BY id", (desde,))]


def _comparar(c, e, desde):
    dec = e["decision_esperada"]
    fallos = []
    for tarea, esperado in (dec.get("tareas") or {}).items():
        real = c.execute("SELECT estado FROM tareas WHERE id=?", (tarea,)).fetchone()
        esperado = esperado if isinstance(esperado, list) else [esperado]
        if not real or real[0] not in esperado:
            fallos.append(f"tarea {tarea}: esperaba {esperado}, hay {real[0] if real else None}")
    for r in dec.get("restricciones") or []:
        f = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND tipo=? ORDER BY id DESC LIMIT 1",
                      (r["tarea_id"], r["tipo"])).fetchone()
        if not f:
            fallos.append(f"falta la restricción {r['tarea_id']}/{r['tipo']}")
            continue
        for k in ("origen", "responsable_id", "estado"):
            esp = r.get(k)
            esp = esp if isinstance(esp, list) else [esp]
            if f[k] not in esp:
                fallos.append(f"restricción {r['tarea_id']}: {k} esperado {esp}, hay {f[k]}")
    if "restricciones_total" in dec:
        n = c.execute("SELECT count(*) FROM restricciones").fetchone()[0]
        if n != dec["restricciones_total"]:
            fallos.append(f"restricciones_total: esperaba {dec['restricciones_total']}, hay {n}")
    for tarea, reserva in (dec.get("reservas") or {}).items():
        f = c.execute("SELECT reserva_id FROM propuestas_reserva WHERE tarea_id=?", (tarea,)).fetchone()
        if (f[0] if f else None) != reserva:
            fallos.append(f"reserva de {tarea}: esperaba {reserva}, hay {f[0] if f else None}")
    nuevos = _nuevos(c, desde)
    por_persona = {}
    for m in nuevos:
        por_persona.setdefault(m["persona_id"], []).append(m["texto"].lower())
    for quien, texto in _DIRECTAS:
        por_persona.setdefault(quien, []).append(texto)
    for persona in dec.get("avisar_a") or []:
        if persona not in por_persona:
            fallos.append(f"no avisó a {persona}")
    for m in e.get("mensaje_esperado") or []:
        textos = por_persona.get(m["a"], [])
        if not any(all(f.lower() in t for f in m["debe_decir"]) for t in textos):
            fallos.append(f"a {m['a']} debía decir {m['debe_decir']}")
    todos = " ".join(t for ts in por_persona.values() for t in ts)
    for palabra in e.get("no_debe_decir") or []:
        if palabra.lower() in todos:
            fallos.append(f"dijo «{palabra}»")
    return fallos


cargar = _leer


def correr_escenario(escenarios, id_, ruta_db=None):
    """Devuelve {"id", "estado": pasa|falla|no_ejecutable, "fallos": [...]}. Deja el entorno como estaba."""
    import os
    guardado = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "TELEFONOS_REALES", "CANAL", "RESPUESTAS_SIMULADAS")}
    os.environ.pop("TELEFONOS_REALES", None)
    os.environ["RESPUESTAS_SIMULADAS"] = ""      # cada escenario pone lo que contesta la gente: nadie responde solo
    try:
        return _correr(escenarios, id_, ruta_db)
    finally:
        for k, v in guardado.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _correr(escenarios, id_, ruta_db=None):
    import os
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["OBRA_DB"] = ruta_db or str(Path(tmp) / "escenario.db")
        os.environ["IA_APAGADA"] = "1"
        cadena = _orden(escenarios, id_)
        db.reiniciar(escenarios[cadena[0]]["estado_previo"]["modo_base"])
        revision = escenarios[id_]["estado_previo"].get("revision_18_antes")
        if revision:
            demo.avanzar("18:00")
        anterior, desde_anterior = None, ""
        for i in cadena:
            e = escenarios[i]
            with abrir() as c:
                desde = (c.execute("SELECT max(id) FROM mensajes").fetchone()[0]) or ""
            mismo_tic = anterior and anterior["entrada"]["canal"] == "reloj" and e["entrada"]["canal"] == "reloj" \
                and anterior["hora_simulada"] == e["hora_simulada"]
            if mismo_tic:
                desde = desde_anterior        # dos escenarios del mismo avance de reloj comparten los mensajes que sale
            motivo = _ejecutar(e)
            anterior, desde_anterior = e, desde
            if motivo:
                return {"id": id_, "estado": "no_ejecutable", "fallos": [motivo]}
            if i == id_:
                with abrir() as c:
                    fallos = _comparar(c, e, desde)
                return {"id": id_, "estado": "falla" if fallos else "pasa", "fallos": fallos}


def main(argv=None):
    argv = argv or sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    esc = _leer(argv[0])
    pedidos = argv[1:] or list(esc)
    resultados = []
    for i in pedidos:
        try:
            resultados.append(correr_escenario(esc, i))
        except Exception as exc:       # un escenario roto no tapa a los demás
            resultados.append({"id": i, "estado": "falla", "fallos": [f"error: {type(exc).__name__}: {exc}"]})
    for r in resultados:
        print(f"{r['id']:4} {r['estado']:14} {'; '.join(r['fallos'])[:200]}")
    cuenta = {k: sum(1 for r in resultados if r["estado"] == k) for k in ("pasa", "falla", "no_ejecutable")}
    print(f"\n{cuenta['pasa']} pasan · {cuenta['falla']} fallan · {cuenta['no_ejecutable']} no ejecutables aquí (de {len(resultados)})")
    return 1 if cuenta["falla"] else 0


if __name__ == "__main__":
    sys.exit(main())
