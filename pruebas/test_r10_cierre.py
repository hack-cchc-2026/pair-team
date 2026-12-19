"""R10-CIERRE (VERIFICACION_R9, en_vivo_adversarial B3): «quedó al setenta» o «quedó en 70» corrige el cierre igual que
«quedó al 70» (ESPEC §17.8: los números en palabras los leen las reglas)."""
import pytest

from canal import conversacion
from canal.entrantes import CORRIGE_DEBIL
from voz.extraer import _pct, numeros_hablados


def _t(texto):
    return numeros_hablados(conversacion._plano(texto))


@pytest.mark.parametrize("texto", ["el estar 301 quedó al setenta",
                                   "la segunda mano del estar 301 quedó al setenta por ciento",
                                   "el estar 301 quedó en 70", "el estar 301 quedó en un 70", "el estar 301 quedó al 70"])
def test_b3_la_correccion_debil_acepta_palabras_y_en_70(texto):
    assert CORRIGE_DEBIL.search(_t(texto))


@pytest.mark.parametrize("texto", ["quedo en 70", "quedo en un 70", "quedo al 70 por ciento", "70 %", "quedo al 70"])
def test_b3_en_70_es_parcial_al_70(texto):
    assert _pct(texto) == 70


def test_b3_un_recinto_no_es_porcentaje():
    assert _pct("quedo en el 302") is None
