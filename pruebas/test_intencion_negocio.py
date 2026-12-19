"""R9 (IA-VIVO, pedido del COORDINADOR): las paráfrasis de negocio que las reglas de agente/negocio.py no reconocen
llegan al clasificador (ia/intencion.py) con tres claves nuevas, competencia, usuarios_ganan y negocio, y se contestan
con los textos oficiales de negocio.py. Una pregunta de la obra nunca cae ahí. Modelo simulado: httpx.post devuelve la
intención que diría el modelo; ninguna prueba sale a la red."""
import importlib

import httpx
import pytest

from agente import consultas, demo, negocio
from agente.db import abrir
from ia import contrato, gemini, intencion

llamar_mod = importlib.import_module("ia.llamar")


def con_texto(texto):
    class R:
        status_code, is_success = 200, True

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": texto}]}}]}
    return R()


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    monkeypatch.setenv("IA_APAGADA", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa-de-prueba")
    monkeypatch.setattr(llamar_mod, "REGISTRO", tmp_path / "registro_ia.csv")
    gemini._SIN_NIVEL.clear()
    intencion.limpiar_cache()
    yield
    intencion.limpiar_cache()


def modelo_dice(monkeypatch, clave):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto('{"intencion": "%s"}' % clave))


def responde(persona, texto):
    """Lo que la persona recibe (consultas.responder lo deja como saliente)."""
    with abrir() as c:
        ultimo = c.execute("SELECT coalesce(max(rowid), 0) FROM mensajes").fetchone()[0]
        consultas.responder(c, persona, texto)
        sal = [f[0] for f in c.execute("SELECT texto FROM mensajes WHERE rowid>? AND direccion='saliente' AND "
                                       "persona_id=? ORDER BY rowid", (ultimo, persona))]
    return " ".join(sal)


def test_las_tres_claves_estan_en_el_contrato():
    for clave in ("competencia", "usuarios_ganan", "negocio"):
        assert clave in contrato.INTENCIONES and clave in intencion.DESCRIPCION
    assert "NUNCA el precio" in intencion.DESCRIPCION["negocio"]
    assert "nunca es competencia, usuarios_ganan ni negocio" in intencion.INSTRUCCION


@pytest.mark.parametrize("texto, clave, esperado", [
    ("¿y ustedes qué tienen que no tenga lo que ya usamos para planificar?", "competencia", negocio.OTRAS_HERRAMIENTAS),
    ("¿a quién le sirve más esto en la práctica?", "usuarios_ganan", None),
    ("¿al capataz de qué le serviría tener esto en el celular?", "usuarios_ganan", negocio._gana("capataz")),
    ("¿y esto con qué plata se financia, quién pone las lucas?", "negocio", negocio.QUIEN_PAGA),
    ("¿ya hay alguna constructora usándolo de verdad o es puro prototipo?", "negocio", negocio.CLIENTES),
])
def test_parafrasis_de_negocio_van_al_texto_oficial(obra, monkeypatch, texto, clave, esperado):
    assert negocio.responder(texto, "jefe_obra") is None or clave == "usuarios_ganan"   # las reglas no la toman
    modelo_dice(monkeypatch, clave)
    r = responde("PER-JO", texto)
    oficiales = {negocio.OTRAS_HERRAMIENTAS, negocio.usuarios(), negocio.QUIEN_PAGA, negocio.CLIENTES, negocio.PRECIO,
                 negocio.MODELO, negocio._gana("capataz")}
    if esperado:
        assert esperado in r, r
    else:
        assert any(o in r for o in oficiales), r


@pytest.mark.parametrize("texto", [
    "¿cuánto cuesta el yeso cartón que falta para mañana?",
    "¿quién paga si la cuadrilla de cielos no viene mañana?",
    "¿y el pedido de pasta muro lo vende otro proveedor más barato?",
])
@pytest.mark.parametrize("clave", ["competencia", "usuarios_ganan", "negocio"])
def test_una_pregunta_de_obra_nunca_cae_en_negocio(obra, monkeypatch, texto, clave):
    """Aunque el modelo se equivoque y diga «negocio», si la pregunta nombra algo de la obra el código no contesta
    con un texto de negocio."""
    modelo_dice(monkeypatch, clave)
    r = responde("PER-JT", texto) or ""
    for oficial in (negocio.OTRAS_HERRAMIENTAS, negocio.usuarios(), negocio.QUIEN_PAGA, negocio.CLIENTES,
                    negocio.PRECIO, negocio.MODELO):
        assert oficial not in r, (texto, clave, r)


def test_con_ia_apagada_no_hay_red(obra, monkeypatch):
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debía llamar"))
    r = responde("PER-JO", "¿y ustedes qué tienen que no tenga lo que ya usamos para planificar?")
    assert negocio.OTRAS_HERRAMIENTAS not in (r or "")
