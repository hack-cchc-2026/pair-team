import asyncio
import csv
import io
import logging
import time
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal

import httpx
from fastapi import FastAPI, Request, Query, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from PIL import Image
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from herramientas.muestras import ruta_muestras
from . import gemini
from .agente import Agente, recorrido
from .canal import Telegram, dia_obra, programador, voz, MAX_AUDIO
from .documento import informe_html
from .inspector import EntradaInspector
from .plan import BASE, Entrada, Revision, ESTADOS
from .vision import perspectiva
from .whatsapp import WhatsApp


def preparar_muestras(agente, ensayo):
    """Solo importa imágenes y lecturas del modelo actual para la misma captura."""
    for dia in (1,2):
        with agente.conexion() as con:
            visita = recorrido(con,dia)
        if not visita:
            agente.cargar(ruta_muestras()/f"dia{dia}.json", muestra=True)
    if not ensayo.is_file():
        return
    fuente = sqlite3.connect(ensayo.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        cache = fuente.execute("""SELECT dia,tarea,revision,datos,motor,vista
                                FROM observaciones WHERE motor=?""",(gemini.VISION,)).fetchall()
    finally:
        fuente.close()
    with agente.conexion(True) as con:
        for dato in cache:
            visita = recorrido(con,dato[0])
            if visita and visita["muestra"] and visita["revision"] == dato[2]:
                con.execute("INSERT OR IGNORE INTO observaciones VALUES(?,?,?,?,?,?)",dato)


def crear_app(*, whatsapp=None, muestras=False):
    demo = whatsapp is None and os.getenv("TESTIGO_DEMO","1")=="1"
    enlazado = whatsapp is None and os.getenv("TELEGRAM_ACTIVO")=="1"
    if demo and enlazado:
        raise ValueError("Usa TESTIGO_DEMO=0 y un directorio propio para los chats del bot.")
    if os.getenv("LUNES_OBRA") and date.fromisoformat(os.environ["LUNES_OBRA"]).weekday()!=0:
        raise ValueError("LUNES_OBRA debe corresponder a un lunes.")
    carpeta = BASE/os.getenv("TESTIGO_DIR", ".local")
    nombre = "ensayo" if demo else "obra"
    if whatsapp:
        nombre = "whatsapp" if muestras else "whatsapp-obra"
    agente = Agente(carpeta/nombre,enlazado,whatsapp=bool(whatsapp))
    if whatsapp and muestras:
        preparar_muestras(agente,carpeta/"ensayo"/"obra.sqlite3")
    agente.preparar(demo)
    bot = WhatsApp(agente,whatsapp) if whatsapp else Telegram(agente) if enlazado else None
    inspector = EntradaInspector(agente)
    error_vision = {}
    en_curso = set()
    anteriores = {}
    intentos = {}
    log = logging.getLogger("uvicorn.error")

    async def analizar(dia, piso=3, forzar=False):
        clave = (dia,piso)
        if clave in en_curso:
            if forzar:
                raise HTTPException(409,"El recorrido ya se está analizando.")
            return
        en_curso.add(clave)
        try:
            procesadas = await asyncio.to_thread(agente.analizar,dia,False,forzar,piso)
            error_vision.pop(clave,None)
            intentos.pop(clave,None)
            return procesadas
        except (httpx.HTTPError, RuntimeError, ValueError, OSError) as exc:
            motivo = str(exc) if isinstance(exc,RuntimeError) else "No se pudo analizar el recorrido."
            error_vision[clave] = f"Piso {piso}. {motivo}"
            n = intentos.get(clave,(0,0))[0]+1
            intentos[clave] = (n,time.monotonic()+min(300,15*2**min(n-1,5)))
            agente.supervisar(dia)
        finally:
            en_curso.discard(clave)

    async def actualizar_vision():
        if not os.getenv("GEMINI_API_KEY"):
            return
        with agente.conexion() as con:
            fuentes = con.execute("""SELECT dia,piso,json_extract(datos,'$.revision'),
                        json_extract(datos,'$.muestra') FROM recorridos ORDER BY dia DESC,piso""").fetchall()
        for dia,piso,revision,muestra in fuentes:
            if muestra and os.getenv("ANALIZAR_MUESTRAS")!="1":
                continue
            clave = (dia,piso)
            if anteriores.get(clave)!=revision:
                intentos.pop(clave,None)
                error_vision.pop(clave,None)
            elif clave not in intentos or intentos[clave][1]>time.monotonic():
                continue
            if clave in en_curso:
                continue
            await analizar(dia,piso)
            anteriores[clave] = revision

    async def actualizar_inspector():
        await asyncio.to_thread(inspector.revisar)

    async def vigilar(actualizar):
        while True:
            try:
                await actualizar()
            except Exception as exc:
                log.error("Se reintentará %s (%s)",actualizar.__name__,type(exc).__name__)
            await asyncio.sleep(6)

    @asynccontextmanager
    async def vida(app):
        procesos = [asyncio.create_task(programador(agente)),asyncio.create_task(vigilar(actualizar_inspector)),
                    asyncio.create_task(vigilar(actualizar_vision))]
        if bot:
            procesos.append(asyncio.create_task(bot.ejecutar()))
        try:
            yield
        finally:
            for p in procesos:
                p.cancel()
            await asyncio.gather(*procesos,return_exceptions=True)

    app = FastAPI(title="Testigo de Obra",lifespan=vida)
    app.state.agente = agente
    app.state.canal = bot
    app.state.inspector = inspector
    app.state.actualizar_vision = actualizar_vision
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","testserver"])

    @app.middleware("http")
    async def solo_local(request, call_next):
        if request.method=="POST" and request.headers.get("origin") not in (None, str(request.base_url).rstrip("/")):
            return JSONResponse({"detail":"Origen inválido"},status_code=403)
        return await call_next(request)

    @app.exception_handler(ValueError)
    async def datos_invalidos(request,exc):
        return JSONResponse({"detail":str(exc)[:450]},status_code=422)

    @app.get("/")
    def inicio():
        return FileResponse(BASE/"web/index.html",headers={"Cache-Control":"no-store"})

    @app.get("/api/estado")
    async def estado(dia:int|None=Query(None,ge=1,le=5)):
        dia = dia or max(1,min(5,dia_obra()))
        datos = await asyncio.to_thread(agente.estado,dia)
        if whatsapp:
            bot.mostrar(datos)
        canal = "WhatsApp" if whatsapp else "Telegram"
        errores = [texto for (d,p),texto in error_vision.items() if dia==d]
        return {**datos, "error_vision":" ".join(errores) or None,
                "analizando":any(d==dia for d,p in en_curso),
                "entrada":str(inspector.ruta),"errores_entrada":list(inspector.errores.values()),
                "calendario":bool(os.getenv("LUNES_OBRA")),
                "canal_supervisor":canal if bot and "jefe" in bot.chats else "Bandeja local"}

    @app.get("/evidencia/{archivo}")
    def foto(archivo:str):
        if not re.fullmatch(r"[a-f0-9]{64}\.(jpg|png)",archivo) or not (agente.fotos/archivo).is_file():
            raise HTTPException(404,"Imagen desconocida")
        return FileResponse(agente.fotos/archivo,headers={"Cache-Control":"private, max-age=86400"})

    @app.get("/api/vista/{archivo}")
    def vista(archivo:str,yaw:int=Query(0,ge=-360,le=360),pitch:int=Query(-10,ge=-90,le=90)):
        """Recorte en perspectiva de una captura, con el mismo encuadre que recibe el modelo."""
        if not re.fullmatch(r"[a-f0-9]{64}\.(jpg|png)",archivo) or not (agente.fotos/archivo).is_file():
            raise HTTPException(404,"Imagen desconocida")
        with Image.open(agente.fotos/archivo) as img:
            salida = io.BytesIO()
            perspectiva(img.convert("RGB"),yaw,pitch).save(salida,"JPEG",quality=88)
        return Response(salida.getvalue(),media_type="image/jpeg",headers={"Cache-Control":"private, max-age=86400"})

    @app.get("/informe")
    async def informe(dia:int|None=Query(None,ge=1,le=5)):
        dia = dia or max(1,min(5,dia_obra()))
        datos = await asyncio.to_thread(agente.estado,dia)
        return HTMLResponse(informe_html(datos),headers={"Cache-Control":"no-store"})

    @app.post("/api/reportes")
    def reportar(entrada:Entrada):
        return agente.registrar(entrada)

    @app.post("/api/voz")
    async def audio(request:Request,capataz:str,dia:int=Query(ge=1,le=5),evento:str|None=None):
        trozos = bytearray()
        async for trozo in request.stream():
            trozos.extend(trozo)
            if len(trozos)>MAX_AUDIO:
                raise HTTPException(413,"Audio de más de 12MB")
        mime = request.headers.get("content-type","").split(";")[0]
        try:
            return await asyncio.to_thread(voz,agente,bytes(trozos),mime,capataz,dia,evento or str(uuid.uuid4()))
        except (httpx.HTTPError,RuntimeError,ImportError,OSError) as exc:
            raise HTTPException(503,"No se pudo transcribir. Verifica el modelo y la conexión o escribe la nota.") from exc

    @app.post("/api/reportes/{numero}/revision")
    def corregir(numero:int,revision:Revision):
        return agente.revisar(numero,revision)

    @app.post("/api/bloqueos/{numero}/liberar")
    def liberar(numero:int,rol:Literal["bodega","jefe"]):
        return agente.liberar(numero,rol)

    @app.post("/api/bloqueos/{numero}/recordar")
    def recordar(numero:int):
        agente.recordar(numero)
        return {"ok":True}

    @app.post("/api/jornada/{accion}")
    def jornada(accion:Literal["inicio","resumen","cierre"],dia:int=Query(ge=1,le=5)):
        agente.programar(accion,dia)
        return {"ok":True}

    @app.post("/api/analizar")
    async def procesar(dia:int=Query(ge=1,le=5),piso:int=Query(3,ge=1,le=5)):
        if not os.getenv("GEMINI_API_KEY"):
            raise ValueError("Configura GEMINI_API_KEY para procesar panoramas externos.")
        procesadas = await analizar(dia,piso,True)
        if error_vision.get((dia,piso)):
            raise HTTPException(503,error_vision[(dia,piso)])
        return {"ok":True,"procesadas":procesadas}

    @app.get("/api/estado-pago.csv")
    def descargar(dia:int=Query(ge=1,le=5)):
        archivo = io.StringIO()
        tabla = csv.writer(archivo,delimiter=";")
        tabla.writerow(["Día","Subcontrato","Recinto","Partida","Declarado","Verificado","Estado","Evidencia","Diferencia o motivo"])
        for r in agente.estado(dia)["pago"]:
            campos=[r["dia"],r["subcontrato"],r["recinto"],r["nombre"],r["avance"],
                    r["verificado"] or "Por revisar",ESTADOS[r["estado"]],r["evidencia"] or "",r["motivo"]]
            tabla.writerow(["'"+s if s.lstrip().startswith(("=","+","-","@")) else s for s in map(str,campos)])
        return Response(archivo.getvalue().encode("utf-8-sig"),media_type="text/csv",
                        headers={"Content-Disposition":f'attachment; filename="estado_pago_dia_{dia}.csv"'})

    app.mount("/web",StaticFiles(directory=BASE/"web"),name="web")
    return app
