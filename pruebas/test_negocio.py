"""Preguntas de negocio por WhatsApp (verificación R8, lente negocio_competencia; ESPEC §2, §10, §18.1 y §21.6).

En la final el jurado puede escribirle al agente. Competencia, qué gana cada rol, precio, modelo de negocio, clientes y
ahorro se contestan con los textos oficiales (`agente/negocio.py`), nunca con «Eso no lo sé». Cobro y costo van
separados (§18.1), no hay precio inventado y las cifras son las del ensayo, con su rótulo. Lo que nombra algo de la
obra («¿cuánto cuesta el yeso cartón?») sigue yendo a la obra.
"""
import json
import os
import shutil
import sqlite3

import pytest

from agente import demo, negocio
from agente.db import RAIZ, abrir

RESPALDOS = ("Eso no lo sé", "No entendí", "No te entendí", "Sobre mí te puedo contar")
PROHIBIDO = ("competidor", "360", "entrena el modelo", "no existe nada parecido")

BOT = ("nunca inicia una conversación", "Son complementarios")
PRECIO = ("Cobro: suscripción mensual por obra (hipótesis; el precio no está decidido)",
          "Aparte, nuestro costo variable: menos de US$ 50 por obra al mes (estimación)")
CASOS = [
    ("¿No es lo mismo que Bot el Constructor?", BOT),
    ("¿Conoces Bot el Constructor?", BOT),
    ("¿En qué te diferencias de Bot el Constructor?", BOT),
    ("¿Cómo se diferencian de la competencia?", ("Cancha Lista sale a buscarla",) + BOT),
    ("¿Por qué no usar Outbuild?", ("Outbuild es donde vive el plan", "Son complementarios")),
    ("¿Tienen clientes?", ("Todavía no", "obra ficticia", "piloto de 4 semanas")),
    # IA-VIVO 19:06: antes caían en «No compro ni hago pedidos…»
    ("¿alguna empresa ya les compró esto?", ("Todavía no", "obra ficticia", "piloto de 4 semanas")),
    ("¿alguien ya lo compró?", ("Todavía no", "obra ficticia", "piloto de 4 semanas")),
    ("¿ya lo vendieron?", ("Todavía no", "obra ficticia", "piloto de 4 semanas")),
    ("¿tienen empresas usándolo?", ("Todavía no", "obra ficticia", "piloto de 4 semanas")),
    ("¿cuál es el precio?", PRECIO),
    ("¿Cuánto cobran?", PRECIO),
    ("¿cuánto vale el servicio?", PRECIO),
    ("¿cuánto cuesta?", PRECIO),
    ("¿Cuál es el modelo de negocio?", PRECIO + ("Paga la constructora, con gastos generales de la obra",
                                                 "piloto de 4 semanas en una obra en terminaciones")),
    ("¿Cuánto ahorra esto?", ("ensayo de la semana simulada", "33,2 HH protegidas", "52,9 HH destrabadas")),
    ("¿Qué ganan los capataces?", ("Lo que gana el capataz: su cuadrilla no llega a quedarse parada",)),
    ("¿Qué gana el jefe de terreno?", ("Lo que gana el jefe de terreno: deja de perseguir confirmaciones por teléfono",)),
    ("¿Qué gana el bodeguero?", ("Prepara el despacho la tarde anterior",)),
    ("¿Quiénes son tus usuarios?", ("Mi dueño es el jefe de terreno", "Qué gana cada uno")),
]
NEGATIVAS = [
    ("¿cuánto cuesta el yeso cartón?", ("suscripción", "US$")),
    ("¿cuánto vale el pedido PED-01?", ("suscripción", "US$")),
    ("¿qué gana la cuadrilla si parte mañana?", ("Lo que gana", "Qué gana cada uno")),
    ("¿le compraste el yeso cartón a la empresa?", ("Todavía no", "prototipo")),   # sigue yendo a pedidos
]


@pytest.fixture(scope="module")
def foto(tmp_path_factory):
    """La demo a las 18:15 del martes (como la verificación R8: después de la revisión de las 18:00 y la lista corta)."""
    carpeta = tmp_path_factory.mktemp("negocio")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES",
                                             "GEMINI_API_KEY")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1")
    for k in ("RESPUESTAS_SIMULADAS", "TELEFONOS_REALES", "GEMINI_API_KEY"):
        os.environ.pop(k, None)
    try:
        demo.reiniciar("demo")
        demo.saltar("18:15")
        src, dst = sqlite3.connect(base), sqlite3.connect(carpeta / "t1815.db")
        src.backup(dst)
        dst.close()
        src.close()
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return carpeta / "t1815.db"


