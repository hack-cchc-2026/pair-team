"""Pruebas del flujo autónomo. No requieren Internet, claves ni datos privados."""
import asyncio
import json
import shutil
from datetime import datetime

import httpx
import pytest

from herramientas.muestras import ruta_muestras
from obra import gemini
from obra.agente import Agente
from obra.api import crear_app
from obra.canal import Telegram, ZONA, reloj, voz
from obra.inspector import EntradaInspector
from obra.plan import Declaracion, Entrada, Observacion, Revision


@pytest.fixture(autouse=True)
def aislado(monkeypatch,tmp_path):
    for k in ["GEMINI_API_KEY","WHISPER_DIR","LUNES_OBRA","TELEGRAM_BOT_TOKEN","TELEGRAM_CHATS"]:
        monkeypatch.delenv(k,raising=False)
    monkeypatch.setenv("TELEGRAM_ACTIVO","0")
    monkeypatch.setenv("TESTIGO_DIR",str(tmp_path))
    monkeypatch.setenv("TESTIGO_DEMO","0")
    monkeypatch.setenv("TESTIGO_DIA","2")


def entrada(texto,evento="n1"):
    return Entrada(dia=2,capataz="CAP-02",evento=evento,texto=texto)


def informes(agente,dia=2):
    return [m for m in agente.estado(dia)["mensajes"] if m["clave"].startswith(f"informe:{dia}:")]


def visita(padre,dia=2,piso=3):
    destino=padre/f"dia{dia}_p{piso}"
    destino.mkdir()
    data=json.loads((ruta_muestras()/f"dia{dia}.json").read_text())
    if piso!=3:
        dato=data["planta"]["recintos"]["P3-301-EST"]
        recinto=f"P{piso}-{piso}01-EST"
        data["planta"]["recintos"]={recinto:dato}
        data["capturas"]=[dict(data["capturas"][1],recinto=recinto)]
    for p in data["capturas"]:
        shutil.copyfile(ruta_muestras()/p["archivo"],destino/p["archivo"])
    archivo=destino/"visita.json"
    archivo.write_text(json.dumps(data))
    return archivo


def test_reporte_veraz_pero_atrasado_y_correccion(tmp_path):
    a=Agente(tmp_path)
    a.preparar(True)
    assert len(informes(a))==1
    r=a.registrar(entrada("En el 302 solo la estructura."))
    assert r["reporte"]["estado"]=="verificada"
    datos=a.estado(2)
    assert datos["resumen"][0]["tipo"]=="Meta pendiente"
    assert datos["tareas"][1]["plan"]=="Meta pendiente"
    assert "Pintura · día 3" in datos["supervisor"]["texto"]
    assert datos["supervisor"]["estado"]=="local"
    a.registrar(entrada("En el 302 solo la estructura."))
    a.supervisar(2)
    assert len(informes(a))==2
    a.registrar(entrada("Terminamos los tabiques del 302","n2"))
    actualizado=a.estado(2)["reportes"][0]
    assert "Con diferencia" in informes(a)[0]["texto"]
    a.revisar(actualizado["id"],Revision(rol="jefe",estado="verificada",version=0,
              observado="placa_instalada",motivo="Confirmado en terreno"))
    assert "Con diferencia" not in informes(a)[0]["texto"]
    assert a.estado(2)["tareas"][1]["plan"]=="Cumplida"


