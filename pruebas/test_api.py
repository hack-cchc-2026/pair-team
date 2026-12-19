import asyncio
import json

import httpx

from obra.api import crear_app
from obra.canal import Telegram
from obra import gemini


def test_api_local_y_voz_con_transporte_simulado(tmp_path,monkeypatch):
    monkeypatch.setenv("TESTIGO_DIR",str(tmp_path))
    monkeypatch.setenv("TESTIGO_DEMO","1")
    monkeypatch.setenv("TELEGRAM_ACTIVO","0")
    monkeypatch.delenv("WHISPER_DIR",raising=False)
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    app=crear_app()

    def respuesta(modelo, partes, esquema):
        assert partes[1]["inlineData"]["mimeType"]=="audio/ogg"
        return {"texto_original":"Terminamos los tabiques del 302", "tarea_id":"T-302-01",
                "declarado":"placa_instalada","causa":"","material":""}

    monkeypatch.setattr(gemini,"generar",respuesta)

    async def flujo():
        # Una espera periódica permite ejecutar las pruebas también en sandboxes sin sockets.
        loop = asyncio.get_running_loop()
        def pulso():
            loop.call_later(.015,pulso)
        pulso()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://testserver") as c:
            assert (await c.get("/")).status_code==200
            assert (await c.get("/web/app.js")).status_code==200
            datos = (await c.get("/api/estado?dia=2")).json()
            archivo = datos["visita"]["capturas"][0]["archivo"]
            assert (await c.get("/evidencia/"+archivo)).content.startswith(b"\xff\xd8")
            assert (await c.get("/api/estado?dia=7")).status_code==422
            assert (await c.post("/api/jornada/inicio?dia=2",headers={"origin":"https://externo.invalid"})).status_code==403
            payload = dict(evento="abc",dia=2,capataz="CAP-02",texto="Faltó yeso cartón")
            result = (await c.post("/api/reportes",json=payload)).json()
            num = result["bloqueo"]["id"]
            assert (await c.post(f"/api/bloqueos/{num}/liberar?rol=bodega")).status_code==200
            monkeypatch.setenv("GEMINI_API_KEY","falsa")
            voz = await c.post("/api/voz?dia=2&capataz=CAP-02",content=b"audio de prueba",
                               headers={"content-type":"audio/ogg"})
            assert voz.json()["reporte"]["estado"]=="con_diferencia"
            assert "Solo estructura" in (await c.get("/api/estado-pago.csv?dia=2")).text

    asyncio.run(flujo())


def test_telegram_sin_red(tmp_path,monkeypatch):
    from obra.agente import Agente
    agente = Agente(tmp_path,telegram=True)
    agente.preparar(False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN","token-de-prueba")
    monkeypatch.setenv("TELEGRAM_CHATS",json.dumps({"CAP-02":10,"bodega":25}))
    monkeypatch.setenv("TESTIGO_DIA","2")
    monkeypatch.delenv("LUNES_OBRA",raising=False)
    bot=Telegram(agente)
    async def enviar(ident,chat,texto):
        await bot.procesar(None,{"update_id":ident,"message":{"chat":{"id":chat,"type":"private"},"text":texto}})
    async def flujo():
        await enviar(1,999,"Faltó yeso cartón")
        assert not agente.estado(2)["bloqueos"]
        await enviar(2,10,"Faltó yeso cartón")
        await enviar(2,10,"Faltó yeso cartón")
        assert len(agente.estado(2)["bloqueos"])==1
        await enviar(3,25,"/liberar 1")
        assert agente.estado(2)["bloqueos"][0]["hasta"]
    asyncio.run(flujo())
