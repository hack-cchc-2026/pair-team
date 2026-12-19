"""Las pruebas parten sin personas simuladas que contesten solas y sin teléfonos reales: cada prueba pone lo que necesita."""
import pytest


@pytest.fixture(autouse=True)
def _sin_simulacion_ni_telefonos(monkeypatch):
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)
    monkeypatch.setenv("IA_APAGADA", "1")