def test_una_voz_varias_tareas_una_sola_notificacion(tmp_path,monkeypatch):
    a=Agente(tmp_path)
    a.preparar(False)
    monkeypatch.setenv("GEMINI_API_KEY","prueba")
    def audio(modelo,partes,esquema):
        assert partes[1]["inlineData"]["mimeType"]=="audio/ogg"
        assert "T-101" in partes[0]["text"] and "T-201" not in partes[0]["text"]
        assert esquema["properties"]["tareas"]["type"]=="ARRAY"
        return {"texto_original":"Ventanas listas en el 101. No empezamos las instalaciones del 302 por falta de tuberías.",
                "tareas":[{"tarea_id":"T-101","declarado":"ventana_instalada","causa":"","material":""},
                          {"tarea_id":"T-302-I","declarado":"no_iniciado","causa":"materiales","material":"tuberías"}]}
    monkeypatch.setattr(gemini,"generar",audio)
    salida=voz(a,b"audio","audio/ogg","CAP-04",1,"audio1")
    assert len(salida["items"])==2
    datos=a.estado(1)
    assert len(datos["reportes"])==2 and len(datos["bloqueos"])==1
    assert len(informes(a,1))==1
    assert "Tuberías" in datos["supervisor"]["texto"]
    assert len([m for m in datos["mensajes"] if m["para"]=="inspector"])==2
    assert any(m["para"]=="bodega" for m in datos["mensajes"])
    # Una nota con una tarea ajena no puede guardar declaraciones parciales.
    with pytest.raises(ValueError):
        a.registrar(entrada("Reporte de dos dormitorios"),[
            Declaracion(tarea_id="T-302-01",declarado="placa_instalada"),
            Declaracion(tarea_id="T-301-01",declarado="placa_instalada")])
    assert not a.estado(2)["reportes"] and not informes(a)
    with pytest.raises(ValueError):
        a.registrar(entrada("Declaración duplicada"),[Declaracion(tarea_id="T-302-01",declarado="solo_estructura")]*2)


@pytest.mark.parametrize("primero_voz",[True,False])
def test_inspector_reintento_y_dos_ordenes(primero_voz,monkeypatch):
    app=crear_app()
    a=app.state.agente
    inspector=app.state.inspector
    monkeypatch.setenv("GEMINI_API_KEY","prueba")
    llamadas=[]
    def ver(t,fotos):
        llamadas.append(t["id"])
        assert len(fotos)==4
        return Observacion(observado="solo_estructura",suficiente=True,motivo="Se ven perfiles expuestos.",vista=1)
    monkeypatch.setattr(gemini,"observar",ver)
    if primero_voz:
        a.registrar(entrada("Terminamos los tabiques del 302"))
        assert "Pendiente de evidencia" in informes(a)[0]["texto"]
    archivo=visita(inspector.ruta)
    inspector.revisar()
    asyncio.run(app.state.actualizar_vision())
    if not primero_voz:
        assert not informes(a)
        a.registrar(entrada("Terminamos los tabiques del 302"))
    msg=informes(a)[0]
    assert msg["para"]=="jefe" and "Con diferencia" in msg["texto"]
    for frase in ["Dormitorio 302","Pablo Soto","Placa instalada","Solo estructura","0005","Pintura","Revisar"]:
        assert frase in msg["texto"]
    assert len(llamadas)==3
    inspector.revisar()
    archivo.touch()
    inspector.revisar()
    asyncio.run(app.state.actualizar_vision())
    a.preparar(False)
    assert informes(a)[0]["id"]==msg["id"] and len(llamadas)==3
    archivo.write_text("{")
    inspector.revisar()
    assert inspector.errores and a.estado(2)["reportes"][0]["estado"]=="con_diferencia"


def test_pisos_independientes_mismo_dia(tmp_path):
    a=Agente(tmp_path)
    i=EntradaInspector(a)
    visita(i.ruta,1,1)
    visita(i.ruta,1,3)
    i.revisar()
    assert set(a.estado(1)["pisos"])=={1,3}
    a.registrar(Entrada(dia=1,capataz="CAP-04",evento="ventana",texto="Ventana instalada en el 101"))
    assert a.estado(1)["reportes"][0]["evidencia"]=="0001"
    assert a.estado(1)["reportes"][0]["estado"]=="pendiente"
    assert a.estado(1)["visita"]["piso"]==3


