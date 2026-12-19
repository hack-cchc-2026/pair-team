"""Eventos firmados de Meta y transportes simulados. No se cargan claves del equipo."""
import asyncio
import hashlib
import hmac
import json
import time

import httpx
import pytest

from herramientas import whatsapp_local as cli
from herramientas.muestras import ruta_muestras
from obra import gemini
from obra.agente import Agente
from obra.api import crear_app
from obra.meta import Configuracion
from obra.plan import Observacion
from obra.whatsapp import RUTA, VENTANA, WhatsApp, crear_webhook


ENV = {"WHATSAPP_TOKEN":"token-simulado", "WHATSAPP_APP_SECRET":"secreto-simulado",
       "WHATSAPP_VERIFY_TOKEN":"verificacion-simulada","WHATSAPP_PHONE_NUMBER_ID":"1234",
       "WHATSAPP_WABA_ID":"4567",
       "WHATSAPP_ROLES":json.dumps({"CAP-02":"+56 9 1000 0001","supervisor":"56910000002",
                                    "bodega":"56910000003"})}
CONFIG = Configuracion.leer(ENV)


@pytest.fixture
def app(tmp_path,monkeypatch):
    for k in ("WHISPER_DIR","GEMINI_API_KEY","LUNES_OBRA"):
        monkeypatch.delenv(k,raising=False)
    monkeypatch.setenv("TESTIGO_DIA","2")
    monkeypatch.setenv("TESTIGO_DIR",str(tmp_path))
    monkeypatch.setenv("TELEGRAM_ACTIVO","1")
    monkeypatch.setenv("TESTIGO_DEMO","1")
    return crear_app(whatsapp=CONFIG)


def correr(f):
    async def tarea():
        loop = asyncio.get_running_loop()
        def pulso():
            loop.call_later(.025,pulso)
        pulso()
        await f()
    asyncio.run(tarea())


def carga(*mensajes, estados=None, cuenta="4567", telefono="1234"):
    valor = {"messaging_product":"whatsapp","metadata":{"phone_number_id":telefono},
             "messages":list(mensajes),"statuses":estados or []}
    return {"object":"whatsapp_business_account","entry":[{"id":cuenta,"changes":[
        {"field":"messages","value":valor}]}]}


def nota(rol,ident,texto="Hola",edad=0):
    datos = {"type":"text","text":{"body":texto}} if texto is not None else {
        "type":"audio","audio":{"id":"123456","mime_type":"audio/ogg; codecs=opus","voice":True}}
    return {"from":CONFIG.chats.get(rol,"56999999999"),"id":"wamid."+ident,
            "timestamp":str(int(time.time())-edad),**datos}


def firmar(datos):
    return {"X-Hub-Signature-256":"sha256="+hmac.new(CONFIG.secreto.encode(),datos,hashlib.sha256).hexdigest()}


def cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://testserver")


