"""R8 (IA-VIVO): el modelo encendido en vivo nunca deja en silencio ni pasa del tope. Todo con dobles del modelo:
ninguna prueba sale a la red (httpx.post se reemplaza o la IA queda apagada)."""
import json
import threading
import time

import httpx
import pytest

from ia import contrato, gemini, intencion
from ia import llamar as llamar_fn

llamar_mod = __import__("importlib").import_module("ia.llamar")


class Respuesta:
    def __init__(self, estado, cuerpo):
        self.status_code, self._c = estado, cuerpo

    is_success = property(lambda s: 200 <= s.status_code < 300)

    def json(self):
        return self._c


def con_texto(texto):
    return Respuesta(200, {"candidates": [{"content": {"parts": [{"text": texto}]}}]})


@pytest.fixture
def activo(monkeypatch, tmp_path):
    monkeypatch.setenv("IA_APAGADA", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa-de-prueba")
    monkeypatch.setattr(llamar_mod, "REGISTRO", tmp_path / "registro_ia.csv")
    gemini._SIN_NIVEL.clear()
    intencion.limpiar_cache()
    yield tmp_path / "registro_ia.csv"
    intencion.limpiar_cache()


# ---------------------------------------------------------------- tope, reintento y respaldo
def test_reintenta_una_vez_si_falla_rapido(activo, monkeypatch):
    vueltas = []

    def post(url, headers=None, json=None, timeout=None):
        vueltas.append(1)
        return Respuesta(503, {}) if len(vueltas) == 1 else con_texto("hola")
    monkeypatch.setattr(httpx, "post", post)
    assert llamar_fn("redactar", texto="x") == "hola"
    assert len(vueltas) == 2


def test_no_reintenta_mas_de_una_vez(activo, monkeypatch):
    vueltas = []
    monkeypatch.setattr(httpx, "post", lambda *a, **k: vueltas.append(1) or Respuesta(500, {}))
    assert llamar_fn("redactar", texto="x") is None
    assert len(vueltas) == 2
    assert "intentos" in activo.read_text(encoding="utf-8").splitlines()[0]


def test_nunca_pasa_del_tope_aunque_el_proveedor_se_cuelgue(activo, monkeypatch):
    def colgado(*a, **k):
        time.sleep(3)
        return con_texto("tarde")
    monkeypatch.setattr(httpx, "post", colgado)
    t = time.monotonic()
    assert llamar_fn("interpretar", texto="sí", limite_s=1.2) is None
    assert time.monotonic() - t < 1.6


def test_si_la_primera_se_demora_gana_la_segunda(activo, monkeypatch):
    monkeypatch.setenv("RESPALDO_S", "0.3")
    vueltas = []
    candado = threading.Lock()

    def post(url, headers=None, json=None, timeout=None):
        with candado:
            vueltas.append(1)
            n = len(vueltas)
        if n == 1:
            time.sleep(2.5)
            return con_texto("lenta")
        return con_texto("rápida")
    monkeypatch.setattr(httpx, "post", post)
    t = time.monotonic()
    assert llamar_fn("redactar", texto="x", limite_s=3) == "rápida"
    assert time.monotonic() - t < 1.5


def test_el_chat_nunca_espera_mas_de_seis_segundos():
    assert llamar_mod.limite_de("transcribir", 30) == 6.0
    assert llamar_mod.limite_de("estructurar") <= 6.0
    assert llamar_mod.limite_de("interpretar") <= 6.0
    assert llamar_mod.limite_de("clasificar") <= 6.0


def test_calentar_con_ia_apagada_no_hace_nada(monkeypatch):
    import ia
    monkeypatch.setattr(gemini, "calentar", lambda *a, **k: pytest.fail("no debía abrir conexión"))
    assert ia.calentar() is False


def test_json_con_cercas_o_texto_alrededor_igual_sirve(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto('```json\n{"intencion": "Confirma", "cantidad": "3"}\n```'))
    assert llamar_fn("interpretar", texto="sí, los tres") == {"intencion": "confirma", "cantidad": 3.0, "fecha": None,
                                                              "hora": None}


# ---------------------------------------------------------------- normalización con valores por defecto
def test_estructura_normalizada_con_todas_las_claves():
    r = contrato.validar_estructura({"tareas": [{"tarea_id": "t-008", "avance_declarado_pct": "50 %", "causa": "Cuadrilla"},
                                                {"tarea_id": "T009"}, "basura", {"tarea_id": "T-999"},
                                                {"tarea_id": "T-008", "avance_declarado_pct": 100}]},
                                    {"T-008", "T-009"})
    assert r["texto_original"] == ""
    assert r["tareas"] == [{"tarea_id": "T-008", "avance_declarado_pct": 50.0, "cantidad": None, "causa": "mano_obra"},
                           {"tarea_id": "T-009", "avance_declarado_pct": None, "cantidad": None, "causa": None}]


def test_estructura_con_cero_por_ciento_no_llega_como_avance():
    """Quien lee hace «pct or 100»: un 0 % llegaría como terminada. 0 % no es avance y se descarta aquí."""
    assert contrato.validar_estructura({"tareas": [{"tarea_id": "T-008", "avance_declarado_pct": 0}]}, {"T-008"}) is None


@pytest.mark.parametrize("malo", [None, [], "texto", {"tareas": "x"}, {"tareas": [{"tarea_id": None}]}])
def test_estructura_rara_da_none(malo):
    assert contrato.validar_estructura(malo, {"T-008"}) is None


def test_respuesta_normalizada():
    assert contrato.validar_respuesta({"intencion": "SI", "fecha": "17-12-2026", "hora": "8:00", "cantidad": True}) == \
        {"intencion": "confirma", "cantidad": None, "fecha": "2026-12-17", "hora": "08:00"}
    assert contrato.validar_respuesta({"intencion": "no_entiendo"}) is None
    assert contrato.validar_respuesta({}) is None
    assert contrato.validar_respuesta({"intencion": "niega", "cantidad": -3})["cantidad"] is None


def test_mirar_normalizado():
    assert contrato.validar_mirar({"respuesta": "Sí", "confianza": "0.9"}, contrato.ESQUEMA_PREGUNTA) == \
        {"respuesta": "si", "confianza": 0.9}
    assert contrato.validar_mirar({"respuesta": "quizás"}, contrato.ESQUEMA_PREGUNTA) is None
    assert contrato.validar_mirar({"observado": "Terminada"}, None) == {"observado": "terminada", "suficiente": False,
                                                                       "motivo": ""}
    assert contrato.validar_mirar("texto", None) is None


# ---------------------------------------------------------------- red de intención (§23.6)
def test_clasificar_con_ia_apagada_devuelve_none(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debía llamar"))
    assert intencion.clasificar("¿eres una IA?", "jefe_obra") is None


def test_clasificar_sin_clave_devuelve_none(monkeypatch):
    monkeypatch.setenv("IA_APAGADA", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debía llamar"))
    assert intencion.clasificar("¿eres una IA?", "jefe_obra") is None


def test_clasificar_devuelve_el_contrato(activo, monkeypatch):
    enviado = {}

    def post(url, headers=None, json=None, timeout=None):
        enviado.update(json)
        return con_texto('{"intencion": "estado", "recinto": "Baño 302"}')
    monkeypatch.setattr(httpx, "post", post)
    r = intencion.clasificar("cómo está el cielo del baño 302? y la T-017", "jefe_terreno")
    assert r == {"intencion": "estado", "tarea": "T-017", "recinto": "baño 302"}
    esquema = enviado["generationConfig"]["responseSchema"]
    assert esquema["properties"]["intencion"]["enum"] == list(contrato.INTENCIONES)


def test_clasificar_no_acepta_un_recinto_que_la_persona_no_dijo(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto('{"intencion": "estado", "recinto": "dormitorio 401"}'))
    assert intencion.clasificar("¿y qué pasa con el 302?", "jefe_terreno")["recinto"] == "302"
    intencion.limpiar_cache()
    assert intencion.clasificar("cómo va a estar el clima mañana", "jefe_obra")["recinto"] is None


def test_clasificar_entiende_cifras_dictadas(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto('{"intencion": "estado", "recinto": "302"}'))
    assert intencion.clasificar("el tres cero dos cómo va", "jefe_terreno")["recinto"] == "302"


@pytest.mark.parametrize("respuesta", ['{"intencion": "reprograma_todo"}', '{"x": 1}', "no es json", "[]"])
def test_clasificar_fuera_del_conjunto_cerrado_da_none(activo, monkeypatch, respuesta):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto(respuesta))
    assert intencion.clasificar("¿algo raro?", "jefe_obra") is None


def test_clasificar_si_el_modelo_falla_da_none_y_no_se_cae(activo, monkeypatch):
    def rota(*a, **k):
        raise httpx.ConnectError("sin red")
    monkeypatch.setattr(httpx, "post", rota)
    assert intencion.clasificar("¿cuál es la prioridad?", "jefe_terreno") is None


def test_clasificar_repetido_no_vuelve_a_llamar(activo, monkeypatch):
    vueltas = []
    monkeypatch.setattr(httpx, "post", lambda *a, **k: vueltas.append(1) or con_texto('{"intencion": "ppc"}'))
    assert intencion.clasificar("¿cómo vamos?", "jefe_terreno")["intencion"] == "ppc"
    assert intencion.clasificar("  ¿Cómo vamos?  ", "jefe_terreno")["intencion"] == "ppc"
    assert len(vueltas) == 1


def test_clasificar_texto_vacio_o_solo_emojis_no_llama(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debía llamar"))
    assert intencion.clasificar("", "jefe_terreno") is None
    assert intencion.clasificar("😂😂😂", "jefe_terreno") is None


def test_la_instruccion_no_pide_cifras_ni_respuestas():
    """El modelo solo elige una intención: la instrucción no le pide redactar ni calcular."""
    assert "NO lo contestes" in intencion.INSTRUCCION
    assert set(intencion.DESCRIPCION) == set(contrato.INTENCIONES)


def test_privacidad_es_su_propia_intencion(activo, monkeypatch):
    """R8 16:22: «¿se filtran mis datos?» no es «qué necesitas»; va a su propia clave (el código responde DATOS_TXT)."""
    assert "privacidad" in contrato.INTENCIONES
    assert "seguridad" not in intencion.DESCRIPCION["que_necesita"]
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto('{"intencion": "privacidad"}'))
    assert intencion.clasificar("¿qué tan seguro es esto, se filtran mis datos?", "jefe_obra") == {
        "intencion": "privacidad", "tarea": None, "recinto": None}


def test_la_transcripcion_pide_puntuacion():
    """Sin comas, «el baño del 302 la pieza del 302 no» se lee con el «no» en los dos recintos."""
    from ia import llamar as _  # noqa: F401
    import sys
    assert "coma o punto" in sys.modules["ia.llamar"].INSTRUCCION_TRANSCRIBIR
