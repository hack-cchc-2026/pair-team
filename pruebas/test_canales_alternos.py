"""Telegram (plan B) y respuestas simuladas."""
import json

import httpx
import pytest

from agente import demo
from agente.db import abrir
from canal import simulador, telegram


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token-telegram-de-prueba")
    demo.reiniciar("demo")
    return demo


def test_telegram_manda_botones_inline_con_el_id_del_mensaje(obra):
    cuerpo = telegram.carga_de({"id": "MSG-0007", "texto": "¿Cuál terminaron?", "chat_id": 12345,
                                "botones": json.dumps(["Dormitorio", "Baño", "Los dos"])})
    filas = cuerpo["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in filas] == ["MSG-0007|Dormitorio", "MSG-0007|Baño", "MSG-0007|Los dos"]
    vistas = []

    def responder(req):
        vistas.append(req)
        return httpx.Response(200, json={"ok": True})
    assert telegram.enviar({"id": "MSG-1", "texto": "hola", "chat_id": 12345, "botones": None},
                           cliente=httpx.Client(transport=httpx.MockTransport(responder))) == "telegram"
    assert "token-telegram-de-prueba" in str(vistas[0].url) and json.loads(vistas[0].content)["chat_id"] == "12345"


def test_telegram_recibe_texto_y_boton(obra):
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='777' WHERE id='PER-CAP-TAB'")
    telegram.procesar({"update_id": 1, "message": {"chat": {"id": 777}, "text": "Terminamos los tabiques del 301 y del 302."}})
    with abrir() as c:
        pregunta = c.execute("SELECT id FROM mensajes WHERE botones IS NOT NULL").fetchone()[0]
    telegram.procesar({"update_id": 2, "callback_query": {"data": f"{pregunta}|Dormitorio", "message": {"chat": {"id": 777}}}})
    with abrir() as c:       # D1 (ESPEC §20): queda por confirmar hasta el «Sí, correcto»
        assert not c.execute("SELECT 1 FROM reporte_tarea WHERE reporte_id='REP-002'").fetchone()
        lectura = c.execute("SELECT id FROM mensajes WHERE clave LIKE 'confirmar:REP-002%'").fetchone()[0]
    telegram.procesar({"update_id": 3, "callback_query": {"data": f"{lectura}|Sí, correcto", "message": {"chat": {"id": 777}}}})
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT tarea_id FROM reporte_tarea WHERE reporte_id='REP-002' ORDER BY 1")] == \
            [("T-008",), ("T-010",)]


def test_personas_simuladas_contestan_despues_de_su_demora(obra, tmp_path):
    csv = tmp_path / "r.csv"
    csv.write_text("persona_id,clave,orden,texto,boton,intencion,demora_min\n"
                   "PER-BOD,restriccion:material:MAT-PASTA,1,No hay nada pedido.,,niega,12\n", encoding="utf-8")
    assert simulador.cargar(csv) == 1
    obra.avanzar("18:00")
    with abrir() as c:     # ESPEC §17.3: preguntada = en seguimiento, esperando la respuesta
        assert c.execute("SELECT estado FROM restricciones WHERE tarea_id='T-030'").fetchone()[0] == "en_seguimiento"
    obra.avanzar("18:11")
    with abrir() as c:
        assert c.execute("SELECT estado FROM restricciones WHERE tarea_id='T-030'").fetchone()[0] == "en_seguimiento"
    obra.avanzar("18:12")
    with abrir() as c:
        assert [r[0] for r in c.execute("SELECT estado FROM restricciones WHERE tipo='material' AND tarea_id IN "
                                        "('T-030','T-036','T-042')")] == ["escalada"] * 3
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND persona_id='PER-BOD'").fetchone()[0] == 1


def test_a_un_telefono_real_no_se_le_contesta_por_el(obra, tmp_path):
    csv = tmp_path / "r.csv"
    csv.write_text("persona_id,clave,orden,texto,boton,intencion,demora_min\n"
                   "PER-BOD,restriccion:material:MAT-PASTA,1,No hay nada pedido.,,niega,0\n", encoding="utf-8")
    simulador.cargar(csv)
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='56900000001' WHERE id='PER-BOD'")
    obra.avanzar("18:30")
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND persona_id='PER-BOD'").fetchone()[0] == 0
