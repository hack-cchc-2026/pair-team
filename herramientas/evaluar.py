"""Mide la verificación visual contra la tabla de verdad.

    python -m herramientas.evaluar --visita RUTA/visita.json            # Gemini en vivo
    python -m herramientas.evaluar --muestras --local                   # detector de las muestras
    python -m herramientas.evaluar --visita RUTA/visita.json --intercambiar

La verdad vive en pruebas/verdad.json y nunca se envía al modelo. Cada caso supone que el
capataz declaró la meta de la tarea y mide si el estado resultante coincide con la verdad.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parents[1]
VERDAD = BASE/"pruebas"/"verdad.json"


def tarea_de(caso):
    from obra.plan import TAREAS
    for t in TAREAS.values():
        if t["dia"] == caso["dia"] and t["recinto"] == caso["recinto"] and t["partida"] == caso["partida"]:
            return t
    raise ValueError(f"El plan no tiene una tarea para el caso {caso['caso']}.")


def intercambio(casos):
    """Primer par de casos de una misma partida con estados físicos distintos."""
    for i, a in enumerate(casos):
        for b in casos[i+1:]:
            if a["partida"] == b["partida"] and a["observado"] != b["observado"] != "indeterminado":
                return a, b
    raise ValueError("No hay dos casos de la misma partida con evidencia distinta para intercambiar.")


def observar(tarea, ruta, local, vistas, inspeccionar_muestra, incierta, gemini):
    inicio = time.perf_counter()
    if tarea["partida"] == "pintura":
        obs, motor = incierta("La imagen no acredita el número de capas."), "Regla de visibilidad"
    elif local:
        obs, motor = inspeccionar_muestra(ruta, tarea["partida"]), "Prueba local"
    else:
        obs, motor = gemini.observar(tarea, vistas(ruta, tarea["partida"] == "ceramica")), gemini.VISION
    return obs, motor, time.perf_counter()-inicio


def evaluar(args):
    from herramientas.muestras import ruta_muestras
    from obra import gemini
    from obra.recorrido import importar
    from obra.vision import comparar, incierta, inspeccionar_muestra, vistas

    archivo = ruta_muestras()/f"dia{args.dia}.json" if args.muestras else Path(args.visita)
    if not args.local and not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("Falta GEMINI_API_KEY. Usa --local para el detector de las muestras.")
    if args.local and not args.muestras:
        raise SystemExit("--local solo funciona con --muestras.")
    casos = [c for c in json.loads(VERDAD.read_text()) if c["dia"] == args.dia]
    if not casos:
        raise SystemExit(f"La tabla de verdad no tiene casos del día {args.dia}.")
    with tempfile.TemporaryDirectory() as tmp:
        visita = importar(archivo, Path(tmp), args.muestras)
        capturas = {c["recinto"]: c for c in visita["capturas"] if c["recinto"]}
        esperado = {c["caso"]: c for c in casos}
        if args.intercambiar:
            a, b = intercambio(casos)
            capturas[a["recinto"]], capturas[b["recinto"]] = capturas[b["recinto"]], capturas[a["recinto"]]
            esperado[a["caso"]] = {**a, "observado": b["observado"], "estado": b["estado"]}
            esperado[b["caso"]] = {**b, "observado": a["observado"], "estado": a["estado"]}
            print(f"Control: se intercambian las capturas de {a['recinto']} y {b['recinto']}.\n")
        filas, tiempos = [], []
        for caso in casos:
            tarea = tarea_de(caso)
            captura = capturas.get(caso["recinto"])
            ruta = Path(tmp)/captura["archivo"] if captura else None
            verdad = esperado[caso["caso"]]
            if not ruta:
                filas.append((caso["caso"], caso["recinto"], "sin captura", "-", verdad["estado"], False, 0, ""))
                continue
            obs = estado = motor = None
            segundos = 0.0
            for _ in range(args.repeticiones):
                obs, motor, s = observar(tarea, ruta, args.local, vistas, inspeccionar_muestra, incierta, gemini)
                estado = comparar(tarea, tarea["meta"], obs)[0]
                tiempos.append(s)
                segundos += s
            ok = estado == verdad["estado"] and (verdad["observado"] == "indeterminado" or obs.observado == verdad["observado"])
            filas.append((caso["caso"], caso["recinto"], obs.observado, estado, verdad["estado"], ok,
                          segundos/args.repeticiones, motor))
    print(f"Visita: {archivo.name} · origen: {visita['origen']} · modelo: {filas[0][7] if filas else '-'}\n")
    print(f"{'Caso':<5}{'Recinto':<13}{'Observado':<18}{'Estado':<27}{'Verdad':<27}{'Ok':<4}{'s':>6}")
    for c, r, o, e, v, ok, s, _ in filas:
        print(f"{c:<5}{r:<13}{o:<18}{e:<27}{v:<27}{'sí' if ok else 'NO':<4}{s:>6.1f}")
    aciertos = sum(f[5] for f in filas)
    print(f"\nAciertos: {aciertos}/{len(filas)}")
    if tiempos:
        print(f"Tiempo por análisis: mediana {statistics.median(tiempos):.1f} s, máximo {max(tiempos):.1f} s "
              f"({len(tiempos)} ejecuciones)")
    if args.salida:
        Path(args.salida).write_text(json.dumps(
            [dict(caso=f[0], recinto=f[1], observado=f[2], estado=f[3], verdad=f[4], ok=f[5], segundos=round(f[6], 2))
             for f in filas], ensure_ascii=False, indent=2))
    return 0 if aciertos == len(filas) else 1


def main():
    load_dotenv(BASE/".env")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--visita", help="visita.json exportado de Blender")
    p.add_argument("--muestras", action="store_true", help="usar las muestras sintéticas del repositorio")
    p.add_argument("--local", action="store_true", help="detector de las muestras, sin llamar a Gemini")
    p.add_argument("--dia", type=int, default=2)
    p.add_argument("--repeticiones", type=int, default=1)
    p.add_argument("--intercambiar", action="store_true",
                   help="control: intercambia dos capturas y el resultado debe seguir la evidencia")
    p.add_argument("--salida", help="guardar el resultado en JSON")
    args = p.parse_args()
    if bool(args.visita) == args.muestras:
        p.error("Indica --visita o --muestras.")
    if args.repeticiones < 1:
        p.error("--repeticiones debe ser al menos 1.")
    sys.exit(evaluar(args))


if __name__ == "__main__":
    main()
