"""Comprobación del adaptador al modelo: llama a las cuatro tareas e imprime tiempo y resultado.

    python -m pruebas.probar_ia [--audio demo/audios/rep002.ogg] [--panoramica capturas/d2/P3-302-DOR.jpg]

Necesita GEMINI_API_KEY en .env. Al final repite cada tarea con limite_s=0.01: tiene que devolver None y dejar su fila
en demo/registro_ia.csv (así se comprueba que el agente sigue con reglas cuando el modelo no responde).
"""
import argparse
import io
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def _recorte(ruta):
    from PIL import Image
    from vision import recortes
    if ruta and Path(ruta).exists():
        return recortes.recortar(ruta, 0, 0, 90)
    import numpy as np
    sintetica = Image.fromarray((np.random.default_rng(0).random((256, 512, 3)) * 255).astype("uint8"))
    buf = io.BytesIO()
    sintetica.save(buf, "JPEG")
    return buf.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audio", default=str(RAIZ / "demo" / "audios" / "rep002.ogg"))
    ap.add_argument("--panoramica")
    a = ap.parse_args(argv)
    import config  # noqa: F401  (carga .env)
    if not os.environ.get("GEMINI_API_KEY"):
        print("Falta GEMINI_API_KEY en .env. No se llama a nadie sin clave.")
        return 2
    from ia import contrato, llamar
    catalogo = [{"id": "T-008", "texto": "tabique placa dormitorio 301"}, {"id": "T-010", "texto": "tabique placa dormitorio 302"}]
    recorte = _recorte(a.panoramica)
    audio = Path(a.audio)
    pruebas = {
        "transcribir": dict(audio=audio.read_bytes(), mime="audio/ogg") if audio.exists() else None,
        "estructurar": dict(texto="Terminamos el tabique del dormitorio 301.", catalogo=catalogo,
                            instruccion="Devuelve las tareas del catálogo que el texto declara."),
        "mirar": dict(imagenes=[recorte], instruccion="Responde si, no o no_se: ¿se ve una imagen?",
                      esquema=contrato.ESQUEMA_PREGUNTA),
        "redactar": dict(texto="Avisa en una frase que mañana no parte el cielo por falta de placas.", instruccion="Español de obra."),
    }
    fallas = 0
    for tarea, kw in pruebas.items():
        if kw is None:
            print(f"{tarea:12} omitida: falta el audio {audio} (lo graba Martín).")
            continue
        t0 = time.monotonic()
        r = llamar(tarea, **kw)
        seg = time.monotonic() - t0
        print(f"{tarea:12} {seg:5.2f} s  {'ok  ' if r is not None else 'None'}  {str(r)[:100]!r}")
        fallas += r is None
    print("\nCon limite_s=0.01 cada tarea tiene que devolver None:")
    for tarea, kw in pruebas.items():
        if kw is not None:
            r = llamar(tarea, limite_s=0.01, **kw)
            print(f"{tarea:12} {'None (bien)' if r is None else 'respondió (mal)'}")
            fallas += r is not None
    print("Registro de llamadas: demo/registro_ia.csv")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
