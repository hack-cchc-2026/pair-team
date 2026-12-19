import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from herramientas.muestras import ruta_muestras
from obra import gemini
from obra.agente import Agente, recorrido
from obra.canal import reloj, ZONA
from obra.plan import Entrada, Revision
from obra.reportes import interpretar
from obra.vision import inspeccionar_muestra, incierta, comparar
from obra.plan import TAREAS


@pytest.fixture
def agente(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    a = Agente(tmp_path)
    a.preparar(True)
    return a


def nota(texto="Nos faltó yeso cartón en el 302", id="evento1"):
    return Entrada(capataz="CAP-02", texto=texto, dia=2, evento=id)


def test_oficiales_y_cambio_de_evidencia(agente):
    filas = agente.estado(2)["reportes"]
    verdad = json.loads(Path(__file__).with_name("verdad.json").read_text())
    assert len(filas) == 3
    for caso in verdad:
        fila = next(r for r in filas if r["recinto"]==caso["recinto"])
        assert all(fila[k]==v for k,v in caso.items() if k!="caso")
        assert fila["evidencia"]
    assert agente.estado(2)["resumen"][0]["tarea"]=="T-302-01"
    placa = inspeccionar_muestra(ruta_muestras()/"placa.jpg","tabique_yeso_carton")
    # El dormitorio 302 pasa a verificado si cambiamos el paño visible.
    assert comparar(TAREAS["T-302-01"],"placa_instalada",placa)[0]=="verificada"
    assert comparar(TAREAS["T-302-01"],"placa_instalada",incierta("Vista tapada."))[0]=="no_verificable_por_imagen"


def test_historia_sin_declaracion_y_artefactos(agente):
    for dia in [1,2]:
        datos = agente.estado(dia)
        assert any(p["recinto"]=="P3-302-BAN" for p in datos["visita"]["capturas"])
        assert all(r["recinto"]!="P3-302-BAN" for r in datos["reportes"])
    res = agente.registrar(Entrada(capataz="CAP-04",dia=2,evento="e",texto="Artefactos instalados en el 301."))
    assert res["reporte"]["estado"]=="verificada"


def test_bodega_reintentos_y_reinicio(agente):
    with ThreadPoolExecutor(max_workers=3) as pool:
        respuestas = list(pool.map(agente.registrar,[nota()]*3))
    assert respuestas[0]==respuestas[1]==respuestas[2]
    agente.registrar(nota(id="otro"))
    agente = Agente(agente.ruta)
    datos = agente.estado(2)
    assert len(datos["bloqueos"])==1
    assert len([m for m in datos["mensajes"] if m["para"]=="bodega"])==1
    n = datos["bloqueos"][0]["id"]
    with pytest.raises(ValueError):
        agente.liberar(n,"jefe")
    agente.recordar(n)
    agente.liberar(n,"bodega")
    agente.liberar(n,"bodega")
    agente.recordar(n)
    datos = agente.estado(2)
    assert datos["bloqueos"][0]["recordatorios"]==1
    assert not any(d["tipo"]=="Bloqueo" for d in datos["resumen"])
    assert any(d["tipo"]=="Con diferencia" for d in datos["resumen"])
    with pytest.raises(ValueError):
        agente.registrar(nota("Terminamos los tabiques del 302"))


def test_revision_no_duplica_pago(agente):
    fila = next(f for f in agente.estado(2)["reportes"] if f["recinto"]=="P3-302-DOR")
    rev = Revision(rol="oficina",estado="verificada",observado="placa_instalada",
                   motivo="Confirmada en terreno después del recorrido",version=0)
    agente.revisar(fila["id"],rev)
    with pytest.raises(ValueError):
        agente.revisar(fila["id"],rev)
    agente.analizar(2,local=True,forzar=True)
    datos = agente.estado(2)
    actual = next(f for f in datos["pago"] if f["id"]==fila["id"])
    assert actual["estado"]=="verificada" and actual["version"]>0
    assert len(datos["pago"])==3
    assert not any(r["recinto"]=="P3-302-DOR" for r in datos["resumen"])


def test_voz_ambigua_negaciones_y_fuera_de_plan():
    assert interpretar(nota("No terminamos los tabiques del 302")).declarado=="incompleto"
    assert interpretar(nota("Terminamos los tabiques del trescientos dos")).declarado=="placa_instalada"
    assert interpretar(nota("Nos faltó personal")).causa=="mano_de_obra"
    assert interpretar(nota("Faltó el taladro")).causa=="equipos"
    with pytest.raises(ValueError):
        interpretar(nota("Terminamos los tabiques del 301"))
    with pytest.raises(ValueError):
        interpretar(nota("Queremos terminar los tabiques mañana"))
    with pytest.raises(ValueError):
        interpretar(Entrada(dia=1,capataz="CAP-04",texto="Terminamos todo",evento="x"))


def test_reloj_dispara_una_vez(agente, monkeypatch):
    monkeypatch.setenv("LUNES_OBRA","2026-12-14")
    for _ in range(2):
        reloj(agente, datetime(2026,12,16,8,0,tzinfo=ZONA))
        reloj(agente, datetime(2026,12,18,18,15,tzinfo=ZONA))
    msjs = agente.estado(2)["mensajes"]
    assert sum(m["clave"]=="resumen:2" for m in msjs)==1
    assert sum(m["clave"]=="cierre:5" for m in msjs)==1
    assert any("Dormitorio 302" in m["texto"] for m in msjs if m["clave"]=="resumen:2")


def test_orden_tardio_y_cache(tmp_path,monkeypatch):
    a = Agente(tmp_path)
    a.preparar(False)
    r = a.registrar(nota("Terminamos los tabiques del 302"))
    assert r["reporte"]["estado"]=="pendiente"
    a.cargar(ruta_muestras()/"dia2.json")
    monkeypatch.setenv("GEMINI_API_KEY","clave-simulada")
    llamadas = []

    def observar(t,fotos):
        llamadas.append(t["id"])
        assert len(fotos)==4
        return incierta("La pared está tapada.")

    monkeypatch.setattr(gemini,"observar",observar)
    assert a.analizar(2)==3
    assert a.analizar(2)==0
    assert len(llamadas)==3
    assert a.estado(2)["reportes"][0]["estado"]=="no_verificable_por_imagen"
    with a.conexion() as con:
        assert recorrido(con,2)["origen"]=="Posiciones de Blender"
