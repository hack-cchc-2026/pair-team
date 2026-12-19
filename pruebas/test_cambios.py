"""Cambios al programa (ESPEC §8): propone el agente, decide una persona, y se refleja en cuatro lugares.

Nunca se escribe en un sistema externo: el paquete se exporta en CSV (Excel) y XML de MS Project (MSPDI).
"""
import xml.etree.ElementTree as ET

import pytest

from agente import cambios, demo
from agente.db import abrir

NS = "{http://schemas.microsoft.com/project}"


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def test_reserva_de_la_bolsa_aceptada_se_refleja_en_cuatro_lugares(obra):
    cid = cambios.proponer_reserva(obra, "T-017")
    f = obra.execute("SELECT * FROM cambios_programa WHERE id=?", (cid,)).fetchone()
    assert (f["tarea_id"], f["campo"], f["estado"], f["decide_rol"]) == ("TR-05", "alta", "propuesto", "capataz")
    r = cambios.aceptar(obra, cid, "PER-CAP-CIE")
    assert r["reflejado_en"] == ["plan_de_manana", "registro_last_planner", "bitacora", "cambios_programa"]
    # 1. plan de Cancha Lista: TR-05 entra al miércoles de la cuadrilla de cielos
    t = obra.execute("SELECT * FROM tareas WHERE id='TR-05'").fetchone()
    assert (t["fecha_inicio"], t["cuadrilla_id"], t["estado"]) == ("2026-12-16", "CUA-CIE", "liberada")
    # 2. registro Last Planner: original no cumplida, reserva agregada al plan semanal
    k = {r["tarea_id"]: dict(r) for r in obra.execute("SELECT * FROM compromisos WHERE fecha='2026-12-16'")}
    assert k["T-017"]["estado"] == "no_cumplida"
    assert (k["TR-05"]["origen"], k["TR-05"]["estado"], k["TR-05"]["cambio_id"]) == ("reserva", "comprometida", cid)
    # 3. bitácora
    ev = [r["motivo"] for r in obra.execute("SELECT motivo FROM eventos_tarea WHERE tarea_id IN ('TR-05','T-017')")]
    assert any("Capataz de cielos" in m for m in ev)
    # 4. el paquete
    f = obra.execute("SELECT * FROM cambios_programa WHERE id=?", (cid,)).fetchone()
    assert (f["estado"], f["decidido_por"]) == ("aceptado", "PER-CAP-CIE") and f["decidido_en"]


def test_reserva_del_plan_adelanta_la_fecha(obra):
    cid = cambios.proponer_reserva(obra, "T-020")
    cambios.aceptar(obra, cid, "PER-CAP-PIN")
    t = obra.execute("SELECT fecha_inicio, fecha_fin, estado FROM tareas WHERE id='T-035'").fetchone()
    assert tuple(t) == ("2026-12-16", "2026-12-16", "liberada")
    k = {(r["fecha"], r["tarea_id"]): r["estado"] for r in obra.execute("SELECT * FROM compromisos")}
    assert k[("2026-12-16", "T-035")] == "comprometida"
    assert k[("2026-12-18", "T-035")] == "reprogramada"      # ya no cuenta el viernes


def test_solo_decide_quien_corresponde(obra):
    cid = cambios.proponer_reserva(obra, "T-017")
    with pytest.raises(PermissionError):
        cambios.aceptar(obra, cid, "PER-CAP-PIN")            # otro capataz
    with pytest.raises(PermissionError):
        cambios.aceptar(obra, cid, "PER-BOD")
    rid = cambios.proponer_reprogramacion(obra, "T-017", "2026-12-18", "Sin andamio el jueves")
    with pytest.raises(PermissionError):
        cambios.aceptar(obra, rid, "PER-CAP-CIE")            # la reprogramación la decide el jefe de terreno
    assert cambios.aceptar(obra, rid, "PER-JT")["estado"] == "aceptado"
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-18"


def test_no_se_decide_dos_veces(obra):
    cid = cambios.proponer_reserva(obra, "T-017")
    cambios.aceptar(obra, cid, "PER-CAP-CIE")
    with pytest.raises(ValueError):
        cambios.aceptar(obra, cid, "PER-CAP-CIE")


def test_ver_otra_rechaza_y_propone_la_siguiente(obra):
    r = cambios.ver_otra_reserva(obra, "T-017")
    assert r["candidata_id"] == "TR-06"
    rechazadas = [x["tarea_id"] for x in cambios.listar(obra, "rechazado")]
    assert rechazadas == ["TR-05"]
    r = cambios.ver_otra_reserva(obra, "T-017")             # no queda otra
    assert r["candidata_id"] is None and "jefe de terreno" in r["mensaje"]


