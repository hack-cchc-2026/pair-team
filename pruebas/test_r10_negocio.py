"""R10-NEGOCIO: preguntas de negocio y del producto con la IA apagada (VERIFICACION_R9_material, negocio_competencia).
Ninguna recibe «Eso no lo sé» ni «No entendí bien»; las de la obra siguen siendo de la obra."""
import pytest

from agente import negocio

PREGUNTAS = {
    "¿Por qué una constructora te pagaría?": negocio.QUIEN_PAGA,
    "¿Por qué la empresa pagaría por esto?": negocio.QUIEN_PAGA,
    "¿Quién es el cliente?": negocio.PRIMER_CLIENTE,
    "¿Cómo llegan al primer cliente? ¿Quién firma?": negocio.PRIMER_CLIENTE,
    "¿Cómo escalan esto a muchas obras?": negocio.CRECIMIENTO,
    "¿Se puede usar en varias obras a la vez?": negocio.CRECIMIENTO,
    "¿Esto escala a otras obras?": negocio.CRECIMIENTO,
    "¿Entrenas el modelo con nuestros datos?": negocio.DATOS_ENTRENAR,
    "¿Usan mis datos para entrenar la IA?": negocio.DATOS_ENTRENAR,
    "¿Cuánto cuesta el piloto?": negocio.PILOTO_PRECIO,
    "¿Cuánto vale el piloto?": negocio.PILOTO_PRECIO,
    "¿Qué ofreces?": negocio.QUE_OFREZCO,
    "¿Qué mides?": negocio.QUE_MIDO,
    "¿Mides el tiempo de respuesta?": negocio.QUE_MIDO,
    "Ellos miden PPC, PCR y SPI. ¿Ustedes qué miden?": negocio.QUE_MIDO,
    "¿Cuál es su ventaja competitiva?": negocio.N7,
    "¿Qué impide que otro los copie?": negocio.N7,
    "¿Por qué esto es un negocio y no una función que mañana agrega otro software?": negocio.N7,
    "¿Y si mañana ellos agregan persecución?": negocio.BC4,
    "¿Cuánto se demora la puesta en marcha?": negocio.N10,
    "¿Cuánto toma ponerlo a andar en una obra?": negocio.N10,
    "¿De qué tamaño es el mercado?": negocio.N13,
    "¿Por qué ahora?": negocio.N9,
    "¿Qué les copiaron?": negocio.BC8,
    "¿Qué pasa con Procore?": negocio.C4,
    "¿y esto lo usa alguien?": negocio.USO_REAL,
    "¿quién usa esto?": negocio.USO_REAL,
    "¿esto ya se usa en alguna obra?": negocio.USO_REAL,
    "¿Por qué no se asocian con ellos?": negocio.BC3,
    "¿No es mejor no escribir primero, por costo y para no molestar?": negocio.BC7,
    "¿Por qué un jefe de terreno usaría dos bots?": negocio.BC10,
}


@pytest.mark.parametrize("pregunta,esperada", list(PREGUNTAS.items()))
def test_respuesta_oficial(pregunta, esperada):
    assert negocio.responder(pregunta, "jefe_terreno") == esperada


@pytest.mark.parametrize("pregunta", ["¿cuánto cuesta el yeso cartón?", "¿qué no parte mañana?", "¿cuánta pasta muro hay?",
                                      "¿qué necesitas?", "¿quién es tu dueño?", "¿cuándo escalas?", "¿cuál es el PPC?",
                                      "¿quién lo usa?"])
def test_obra_y_cinco_preguntas_no_cambian(pregunta):
    assert negocio.responder(pregunta, "jefe_terreno") is None


def test_textos_sin_prohibidos():
    for txt in set(PREGUNTAS.values()):
        bajo = txt.lower()
        for prohibido in ("360", "competidor", "no existe nada parecido", "entrena el modelo", "t-0", "tr-"):
            assert prohibido not in bajo
    assert "nuestro costo de un mes" in negocio.QUIEN_PAGA
    assert "no se calcula ni se muestra hoy" in negocio.QUE_MIDO
    assert "no está decidido" in negocio.PILOTO_PRECIO and "US$" not in negocio.PILOTO_PRECIO