def test_cierre_detecta_silencios_y_reinicio(tmp_path,monkeypatch):
    a=Agente(tmp_path)
    a.preparar(True)
    monkeypatch.setenv("LUNES_OBRA","2026-12-14")
    for hora in (8,17):
        reloj(a,datetime(2026,12,15,hora,0,tzinfo=ZONA))
        assert not any(r["tipo"]=="Sin reporte" for r in a.estado(2)["resumen"])
    for _ in range(2):
        a=Agente(tmp_path)
        reloj(a,datetime(2026,12,15,18,0,tzinfo=ZONA))
    d=a.estado(2)
    assert sum(r["tipo"]=="Sin reporte" for r in d["resumen"])==1
    assert sum(m["clave"]=="faltante:T-301-A" for m in d["mensajes"])==1
    assert "Luis Pérez" in d["supervisor"]["texto"]
    a.registrar(Entrada(dia=2,capataz="CAP-04",evento="artefactos",texto="Artefactos instalados en el 301"))
    assert "Sin reporte" not in a.estado(2)["supervisor"]["texto"]


def test_bot_entrega_a_supervisor_sin_red(tmp_path,monkeypatch):
    a=Agente(tmp_path,telegram=True)
    a.preparar(False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN","prueba")
    monkeypatch.setenv("TELEGRAM_CHATS",'{"supervisor":1234}')
    bot=Telegram(a)
    a.registrar(entrada("Terminamos los tabiques del 302"))
    a.registrar(entrada("Faltó yeso cartón en el 302","n2"))
    assert informes(a)[1]["estado"]=="cancelado"
    solicitudes=[]
    async def ejecutar():
        notificado=asyncio.Event()
        def recibir(request):
            solicitudes.append(json.loads(request.content))
            notificado.set()
            return httpx.Response(200,json={"ok":True,"result":{"message_id":43}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(recibir)) as cliente:
            envio=asyncio.create_task(bot.enviar(cliente))
            await asyncio.wait_for(notificado.wait(),timeout=3)
            envio.cancel()
            await asyncio.gather(envio,return_exceptions=True)
    asyncio.run(ejecutar())
    assert [e["chat_id"] for e in solicitudes]==[1234]
    assert "Yeso cartón" in solicitudes[0]["text"]
    assert informes(a)[0]["estado"]=="enviado" and informes(a)[0]["externo"]==43


def test_checklist_por_capataz_y_aviso_de_cierre(tmp_path):
    a=Agente(tmp_path)
    for _ in range(2):
        a.programar("inicio",1)
    m=[m for m in a.estado(1)["mensajes"] if m["para"]=="CAP-04"]
    assert len(m)==1 and "Estar 101" in m[0]["texto"] and "Baño 302" in m[0]["texto"]
    r=a.registrar(entrada("No empezamos el tabique del 302. Faltó yeso cartón."))
    assert r["reporte"]["declarado"]=="no_iniciado"
    a.liberar(r["bloqueo"]["id"],"bodega")
    assert "Bloqueos liberados" in informes(a)[0]["texto"]
    assert a.estado(2)["tareas"][1]["plan"]=="Meta pendiente"


def test_reintento_vision_no_reutiliza_resultado_anterior(monkeypatch):
    app=crear_app()
    a=app.state.agente
    i=app.state.inspector
    visita(i.ruta)
    i.revisar()
    a.registrar(entrada("Terminamos los tabiques del 302"))
    monkeypatch.setenv("GEMINI_API_KEY","prueba")
    fallos=[]
    def ver(t,fotos):
        if not fallos:
            fallos.append(True)
            raise httpx.ConnectError("conexión interrumpida")
        return Observacion(observado="solo_estructura",suficiente=True,motivo="Estructura sin placas",vista=0)
    monkeypatch.setattr(gemini,"observar",ver)
    asyncio.run(app.state.actualizar_vision())
    assert a.estado(2)["reportes"][0]["estado"]=="pendiente"
    from obra import api
    class Reloj:
        @staticmethod
        def monotonic():
            return float("inf")
    monkeypatch.setattr(api,"time",Reloj)
    asyncio.run(app.state.actualizar_vision())
    assert "Con diferencia" in informes(a)[0]["texto"]
