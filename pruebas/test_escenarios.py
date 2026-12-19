"""La batería de escenarios del equipo (pruebas/escenarios_en_vivo): cada escenario ejecutable tiene que pasar.

Los que necesitan un servicio real o inyectar una falla (F03–F10, F12, F14, F16) y las órdenes del operador
(J07, J16) no se ejecutan aquí: salen como «no ejecutable» y quedan para el ensayo con teléfono real.
"""
import json
from pathlib import Path

import pytest

from agente import pruebas

RUTA = Path(__file__).parent / "escenarios_en_vivo" / "escenarios.json"
ESCENARIOS = pruebas.cargar(RUTA)


@pytest.mark.parametrize("id_", sorted(ESCENARIOS))
def test_escenario(id_):
    r = pruebas.correr_escenario(ESCENARIOS, id_)
    if r["estado"] == "no_ejecutable":
        pytest.skip(r["fallos"][0])
    assert r["estado"] == "pasa", r["fallos"]
