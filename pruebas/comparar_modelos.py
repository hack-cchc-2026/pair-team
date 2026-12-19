"""Prueba de modelos para decidir con datos (nota 06, sección 5). Pasa por ia/llamar.py.

    python -m pruebas.comparar_modelos mirar     --modelos gemini-3.1-pro-preview,gemini-3.8-flash
    python -m pruebas.comparar_modelos estructurar --modelos gemini-3.8-flash,gemini-3.5-flash-lite
    python -m pruebas.comparar_modelos transcribir --modelos gemini-3.8-flash

Regla escrita antes de correr: se descarta todo candidato con un error crítico (en visión: los casos A, B o E) o con p95
sobre el límite; entre los que quedan gana el más barato con 90 % de aciertos o más; si dos quedan a menos de 10 puntos,
se queda el primero de --modelos (Gemini por defecto). Claude entra solo si hay clave con saldo: aquí no se usa.

Datos: mirar → recortes de capturas/ etiquetados con verdad_terreno (vision.medir); estructurar → pruebas/respuestas_responsables.csv
no aplica (eso mide la intención): se usa pruebas/voz.csv; transcribir → pruebas/voz.csv con sus audios.
"""
import argparse
import csv
import os
import statistics
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# USD por millón de tokens (entrada, salida), de la nota 06. Se actualizan aquí si Google cambia los precios.
PRECIOS = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.8-flash": (0.75, 3.75), "gemini-3.1-pro-preview": (2.00, 12.00)}
UMBRAL_ACIERTO = 0.90
EMPATE_PUNTOS = 0.10


def elegir(resultados, limite_p95_s):
    """resultados: {modelo: {"aciertos": 0..1, "p95_s": float, "criticos": int, "costo_usd": float}}.
    Devuelve (ganador|None, motivos por modelo)."""
    motivos, vivos = {}, {}
    for modelo, r in resultados.items():
        if r["criticos"]:
            motivos[modelo] = f"descartado: {r['criticos']} error(es) crítico(s)"
        elif r["p95_s"] > limite_p95_s:
            motivos[modelo] = f"descartado: p95 {r['p95_s']:.1f} s sobre el límite de {limite_p95_s} s"
        else:
            vivos[modelo] = r
    buenos = {m: r for m, r in vivos.items() if r["aciertos"] >= UMBRAL_ACIERTO}
    for m in vivos:
        motivos.setdefault(m, "aciertos" + (" suficientes" if m in buenos else " insuficientes (menos de 90 %)"))
    if not buenos:
        return None, motivos
    ganador = min(buenos, key=lambda m: (buenos[m]["costo_usd"], -buenos[m]["aciertos"]))
    orden = list(resultados)             # el primero de --modelos es el preferido (Gemini)
    for m in buenos:
        if m != ganador and abs(buenos[m]["aciertos"] - buenos[ganador]["aciertos"]) < EMPATE_PUNTOS and orden.index(m) < orden.index(ganador):
            motivos[m] += " (a menos de 10 puntos del más barato: se queda el preferido)"
            return m, motivos
    return ganador, motivos


def _costo(modelo, tokens_in, tokens_out):
    pi, po = PRECIOS.get(modelo, (0.0, 0.0))
    return (tokens_in * pi + tokens_out * po) / 1_000_000


def _p95(tiempos):
    return statistics.quantiles(tiempos, n=20)[18] if len(tiempos) >= 2 else (tiempos[0] if tiempos else 0.0)


def correr_vision(modelo, corridas=1):
    import config
    from agente.db import abrir
    from vision import medir, verificar
    config.MODELOS["mirar"]["modelo"] = modelo
    tiempos, aciertos, criticos, n = [], 0, 0, 0
    with abrir() as c:
        pares = medir._pares(c, ["D1", "D2"], set())
        for par in pares:
            t0 = time.monotonic()
            r = medir._una_pregunta(c, par["dia"], par["recinto_id"], par["partida_id"], corridas)
            tiempos.append(time.monotonic() - t0)
            if r is None:
                continue
            n += 1
            real = par["estado_real"] == "terminada"
            ok = (r[1] == "verificada") == real and r[1] != "no_verificable"
            aciertos += ok
            if (r[1] == "verificada" and not real) and (par["dia"], par["recinto_id"], par["partida_id"]) in (
                    medir.CASO_B, ("D1", "P3-301-DOR", "TAB-PLA"), ("D2", "P3-301-BAN", "ART")):
                criticos += 1          # error crítico: dice «cerrado» donde hay solo estructura (A, B o E)
    return {"aciertos": aciertos / n if n else 0.0, "p95_s": _p95(tiempos), "criticos": criticos, "n": n, "costo_usd": 0.0}


def correr_voz(modelo):
    import config
    from ia import llamar
    from voz.extraer import plano
    ruta = RAIZ / "pruebas" / "voz.csv"
    if not ruta.exists():
        return None
    config.MODELOS["transcribir"]["modelo"] = modelo
    tiempos, ok, n = [], 0, 0
    for f in csv.DictReader(ruta.open(encoding="utf-8")):
        audio = RAIZ / f["audio"]
        if not audio.exists():
            continue
        t0 = time.monotonic()
        texto = llamar("transcribir", audio=audio.read_bytes(), mime="audio/ogg") or ""
        tiempos.append(time.monotonic() - t0)
        n += 1
        esperado = set(plano(f["transcripcion_esperada"]).split())
        ok += len(esperado & set(plano(texto).split())) / max(len(esperado), 1) >= 0.8
    return {"aciertos": ok / n if n else 0.0, "p95_s": _p95(tiempos), "criticos": 0, "n": n, "costo_usd": 0.0}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tarea", choices=["mirar", "transcribir"])
    ap.add_argument("--modelos", required=True)
    ap.add_argument("--limite-p95", type=float)
    a = ap.parse_args(argv)
    import config  # noqa: F401
    if not os.environ.get("GEMINI_API_KEY"):
        print("Falta GEMINI_API_KEY en .env. No se compara sin modelo.")
        return 2
    limite = a.limite_p95 or (config.LIMITE_VISION_S if a.tarea == "mirar" else config.LIMITE_VOZ_S)
    resultados = {}
    for modelo in [m.strip() for m in a.modelos.split(",") if m.strip()]:
        r = correr_vision(modelo) if a.tarea == "mirar" else correr_voz(modelo)
        if r is None:
            print("Faltan los datos de esta prueba (ver la cabecera del script).")
            return 2
        resultados[modelo] = r
        print(f"{modelo:28} aciertos {100 * r['aciertos']:.0f} % de {r['n']} · p95 {r['p95_s']:.1f} s · críticos {r['criticos']}")
    ganador, motivos = elegir(resultados, limite)
    for m, motivo in motivos.items():
        print(f"  {m}: {motivo}")
    print(f"Ganador: {ganador or 'ninguno cumple la regla: se queda el modelo actual'}")
    print("El costo por llamada sale de demo/registro_ia.csv (tokens) y de PRECIOS en este archivo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