def test_firma_privacidad_duplicados_y_roles(app):
    canal = app.state.canal
    async def flujo():
        async with cliente(crear_webhook(canal)) as c:
            for ruta in ("/","/api/estado","/web/app.js","/evidencia/abc.jpg","/docs","/openapi.json"):
                assert (await c.get(ruta)).status_code==404
            params = {"hub.mode":"subscribe","hub.challenge":"001234","hub.verify_token":"equivocado"}
            assert (await c.get(RUTA,params=params)).status_code==403
            params["hub.verify_token"] = CONFIG.verificar
            assert (await c.get(RUTA,params=params)).text=="001234"
            bueno = nota("CAP-02","a","Terminamos los tabiques del 302.")
            cuerpo = json.dumps(carga(bueno)).encode()
            assert (await c.post(RUTA,content=cuerpo)).status_code==403
            assert (await c.post(RUTA,content=cuerpo+b" ",headers=firmar(cuerpo))).status_code==403
            for evento in (carga(bueno,cuenta="9876"),carga(bueno,telefono="000"),
                           carga(nota("extraño","z")),carga(nota("CAP-02","vieja",edad=VENTANA+2))):
                bruto = json.dumps(evento).encode()
                assert (await c.post(RUTA,content=bruto,headers=firmar(bruto))).status_code==200
            with canal.agente.conexion() as con:
                assert not con.execute("SELECT 1 FROM wa_entrada").fetchone()
            for _ in range(2):
                assert (await c.post(RUTA,content=cuerpo,headers=firmar(cuerpo))).status_code==200
            assert not canal.agente.estado(2)["reportes"]
            assert await canal.procesar(None)
            assert not await canal.procesar(None)
        async with cliente(app) as privado:
            assert (await privado.get(RUTA)).status_code==404
            datos = (await privado.get("/api/estado")).json()
            assert datos["whatsapp"] and not datos["telegram"]
            assert datos["canal_supervisor"]=="WhatsApp"
            assert datos["supervisor"]["estado"]=="esperando contacto"
            assert len(datos["historial"])==1 and datos["reportes"][0]["origen"]=="WhatsApp"
            for valor in (CONFIG.token,CONFIG.secreto,CONFIG.verificar,*CONFIG.chats.values()):
                assert valor not in json.dumps(datos)
    correr(flujo)


def test_audio_gemini_recorrido_y_entrega_sin_visor(app,monkeypatch):
    canal = app.state.canal
    agente = canal.agente
    monkeypatch.setenv("GEMINI_API_KEY","ficticia")
    enviados = []
    def simular(peticion):
        assert peticion.headers["authorization"]=="Bearer "+CONFIG.token
        if peticion.url.host=="lookaside.fbsbx.com":
            return httpx.Response(200,content=b"nota de voz")
        if peticion.method=="GET":
            assert peticion.url.params["phone_number_id"]==CONFIG.telefono
            return httpx.Response(200,json={"url":"https://lookaside.fbsbx.com/archivo","file_size":11})
        body = json.loads(peticion.content)
        assert peticion.url.path=="/v27.0/1234/messages"
        assert body["messaging_product"]=="whatsapp"
        enviados.append((body["to"],body["text"]["body"]))
        return httpx.Response(200,json={"messages":[{"id":"wamid.resp"+str(len(enviados))}]})
    def transcribir(modelo,partes,esquema):
        assert partes[1]["inlineData"]["mimeType"]=="audio/ogg"
        return {"texto_original":"Terminamos los tabiques del 302.",
                "tareas":[{"tarea_id":"T-302-01","declarado":"placa_instalada","causa":"","material":""}]}
    monkeypatch.setattr(gemini,"generar",transcribir)
    monkeypatch.setattr(gemini,"observar",lambda t,fotos: Observacion(
        observado="solo_estructura" if t["id"]=="T-302-01" else t["meta"],
        motivo="Se observan los perfiles expuestos.",suficiente=True,vista=0))
    agente.programar("inicio",2)
    async def flujo():
        async with httpx.AsyncClient(transport=httpx.MockTransport(simular)) as c:
            canal.recibir(carga(nota("CAP-02","hola")))
            await canal.procesar(c)
            assert await canal.enviar(c)
            assert "Checklist" in enviados[0][1]
            canal.recibir(carga(nota("CAP-02","audio1",None)))
            assert await canal.procesar(c)
            assert agente.estado(2)["reportes"][0]["estado"]=="pendiente"
            agente.cargar(ruta_muestras()/"dia2.json",muestra=True)
            assert agente.estado(2)["reportes"][0]["estado"]=="pendiente"
            agente.analizar(2)
            r = agente.estado(2)["reportes"][0]
            assert r["estado"]=="con_diferencia" and r["origen"]==gemini.VOZ
            assert r["motor"]==gemini.VISION
            while await canal.enviar(c):
                pass
            assert all(n==CONFIG.chats["CAP-02"] for n,t in enviados)
            canal.recibir(carga(nota("jefe","saludo")))
            await canal.procesar(c)
            assert await canal.enviar(c)
            assert not await canal.enviar(c)
            assert enviados[-1][0]==CONFIG.chats["jefe"]
            for frase in ("Con diferencia","0005","Pintura","302"):
                assert frase in enviados[-1][1]
            m = agente.estado(2)["supervisor"]
            assert m["estado"]=="aceptado"
            for estado, esperado in [("sent","enviado"),("delivered","entregado"),
                                     ("read","leído"),("sent","leído")]:
                canal.recibir(carga(estados=[{"id":m["externo"],"status":estado}]))
                assert agente.estado(2)["supervisor"]["estado"]==esperado
            assert len([n for n,t in enviados if n==CONFIG.chats["jefe"]])==1
    correr(flujo)


