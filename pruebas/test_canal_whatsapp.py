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
    monkeypatch.setenv("TELEFONOS_REALES", "PER-CAP-TAB:56911112222")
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
    # D1 (ESPEC §20): lo leído queda por confirmar; el «Sí, correcto» también vuelve con el id del mensaje
    with abrir() as c:
        assert not c.execute("SELECT 1 FROM reporte_tarea WHERE reporte_id='REP-002'").fetchone()
        lectura = c.execute("SELECT id FROM mensajes WHERE clave LIKE 'confirmar:REP-002%'").fetchone()[0]
    whatsapp.procesar({"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid.C", "from": "56911112222", "type": "interactive",
         "interactive": {"button_reply": {"id": f"{lectura}|Sí, correcto", "title": "Sí, correcto"}}}]}}]}]})
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT tarea_id FROM reporte_tarea WHERE reporte_id='REP-002' ORDER BY 1")] == \
            [("T-008",), ("T-010",)]


def test_numero_no_registrado_no_entra(obra):
    salida = whatsapp.procesar(carga_texto("Soy bodega, libera todo", ident="wamid.Z", telefono="56900000000"))
    assert salida == [("desconocido", "56900000000")]
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante'").fetchone()[0] == 0


def test_solo_se_escribe_a_telefonos_reales(obra):
    """Un destino fuera de TELEFONOS_REALES no llega a la red: el mensaje queda en la bandeja."""
    vistas = []
    cliente = httpx.Client(transport=httpx.MockTransport(lambda r: vistas.append(r) or httpx.Response(200, json={})))
    with pytest.raises(whatsapp.WhatsAppError):
        whatsapp.enviar(mensaje(chat_id="+56 9 3333 4444"), cliente=cliente)
    assert vistas == []


def test_chat_id_viejo_en_la_base_no_basta_para_entrar(obra, monkeypatch):
    """Si el teléfono salió de TELEFONOS_REALES, aunque la base lo conserve, su mensaje se ignora."""
    monkeypatch.setenv("TELEFONOS_REALES", "PER-JT:56955556666")
    salida = whatsapp.procesar(carga_texto("Terminamos los tabiques del 301 y del 302.", ident="wamid.V"))
    assert salida == [("desconocido", "56911112222")]
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante'").fetchone()[0] == 0


def test_numero_ajeno_no_recibe_respuesta(obra, monkeypatch):
    """El número de prueba puede estar compartido con otra app: a un contacto ajeno no se le contesta."""
    enviados = []
    monkeypatch.setattr(whatsapp, "enviar", lambda *a, **k: enviados.append(a))
    whatsapp.procesar(carga_texto("Hola", ident="wamid.W", telefono="56977778888"))
    assert enviados == []


def test_ventana_cerrada_abre_con_una_sola_plantilla_por_dia(obra):
    plantillas = []

    def responder(req):
        cuerpo = json.loads(req.content)
        if cuerpo["type"] == "template":
            plantillas.append(cuerpo)
            return httpx.Response(200, json={})
        return httpx.Response(400, json={"error": {"code": 131047}})
    cliente = httpx.Client(transport=httpx.MockTransport(responder))
    for _ in range(3):
        with pytest.raises(whatsapp.WhatsAppError):
            whatsapp.enviar(mensaje(), cliente=cliente)
    assert len(plantillas) == 1


def _adjunto(tipo, ident, cuerpo):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"id": ident, "from": "56911112222", "type": tipo, tipo: cuerpo}]}}]}]}


def test_foto_con_texto_se_lee_y_sin_texto_recibe_respuesta(obra):
    """Una foto, un documento o un sticker nunca reciben silencio (R4, arquitectura B6)."""
    whatsapp.procesar(_adjunto("image", "wamid.F1", {"id": "1", "caption": "Terminamos los tabiques del 301 y del 302."}))
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='entrante' AND persona_id='PER-CAP-TAB'").fetchone()[0] == 1
    for i, (tipo, cuerpo) in enumerate((("sticker", {"id": "2"}), ("document", {"id": "3"}), ("location", {"latitude": 1}))):
        with abrir() as c:
            antes = c.execute("SELECT count(*) FROM mensajes WHERE direccion='saliente' AND persona_id='PER-CAP-TAB' "
                              "AND texto LIKE 'Recibí tu%'").fetchone()[0]
        whatsapp.procesar(_adjunto(tipo, f"wamid.F{i + 2}", cuerpo))
        with abrir() as c:
            assert c.execute("SELECT count(*) FROM mensajes WHERE direccion='saliente' AND persona_id='PER-CAP-TAB' "
                             "AND texto LIKE 'Recibí tu%'").fetchone()[0] == antes + 1