@pytest.fixture
def obra(foto, tmp_path, monkeypatch):
    destino = tmp_path / "obra.db"
    shutil.copy(foto, destino)
    monkeypatch.setenv("OBRA_DB", str(destino))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return demo


def preguntar(persona, texto):
    with abrir() as c:
        desde = c.execute("SELECT max(rowid) FROM mensajes").fetchone()[0] or 0
    demo.entrante(persona, texto)
    with abrir() as c:
        filas = c.execute("SELECT texto FROM mensajes WHERE persona_id=? AND direccion='saliente' AND rowid>? "
                          "ORDER BY rowid", (persona, desde)).fetchall()
    return " ".join(f[0] or "" for f in filas)


@pytest.mark.parametrize("persona", ["PER-JT", "PER-CAP-TAB"])
@pytest.mark.parametrize("texto,esperado", CASOS)
def test_pregunta_de_negocio_por_whatsapp(obra, persona, texto, esperado):
    todo = preguntar(persona, texto)
    assert todo, (persona, texto)
    for r in RESPALDOS:
        assert r not in todo, (persona, texto, todo)
    for e in esperado:
        assert e in todo, (persona, texto, todo)
    for p in PROHIBIDO:
        assert p not in todo.lower(), (persona, texto, todo)
    assert "El modelo entiende lo que la gente escribe" not in todo          # «modelo de negocio» no es el modelo de IA
    assert not todo.split(": ", 1)[-1].startswith("Necesito WhatsApp")       # el precio no empieza por «qué necesito»


@pytest.mark.parametrize("texto,no_debe", NEGATIVAS)
def test_lo_que_nombra_la_obra_sigue_yendo_a_la_obra(obra, texto, no_debe):
    assert negocio.responder(texto, "jefe_terreno") is None
    todo = preguntar("PER-JT", texto)
    assert todo
    for x in no_debe:
        assert x not in todo, (texto, todo)


def test_comprar_material_sigue_yendo_a_pedidos(obra):
    todo = preguntar("PER-JT", "¿le compraste el yeso cartón a la empresa?")
    assert "No compro ni hago pedidos" in todo and "Todavía no" not in todo, todo


def test_que_necesitas_sigue_siendo_p20(obra):
    todo = preguntar("PER-JT", "¿qué necesitas?")
    assert "una carga semanal del programa y la bodega" in todo and "Cobro:" not in todo, todo


def test_cobro_y_costo_separados_y_sin_precio():
    """§18.1: cobro y costo nunca bajo el mismo rótulo; el precio no está decidido y no se inventa."""
    for texto in ("¿cuánto cobran?", "¿cuál es el precio?", "¿cuál es el modelo de negocio?", "¿quién paga esto?"):
        r = negocio.responder(texto, "jefe_terreno")
        assert r.index("Cobro:") < r.index("Aparte, nuestro costo variable:"), r
        assert "el precio no está decidido" in r
        assert not any(x in r for x in ("UF", "$ por", "CLP", "pesos al mes")), r


def test_ahorro_sale_de_cifras_json():
    d = json.loads((RAIZ / "demo" / "cifras.json").read_text(encoding="utf-8"))
    r = negocio.responder("¿Cuánto ahorra esto?", "jefe_terreno")
    prot = str(d["hh_protegidas"]["hh"]).replace(".", ",")
    des = str(d["hh_destrabadas"]["hh"]).replace(".", ",")
    assert f"{prot} HH protegidas" in r and f"{des} HH destrabadas" in r and "ensayo" in r and "no prometemos plata" in r
    # las cifras de la semana en vivo siguen en consultas (§21.7): no se contestan con las del ensayo
    assert negocio.responder("¿cuántas HH ahorramos esta semana?", "jefe_terreno") is None


def test_que_gano_yo_segun_quien_pregunta():
    assert negocio.responder("¿qué gano yo?", "capataz").startswith("Lo que gana el capataz:")
    assert negocio.responder("¿qué gano yo?", "bodega").startswith("Lo que gana el bodeguero:")
    assert negocio.responder("¿qué gano yo con esto?", None).startswith("Mi dueño es el jefe de terreno")


def test_textos_sin_palabras_prohibidas():
    textos = [negocio.BOT_EL_CONSTRUCTOR, negocio.OUTBUILD, negocio.OTRAS_HERRAMIENTAS, negocio.PRECIO, negocio.MODELO,
              negocio.QUIEN_PAGA, negocio.CLIENTES, negocio.AHORRO_SIN_CIFRAS, negocio.ahorro(), negocio.usuarios()]
    textos += [negocio._gana(r) for r in negocio.GANA]
    for t in textos:
        for p in PROHIBIDO:
            assert p not in t.lower(), (p, t)
