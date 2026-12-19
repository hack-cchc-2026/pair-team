"""La verificación con imagen por pregunta (sí / no / no sé) sobre un recorte, con el modelo simulado.

Las panorámicas son sintéticas (ruido): lo que se prueba es la cañería (recorte, corridas, mayoría, estado, explicación,
caída al resultado guardado), no la calidad del modelo. La calidad se mide con vision/medir.py y las imágenes reales.
"""
import csv

import numpy as np
import pytest
from PIL import Image

import config
from agente import db, demo
from agente.db import abrir
from vision import medir, verificar


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)
    demo.reiniciar("demo")
    monkeypatch.setattr(verificar, "RAIZ", tmp_path)
    # una panorámica sintética para cada captura
    rng = np.random.default_rng(1)
    with abrir() as c:
        for cap in c.execute("SELECT id, archivo FROM capturas_360").fetchall():
            ruta = tmp_path / cap["archivo"]
            ruta.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(rng.integers(0, 255, (256, 512, 3), dtype=np.uint8)).save(ruta, "JPEG")
    monkeypatch.setattr(config, "VISION", "real")
    return tmp_path


def modelo(monkeypatch, *respuestas):
    cola = list(respuestas)
    llamadas = []

    def falso(tarea, **kw):
        llamadas.append((tarea, kw.get("instruccion")))
        r = cola.pop(0) if cola else cola_final[0]
        return None if r is None else {"respuesta": r, "confianza": 0.9}
    cola_final = [respuestas[-1]]
    monkeypatch.setattr("ia.llamar", falso)
    return llamadas


def listo_para_verificar(hora="18:00"):
    """T-010 declarada al 100 % por Juan; la captura de las 17:15 ya está visible."""
    with abrir() as c:
        c.execute("UPDATE obra SET ahora_simulado=?", (f"2026-12-15 {hora}",))
        c.execute("INSERT INTO reportes(id, fecha_hora, persona_id, transcripcion) VALUES('REP-050','2026-12-15 12:40','PER-CAP-TAB','x')")
        c.execute("INSERT INTO reporte_tarea VALUES('REP-050','T-010',100,NULL)")


def test_caso_b_tres_de_tres_con_diferencia(obra, monkeypatch):
    llamadas = modelo(monkeypatch, "no", "no", "no")
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=True, corridas=3)
    assert v["estado"] == "con_diferencia" and v["fuente"] == "en_vivo" and v["corridas"] == 3
    assert len(llamadas) == 3 and all(t == "mirar" for t, _ in llamadas)
    assert "veo solo estructura" in v["explicacion"] and "17:15" in v["explicacion"] and "dormitorio 302" in v["explicacion"]
    assert "falso" not in v["explicacion"].lower()
    assert v["recorte_archivo"].endswith("T1.jpg") and (obra / v["recorte_archivo"]).exists()    # salió de recortes.csv


def test_si_en_la_cara_visible_es_verificada(obra, monkeypatch):
    modelo(monkeypatch, "si", "si", "si")
    monkeypatch.setitem(verificar.GUARDADOS, "CAP-13", {"estado": "verificada", "observado": "placa_instalada",
                                                         "explicacion": "guardado"})      # lo medido antes coincide con lo de ahora
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=True)
    assert v["estado"] == "verificada" and "veo el tabique cerrado con placa" in v["explicacion"]


def test_mayoria_de_dos_de_tres(obra, monkeypatch):
    modelo(monkeypatch, "no", "si", "no")
    listo_para_verificar()
    assert verificar.verificar_con_imagen("T-010", en_vivo=True)["estado"] == "con_diferencia"


def test_sin_acuerdo_es_no_verificable(obra, monkeypatch):
    modelo(monkeypatch, "no", "si", "no_se")
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=True)
    assert v["estado"] == "no_verificable" and "terreno" in v["explicacion"]


def test_no_se_es_no_verificable(obra, monkeypatch):
    modelo(monkeypatch, "no_se", "no_se", "no_se")
    listo_para_verificar()
    assert verificar.verificar_con_imagen("T-010", en_vivo=True)["estado"] == "no_verificable"


def test_si_el_modelo_no_responde_vale_el_guardado_y_se_dice(obra, monkeypatch):
    modelo(monkeypatch, None, None, None)
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=True)
    assert v["fuente"] == "guardado" and v["estado"] == "con_diferencia" and "noche anterior" in v["explicacion"]


def test_si_lo_vivo_contradice_lo_medido_se_pregunta_igual(obra, monkeypatch):
    modelo(monkeypatch, "si", "si", "si")                  # el modelo ve «cerrado», lo guardado dice «con diferencia»
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=True)
    assert v["estado"] == "no_verificable" and v["fuente"] == "en_vivo"
    from agente import seguimiento
    seguimiento.verificar_declaradas(en_vivo=False)        # no cambia nada: aquí solo se comprueba que no se cae
    with abrir() as c:
        from agente.seguimiento import _tras_verificacion
        _tras_verificacion(c, "T-017", "T-010", v)
        assert c.execute("SELECT estado FROM tareas WHERE id='T-017'").fetchone()[0] != "liberada"
        pregunta = c.execute("SELECT texto, botones FROM mensajes WHERE persona_id='PER-CAP-TAB' ORDER BY id DESC LIMIT 1").fetchone()
        assert "no me deja confirmar" in pregunta["texto"] and "Quedó en estructura" in pregunta["botones"]


def test_modo_prueba_no_llama_al_modelo(obra, monkeypatch):
    llamadas = modelo(monkeypatch, "no")
    monkeypatch.setattr(config, "VISION", "prueba")
    listo_para_verificar()
    v = verificar.verificar_con_imagen("T-010", en_vivo=False)
    assert v["fuente"] == "prueba" and not llamadas


def test_estado_de_con_si_indica():
    assert verificar.estado_de("si", None) == "verificada" and verificar.estado_de("no", None) == "con_diferencia"
    assert verificar.estado_de("si", "no_terminada") == "con_diferencia" and verificar.estado_de("no", "no_terminada") == "verificada"
    assert verificar.estado_de("no_se", "terminada") == "no_verificable"


def test_medir_arma_la_matriz_y_el_csv(obra, monkeypatch, tmp_path):
    modelo(monkeypatch, "si")                               # el modelo dice «sí» a todo: debe verse como [F] > 0
    r = medir.medir(corridas=3, repeticiones_b=4, salida=tmp_path / "res.csv", guardar=False)
    assert r["N"] > 0 and r["F"] >= 1                       # hay pares no terminados contestados «sí» → verificada falso
    assert r["B_de"] == 4 and r["B"] == 0
    filas = list(csv.DictReader((tmp_path / "res.csv").open(encoding="utf-8")))
    assert filas and set(filas[0]) >= {"dia", "recinto_id", "partida_id", "corrida_1", "resultado", "estado_real", "acierto"}