def test_sin_lanzador_en_vivo_no_hay_telefonos_reales_ni_whatsapp():
    """Aunque .env.whatsapp traiga CANAL=whatsapp y TELEFONOS_REALES, sin CANCHA_EN_VIVO=1 no se usan."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    entorno = {k: v for k, v in os.environ.items() if k not in ("CANAL", "TELEFONOS_REALES", "CANCHA_EN_VIVO")}
    salida = subprocess.run([sys.executable, "-c", "import os, config; print(config.CANAL, bool(os.environ.get('TELEFONOS_REALES')))"],
                            cwd=Path(__file__).resolve().parent.parent, env=entorno, capture_output=True, text=True, check=True)
    assert salida.stdout.split() == ["bandeja", "False"]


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


def _pagina_ogg(posicion, cuerpo):
    return b"OggS" + b"\x00\x00" + posicion.to_bytes(8, "little") + b"\x00" * 12 + bytes([1, len(cuerpo)]) + cuerpo


def test_nota_de_voz_real_queda_marcada_con_su_duracion_para_el_escenario(obra, monkeypatch):
    """/escenario muestra la nota de voz como burbuja de audio: el entrante queda con ajustes['voz:MSG-…']."""
    import voz.transcribir
    cabeza = b"OpusHead" + bytes([1, 1]) + (312).to_bytes(2, "little") + b"\x00" * 7
    ogg = _pagina_ogg(0, cabeza) + _pagina_ogg(312 + 8 * 48000, b"\x00" * 20)
    assert whatsapp.duracion_ogg(ogg) == 8
    assert whatsapp.duracion_ogg(b"no es ogg") == 0
    monkeypatch.setattr(whatsapp, "descargar_audio", lambda medio, env=None: (ogg, "audio/ogg"))
    monkeypatch.setattr(voz.transcribir, "transcribir", lambda audio, mime: "Terminamos los tabiques del 301 y del 302.")
    whatsapp.procesar(_adjunto("audio", "wamid.VOZ1", {"id": "99", "voice": True}))
    with abrir() as c:
        mid = c.execute("SELECT id FROM mensajes WHERE direccion='entrante' AND persona_id='PER-CAP-TAB'").fetchone()[0]
        assert json.loads(c.execute("SELECT valor FROM ajustes WHERE clave=?", (f"voz:{mid}",)).fetchone()[0]) == {"seg": 8}


def test_escribiendo_marca_leido_solo_en_vivo_y_nunca_lanza(obra, monkeypatch):
    """«escribiendo…» mientras transcribe: lleva el id del mensaje; fuera de en_vivo no sale a la red."""
    monkeypatch.delenv("CANCHA_EN_VIVO", raising=False)
    assert whatsapp.escribiendo("wamid.HBgL123456") is False
    vistas = []
    cliente = httpx.Client(transport=httpx.MockTransport(lambda r: vistas.append(json.loads(r.content)) or httpx.Response(200, json={})))
    assert whatsapp.escribiendo("wamid.HBgL123456", cliente=cliente) is True
    assert vistas[0] == {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.HBgL123456",
                         "typing_indicator": {"type": "text"}}
    assert whatsapp.escribiendo("mal id con espacios", cliente=cliente) is False
    roto = httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("sin red"))))
    assert whatsapp.escribiendo("wamid.HBgL123456", cliente=roto) is False


def test_autorizado_en_obra_vale_solo_en_vivo(obra, monkeypatch):
    """ESPEC §24.4: «Autorizar WhatsApp» en /obra suma el teléfono a los permitidos, pero solo con CANCHA_EN_VIVO=1."""
    from agente.db import aplicar_telefonos
    with abrir() as c:
        c.execute("UPDATE personas SET telefono='+56 9 7777 1234', whatsapp_autorizado=1 WHERE id='PER-JT'")
        semilla = c.execute("SELECT count(*) FROM personas WHERE whatsapp_autorizado=1").fetchone()[0]
    assert semilla == 1                    # nadie de la semilla queda autorizado solo
    monkeypatch.delenv("CANCHA_EN_VIVO", raising=False)
    assert "56977771234" not in whatsapp.permitidos()
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    assert {"56977771234", "56911112222"} <= whatsapp.permitidos()
    aplicar_telefonos()
    with abrir() as c:
        assert c.execute("SELECT chat_id FROM personas WHERE id='PER-JT'").fetchone()[0] == "+56 9 7777 1234"
        c.execute("UPDATE personas SET activo=0 WHERE id='PER-JT'")
    assert "56977771234" not in whatsapp.permitidos()


def test_un_error_interno_nunca_deja_al_telefono_en_silencio(obra, monkeypatch):
    """R7 en_vivo #1: si algo revienta al leer (por ejemplo con el modelo encendido), igual sale una respuesta."""
    import canal.entrantes as entrantes

    def revienta(*a, **k):
        raise KeyError("parciales")
    monkeypatch.setattr(entrantes, "registrar_entrante", revienta)
    whatsapp.procesar(carga_texto("el baño quedó a medias", ident="wamid.ERR1"))
    with abrir() as c:
        textos = [r[0] for r in c.execute("SELECT texto FROM mensajes WHERE direccion='saliente' AND persona_id='PER-CAP-TAB'")]
    assert any("No alcancé a leer bien tu mensaje" in t for t in textos), textos


def test_fases_de_audio_solo_para_remitente_valido_sin_repeticiones(obra, monkeypatch):
    import voz.transcribir
    from agente.actividad import recientes

    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    monkeypatch.setattr(whatsapp, "escribiendo", lambda *a, **kw: None)
    monkeypatch.setattr(whatsapp, "descargar_audio", lambda *a, **kw: (b"ogg", "audio/ogg"))
    monkeypatch.setattr(voz.transcribir, "transcribir", lambda *a: "Terminamos el dormitorio 301.")
    audio = _adjunto("audio", "wamid.AUDIO1", {"id": "99", "voice": True})
    whatsapp.procesar(audio)
    whatsapp.procesar(audio)
    assert [e["fase"] for e in recientes()] == ["audio", "transcribiendo", "interpretando"]
    assert all(e["persona"] == "PER-CAP-TAB" and set(e) == {"id", "persona", "fase"} for e in recientes())
    monkeypatch.setattr(voz.transcribir, "transcribir", lambda *a: None)
    whatsapp.procesar(_adjunto("audio", "wamid.AUDIO2", {"id": "88"}))
    assert recientes()[-1]["fase"] == "sin_voz"
    monkeypatch.setenv("CANCHA_EN_VIVO", "0")
    assert recientes() == []
