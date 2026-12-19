"""Notas de voz, reloj de obra y transporte opcional de Telegram."""
import asyncio
import io
import json
import logging
import os
from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import httpx

from . import gemini
from .base import obtener, guardar
from .plan import CAPATACES, Entrada

LOG = logging.getLogger("uvicorn.error")
ZONA = ZoneInfo("America/Santiago")
MAX_AUDIO = 12*1024*1024


@lru_cache(maxsize=1)
def whisper(ruta):
    from faster_whisper import WhisperModel
    return WhisperModel(ruta,device="cpu",compute_type="int8",local_files_only=True)


def voz(agente, audio, mime, capataz, dia, evento):
    if not audio or len(audio)>MAX_AUDIO or mime not in (
        "audio/wav","audio/webm","audio/ogg","audio/mp4","audio/mpeg","audio/x-wav","audio/flac"):
        raise ValueError("Envía una nota de voz compatible de hasta 12MB.")
    if capataz not in CAPATACES:
        raise ValueError("Capataz desconocido.")
    if os.environ.get("WHISPER_DIR"):
        segmentos, _ = whisper(os.environ["WHISPER_DIR"]).transcribe(io.BytesIO(audio), language="es")
        texto = " ".join(s.text for s in segmentos).strip()
        declaracion, origen = None, "Whisper local"
    elif os.environ.get("GEMINI_API_KEY"):
        texto, declaracion = gemini.escuchar(audio,mime,capataz,dia)
        origen = gemini.VOZ
    else:
        raise ValueError("Transcripción automática sin configurar. Escribe la nota para ensayar.")
    entrada = Entrada(capataz=capataz,dia=dia,texto=texto,evento=evento)
    return agente.registrar(entrada,declaracion,origen)


def dia_obra(instante=None):
    if not os.getenv("LUNES_OBRA"):
        return int(os.getenv("TESTIGO_DIA","2"))
    hoy = (instante or datetime.now(ZONA)).date()
    return (hoy - date.fromisoformat(os.environ["LUNES_OBRA"])).days+1


def reloj(agente, instante):
    agente.recordar()
    dia = dia_obra(instante)
    if not os.getenv("LUNES_OBRA"):
        if 1 <= dia <= 5:
            agente.programar("inicio",dia)
        return
    if instante.hour>=8:
        if 1 <= dia <= 5:
            agente.programar("inicio",dia)
        if 2 <= dia <= 6:
            agente.programar("resumen",dia-1)
    if 1<=dia<=5 and instante.hour>=18:
        agente.supervisar(dia,cerrar=True)
    if (dia==5 and instante.hour>=18) or dia==6:
        agente.programar("cierre",5)


async def programador(agente):
    while True:
        try:
            await asyncio.to_thread(reloj,agente,datetime.now(ZONA))
        except Exception:
            LOG.exception("Fallo al revisar pendientes del reloj local")
        await asyncio.sleep(30)


