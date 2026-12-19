"""Mide canal/conversacion.interpretar_respuesta contra las respuestas de los responsables.

    python -m pruebas.medir_conversacion [pruebas/respuestas_responsables.csv]

El CSV lo arma el equipo (id,persona_id,clave,texto,intencion_esperada,fecha_esperada,cantidad_esperada). Informa los
aciertos por intención y, aparte, cuántas veces leyó «confirma» donde no lo era: ese es el error que importa, porque una
confirmación mal leída liberaría una tarea. Si falta el archivo lo dice y termina; no inventa respuestas.
"""
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

HOY = "2026-12-15"


def medir(ruta):
    from canal.conversacion import interpretar_respuesta
    filas = list(csv.DictReader(Path(ruta).open(encoding="utf-8")))
    por_intencion, confusion = defaultdict(lambda: [0, 0]), Counter()
    confirma_mal, fecha_ok, cantidad_ok, con_fecha, con_cantidad = [], 0, 0, 0, 0
    for f in filas:
        r = interpretar_respuesta(f["texto"], None, HOY)
        esperado = f["intencion_esperada"].strip()
        por_intencion[esperado][1] += 1
        por_intencion[esperado][0] += r["intencion"] == esperado
        confusion[(esperado, r["intencion"])] += 1
        if r["intencion"] == "confirma" and esperado != "confirma":
            confirma_mal.append(f["id"])
        if (f.get("fecha_esperada") or "").strip():
            con_fecha += 1
            fecha_ok += r.get("fecha") == f["fecha_esperada"].strip()
        if (f.get("cantidad_esperada") or "").strip():
            con_cantidad += 1
            cantidad_ok += r.get("cantidad") is not None and float(r["cantidad"]) == float(f["cantidad_esperada"])
    return {"n": len(filas), "por_intencion": dict(por_intencion), "confusion": confusion, "confirma_mal": confirma_mal,
            "fecha": (fecha_ok, con_fecha), "cantidad": (cantidad_ok, con_cantidad)}


def main(argv=None):
    ruta = Path((argv or sys.argv[1:] or [RAIZ / "pruebas" / "respuestas_responsables.csv"])[0])
    if not ruta.exists():
        print(f"Falta {ruta}: es el conjunto de unas 30 respuestas que arma el equipo. No hay nada que medir todavía.")
        return 2
    r = medir(ruta)
    total_ok = sum(a for a, _ in r["por_intencion"].values())
    print(f"{r['n']} respuestas · intención acertada en {total_ok} ({100 * total_ok / max(r['n'], 1):.0f} %)")
    for intencion, (ok, n) in sorted(r["por_intencion"].items()):
        print(f"  {intencion:14} {ok} de {n}")
    print(f"Fecha acertada: {r['fecha'][0]} de {r['fecha'][1]} · cantidad acertada: {r['cantidad'][0]} de {r['cantidad'][1]}")
    print(f"Leyó «confirma» donde no lo era: {len(r['confirma_mal'])} veces" + (f" ({', '.join(r['confirma_mal'])})" if r["confirma_mal"] else ""))
    print("Con 0 en la línea anterior se puede dejar a bodega responder con texto libre; si no, toca un botón.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
