"""python evaluar.py --correr: la demo completa, sin internet ni teléfonos, tiene que dar 10 de 10, PS-11 y 0 falsas alarmas."""
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_evaluar_da_diez_de_diez_ps11_y_cero_falsas_alarmas():
    entorno = {k: v for k, v in os.environ.items() if k not in ("RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}   # aquí sí contestan los simulados
    entorno["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(RAIZ / "evaluar.py"), "--correr"], cwd=RAIZ, capture_output=True, text=True,
                       encoding="utf-8", timeout=240, env=entorno)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "encontrados: 10 de 10" in r.stdout
    assert "PS-11 (T-017, tras la verificación): encontrado" in r.stdout
    assert "Falsas alarmas: 0" in r.stdout
    assert "[T] tareas protegidas: 11" in r.stdout and "[D] días de cuadrilla protegidos: 4,3" in r.stdout
