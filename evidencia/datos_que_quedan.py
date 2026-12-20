"""Evidencia: qué datos deja guardados una semana de uso del agente.

Corre la semana del ensayo (martes a viernes, con el modelo apagado y respuestas simuladas) en una base
propia y cuenta lo que quedó: restricciones por variable y por responsable, cuánto tardó cada respuesta,
lecturas confirmadas por la persona, decisiones del jefe de terreno y cumplimiento con su causa.

Uso (desde la carpeta del repositorio):
    python evidencia/datos_que_quedan.py

Deja el resultado en evidencia/datos_resultado.json y evidencia/datos_resultado.md.
No usa llave del modelo ni sale a internet. Todo es ficticio: son respuestas simuladas de una obra inventada.
"""
import json
import os
import socket
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AQUI = Path(__file__).resolve().parent
TRABAJO = RAIZ / ".local" / "evidencia"

VARIABLES = {"tarea_previa": "Tarea previa", "material": "Material", "mano_obra": "Mano de obra",
             "equipo": "Equipo", "subcontrato": "Subcontrato", "protocolo": "Protocolo"}


def _minutos(a, b):
    try:
        return int((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() // 60)
    except (TypeError, ValueError):
        return None


def correr_semana():
    TRABAJO.mkdir(parents=True, exist_ok=True)
    base = TRABAJO / "semana.db"
    for sufijo in ("", "-wal", "-shm"):
        p = Path(str(base) + sufijo)
        if p.exists():
            p.unlink()
    os.environ["CANAL"] = "bandeja"
    os.environ.pop("TELEFONOS_REALES", None)          # nadie recibe nada de verdad
    os.environ.pop("CANCHA_ENV_FILE", None)
    os.environ.pop("GEMINI_API_KEY", None)
    os.environ["IA_APAGADA"] = "1"
    sys.path.insert(0, str(RAIZ))
    red = []
    conectar_original = socket.socket.connect

    def conectar(self, direccion, *a, **k):
        anfitrion = direccion[0] if isinstance(direccion, tuple) else str(direccion)
        if anfitrion not in ("127.0.0.1", "localhost", "::1"):
            red.append(anfitrion)
            raise OSError("evidencia: la red está cortada en esta corrida")
        return conectar_original(self, direccion, *a, **k)
    socket.socket.connect = conectar
    from agente import ensayo
    ensayo.correr(db=base, carpeta=TRABAJO / "semana_salida")     # no toca demo/
    return base, len(red)


def contar(base):
    con = sqlite3.connect(base)
    con.row_factory = sqlite3.Row
    q = lambda sql, *p: [dict(f) for f in con.execute(sql, p)]
    uno = lambda sql, *p: con.execute(sql, p).fetchone()[0]
    rol = {f["id"]: f["nombre"] for f in q("SELECT id, nombre FROM personas")}

    restricciones = q("SELECT * FROM restricciones ORDER BY id")
    por_variable = {}
    for r in restricciones:
        v = por_variable.setdefault(r["tipo"], {"total": 0, "liberadas": 0, "vencidas": 0, "abiertas": 0})
        v["total"] += 1
        if r["estado"] == "liberada":
            v["liberadas"] += 1
        elif r["estado"] == "vencida":
            v["vencidas"] += 1
        else:
            v["abiertas"] += 1
    por_responsable = {}
    for r in restricciones:
        nombre = rol.get(r["responsable_id"], r["responsable_id"] or "sin responsable")
        v = por_responsable.setdefault(nombre, {"total": 0, "liberadas": 0, "minutos": []})
        v["total"] += 1
        if r["estado"] == "liberada":
            v["liberadas"] += 1
            m = _minutos(r["creada"], r["liberada_en"])
            if m is not None and r["liberada_como"] == "respuesta":
                v["minutos"].append(m)
    for v in por_responsable.values():
        ms = sorted(v.pop("minutos"))
        v["respuestas_con_hora"] = len(ms)
        v["minutos_mediana"] = ms[len(ms) // 2] if ms else None
    como = {}
    for r in restricciones:
        if r["estado"] == "liberada":
            como[r["liberada_como"] or "sin dato"] = como.get(r["liberada_como"] or "sin dato", 0) + 1

    cierres = q("SELECT resultado, causa, confirmado FROM cierre_tarea")
    compromisos = q("SELECT estado, causa, causa_confirmada, origen_causa FROM compromisos")
    cambios = q("SELECT estado, decidido_por, propuesto_por, motivo FROM cambios_programa")
    reservas = q("SELECT estado, decidida_por FROM propuestas_reserva")
    acciones = q("SELECT tipo, COUNT(*) n FROM acciones_agente GROUP BY tipo ORDER BY n DESC")
    con_boton = uno("SELECT COUNT(*) FROM mensajes WHERE direccion='entrante' AND boton IS NOT NULL AND boton<>''")
    entrantes = uno("SELECT COUNT(*) FROM mensajes WHERE direccion='entrante'")
    salientes = uno("SELECT COUNT(*) FROM mensajes WHERE direccion='saliente'")
    dias = [f["d"] for f in q("SELECT DISTINCT substr(fecha_hora,1,10) d FROM mensajes ORDER BY d")]

    def cuenta(filas, campo):
        r = {}
        for f in filas:
            r[f[campo] or "sin dato"] = r.get(f[campo] or "sin dato", 0) + 1
        return dict(sorted(r.items(), key=lambda kv: -kv[1]))

    res = {
        "dias": dias,
        "mensajes": {"salientes": salientes, "entrantes": entrantes, "entrantes_con_boton": con_boton},
        "restricciones": {"total": len(restricciones), "por_variable": por_variable,
                          "por_responsable": por_responsable, "liberadas_como": como,
                          "por_origen": cuenta(restricciones, "origen")},
        "lecturas_de_cierre": {"total": len(cierres), "confirmadas_por_la_persona": sum(c["confirmado"] for c in cierres),
                               "por_resultado": cuenta(cierres, "resultado"),
                               "causas_de_lo_no_hecho": cuenta([c for c in cierres if c["causa"]], "causa")},
        "reportes_de_voz_o_texto": uno("SELECT COUNT(*) FROM reportes"),
        "compromisos": {"total": len(compromisos), "por_estado": cuenta(compromisos, "estado"),
                        "causas": cuenta([c for c in compromisos if c["causa"]], "causa"),
                        "causas_por_origen": cuenta([c for c in compromisos if c["causa"]], "origen_causa"),
                        "causas_confirmadas": sum(1 for c in compromisos if c["causa"] and c["causa_confirmada"])},
        "decisiones": {"cambios_al_programa": cuenta(cambios, "estado"),
                       "cambios_decididos_por": cuenta([c for c in cambios if c["decidido_por"]], "decidido_por"),
                       "reservas": cuenta(reservas, "estado")},
        "acciones_del_agente": {a["tipo"]: a["n"] for a in acciones},
        "acciones_con_su_porque": uno("SELECT COUNT(*) FROM acciones_agente WHERE por_que IS NOT NULL AND por_que<>''"),
        "total_acciones": uno("SELECT COUNT(*) FROM acciones_agente"),
    }
    res["decisiones"]["cambios_decididos_por"] = {rol.get(k, k): v for k, v in
                                                  res["decisiones"]["cambios_decididos_por"].items()}
    con.close()
    return res


def informe(res):
    r, L = res["datos"], []
    L.append("# Los datos que deja una semana de uso")
    L.append("")
    L.append(f"Resultado de `python evidencia/datos_que_quedan.py`, corrido el {res['corrido_el']}. Es la semana del "
             f"ensayo ({len(r['dias'])} días, modelo apagado, respuestas simuladas). Salidas a la red: {res['salidas_a_la_red']}. "
             "Todo es ficticio: sirve para ver qué queda guardado, no para sacar conclusiones de una obra.")
    L.append("")
    m = r["mensajes"]
    L.append(f"En la semana el agente mandó {m['salientes']} mensajes y recibió {m['entrantes']}; "
             f"{m['entrantes_con_boton']} llegaron con botón.")
    L.append("")
    L.append("## Restricciones por variable")
    L.append("")
    L.append("| Variable de la receta | Detectadas | Liberadas | Vencidas | Siguen abiertas |")
    L.append("|---|---:|---:|---:|---:|")
    for clave, v in sorted(r["restricciones"]["por_variable"].items(), key=lambda kv: -kv[1]["total"]):
        L.append(f"| {VARIABLES.get(clave, clave)} | {v['total']} | {v['liberadas']} | {v['vencidas']} | {v['abiertas']} |")
    L.append(f"| **Total** | **{r['restricciones']['total']}** | | | |")
    L.append("")
    if r["restricciones"]["liberadas_como"]:
        nombres = {"respuesta": "por la respuesta de una persona", "dato": "por un dato nuevo de la carga",
                   "orden": "por orden del jefe de terreno"}
        L.append("Cómo se liberaron: " + "; ".join(f"{n} {nombres.get(k, k)}"
                                                    for k, n in r["restricciones"]["liberadas_como"].items()) + ".")
        L.append("")
    L.append("## Restricciones por responsable")
    L.append("")
    L.append("| A quién se le preguntó | Restricciones | Liberadas | Mediana entre la pregunta y la respuesta que liberó |")
    L.append("|---|---:|---:|---|")
    for nombre, v in sorted(r["restricciones"]["por_responsable"].items(), key=lambda kv: -kv[1]["total"]):
        n = v["respuestas_con_hora"]
        med = f"{v['minutos_mediana']} min ({n} {'respuesta' if n == 1 else 'respuestas'})" if v["minutos_mediana"] is not None else "—"
        L.append(f"| {nombre} | {v['total']} | {v['liberadas']} | {med} |")
    L.append("")
    c = r["lecturas_de_cierre"]
    L.append("## Lecturas confirmadas por quien habló")
    L.append("")
    L.append(f"- Reportes de voz o texto recibidos: {r['reportes_de_voz_o_texto']}.")
    L.append(f"- Lecturas de cierre anotadas: {c['total']}. Confirmadas con «Sí, correcto»: {c['confirmadas_por_la_persona']}.")
    L.append("- Resultado: " + "; ".join(f"{k.replace('_', ' ')}: {n}" for k, n in c["por_resultado"].items()) + ".")
    if c["causas_de_lo_no_hecho"]:
        L.append("- Causas de lo que no se hizo: "
                 + "; ".join(f"{VARIABLES.get(k, k).lower()}: {n}" for k, n in c["causas_de_lo_no_hecho"].items()) + ".")
    L.append("")
    k = r["compromisos"]
    L.append("## Compromisos y causas")
    L.append("")
    L.append(f"- Compromisos del plan: {k['total']}. " + "; ".join(f"{e.replace('_', ' ')}: {n}" for e, n in k["por_estado"].items()) + ".")
    if k["causas"]:
        origenes = {"restriccion": "la restricción que venció", "reporte": "el reporte del capataz",
                    "imagen": "la imagen del recinto"}
        L.append("- Causas de no cumplimiento: " + "; ".join(f"{VARIABLES.get(e, e).lower()}: {n}" for e, n in k["causas"].items()) + ".")
        L.append("- De dónde salió cada causa: "
                 + "; ".join(f"{origenes.get(e, e)}: {n}" for e, n in k["causas_por_origen"].items()) + ".")
    L.append("")
    d = r["decisiones"]
    L.append("## Decisiones de las personas")
    L.append("")
    L.append("- Cambios al programa: " + ("; ".join(f"{e.replace('_', ' ')}: {n}" for e, n in d["cambios_al_programa"].items()) or "ninguno") + ".")
    if d["cambios_decididos_por"]:
        L.append("- Quién decidió: " + "; ".join(f"{e.lower()}: {n}" for e, n in d["cambios_decididos_por"].items()) + ".")
    L.append("- Tareas de reserva propuestas a un capataz: " + ("; ".join(f"{e.replace('_', ' ')}: {n}" for e, n in d["reservas"].items()) or "ninguna") + ".")
    L.append("")
    L.append("## Acciones del agente")
    L.append("")
    L.append(f"{r['total_acciones']} acciones registradas; {r['acciones_con_su_porque']} llevan escrito por qué se hicieron. "
             "Por tipo: " + "; ".join(f"{t.replace('_', ' ')}: {n}" for t, n in r["acciones_del_agente"].items()) + ".")
    L.append("")
    return "\n".join(L)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    base, red = correr_semana()
    res = {"corrido_el": datetime.now().strftime("%d-%m-%Y %H:%M"), "salidas_a_la_red": red, "datos": contar(base)}
    texto = informe(res)
    (AQUI / "datos_resultado.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (AQUI / "datos_resultado.md").write_text(texto, encoding="utf-8")
    print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
