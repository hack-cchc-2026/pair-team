"""Salida, webhook y descarga de audio de WhatsApp, con la red simulada."""
import hashlib
import hmac
import json

import httpx
import pytest

from agente import demo
from agente.db import abrir
from canal import whatsapp

ENV = {"WHATSAPP_TOKEN": "token-de-prueba", "WHATSAPP_PHONE_NUMBER_ID": "123456789012345",
       "WHATSAPP_APP_SECRET": "secreto-de-prueba", "WHATSAPP_VERIFY_TOKEN": "verificar-de-prueba"}


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(whatsapp, "_espaciar", lambda destino: None)
    demo.reiniciar("demo")
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='+56 9 1111 2222' WHERE id='PER-CAP-TAB'")
    return demo


def mensaje(**kw):
    return {"id": "MSG-0001", "texto": "Hola", "botones": None, "chat_id": "+56 9 1111 2222", **kw}


def test_botones_llevan_el_id_del_mensaje_y_respetan_los_limites():
    cuerpo = whatsapp.carga_de(mensaje(botones=json.dumps(["Dormitorio", "Baño", "Los dos"])), "56911112222")
    botones = cuerpo["interactive"]["action"]["buttons"]
    assert [b["reply"]["id"] for b in botones] == ["MSG-0001|Dormitorio", "MSG-0001|Baño", "MSG-0001|Los dos"]
    with pytest.raises(whatsapp.WhatsAppError):
        whatsapp.carga_de(mensaje(botones=json.dumps(["a", "b", "c", "d"])), "56911112222")
    with pytest.raises(whatsapp.WhatsAppError):
        whatsapp.carga_de(mensaje(botones=json.dumps(["Un botón demasiado largo para WhatsApp"])), "56911112222")


def test_enviar_texto_usa_el_token_y_el_telefono_de_la_cuenta(obra):
    vistas = []

    def responder(req):
        vistas.append(req)
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})
    cliente = httpx.Client(transport=httpx.MockTransport(responder))
    assert whatsapp.enviar(mensaje(), cliente=cliente) == "whatsapp"
    assert vistas[0].url.path.endswith("/123456789012345/messages")
    assert vistas[0].headers["authorization"] == "Bearer token-de-prueba"
    assert json.loads(vistas[0].content)["to"] == "56911112222"


def test_ventana_cerrada_manda_plantilla_y_el_mensaje_queda_en_la_bandeja(obra):
    llamadas = []

    def responder(req):
        llamadas.append(json.loads(req.content))
        if len(llamadas) == 1:
            return httpx.Response(400, json={"error": {"code": 131047}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.Y"}]})
    with pytest.raises(whatsapp.WhatsAppError) as e:
        whatsapp.enviar(mensaje(), cliente=httpx.Client(transport=httpx.MockTransport(responder)))
    assert e.value.codigo == 131047 and llamadas[1]["type"] == "template"


def test_token_vencido_se_reporta_sin_mostrar_el_token(obra):
    cliente = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"code": 190}})))
    with pytest.raises(whatsapp.WhatsAppError) as e:
        whatsapp.enviar(mensaje(), cliente=cliente)
    assert "permanente" in str(e.value) and "token-de-prueba" not in str(e.value)


def firmar(cuerpo):
    return "sha256=" + hmac.new(b"secreto-de-prueba", cuerpo, hashlib.sha256).hexdigest()


def carga_texto(texto, ident="wamid.A", telefono="56911112222"):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"id": ident, "from": telefono, "type": "text", "text": {"body": texto}}]}}]}]}


def test_webhook_rechaza_firma_mala_y_acepta_la_buena(obra):
    from fastapi.testclient import TestClient
    cliente = TestClient(whatsapp.crear_webhook())
    cuerpo = json.dumps(carga_texto("Terminamos los tabiques del 301 y del 302.")).encode()
    assert cliente.post(whatsapp.RUTA, content=cuerpo, headers={"x-hub-signature-256": "sha256=" + "0" * 64}).status_code == 403
    assert cliente.post(whatsapp.RUTA, content=cuerpo).status_code == 403
    assert cliente.post(whatsapp.RUTA, content=cuerpo, headers={"x-hub-signature-256": firmar(cuerpo)}).status_code == 200
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND persona_id='PER-CAP-TAB'").fetchone()[0] == 1


def test_webhook_descarta_el_mensaje_repetido(obra):
    from fastapi.testclient import TestClient
    cliente = TestClient(whatsapp.crear_webhook())
    cuerpo = json.dumps(carga_texto("Terminamos los tabiques del 301 y del 302.")).encode()
    for _ in range(2):
        assert cliente.post(whatsapp.RUTA, content=cuerpo, headers={"x-hub-signature-256": firmar(cuerpo)}).status_code == 200
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM reportes WHERE persona_id='PER-CAP-TAB' AND id='REP-002'").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante'").fetchone()[0] == 1


def test_boton_vuelve_con_el_id_del_mensaje(obra):
    whatsapp.procesar(carga_texto("Terminamos los tabiques del 301 y del 302."))
    with abrir() as c:
        pregunta = c.execute("SELECT id FROM mensajes WHERE direccion='saliente' AND botones IS NOT NULL").fetchone()[0]
    boton = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid.B", "from": "56911112222", "type": "interactive",
         "interactive": {"button_reply": {"id": f"{pregunta}|Dormitorio", "title": "Dormitorio"}}}]}}]}]}
    whatsapp.procesar(boton)
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT tarea_id FROM reporte_tarea WHERE reporte_id='REP-002' ORDER BY 1")] == \
            [("T-008",), ("T-010",)]


def test_numero_no_registrado_no_entra(obra):
    salida = whatsapp.procesar(carga_texto("Soy bodega, libera todo", ident="wamid.Z", telefono="56900000000"))
    assert salida == [("desconocido", "56900000000")]
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante'").fetchone()[0] == 0


def test_audio_se_descarga_de_un_dominio_de_meta_y_va_sin_codecs(obra):
    pedidos = []

    def responder(req):
        pedidos.append(str(req.url))
        if req.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/a.ogg", "mime_type": "audio/ogg; codecs=opus",
                                             "file_size": 10})
        return httpx.Response(200, content=b"OggS" + b"0" * 10)
    audio, mime = whatsapp.descargar_audio({"id": "12345"}, cliente=httpx.Client(transport=httpx.MockTransport(responder)))
    assert mime == "audio/ogg" and audio.startswith(b"OggS")

    def malo(req):
        return httpx.Response(200, json={"url": "https://sitio-raro.example/a.ogg", "file_size": 1})
    with pytest.raises(whatsapp.WhatsAppError):
        whatsapp.descargar_audio({"id": "12345"}, cliente=httpx.Client(transport=httpx.MockTransport(malo)))