def test_por_tarea_aceptar_y_cambiar(obra):
    a = cambios.aceptar_reserva(obra, "T-020")
    assert a["candidata_id"] == "T-035" and a["decidido_por"] == "Capataz de pintura"
    b = cambios.cambiar_reserva(obra, "T-017", "TR-06")
    assert b["candidata_id"] == "TR-06" and b["decidido_por"] == "Jefe de terreno"
    with pytest.raises(PermissionError):
        cambios.cambiar_reserva(obra, "T-017", "TR-05", persona="PER-CAP-CIE")


def test_sugerir_fecha_salta_el_jueves_sin_andamio(obra):
    fecha, descartes = cambios.sugerir_fecha(obra, "T-017")
    assert fecha == "2026-12-18"
    assert descartes and "andamio" in descartes[0]


def test_exportar_csv_para_excel(obra):
    cambios.aceptar_reserva(obra, "T-017")
    datos = cambios.exportar_csv(obra)
    assert datos.startswith(b"\xef\xbb\xbf")                 # BOM: Excel en Windows lee bien las tildes
    texto = datos.decode("utf-8-sig")
    assert "\r\n" in texto and texto.splitlines()[0].count(";") == len(cambios.COLUMNAS_CSV) - 1
    assert "TR-05" in texto and "Capataz de cielos" in texto


def test_exportar_mspdi_bien_formado_y_solo_lo_cambiado(obra):
    cambios.aceptar_reserva(obra, "T-017")
    cambios.aceptar_reserva(obra, "T-020")
    cambios.proponer_reprogramacion(obra, "T-023", "2026-12-17", "Protocolo pendiente")   # propuesto: no se exporta
    xml = cambios.exportar_mspdi(obra)
    raiz = ET.fromstring(xml.encode("utf-8"))
    assert raiz.tag == f"{NS}Project"
    tareas = raiz.findall(f"{NS}Tasks/{NS}Task")
    # UID real del programa de la obra (EMI-PLA-PRG-0001-R8): T-035 es 204; TR-05 está más adelante, con UID 332.
    assert [t.find(f"{NS}UID").text for t in tareas] == ["204", "332"]
    for t in tareas:
        for campo in ("UID", "ID", "Name", "Start", "Finish", "Notes"):
            assert t.find(f"{NS}{campo}") is not None
    assert tareas[0].find(f"{NS}Name").text == "Pintura: segunda mano · Pasillo común"
    codigos = [t.find(f"{NS}ExtendedAttribute/{NS}Value").text for t in tareas]
    assert codigos == ["T-035", "TR-05"]
    notas = tareas[1].find(f"{NS}Notes").text
    assert "Aprobó: Capataz de cielos" in notas and "Motivo:" in notas
    assert notas.startswith("Reserva: en el programa comenzaba el lunes 21; se adelanta al miércoles 16")
    assert "Tarea nueva" not in notas
    assert tareas[0].find(f"{NS}Start").text == "2026-12-16T08:00:00"
    # WBS del programa: distingue dos tareas con el mismo nombre («Pasillo común» del piso 2 y del piso 4)
    assert [t.find(f"{NS}WBS").text for t in tareas] == ["9.2.2.3", "9.4.2.1"]
    # TR-05 ya está en el programa (lunes 21): para MS Project es un cambio de fecha de inicio, no una tarea nueva
    assert "Inicio (entra al plan semanal desde la bolsa de reservas)" in notas and "· alta:" not in notas
    assert cambios.validar_mspdi(xml) == 2


def test_csv_dice_que_la_reserva_de_la_bolsa_mueve_la_fecha_del_programa(obra):
    cambios.aceptar_reserva(obra, "T-017")
    texto = cambios.exportar_csv(obra).decode("utf-8-sig")
    fila = next(l for l in texto.splitlines() if l.startswith("CP-") and ";TR-05;" in l)
    assert ";Inicio (entra al plan semanal desde la bolsa de reservas);" in fila
    assert "2026-12-21 (bolsa de reservas; fecha del programa)" in fila and ";2026-12-16;" in fila
    obra.execute("DELETE FROM programa_uid WHERE tarea_id='TR-05'")          # si no estuviera en el programa
    texto = cambios.exportar_csv(obra).decode("utf-8-sig")
    assert ";Tarea nueva (no está en el programa);" in texto


