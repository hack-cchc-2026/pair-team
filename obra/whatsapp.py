"""Buzón de obra. Confirma el webhook tras guardar el evento y procesa en segundo plano."""
import asyncio
from datetime import datetime
import hashlib
import hmac
import json
import logging
import re
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import ValidationError

from .canal import ZONA, dia_obra, voz
from .meta import error_meta
from .plan import CAPATACES, Entrada

LOG = logging.getLogger("uvicorn.error")
VENTANA = 24*3600
ESTADOS = {"sent":"enviado", "delivered":"entregado", "read":"leído", "failed":"fallido"}
ORDEN = {"aceptado":0, "enviado":1, "fallido":2, "entregado":3, "leído":4}
ESQUEMA = """
CREATE TABLE IF NOT EXISTS wa_entrada(
 evento TEXT PRIMARY KEY, rol TEXT, contacto TEXT, dia INTEGER, datos TEXT,
 estado TEXT DEFAULT 'pendiente', intentos INTEGER DEFAULT 0, reintento INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS wa_contactos(
 rol TEXT PRIMARY KEY, contacto TEXT, ultimo INTEGER);
CREATE TABLE IF NOT EXISTS wa_bajas(contacto TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS wa_salida(
 mensaje INTEGER PRIMARY KEY, reintento INTEGER DEFAULT 0, intentos INTEGER DEFAULT 0, codigo INTEGER);
CREATE TABLE IF NOT EXISTS wa_estados(
 externo TEXT PRIMARY KEY, estado TEXT, fecha INTEGER);
CREATE INDEX IF NOT EXISTS wa_pendientes ON mensajes(estado,id);
CREATE INDEX IF NOT EXISTS wa_externo ON mensajes(externo);
"""


