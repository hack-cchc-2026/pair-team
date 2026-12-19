"""Mide la verificación con imagen contra la verdad del terreno. Es de los dos únicos archivos que leen `verdad_terreno`
(el otro es evaluar.py): el agente nunca la lee.

    python -m vision.medir                       # 66 pares del piso 3 (D1 y D2), tres corridas cada uno, más el caso B
    python -m vision.medir --corridas 1 --caso-b 3 --max-pares 6     # prueba corta
    python -m vision.medir --no-modelados lista.csv                  # excluye lo que Blender no alcanzó a modelar

Cada par pregunta al modelo, por recorte, si se ve lo que debería verse de una partida terminada. Se mide contra el
estado real como si el capataz hubiera declarado la tarea terminada. Salidas:
  vision/resultados_medicion.csv   dia,recinto_id,partida_id,corrida_1..3,resultado,estado_real,acierto
  demo/guardados.json              resultado, explicación, recorte y corridas de T-008, T-010, T-006 y T-007 (por captura)
y por pantalla las cifras para el README: [N] pares, [F] «verificada» falsos, [B] corridas correctas del caso B.
Necesita las panorámicas en capturas/ y GEMINI_API_KEY; sin ellas lo dice y termina (no inventa resultados).
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# Caso B (T-010, CAP-13): el tabique del dormitorio 302 sigue en estructura aunque se declaró terminado.
CASO_B = ("D2", "P3-302-DOR", "TAB-PLA")
# Tareas de la demo cuyos resultados se guardan por captura: tarea -> (dia, recinto, partida)
DEMO = {"T-008": ("D1", "P3-301-DOR", "TAB-PLA"), "T-010": ("D2", "P3-302-DOR", "TAB-PLA"),
        "T-006": ("D2", "P3-301-EST", "PIN-2"), "T-007": ("D2", "P3-301-BAN", "ART")}


def _pares(con, dias, no_modelados):
    filas = con.execute(
        """SELECT v.dia, v.recinto_id, v.partida_id, v.estado_real FROM verdad_terreno v
             JOIN partidas p ON p.id=v.partida_id JOIN recintos r ON r.id=v.recinto_id
            WHERE p.verificable_imagen='si' AND r.piso=3 AND v.dia IN (%s) AND p.pregunta_visual IS NOT NULL
            ORDER BY v.dia, v.recinto_id, v.partida_id""" % ",".join("?" * len(dias)), dias).fetchall()
    return [dict(f) for f in filas if (f["dia"], f["recinto_id"], f["partida_id"]) not in no_modelados]


def _leer_no_modelados(ruta):
    if not ruta:
        return set()
    salida = set()
    for f in csv.DictReader(Path(ruta).open(encoding="utf-8")):
        salida.add((f.get("dia") or f.get("captura"), f["recinto_id"], f["partida_id"]))
    return salida


def _una_pregunta(con, dia, recinto, partida, corridas):
    """Devuelve (respuestas, estado, captura, recorte) o None si no hay captura."""
    from vision import verificar
    cap = con.execute("SELECT * FROM capturas_360 WHERE dia=? AND recinto_id=?", (dia, recinto)).fetchone()
    if not cap:
        return None
    p = con.execute("SELECT pregunta_visual, si_indica FROM partidas WHERE id=?", (partida,)).fetchone()
    hecho = verificar._recorte_de(cap, partida, recinto)
    if not hecho:
        return None
    datos, ruta = hecho
    respuestas = verificar.preguntar_varias(datos, p["pregunta_visual"], corridas)
    decision = verificar.decidir(respuestas, p["si_indica"])
    estado = decision[0] if decision else "no_verificable"
    return respuestas, estado, dict(cap), ruta


def medir(corridas=3, repeticiones_b=10, dias=("D1", "D2"), no_modelados=None, max_pares=None, salida=None, guardar=True):
    from agente.db import abrir
    salida = Path(salida or RAIZ / "vision" / "resultados_medicion.csv")
    faltan = []
    resultados, matriz = [], Counter()
    guardados = {}
    with abrir() as c:
        pares = _pares(c, list(dias), _leer_no_modelados(no_modelados))
        if max_pares:
            pares = pares[:max_pares]
        for par in pares:
            r = _una_pregunta(c, par["dia"], par["recinto_id"], par["partida_id"], corridas)
            if r is None:
                faltan.append(par)
                continue
            respuestas, estado, cap, ruta = r
            real = "terminada" if par["estado_real"] == "terminada" else "no_terminada"
            acierto = (estado == "verificada") == (real == "terminada") and estado != "no_verificable"
            resultados.append({**par, "respuestas": respuestas, "resultado": estado, "real": real, "acierto": acierto,
                               "captura": cap["id"], "recorte": ruta})
            matriz[(estado, real)] += 1
        # caso B, aparte
        b_ok, b_total = 0, 0
        r = None
        if repeticiones_b:
            dia, recinto, partida = CASO_B
            r = _una_pregunta(c, dia, recinto, partida, repeticiones_b)
            if r:
                b_total = len(r[0])
                b_ok = sum(1 for x in r[0] if x and x["respuesta"] in ("no", "si") and
                           verificar_estado(x["respuesta"], c, partida) == "con_diferencia")
        if guardar:
            for tarea, (dia, recinto, partida) in DEMO.items():
                cap = c.execute("SELECT * FROM capturas_360 WHERE dia=? AND recinto_id=?", (dia, recinto)).fetchone()
                hallado = next((x for x in resultados if (x["dia"], x["recinto_id"], x["partida_id"]) == (dia, recinto, partida)), None)
                if cap and hallado:
                    guardados[cap["id"]] = {"estado": hallado["resultado"], "observado": "medido",
                                            "explicacion": f"Resultado medido sobre la imagen {cap['id']} ({hallado['respuestas'] and len(hallado['respuestas'])} corridas).",
                                            "recorte": hallado["recorte"], "corridas": len(hallado["respuestas"]), "tarea": tarea}
    salida.parent.mkdir(parents=True, exist_ok=True)
    with salida.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dia", "recinto_id", "partida_id", "corrida_1", "corrida_2", "corrida_3", "resultado", "estado_real", "acierto"])
        for x in resultados:
            cor = [(r_["respuesta"] if r_ else "falla") for r_ in x["respuestas"]] + [""] * 3
            w.writerow([x["dia"], x["recinto_id"], x["partida_id"], *cor[:3], x["resultado"], x["real"], int(x["acierto"])])
    if guardados and guardar:
        destino = RAIZ / "demo" / "guardados.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps({"_nota": "Escrito por vision/medir.py sobre imágenes ficticias.", **guardados},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    falsos = sum(n for (est, real), n in matriz.items() if est == "verificada" and real == "no_terminada")
    return {"N": len(resultados), "F": falsos, "B": b_ok, "B_de": b_total, "matriz": dict(matriz), "sin_captura": faltan,
            "aciertos": sum(1 for x in resultados if x["acierto"]), "salida": str(salida)}


def verificar_estado(respuesta, c, partida):
    from vision import verificar
    si = c.execute("SELECT si_indica FROM partidas WHERE id=?", (partida,)).fetchone()[0]
    return verificar.estado_de(respuesta, si)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corridas", type=int, default=3)
    ap.add_argument("--caso-b", type=int, default=10)
    ap.add_argument("--max-pares", type=int)
    ap.add_argument("--no-modelados")
    ap.add_argument("--salida")
    ap.add_argument("--sin-guardar", action="store_true", help="no escribe demo/guardados.json")
    a = ap.parse_args(argv)
    import os
    if not os.environ.get("GEMINI_API_KEY"):
        print("Falta GEMINI_API_KEY en el entorno (.env). No se mide sin modelo: no se inventan resultados.")
        return 2
    if not (RAIZ / "capturas").exists():
        print("Faltan las panorámicas en capturas/d1 y capturas/d2 (las entrega Martín). No hay nada que medir.")
        return 2
    r = medir(a.corridas, a.caso_b, no_modelados=a.no_modelados, max_pares=a.max_pares, salida=a.salida, guardar=not a.sin_guardar)
    print(f"[N] pares medidos con {a.corridas} corridas: {r['N']}   (acertados: {r['aciertos']})")
    print(f"[F] «verificada» falsos (dice terminada y no lo está): {r['F']}")
    print(f"[B] corridas correctas del caso B (T-010): {r['B']} de {r['B_de']}")
    print("Matriz (resultado, estado real):", {f"{k[0]} / {k[1]}": v for k, v in sorted(r["matriz"].items())})
    if r["sin_captura"]:
        print(f"Sin captura o recorte, excluidos de [N]: {len(r['sin_captura'])} pares.")
    print("Resultados en", r["salida"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
