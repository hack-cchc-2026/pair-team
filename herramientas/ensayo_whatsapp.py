"""Demostración de la ruta firmada con teléfonos ficticios y transporte HTTP en memoria."""
import hashlib
import hmac
import json
import os
import tempfile
import time
from unittest.mock import patch

import httpx

from obra.agente import Agente
from obra.api import preparar_muestras
from obra.canal import MAX_AUDIO
from obra.meta import Configuracion
from obra.plan import BASE
from obra.whatsapp import WhatsApp, RUTA, crear_webhook


async def ensayo(audio=None):
    tipos = {".ogg":"audio/ogg",".opus":"audio/ogg",".wav":"audio/wav",".webm":"audio/webm",
             ".m4a":"audio/mp4",".mp3":"audio/mpeg",".flac":"audio/flac"}
    contenido, mime = b"", ""
    if audio:
        mime = tipos.get(audio.suffix.lower())
        if not audio.is_file() or not mime or not 0<audio.stat().st_size<=MAX_AUDIO:
            raise ValueError("Indica una nota de voz OGG, OPUS, WAV, WebM, M4A, MP3 o FLAC de hasta 12 MB.")
        if not os.getenv("WHISPER_DIR") and not os.getenv("GEMINI_API_KEY"):
            raise ValueError("Para usar audio configura Gemini o Whisper en .env.")
        contenido = audio.read_bytes()
    print("ENSAYO LOCAL | Día 2 | Sin conexión a WhatsApp. Todos los destinatarios son ficticios.")
    if audio:
        print("El audio se procesará con", "Whisper local." if os.getenv("WHISPER_DIR") else "la API de Gemini.",flush=True)
    chats = {"CAP-02":"56900000001","jefe":"56900000002"}
    etiquetas = {chats["CAP-02"]:"CAPATAZ",chats["jefe"]:"SUPERVISOR"}
    config = Configuracion("ensayo","firma-ficticia","prueba","1000","2000",chats)
    salidas = []

    def meta(req):
        if req.method=="GET":
            if req.url.host=="lookaside.fbsbx.com":
                return httpx.Response(200,content=contenido)
            return httpx.Response(200,json={"url":"https://lookaside.fbsbx.com/ensayo","mime_type":mime,
                                            "file_size":len(contenido)})
        cuerpo = json.loads(req.content)
        print("\nAGENTE → "+etiquetas[cuerpo["to"]])
        print(cuerpo["text"]["body"])
        ident = "wamid.salida-"+str(len(salidas)+1)
        salidas.append(ident)
        return httpx.Response(200,json={"messages":[{"id":ident}]})

    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"TESTIGO_DIA":"2","LUNES_OBRA":""}):
        agente = Agente(tmp,whatsapp=True)
        agente.preparar(False)
        preparar_muestras(agente,BASE/os.getenv("TESTIGO_DIR",".local")/"ensayo"/"obra.sqlite3")
        # El lector de prueba se limita a esta copia efímera y respeta observaciones previas.
        Agente(tmp).analizar(2,local=True)
        with agente.conexion() as con:
            motor = con.execute("SELECT motor FROM observaciones WHERE tarea='T-302-01'").fetchone()[0]
        print("Evidencia del 302 | Muestra 0005 |",
              "Regla local de prueba" if motor=="Prueba local" else "Análisis guardado de "+motor)
        agente.programar("inicio",2)
        canal = WhatsApp(agente,config)
        entrada = httpx.ASGITransport(app=crear_webhook(canal))
        async with httpx.AsyncClient(transport=entrada,base_url="http://testserver") as webhook, \
                   httpx.AsyncClient(transport=httpx.MockTransport(meta)) as api:
            async def publicar(**datos):
                valor = {"metadata":{"phone_number_id":config.telefono},**datos}
                raw = json.dumps({"object":"whatsapp_business_account","entry":[{"id":config.cuenta,
                    "changes":[{"field":"messages","value":valor}]}]}).encode()
                firma = hmac.new(config.secreto.encode(),raw,hashlib.sha256).hexdigest()
                r = await webhook.post(RUTA,content=raw,headers={"X-Hub-Signature-256":"sha256="+firma})
                r.raise_for_status()

            async def hablar(rol,ident,texto):
                print("\n"+etiquetas[chats[rol]]+" → AGENTE")
                print(texto or "Nota de voz")
                adjunto = {"type":"text","text":{"body":texto}} if texto else {
                    "type":"audio","audio":{"id":"12345","mime_type":mime,"voice":True}}
                msg = {"from":chats[rol],"id":"wamid."+ident,"timestamp":str(int(time.time())),**adjunto}
                await publicar(messages=[msg])
                await canal.procesar(api)
                while await canal.enviar(api):
                    await publicar(statuses=[{"id":salidas[-1],"status":"delivered"}])

            await hablar("jefe","a","Hola")
            await hablar("CAP-02","b","Hola")
            await hablar("CAP-02","c",None if audio else "Terminamos los tabiques del 302.")
            datos = agente.estado(2)
            if audio and datos["historial"]:
                print("\nTranscripción |",datos["historial"][0]["texto"])
            if not datos["supervisor"]:
                raise ValueError("Sin informe. Revisa la nota, el motor de voz y las tareas del capataz del día 2.")
            print("\nEntrega simulada al supervisor |",datos["supervisor"]["estado"])
            print("Fin del ensayo. No se enviaron mensajes ni se modificó la obra.")
