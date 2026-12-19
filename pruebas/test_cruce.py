"""Contraste de programa, capataz y cámara, informe de texto y documento imprimible."""
import asyncio

import httpx
import pytest

from obra.agente import Agente
from obra.api import crear_app
from obra.documento import conclusion, informe_html
from obra.plan import Entrada, TAREAS
from obra.supervision import cruce, indicadores


@pytest.fixture(autouse=True)
def aislado(monkeypatch, tmp_path):
    for k in ["GEMINI_API_KEY", "WHISPER_DIR", "LUNES_OBRA", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHATS"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TELEGRAM_ACTIVO", "0")
    monkeypatch.setenv("TESTIGO_DIR", str(tmp_path))
    monkeypatch.setenv("TESTIGO_DEMO", "1")
    monkeypatch.setenv("TESTIGO_DIA", "2")


def fila(tarea, declarado, estado, visto=None, **extra):
    base = dict(tarea=tarea, declarado=declarado, estado=estado, vista_texto=visto, observado=None,
                version=0, revisiones=[])
    return {**base, **extra}


@pytest.mark.parametrize("declarado,estado,visto,codigo", [
    ("placa_instalada", "verificada", "Placa instalada", "conforme"),
    ("placa_instalada", "con_diferencia", "Solo estructura metálica", "discrepancia"),
    ("placa_instalada", "no_verificable_por_imagen", None, "sin_verificacion"),
    ("placa_instalada", "pendiente", None, "evidencia_pendiente"),
    ("solo_estructura", "verificada", "Solo estructura metálica", "avance_inferior"),
    ("no_iniciado", "no_verificable_por_imagen", None, "avance_inferior"),
])
def test_veredicto_de_las_tres_fuentes(declarado, estado, visto, codigo):
    t = TAREAS["T-302-01"]
    c = cruce(t, fila("T-302-01", declarado, estado, visto))
    assert c["codigo"] == codigo
    assert c["programa"] == "Placa instalada"
    assert "Placa instalada" in c["lectura"] or codigo == "avance_inferior"


def test_sin_reporte_y_revision_humana():
    t = TAREAS["T-302-01"]
    assert cruce(t, None)["codigo"] == "sin_reporte"
    r = fila("T-302-01", "placa_instalada", "verificada", "Placa instalada",
             version=3, observado="placa_instalada", revisiones=[{"rol": "oficina"}])
    c = cruce(t, r)
    assert c["codigo"] == "conforme" and "oficina técnica" in c["lectura"]


def test_ppc_declarado_y_verificado(tmp_path):
    a = Agente(tmp_path)
    a.preparar(True)
    ind = a.estado(2)["indicadores"]
    # Cuatro tareas, tres declaradas cumplidas y solo el tabique del 301 respaldado por la cámara.
    assert (ind["programadas"], ind["reportadas"]) == (4, 3)
    assert (ind["ppc_declarado"], ind["ppc_verificado"]) == (75, 25)
    assert (ind["conformes"], ind["discrepancias"], ind["sin_verificacion"], ind["sin_reporte"]) == (1, 1, 1, 1)
    assert indicadores(2, [], [])["ppc_declarado"] == 0


def test_informe_de_texto_estructurado(tmp_path):
    a = Agente(tmp_path)
    a.preparar(True)
    a.registrar(Entrada(capataz="CAP-02", dia=2, evento="b", texto="Nos faltó yeso cartón en el 302"))
    texto = a.estado(2)["supervisor"]["texto"]
    orden = ["Informe de avance diario", "Resumen de la jornada", "PPC declarado: 75% · PPC verificado: 25%",
             "Restricciones abiertas: 1", "Bloqueo", "Programa: Placa instalada", "Capataz (Pablo Soto)",
             "Registro 360° (#0005): Solo estructura metálica", "Veredicto: Discrepancia declarado / observado",
             "Conformes (meta cumplida y verificada)", "No modifica el programa"]
    posiciones = [texto.index(x) for x in orden]
    assert posiciones == sorted(posiciones)
    assert len(texto) < 4096


def test_documento_html_completo_y_escapado(tmp_path):
    a = Agente(tmp_path)
    a.preparar(True)
    a.registrar(Entrada(capataz="CAP-02", dia=2, evento="x", texto="Faltó yeso cartón <script>alert(1)</script>"))
    html = informe_html(a.estado(2))
    for seccion in ["1. Identificación", "2. Resumen ejecutivo", "3. Contraste programa", "4. Desviaciones",
                    "5. Restricciones", "6. Evidencia fotográfica", "7. Correcciones", "8. Alcance y criterios",
                    "Discrepancia declarado / observado", "Causa de no cumplimiento", "Revisado: ITO u oficina técnica"]:
        assert seccion in html
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    assert "/api/vista/" in html


def test_conclusion_concuerda_en_numero():
    base = dict(programadas=4, reportadas=4, ppc_declarado=100, ppc_verificado=100, conformes=4, avance_inferior=0,
                discrepancias=0, sin_verificacion=0, evidencia_pendiente=0, sin_reporte=0, restricciones=0)
    assert "No se detectan desviaciones" in conclusion(base)
    assert "4 cuentan con declaración" in conclusion(base)
    uno_solo = conclusion({**base, "reportadas": 1, "restricciones": 1})
    assert "1 cuenta con declaración" in uno_solo and "1 restricción abierta pendiente de levantamiento" in uno_solo
    assert "2 restricciones abiertas pendientes" in conclusion({**base, "restricciones": 2})
    uno = conclusion({**base, "sin_verificacion": 1, "sin_reporte": 1})
    assert "1 tarea declarada como cumplida no puede" in uno and "1 tarea no cuenta" in uno
    varias = conclusion({**base, "sin_verificacion": 2, "sin_reporte": 3})
    assert "2 tareas declaradas como cumplidas no pueden" in varias and "3 tareas no cuentan" in varias


def test_endpoints_del_documento_y_la_vista():
    app = crear_app()

    async def flujo():
        transporte = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transporte, base_url="http://127.0.0.1") as c:
            pagina = await c.get("/informe?dia=2")
            assert pagina.status_code == 200 and "Informe de Avance Diario de Obra" in pagina.text
            assert (await c.get("/informe?dia=9")).status_code == 422
            estado = (await c.get("/api/estado?dia=2")).json()
            imagen = await c.get(f"/api/vista/{estado['visita']['capturas'][0]['archivo']}?yaw=90")
            assert imagen.status_code == 200 and imagen.headers["content-type"] == "image/jpeg"
            assert (await c.get("/api/vista/..%2Fobra.sqlite3")).status_code == 404
            assert (await c.get(f"/api/vista/{'0'*64}.jpg")).status_code == 404

    asyncio.run(flujo())