def test_el_jefe_de_terreno_aprueba_la_reserva_desde_la_vista(obra):
    """Bloqueante de la verificación 1: «Aprobar» en la vista pasa por el mismo camino que el botón de WhatsApp."""
    cid = cambios.proponer_reserva(obra, "T-017")
    r = cambios.aceptar_cambio(obra, cid)                    # por defecto decide el jefe de terreno
    assert r.get("accion") == "reserva_aceptada"
    f = obra.execute("SELECT estado, decidido_por FROM cambios_programa WHERE id=?", (cid,)).fetchone()
    assert tuple(f) == ("aceptado", "PER-JT")
    assert obra.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()[0] == "aceptada"
    otra = cambios.aceptar_cambio(obra, cid)                 # segundo toque: no duplica nada
    assert otra["accion"] == "ya_decidido"
    assert obra.execute("SELECT count(*) FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'").fetchone()[0] == 1
    assert obra.execute("SELECT count(*) FROM compromisos WHERE tarea_id='TR-05'").fetchone()[0] == 1


def test_reprogramar_la_original_despues_de_la_reserva_avisa_y_no_la_borra(obra):
    cambios.aceptar_reserva(obra, "T-017")                   # el capataz de cielos toma TR-05 el miércoles
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    r = cambios.aceptar_cambio(obra, cid, "PER-JT")
    assert r["estado"] == "aceptado" and r["avisado"]
    m = obra.execute("SELECT texto FROM mensajes WHERE id=?", (r["avisado"],)).fetchone()[0]
    # MOTOR-A R8 (`herramientas.sin_codigos`): al capataz se le escribe sin códigos entre paréntesis
    assert "El jefe de terreno movió el cielo del dormitorio 302 al viernes 18" in m
    assert "el cielo del pasillo del piso 4" in m and "sigue en pie" in m and "(TR-05)" not in m
    assert obra.execute("SELECT persona_id FROM mensajes WHERE id=?", (r["avisado"],)).fetchone()[0] == "PER-CAP-CIE"
    t = obra.execute("SELECT fecha_inicio FROM tareas WHERE id='TR-05'").fetchone()[0]
    assert t == "2026-12-16"                                 # la reserva sigue en el plan del miércoles
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-18"
    assert obra.execute("SELECT count(*) FROM acciones_agente WHERE titulo LIKE 'Reprogramación aceptada: T-017%'").fetchone()[0] == 1
    with pytest.raises(PermissionError):                     # reprogramar lo decide el jefe de terreno
        cid2 = cambios.reprogramar(obra, "T-023", "2026-12-17", "PER-JT")["cambio"]
        cambios.aceptar_cambio(obra, cid2, "PER-CAP-TAB")


def test_uid_del_programa_de_la_obra(obra):
    """Bloqueante de la verificación 1: el XML usaba UID 17 para T-017, que en el programa es «Trazado general»."""
    import xml.etree.ElementTree as ET2
    from agente.db import RAIZ
    r8 = (RAIZ.parent / "obra_simulada" / "04_Planificacion_y_control" / "01_Programa_maestro" / "08_Actualizacion_08_2026-12"
          / "EMI-PLA-PRG-0001-R8_Programa_maestro_actualizacion_08_diciembre.xml")
    assert cambios.uid_de(obra, "T-017") == (312, False) and cambios.uid_de(obra, "T-010") == (311, False)
    assert cambios.uid_de(obra, "TR-05") == (332, False) and cambios.uid_de(obra, "TR-01") == (139, False)
    n = obra.execute("SELECT count(*) FROM programa_uid").fetchone()[0]
    assert n == 42 + 12                                     # el plan semanal y la bolsa de reservas
    obra.execute("DELETE FROM programa_uid WHERE tarea_id='TR-05'")          # una tarea que no estuviera en el programa
    assert cambios.uid_de(obra, "TR-05") == (531, True)    # nueva: sobre el máximo (526), con la nota «Tarea nueva»
    if r8.exists():                                          # el programa de la obra simulada, si está en el equipo
        ns = {"p": "http://schemas.microsoft.com/project"}
        por_uid = {int(t.findtext("p:UID", namespaces=ns)): t for t in ET2.parse(r8).getroot().findall("p:Tasks/p:Task", ns)}
        for tid, uid in obra.execute("SELECT tarea_id, uid FROM programa_uid"):
            codigos = [e.findtext("p:Value", namespaces=ns) for e in por_uid[uid].findall("p:ExtendedAttribute", ns)]
            t = (obra.execute("SELECT recinto_id, partida_id FROM tareas WHERE id=?", (tid,)).fetchone()
                 or obra.execute("SELECT recinto_id, partida_id FROM tareas_reserva WHERE id=?", (tid,)).fetchone())
            assert tid in codigos or f"TI-{t[0]}-{t[1]}" in codigos
        assert max(por_uid) == 526 and 531 not in por_uid and 527 not in por_uid


def test_vista(obra):
    cambios.proponer_reserva(obra, "T-020")
    v = cambios.para_la_vista(obra)
    assert len(v["pendientes"]) == 1 and v["exportables"] == 0
    assert "Escribir en el ERP (compras, stock, pagos)" in v["nunca"]