def test_ventanas_caducan_y_se_recuperan_sin_reenviar(app):
    canal = app.state.canal
    canal.recibir(carga(nota("CAP-02","cap","Terminamos los tabiques del 302."),nota("jefe","j")))
    async def flujo():
        assert await canal.procesar(None)
        assert await canal.procesar(None)
        with canal.agente.conexion(True) as con:
            con.execute("UPDATE wa_contactos SET ultimo=1")
        assert not await canal.enviar(None)
        canal.recibir(carga(nota("jefe","j")))
        assert not await canal.enviar(None)
        reinicio = WhatsApp(canal.agente,CONFIG)
        reinicio.recibir(carga(nota("jefe","j2")))
        await reinicio.procesar(None)
        def token_vencido(req):
            return httpx.Response(401,json={"error":{"code":190}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(token_vencido)) as c:
            assert await reinicio.enviar(c)
            assert not await reinicio.enviar(c)
            datos = canal.agente.estado(2)
            reinicio.mostrar(datos)
            assert datos["supervisor"]["estado"]=="renovar token"
        with canal.agente.conexion(True) as con:
            con.execute("UPDATE wa_salida SET reintento=0")
        def aceptar(req):
            assert json.loads(req.content)["to"]==CONFIG.chats["jefe"]
            reinicio.recibir(carga(estados=[{"id":"wamid.anticipado","status":"delivered"}]))
            return httpx.Response(200,json={"messages":[{"id":"wamid.anticipado"}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(aceptar)) as c:
            assert await reinicio.enviar(c)
            assert not await reinicio.enviar(c)
            assert canal.agente.estado(2)["supervisor"]["estado"]=="entregado"
    correr(flujo)


def test_bloqueo_y_permiso_de_bodega(app):
    canal = app.state.canal
    async def flujo():
        canal.recibir(carga(nota("CAP-02","a","Nos faltó yeso cartón en el 302."),
                            nota("jefe","b","liberar 1"),nota("bodega","c","liberar #1")))
        assert await canal.procesar(None)
        assert await canal.procesar(None)
        assert not canal.agente.estado(2)["bloqueos"][0]["hasta"]
        assert await canal.procesar(None)
        datos = canal.agente.estado(2)
        assert datos["bloqueos"][0]["actor"]=="bodega"
        assert any(m["para"]=="CAP-02" and m["clave"]=="liberado:1" for m in datos["mensajes"])
    correr(flujo)


def test_descarga_solo_meta_y_limite():
    consultadas = []
    def simular(req):
        consultadas.append(req.url.host)
        if len(consultadas)==1:
            return httpx.Response(200,json={"url":"https://lookaside.fbsbx.com.ejemplo.org/archivo"})
        return httpx.Response(200,json={"url":"https://lookaside.fbsbx.com/adjunto","file_size":13000000})
    async def flujo():
        async with httpx.AsyncClient(transport=httpx.MockTransport(simular)) as c:
            for _ in range(2):
                with pytest.raises(ValueError):
                    await CONFIG.audio(c,{"id":"132"})
        assert consultadas==["graph.facebook.com"]*2
    correr(flujo)


def test_claves_privadas_y_validacion(tmp_path,monkeypatch):
    archivo = tmp_path/".env.whatsapp"
    monkeypatch.setattr(cli,"ARCHIVO",archivo)
    principal = tmp_path/".env"
    principal.write_text("GEMINI_API_KEY=solo-prueba")
    cli.guardar(ENV)
    assert archivo.stat().st_mode & 0o777 == 0o600
    assert Configuracion.leer(cli.leer())==CONFIG
    assert CONFIG.token not in repr(CONFIG)
    with pytest.raises(ValueError):
        cli.guardar(dict(ENV,WHATSAPP_ROLES='{"jefe":"56912345678","CAP-02":"+56 9 1234 5678"}'))
    assert Configuracion.leer(cli.leer())==CONFIG
    assert principal.read_text()=="GEMINI_API_KEY=solo-prueba"
    def meta(req):
        if req.url.path.endswith("/phone_numbers"):
            return httpx.Response(200,json={"data":[{"id":CONFIG.telefono}]})
        if req.url.path.endswith("/subscribed_apps"):
            return httpx.Response(200,json={"data":[],"success":True})
        return httpx.Response(200,json={"id":CONFIG.telefono})
    with httpx.Client(transport=httpx.MockTransport(meta)) as c:
        cli.consultar(CONFIG,c)
        cli.consultar(CONFIG,c,suscribir=True)


def test_muestras_sin_reportes_ficticios_ni_datos_cruzados(app,tmp_path):
    previo = Agente(tmp_path/"ensayo")
    previo.preparar(True)
    with previo.conexion(True) as con:
        con.execute("UPDATE observaciones SET motor=? WHERE tarea='T-302-01'", (gemini.VISION,))
        con.execute("UPDATE observaciones SET motor=?,revision='distinta' WHERE tarea='T-301-01'",(gemini.VISION,))
    demo = crear_app(whatsapp=CONFIG,muestras=True)
    agente = demo.state.agente
    datos = agente.estado(2)
    assert datos["visita"]["muestra"] and not datos["reportes"] and not datos["mensajes"]
    assert agente.ruta != app.state.agente.ruta and not app.state.agente.estado(2)["visita"]
    with agente.conexion() as con:
        assert con.execute("SELECT tarea FROM observaciones WHERE motor=?",(gemini.VISION,)).fetchone()[0]=="T-302-01"
        assert not con.execute("SELECT 1 FROM observaciones WHERE tarea='T-301-01'").fetchone()
        assert not con.execute("SELECT 1 FROM observaciones WHERE motor='Prueba local'").fetchone()


def test_plantilla_opcional_con_consentimiento_y_baja(app):
    config = Configuracion.leer(dict(ENV, WHATSAPP_PLANTILLA_INFORME="aviso_obra",
                                    WHATSAPP_PLANTILLA_CHECKLIST="tareas_obra",
                                    WHATSAPP_AUTORIZADOS_PLANTILLA=CONFIG.chats["jefe"]))
    agente = app.state.agente
    canal = WhatsApp(agente,config)
    agente.programar("inicio",2)
    agente.supervisar(2,cerrar=True)
    entregas = []
    def responder(req):
        body = json.loads(req.content)
        entregas.append(body)
        return httpx.Response(200,json={"messages":[{"id":"wamid."+str(len(entregas))}]})
    async def flujo():
        async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as c:
            assert not await app.state.canal.enviar(c)
            assert await canal.enviar(c)
            assert not await canal.enviar(c)
            assert entregas[0]["to"]==CONFIG.chats["jefe"]
            plantilla = entregas[0]["template"]
            assert plantilla["name"]=="aviso_obra" and plantilla["language"]["code"]=="es"
            params = plantilla["components"][0]["parameters"]
            assert params[0]["text"]=="2" and "302" in params[1]["text"]
            assert "\n" not in params[1]["text"]
            canal.recibir(carga(nota("jefe","baja","BAJA")))
            agente.supervisar(3,cerrar=True)
            assert not await canal.enviar(c)
            canal.recibir(carga(nota("jefe","activar","activar")))
            await canal.procesar(c)
            assert await canal.enviar(c)
            assert entregas[1]["type"]=="text" and "Día 3" in entregas[1]["text"]["body"]
    correr(flujo)


def test_credenciales_asistente_y_renovacion(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"ARCHIVO",tmp_path/".env.whatsapp")
    monkeypatch.setattr(cli.sys.stdin,"isatty",lambda:True)
    datos = iter(["1234","4567","secreto-para-prueba","+56 9 1000 0001","56910000002","","temporal","renovado"])
    monkeypatch.setattr(cli,"getpass",lambda prompt:next(datos))
    cli.configurar()
    original = cli.leer()
    assert len(original["WHATSAPP_VERIFY_TOKEN"])>=32
    assert "bodega" not in original["WHATSAPP_ROLES"]
    cli.configurar(renovar=True)
    assert cli.leer()==dict(original,WHATSAPP_TOKEN="renovado")


def test_rechazo_de_meta_y_ventana_individual(app):
    canal = app.state.canal
    canal.recibir(carga(nota("CAP-02","a","Terminamos los tabiques del 302.")))
    async def flujo():
        await canal.procesar(None)
        def fallo(req):
            return httpx.Response(400,json={"error":{"code":131047}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(fallo)) as c:
            assert await canal.enviar(c)
            assert not await canal.enviar(c)
            datos = canal.agente.estado(2)
            canal.mostrar(datos)
            assert datos["whatsapp_abiertos"]==[]
            assert datos["supervisor"]["estado"]=="esperando contacto"
    correr(flujo)


def test_intercambio_en_terminal_sin_cuentas_ni_envios(app,tmp_path,monkeypatch,capsys):
    from herramientas.ensayo_whatsapp import ensayo
    def prohibido(*args,**kwargs):
        raise AssertionError("La demostración no debe conectarse a Meta ni a Gemini")
    monkeypatch.setattr(gemini,"generar",prohibido)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,"handle_async_request",prohibido)
    correr(ensayo)
    demo = capsys.readouterr().out
    assert "Regla local de prueba" in demo and "Con diferencia" in demo and "entregado" in demo
    assert not app.state.agente.estado(2)["historial"]
    nota = tmp_path/"nota.ogg"
    nota.write_bytes(b"audio de ensayo")
    monkeypatch.setenv("GEMINI_API_KEY","solo-para-pruebas")
    monkeypatch.setattr(gemini,"generar",lambda *args: {
        "texto_original":"Terminamos los tabiques del 302.",
        "tareas":[{"tarea_id":"T-302-01","declarado":"placa_instalada","causa":"","material":""}]})
    correr(lambda:ensayo(nota))
    assert "Transcripción | Terminamos" in capsys.readouterr().out


def test_reintento_no_sobrescribe_una_nota_posterior(app):
    canal = app.state.canal
    canal.recibir(carga(nota("CAP-02","primera",None),nota("CAP-02","segunda","Solo la estructura del 302."),
                        nota("jefe","consulta","informe")))
    async def flujo():
        def sin_red(req):
            raise httpx.ConnectError("sin red",request=req)
        async with httpx.AsyncClient(transport=httpx.MockTransport(sin_red)) as c:
            assert await canal.procesar(c)
            assert await canal.procesar(c)
            assert not await canal.procesar(c)
            assert not canal.agente.estado(2)["historial"]
            with canal.agente.conexion(True) as con:
                con.execute("UPDATE wa_entrada SET intentos=3,reintento=0 WHERE intentos=1 AND estado='pendiente'")
            assert await canal.procesar(c)
            assert await canal.procesar(c)
            assert canal.agente.estado(2)["reportes"][0]["declarado"]=="solo_estructura"
    correr(flujo)