def huella(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


def objetos(valor):
    if isinstance(valor, list):
        yield from (x for x in valor if isinstance(x, dict))


class WhatsApp:
    def __init__(self, agente, config):
        self.agente = agente
        self.config = config
        self.chats = config.chats
        self.roles = {n:r for r,n in self.chats.items()}
        self.contactos = {r:huella(config.telefono+"|"+n) for r,n in self.chats.items()}
        with agente.conexion() as con:
            con.executescript(ESQUEMA)

    def recibir(self, carga):
        if not isinstance(carga, dict) or carga.get("object") != "whatsapp_business_account":
            return
        ahora = int(time.time())
        with self.agente.conexion(True) as con:
            for entrada in objetos(carga.get("entry")):
                if str(entrada.get("id")) != self.config.cuenta:
                    continue
                for cambio in objetos(entrada.get("changes")):
                    valor = cambio.get("value")
                    if cambio.get("field") != "messages" or not isinstance(valor, dict):
                        continue
                    meta = valor.get("metadata")
                    if not isinstance(meta, dict) or str(meta.get("phone_number_id")) != self.config.telefono:
                        continue
                    for msg in objetos(valor.get("messages")):
                        self._guardar(con, msg, ahora)
                    for evento in objetos(valor.get("statuses")):
                        self._estado(con, evento, ahora)
            con.execute("DELETE FROM wa_estados WHERE fecha < ?", (ahora-3600,))

    def _guardar(self, con, msg, ahora):
        roles = {self.roles[v] for k in ("from", "from_user_id", "from_parent_user_id")
                 if isinstance((v := msg.get(k)), str) and v in self.roles}
        if len(roles) != 1 or msg.get("group_id") or msg.get("type") in ("reaction", "system"):
            return
        rol = roles.pop()
        ident = msg.get("id")
        if not isinstance(ident, str) or not ident or len(ident)>512:
            return
        try:
            instante = int(msg.get("timestamp", ""))
        except (TypeError, ValueError, OverflowError):
            return
        if not ahora-VENTANA < instante <= ahora+300:
            return
        instante = min(ahora, instante)
        dia = dia_obra(datetime.fromtimestamp(instante, ZONA))
        contacto = self.contactos[rol]
        evento = "wa:"+huella(ident)
        datos = {"tipo":msg.get("type")}
        if datos["tipo"] == "text" and isinstance(msg.get("text"), dict):
            datos["texto"] = str(msg["text"].get("body") or "").strip()
        elif datos["tipo"] == "audio" and isinstance(msg.get("audio"), dict):
            datos["audio"] = {k:msg["audio"].get(k) for k in ("id","mime_type","sha256")}
        nuevo = con.execute("""INSERT OR IGNORE INTO wa_entrada(evento,rol,contacto,dia,datos)
                            VALUES (?,?,?,?,?)""", (evento,rol,contacto,dia,json.dumps(datos)))
        if nuevo.rowcount:
            comando = datos.get("texto","").lower().strip()
            if comando in ("baja","stop","detener"):
                con.execute("INSERT OR IGNORE INTO wa_bajas VALUES(?)", (contacto,))
                con.execute("DELETE FROM wa_contactos WHERE rol=?", (rol,))
                con.execute("UPDATE mensajes SET estado='cancelado' WHERE estado='pendiente' AND para=?", (rol,))
            elif comando in ("activar","start"):
                con.execute("DELETE FROM wa_bajas WHERE contacto=?", (contacto,))
            if con.execute("SELECT 1 FROM wa_bajas WHERE contacto=?", (contacto,)).fetchone():
                con.execute("UPDATE wa_entrada SET estado='omitido',datos='{}' WHERE evento=?", (evento,))
                return
            con.execute("""INSERT INTO wa_contactos VALUES (?,?,?) ON CONFLICT(rol) DO UPDATE SET
                           ultimo=CASE WHEN contacto=excluded.contacto THEN max(ultimo,excluded.ultimo)
                           ELSE excluded.ultimo END, contacto=excluded.contacto""", (rol,contacto,instante))
            LOG.info("WhatsApp recibió %s de %s.", datos["tipo"], rol)

    def _estado(self, con, evento, ahora):
        externo = evento.get("id")
        nuevo = ESTADOS.get(str(evento.get("status")))
        if not isinstance(externo, str) or not nuevo:
            return
        fila = con.execute("SELECT estado,para FROM mensajes WHERE externo=?", (externo,)).fetchone()
        if fila:
            if ORDEN[nuevo] > ORDEN.get(fila["estado"], -1):
                con.execute("UPDATE mensajes SET estado=? WHERE externo=?", (nuevo,externo))
                LOG.info("WhatsApp %s para %s.", nuevo, fila["para"])
        elif con.execute("SELECT 1 FROM mensajes WHERE estado='enviando'").fetchone():
            # El callback de Meta podría adelantarse a la respuesta del POST.
            previa = con.execute("SELECT estado FROM wa_estados WHERE externo=?", (externo,)).fetchone()
            if not previa or ORDEN[nuevo] > ORDEN[previa[0]]:
                con.execute("INSERT OR REPLACE INTO wa_estados VALUES (?,?,?)", (externo,nuevo,ahora))

    def abiertos(self, con):
        filas = con.execute("SELECT * FROM wa_contactos WHERE ultimo > ?", (time.time()-VENTANA+5,))
        return {r["rol"] for r in filas if self.contactos.get(r["rol"])==r["contacto"]}

    def bajas(self, con):
        suspendidos = {r[0] for r in con.execute("SELECT contacto FROM wa_bajas")}
        return {rol for rol,contacto in self.contactos.items() if contacto in suspendidos}

    def mostrar(self, datos):
        with self.agente.conexion() as con:
            abiertos = self.abiertos(con)
            bajas = self.bajas(con)
            errores = dict(con.execute("SELECT mensaje,codigo FROM wa_salida WHERE codigo IS NOT NULL"))
        for m in [datos.get("supervisor"), *datos["mensajes"]]:
            if not m:
                continue
            if m["estado"] == "pendiente":
                if m["para"] not in self.chats:
                    m["estado"] = "sin contacto"
                elif m["para"] in bajas:
                    m["estado"] = "avisos desactivados"
                elif m["para"] not in abiertos and not self.config.plantilla(m):
                    m["estado"] = "esperando contacto"
                elif errores.get(m["id"]) in (190,401):
                    m["estado"] = "renovar token"
            m.pop("externo",None)
        datos["whatsapp_abiertos"] = sorted(abiertos)

    async def interpretar(self, cliente, fila):
        rol, dia, evento = fila["rol"], fila["dia"], fila["evento"]
        datos = json.loads(fila["datos"])
        texto = datos.get("texto", "")
        comando = texto.lower().lstrip("/").rstrip("!. ")
        with self.agente.conexion() as con:
            if con.execute("SELECT 1 FROM eventos WHERE id=?", (evento,)).fetchone():
                return
            if rol in self.bajas(con):
                return
        if self.contactos.get(rol) != fila["contacto"]:
            return
        if re.fullmatch(r"liberar\s+#?[0-9]{1,9}", comando):
            numero = int(comando.split()[-1].lstrip("#"))
            self.agente.liberar(numero,rol)
            return f"Bloqueo #{numero} liberado. La cuadrilla recibirá el aviso."
        if rol in CAPATACES:
            if not 1<=dia<=5:
                return "La jornada queda fuera de la semana planificada."
            if comando in ("hola","inicio","start","activar","tareas","checklist","buenos días","buenas"):
                self.agente.programar("inicio",dia)
                with self.agente.conexion() as con:
                    lista = con.execute("SELECT * FROM mensajes WHERE clave=?",
                                        (f"checklist:{dia}:{rol}",)).fetchone()
                if not lista:
                    return "No tienes tareas asignadas para hoy."
                if lista["estado"] in ("pendiente","enviando"):
                    return
                if comando in ("tareas","checklist"):
                    return lista["texto"]
                return "Recibiré tus notas de voz. Escribe tareas para repetir el checklist."
            if datos.get("audio"):
                audio, mime = await self.config.audio(cliente,datos["audio"])
                await asyncio.to_thread(voz,self.agente,audio,mime,rol,dia,evento)
            elif texto:
                entrada = Entrada(capataz=rol,dia=dia,texto=texto,evento=evento)
                await asyncio.to_thread(self.agente.registrar,entrada,origen="WhatsApp")
            else:
                return "Envía un audio o texto con el recinto y lo realizado o pendiente."
            return
        if rol == "jefe":
            corte = self.agente.estado(max(1,min(5,dia)))["supervisor"]
            if corte and corte["estado"] in ("pendiente","enviando"):
                return
            if corte and comando in ("informe","resumen"):
                return corte["texto"]
            return "Supervisión activada. Recibirás el informe cuando cambie el avance. Escribe informe para consultarlo."
        if rol == "bodega":
            return "Bodega conectada. Confirma cada material disponible escribiendo liberar y el número del bloqueo."
        return "Conectado como "+rol+". Aquí llegarán los avisos de la obra."

    async def procesar(self, cliente):
        with self.agente.conexion() as con:
            # No aplicar una nota antigua tras una corrección del mismo capataz.
            fila = con.execute("""SELECT * FROM wa_entrada WHERE estado='pendiente'
                               AND reintento<=? AND rowid IN (SELECT min(rowid) FROM wa_entrada
                               WHERE estado='pendiente' GROUP BY rol)
                               ORDER BY rowid LIMIT 1""", (time.time(),)).fetchone()
        if not fila:
            return False
        estado, proximo, respuesta = "listo", 0, None
        try:
            respuesta = await self.interpretar(cliente, fila)
        except (httpx.HTTPError, RuntimeError, OSError) as exc:
            LOG.warning("No se completó la nota de %s (%s).",fila["rol"],type(exc).__name__)
            if fila["intentos"] < 3:
                estado, proximo = "pendiente", int(time.time())+10*3**fila["intentos"]
            else:
                estado = "error"
                respuesta = "No pude procesar tu nota de voz. Envía por texto el recinto y lo realizado."
        except (ValidationError, KeyError, TypeError, ImportError):
            estado = "error"
            respuesta = "No pude validar la nota. Envía un texto con el recinto y el avance."
        except ValueError as exc:
            estado = "error"
            respuesta = str(exc)[:300]
        with self.agente.conexion(True) as con:
            if respuesta:
                self.agente.mensaje(con,"respuesta:"+fila["evento"],fila["rol"],respuesta)
            con.execute("""UPDATE wa_entrada SET estado=?,reintento=?,intentos=intentos+1,
                        datos=CASE WHEN ?='pendiente' THEN datos ELSE '{}' END WHERE evento=?""",
                        (estado,proximo,estado,fila["evento"]))
        return True

    def _siguiente(self):
        with self.agente.conexion(True) as con:
            abiertos = self.abiertos(con)
            bajas = self.bajas(con)
            if not abiertos and not self.config.plantillas:
                return
            filas = con.execute("""SELECT m.*,coalesce(s.intentos,0) AS intentos FROM mensajes m
                     LEFT JOIN wa_salida s ON s.mensaje=m.id WHERE m.estado='pendiente'
                     AND coalesce(s.reintento,0)<=? ORDER BY m.id""", (time.time(),))
            for fila in filas:
                if fila["para"] in bajas:
                    continue
                plantilla = None if fila["para"] in abiertos else self.config.plantilla(fila)
                if fila["para"] in abiertos or plantilla:
                    con.execute("UPDATE mensajes SET estado='enviando' WHERE id=?", (fila["id"],))
                    return fila, plantilla

    async def enviar(self, cliente):
        siguiente = self._siguiente()
        if not siguiente:
            return False
        fila, plantilla = siguiente
        rol, ident = fila["para"], fila["id"]
        externo, codigo, estado = None, None, "incierto"
        try:
            respuesta = await self.config.texto(cliente,rol,fila["texto"],plantilla)
            if respuesta.is_success:
                mid = respuesta.json()["messages"][0]["id"]
                if isinstance(mid,str) and mid:
                    externo, estado = mid, "aceptado"
            else:
                codigo = error_meta(respuesta)
                if codigo==131047 and plantilla:
                    estado = "rechazado"
                elif codigo in (190,401,131047,130429,131056) or respuesta.status_code in (401,429):
                    estado = "pendiente"
                elif respuesta.status_code < 500:
                    estado = "rechazado"
                LOG.warning("Meta rechazó el envío a %s. Código %s.",rol,codigo)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            estado = "pendiente"
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            # Si se perdió la respuesta, repetir el POST podría duplicar el informe.
            LOG.warning("No se pudo confirmar el envío a %s.",rol)
        with self.agente.conexion(True) as con:
            if codigo == 131047:
                con.execute("DELETE FROM wa_contactos WHERE rol=?", (rol,))
            if externo:
                previo = con.execute("SELECT estado FROM wa_estados WHERE externo=?", (externo,)).fetchone()
                if previo:
                    estado = previo[0]
                    con.execute("DELETE FROM wa_estados WHERE externo=?", (externo,))
            if estado=="pendiente" and fila["clave"].startswith("informe:"):
                dia = fila["clave"].split(":")[1]
                if con.execute("SELECT 1 FROM mensajes WHERE id>? AND clave LIKE ?",
                               (ident,f"informe:{dia}:%")).fetchone():
                    estado = "cancelado"
            if estado == "pendiente":
                espera = 0 if codigo == 131047 else min(300,10*2**min(fila["intentos"],5))
                con.execute("INSERT OR REPLACE INTO wa_salida VALUES (?,?,?,?)",
                            (ident,int(time.time())+espera,fila["intentos"]+1,codigo))
            else:
                con.execute("DELETE FROM wa_salida WHERE mensaje=?", (ident,))
            con.execute("UPDATE mensajes SET estado=?,externo=? WHERE id=?", (estado,externo,ident))
        LOG.info("WhatsApp %s para %s.",estado,rol)
        return True

    async def ejecutar(self):
        with self.agente.conexion(True) as con:
            con.execute("UPDATE mensajes SET estado='incierto' WHERE estado='enviando'")
            con.execute("UPDATE wa_salida SET reintento=0 WHERE codigo IN (190,401)")
        async def ciclo(operacion, cliente):
            while True:
                try:
                    activo = await operacion(cliente)
                    if activo:
                        continue
                except Exception as exc:
                    LOG.error("Se reintentará %s de WhatsApp (%s).",operacion.__name__,type(exc).__name__)
                    await asyncio.sleep(3)
                await asyncio.sleep(.5)
        async with httpx.AsyncClient(timeout=35, follow_redirects=False) as cliente:
            await asyncio.gather(ciclo(self.procesar, cliente), ciclo(self.enviar, cliente))


RUTA = "/webhook/whatsapp"


def crear_webhook(canal):
    """Aplicación pública mínima. Nunca monta el visor, las imágenes ni la API de obra."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @app.get(RUTA)
    async def verificar(request: Request):
        q = request.query_params
        if (q.get("hub.mode") != "subscribe" or not q.get("hub.challenge")
                or not hmac.compare_digest(q.get("hub.verify_token","").encode(),
                                           canal.config.verificar.encode())):
            return Response(status_code=403)
        return PlainTextResponse(q["hub.challenge"], headers={"Cache-Control":"no-store"})

    @app.post(RUTA)
    async def evento(request: Request):
        firma = request.headers.get("x-hub-signature-256","")
        if not re.fullmatch("sha256=[a-f0-9]{64}",firma):
            return Response(status_code=403)
        bruto = bytearray()
        async for bloque in request.stream():
            if len(bruto)+len(bloque) > 3*1024*1024:
                return Response(status_code=413)
            bruto.extend(bloque)
        esperada = hmac.new(canal.config.secreto.encode(),bruto,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(esperada, firma[7:]):
            return Response(status_code=403)
        try:
            datos = json.loads(bruto)
        except (ValueError, RecursionError):
            return Response(status_code=400)
        await asyncio.to_thread(canal.recibir,datos)
        return Response(status_code=200)

    return app