class Telegram:
    def __init__(self, agente):
        self.agente = agente
        self.token = os.environ["TELEGRAM_BOT_TOKEN"]
        self.chats = {rol:int(chat) for rol,chat in json.loads(os.environ["TELEGRAM_CHATS"]).items()}
        if "supervisor" in self.chats:
            if "jefe" in self.chats:
                raise ValueError("Usa un solo chat de supervisión, jefe o supervisor.")
            self.chats["jefe"] = self.chats.pop("supervisor")
        if not self.token or not self.chats or any(c<=0 for c in self.chats.values()):
            raise ValueError("Configura el token y los chats privados de Telegram.")
        self.roles = {v:k for k,v in self.chats.items()}
        if len(self.roles)!=len(self.chats):
            raise ValueError("Asigna cada chat privado a un solo rol.")
        self.url = f"https://api.telegram.org/bot{self.token}/"

    async def procesar(self, client, evento):
        msg = evento.get("message",{})
        rol = self.roles.get(msg.get("chat",{}).get("id"))
        if not rol or msg["chat"].get("type")!="private":
            return
        texto = msg.get("text","").strip()
        clave = "tg:"+str(evento["update_id"])
        with self.agente.conexion() as con:
            if con.execute("SELECT 1 FROM eventos WHERE id=?",(clave,)).fetchone():
                return
        try:
            if texto.startswith("/liberar ") and rol in ("bodega","jefe"):
                self.agente.liberar(int(texto.split()[-1]),rol)
                respuesta = "Confirmación registrada."
            elif rol=="jefe" and texto=="/informe":
                datos = self.agente.estado(max(1,min(5,dia_obra())))
                respuesta = datos["supervisor"]["texto"] if datos["supervisor"] else "A la espera de reportes."
            elif rol in CAPATACES:
                dia = dia_obra()
                if not 1<=dia<=5:
                    raise ValueError("La jornada queda fuera del plan semanal.")
                if texto in ("/start","/tareas"):
                    asignadas = [t for t in self.agente.estado(dia)["tareas"] if t["capataz"]==rol]
                    respuesta = "\n".join(t["recinto"]+" · "+t["plan"]+" · "+t["especificacion"] for t in asignadas)
                    respuesta = respuesta or "Sin tareas para hoy."
                elif "voice" in msg:
                    if msg["voice"].get("file_size",0)>MAX_AUDIO:
                        raise ValueError("La nota excede los 12MB.")
                    res = await client.post(self.url+"getFile",json={"file_id":msg["voice"]["file_id"]})
                    res.raise_for_status()
                    path = res.json()["result"]["file_path"]
                    archivo = await client.get(f"https://api.telegram.org/file/bot{self.token}/{path}")
                    archivo.raise_for_status()
                    await asyncio.to_thread(voz,self.agente,archivo.content,"audio/ogg",rol,dia,clave)
                    return
                elif texto:
                    self.agente.registrar(Entrada(capataz=rol,dia=dia,evento=clave,texto=texto),
                                           origen="Telegram")
                    return
                else:
                    respuesta = "Envía una nota de voz o un mensaje de texto."
            else:
                respuesta = "Chat de "+rol+". Aquí llegarán los avisos de la obra."
        except (ImportError, OSError):
            respuesta = "No se pudo cargar la transcripción local. Envía un mensaje de texto."
        except (ValueError, RuntimeError) as exc:
            respuesta = str(exc)[:350]
        with self.agente.conexion(True) as con:
            self.agente.mensaje(con,"respuesta:"+clave,rol,respuesta)

    async def recibir(self, client):
        while True:
            try:
                with self.agente.conexion() as con:
                    offset = int(obtener(con,"offset",0))
                r = await client.post(self.url+"getUpdates",json={"offset":offset,"timeout":18,
                                      "allowed_updates":["message"]},timeout=30)
                r.raise_for_status()
                for evento in r.json()["result"]:
                    await self.procesar(client,evento)
                    with self.agente.conexion(True) as con:
                        guardar(con,"offset",evento["update_id"]+1)
            except (httpx.HTTPError, KeyError, ValueError):
                LOG.warning("Telegram no pudo recibir actualizaciones. Nuevo intento en 8s.")
                await asyncio.sleep(8)

    async def enviar(self,client):
        with self.agente.conexion(True) as con:
            con.execute("UPDATE mensajes SET estado='incierto' WHERE estado='enviando'")
        while True:
            with self.agente.conexion(True) as con:
                m = con.execute("SELECT * FROM mensajes WHERE estado='pendiente' ORDER BY id LIMIT 1").fetchone()
                if m:
                    con.execute("UPDATE mensajes SET estado='enviando' WHERE id=?",(m["id"],))
            if not m:
                await asyncio.sleep(1)
                continue
            destino, externo = self.chats.get(m["para"]), None
            estado = "sin chat"
            if destino:
                try:
                    # Nunca marcar un informe largo como enviado si solo se recibió una parte.
                    resto = m["texto"]
                    while resto:
                        corte = len(resto)
                        if corte>3400:
                            corte = resto.rfind("\n",0,3400)
                            if corte<1:
                                corte = 3400
                        parte,resto = resto[:corte],resto[corte:].lstrip("\n")
                        r = await client.post(self.url+"sendMessage",json={"chat_id":destino,"text":parte})
                        if r.is_success:
                            externo = r.json()["result"]["message_id"]
                            estado = "enviado"
                        elif r.status_code == 429 and externo is None:
                            await asyncio.sleep(r.json().get("parameters",{}).get("retry_after",10))
                            estado = "pendiente"
                            break
                        else:
                            estado = "incierto" if externo is not None else "rechazado"
                            break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    await asyncio.sleep(5)
                    estado = "pendiente" if externo is None else "incierto"
                except (httpx.HTTPError, KeyError, ValueError, TypeError):
                    estado = "incierto"
            with self.agente.conexion(True) as con:
                if estado=="pendiente" and m["clave"].startswith("informe:"):
                    dia = m["clave"].split(":")[1]
                    if con.execute("SELECT 1 FROM mensajes WHERE clave LIKE ? AND id>?",
                                   (f"informe:{dia}:%",m["id"])).fetchone():
                        estado = "cancelado"
                con.execute("UPDATE mensajes SET estado=?,externo=? WHERE id=?",(estado,externo,m["id"]))

    async def ejecutar(self):
        async with httpx.AsyncClient(timeout=20) as client:
            async with asyncio.TaskGroup() as grupo:
                grupo.create_task(self.recibir(client))
                grupo.create_task(self.enviar(client))
