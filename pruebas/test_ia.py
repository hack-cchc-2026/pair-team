"""El adaptador al modelo (ia/llamar.py) con respuestas HTTP simuladas: nunca se cae y nunca imprime la clave."""
import json

import httpx
import pytest

from ia import contrato, gemini, llamar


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
    import importlib
    monkeypatch.setattr(importlib.import_module("ia.llamar"), "REGISTRO", tmp_path / "registro_ia.csv")
    return tmp_path / "registro_ia.csv"


def test_redactar_devuelve_el_texto(activo, monkeypatch):
    visto = {}

    def post(url, headers=None, json=None, timeout=None):
        visto.update(url=url, headers=headers)
        return con_texto(" Hola ")
    monkeypatch.setattr(httpx, "post", post)
    assert llamar("redactar", texto="x", instruccion="y") == "Hola"
    assert "gemini" in visto["url"] and visto["headers"]["x-goog-api-key"] == "clave-falsa-de-prueba"   # la clave va en cabecera, no en la URL
    assert "clave-falsa" not in visto["url"]


def test_mirar_con_esquema_de_pregunta(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto(json.dumps({"respuesta": "no", "confianza": 0.8})))
    assert llamar("mirar", imagenes=[b"jpg"], instruccion="¿Se ve?", esquema=contrato.ESQUEMA_PREGUNTA) == {"respuesta": "no", "confianza": 0.8}


def test_transcribir_manda_ogg_sin_codecs(activo, monkeypatch):
    enviado = {}

    def post(url, headers=None, json=None, timeout=None):
        enviado.update(json)
        return con_texto("terminamos el tres cero uno")
    monkeypatch.setattr(httpx, "post", post)
    assert llamar("transcribir", audio=b"OggS", mime="audio/ogg; codecs=opus") == "terminamos el tres cero uno"
    assert enviado["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "audio/ogg"


@pytest.mark.parametrize("falla", [Respuesta(500, {}), Respuesta(200, {"candidates": []}), Respuesta(200, {"candidates": [{"content": {"parts": [{"text": "no es json"}]}}]})])
def test_si_el_modelo_falla_devuelve_none(activo, monkeypatch, falla):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: falla)
    assert llamar("mirar", imagenes=[b"x"], instruccion="?", esquema=contrato.ESQUEMA_PREGUNTA) is None


def test_si_se_agota_el_tiempo_devuelve_none_y_lo_registra(activo, monkeypatch):
    def tarda(*a, **k):
        raise httpx.ReadTimeout("tiempo")
    monkeypatch.setattr(httpx, "post", tarda)
    assert llamar("redactar", texto="x") is None
    registro = activo.read_text(encoding="utf-8")
    assert "redactar" in registro and "clave-falsa" not in registro


def test_un_error_inesperado_tampoco_tumba_al_agente(activo, monkeypatch):
    def rota(*a, **k):
        raise ZeroDivisionError("bug")
    monkeypatch.setattr(httpx, "post", rota)
    assert llamar("redactar", texto="x") is None


def test_sin_clave_o_apagado_no_hay_llamada(monkeypatch, tmp_path):
    import importlib
    monkeypatch.setattr(importlib.import_module("ia.llamar"), "REGISTRO", tmp_path / "registro_ia.csv")
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debía llamar"))
    assert llamar("redactar", texto="x") is None
    monkeypatch.setenv("IA_APAGADA", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert llamar("redactar", texto="x") is None


def test_la_estructura_descarta_ids_inventados():
    datos = {"texto_original": "t", "tareas": [{"tarea_id": "T-999", "avance_declarado_pct": 100},
                                              {"tarea_id": "T-008", "avance_declarado_pct": 100, "causa": "inventada"}]}
    r = contrato.validar_estructura(datos, {"T-008"})
    assert [t["tarea_id"] for t in r["tareas"]] == ["T-008"] and r["tareas"][0]["causa"] is None
    assert contrato.validar_estructura({"tareas": [{"tarea_id": "T-999"}]}, {"T-008"}) is None


def test_el_nivel_de_pensamiento_va_en_la_peticion_y_se_repite_sin_el_si_el_modelo_lo_rechaza(activo, monkeypatch):
    enviados = []

    def post(url, headers=None, json=None, timeout=None):
        enviados.append(json)
        if "thinkingConfig" in json.get("generationConfig", {}):
            return Respuesta(400, {"error": {"message": "nivel no admitido"}})
        return con_texto("ok")
    monkeypatch.setattr(httpx, "post", post)
    assert llamar("redactar", texto="x") == "ok"
    assert enviados[0]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "low"
    assert "thinkingConfig" not in enviados[1].get("generationConfig", {})
