"""Marcador de la corrida: compara lo que encontró el agente con los problemas sembrados en la semilla.

    python evaluar.py                # lee la base que haya (OBRA_DB o obra_demo.db)
    python evaluar.py --correr       # antes, corre la demo completa en una base temporal (sin internet, sin teléfonos)

Esto NO es parte del agente: el agente nunca lee `problemas_sembrados`. Solo este archivo y `vision/medir.py` lo hacen.

Definiciones (las mismas del plan del equipo):
  encontrado     existe una restricción sobre la misma tarea y del mismo tipo, con el origen que corresponde.
  falsa alarma   toda restricción que no sea PS-01 a PS-11 ni la restricción con origen «reporte» sobre T-004.
  [T]            tareas protegidas: tareas con una restricción encontrada la tarde anterior (origen revision_plan o verificacion).
  [D]            días de cuadrilla protegidos: suma de cantidad / rendimiento_dia de esas tareas.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

# PS-11 está planificado y todavía puede no estar en la semilla: se espera por código si falta.
PS_11 = ("PS-11", "T-017", "tarea_previa", "PER-CAP-CIE",
         "Depende de T-010 (tabique del dormitorio 302), que la imagen muestra solo en estructura.")


def correr_demo():
    """Corre la demo completa con las respuestas simuladas, en una base temporal."""
    from agente import db, demo
    db.reiniciar("demo")
    demo.avanzar("12:40")
    demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    demo.avanzar("12:45")
    demo.entrante("PER-CAP-CIE", "No partimos el cielo falso del 302: faltó yeso cartón.")
    demo.avanzar("16:30")
    demo.entrante("PER-CAP-PIN", "Segunda mano lista en el estar del 301.")
    demo.avanzar("16:45")
    demo.entrante("PER-CAP-SAN", "Artefactos instalados en el baño del 301.")
    for hora in ("18:00", "18:05", "18:10", "18:15", "18:30", "19:00", "19:30"):
        demo.avanzar(hora)


def evaluar(con):
    esperados = [dict(f) for f in con.execute("SELECT id, tarea_id, tipo, responsable_id, detalle FROM problemas_sembrados ORDER BY id")]
    if not any(e["id"] == PS_11[0] for e in esperados):
        esperados.append(dict(zip(("id", "tarea_id", "tipo", "responsable_id", "detalle"), PS_11)))
        esperados[-1]["por_codigo"] = True
    filas = []
    usadas = set()
    for e in esperados:
        origen = "verificacion" if e["id"] == "PS-11" else "revision_plan"
        r = con.execute("SELECT * FROM restricciones WHERE tarea_id=? AND tipo=? AND origen=? ORDER BY id",
                        (e["tarea_id"], e["tipo"], origen)).fetchone()
        if r:
            usadas.add(r["id"])
        filas.append({**e, "encontrado": bool(r), "restriccion": r["id"] if r else None,
                      "estado": r["estado"] if r else None, "origen": origen})
    falsas = []
    for r in con.execute("SELECT * FROM restricciones ORDER BY id"):
        if r["id"] in usadas or (r["tarea_id"] == "T-004" and r["origen"] == "reporte"):
            continue
        falsas.append(dict(r))
    protegidas = con.execute(
        """SELECT DISTINCT t.id, t.cantidad, p.rendimiento_dia FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
             JOIN partidas p ON p.id=t.partida_id WHERE r.origen IN ('revision_plan','verificacion')""").fetchall()
    dias = sum(f["cantidad"] / f["rendimiento_dia"] for f in protegidas)
    return {"filas": filas, "falsas": falsas, "T": len(protegidas), "D": round(dias, 1)}


def imprimir(res):
    sembrados = [f for f in res["filas"] if f["id"] != "PS-11"]
    ok = sum(f["encontrado"] for f in sembrados)
    print(f"Problemas sembrados encontrados: {ok} de {len(sembrados)} (meta {len(sembrados)})")
    for f in res["filas"]:
        marca = "sí" if f["encontrado"] else "NO"
        extra = " (lo encuentra la verificación con imagen, no la revisión de las 18:00)" if f.get("por_codigo") else ""
        print(f"  {f['id']}  {f['tarea_id']:6} {f['tipo']:12} {marca:2}  {f['restriccion'] or '-':9} {f['estado'] or '-'}{extra}")
    ps11 = next(f for f in res["filas"] if f["id"] == "PS-11")
    print(f"PS-11 (T-017, tras la verificación): {'encontrado' if ps11['encontrado'] else 'NO encontrado'}")
    print(f"Falsas alarmas: {len(res['falsas'])} (meta 0). Definición: toda restricción que no sea PS-01 a PS-11 "
          "ni la restricción con origen reporte sobre T-004.")
    for r in res["falsas"]:
        print(f"  falsa alarma: {r['id']} {r['tarea_id']} {r['tipo']} origen {r['origen']}")
    print(f"[T] tareas protegidas: {res['T']}   (tareas con restricción de origen revision_plan o verificacion)")
    print(f"[D] días de cuadrilla protegidos: {str(res['D']).replace('.', ',')}   (suma de cantidad / rendimiento_dia de esas tareas)")
    print("Todo es ficticio: obra, personas y cifras salen de la semilla del equipo.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--correr", action="store_true", help="corre la demo completa en una base temporal antes de evaluar")
    a = ap.parse_args(argv)
    raiz = Path(__file__).resolve().parent
    sys.path.insert(0, str(raiz))
    if a.correr:
        tmp = tempfile.mkdtemp(prefix="cancha_eval_")
        os.environ["OBRA_DB"] = str(Path(tmp) / "evaluar.db")
        os.environ["IA_APAGADA"] = "1"
        os.environ.pop("TELEFONOS_REALES", None)       # nadie recibe nada de verdad
        os.environ["CANAL"] = "bandeja"
        correr_demo()
    from agente.db import abrir
    with abrir() as c:
        res = evaluar(c)
    imprimir(res)
    ok = all(f["encontrado"] for f in res["filas"]) and not res["falsas"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
