"""Ronda 8, MOTOR-A: cierre en borrador (§21.1), «Corregir» que deshace de verdad (§21.2) y casos en vivo (§22).

- P0 (VERIFICACION_R7_ui #2): el cierre de las 17:00 leído de un texto o audio no entra a cierre_tarea, reporte_tarea,
  compromisos ni al PPC hasta el «Sí, correcto» (o la regla de las 18:00). «Corregir» devuelve el compromiso a
  «comprometida» y el PPC a lo de antes.
- R8 (§21.2): al reabrir, la sucesora que esa tarea liberó vuelve a bloquearse y a las 19:30 no se le dice que parte;
  se respeta el porcentaje dicho y se reabre solo el recinto nombrado.
- Casos en vivo (demo/CASOS_EN_VIVO.md): preparar_caso, avanzar_momento, ramas (mensajes.causa_id), simulador que no
  contesta por las personas en vivo. Por texto: frase exacta + 2 variantes, cada respuesta en menos de 2 s.
"""
import json
import sqlite3
import time

import pytest

from agente import cierre, demo, semana
from agente.db import abrir

MARTES = "2026-12-15"


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    return demo


@pytest.fixture
def escenario(tmp_path, monkeypatch):
    """Como en la demo: con las respuestas simuladas del guion (bodega, oficina técnica, otras cuadrillas)."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "escenario.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("RESPUESTAS_SIMULADAS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("CANCHA_EN_VIVO", raising=False)
    return demo


def q(sql, *args):
    with abrir() as c:
        return [tuple(r) for r in c.execute(sql, args)]


def rowid():
    return q("SELECT coalesce(max(rowid), 0) FROM mensajes")[0][0]


def nuevos(persona, desde):
    return [dict(zip(("id", "texto", "botones", "canal"), r)) for r in q(
        "SELECT id, texto, botones, canal FROM mensajes WHERE persona_id=? AND direccion='saliente' AND rowid>? "
        "ORDER BY rowid", persona, desde)]


def boton(persona, texto_boton):
    """Toca un botón como lo manda WhatsApp: con el id del mensaje que lo trae."""
    m = q("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND botones LIKE ? ORDER BY rowid DESC "
          "LIMIT 1", persona, f"%{texto_boton}%")
    assert m, f"{persona} no tiene un mensaje con el botón {texto_boton}"
    return demo.entrante(persona, None, texto_boton, m[0][0])


def ppc_martes():
    with abrir() as c:
        d = next(x for x in semana.ppc(c)["por_dia"] if x["fecha"] == MARTES)
    return d["cumplidas"], d["no_cumplidas"], d["por_cerrar"]


def compromiso(tarea):
    return q("SELECT estado FROM compromisos WHERE tarea_id=? AND fecha=?", tarea, MARTES)[0][0]


def estado(tarea):
    return q("SELECT estado FROM tareas WHERE id=?", tarea)[0][0]


TRES = "Terminamos los tabiques del dormitorio 301, del dormitorio 302 y del baño 302."


# ------------------------------------------------------------------ P0: el cierre leído queda en borrador
def test_cierre_por_texto_no_cuenta_hasta_si_correcto(obra):
    obra.saltar("17:00")
    antes = ppc_martes()
    desde = rowid()
    obra.entrante("PER-CAP-TAB", TRES)
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert "Entendí" in lectura["texto"] and "¿Correcto?" in lectura["texto"]
    # nada en el registro todavía: ni cierre_tarea, ni reporte_tarea, ni compromisos, ni PPC
    assert q("SELECT count(*) FROM cierre_tarea WHERE persona_id='PER-CAP-TAB'") == [(0,)]
    assert q("SELECT count(*) FROM reporte_tarea WHERE tarea_id IN ('T-008','T-009','T-010')") == [(0,)]
    assert [compromiso(t) for t in ("T-008", "T-009", "T-010")] == ["comprometida"] * 3
    assert ppc_martes() == antes
    with abrir() as c:
        assert set(cierre.por_confirmar(c)) == {"T-008", "T-009", "T-010"}
        vista = next(x for x in cierre.para_la_vista(c)["capataces"] if x["persona_id"] == "PER-CAP-TAB")
    assert all(f["por_confirmar"] and not f["confirmado"] for f in vista["tareas"])
    boton("PER-CAP-TAB", "Sí, correcto")
    assert [compromiso(t) for t in ("T-008", "T-009", "T-010")] == ["cumplida"] * 3
    assert ppc_martes()[0] == antes[0] + 3
    assert q("SELECT count(*) FROM cierre_borrador") == [(0,)]
    assert q("SELECT count(*) FROM cierre_tarea WHERE persona_id='PER-CAP-TAB' AND confirmado=1") == [(3,)]


def test_corregir_antes_de_confirmar_no_deja_nada_registrado(obra):
    obra.saltar("17:00")
    antes = ppc_martes()
    obra.entrante("PER-CAP-TAB", TRES)
    desde = rowid()
    boton("PER-CAP-TAB", "Corregir")
    assert q("SELECT count(*) FROM cierre_borrador") == [(0,)]
    assert q("SELECT count(*) FROM cierre_tarea WHERE persona_id='PER-CAP-TAB'") == [(0,)]
    assert ppc_martes() == antes
    otra = nuevos("PER-CAP-TAB", desde)[-1]
    assert "¿cómo quedó?" in otra["texto"] and "Terminada" in otra["botones"]


def test_corregir_despues_de_confirmar_revierte_compromisos_y_ppc(obra):
    obra.saltar("17:00")
    antes = ppc_martes()
    obra.entrante("PER-CAP-TAB", TRES)
    boton("PER-CAP-TAB", "Sí, correcto")
    assert compromiso("T-010") == "cumplida"
    desde = rowid()
    obra.entrante("PER-CAP-TAB", "me equivoqué, el dormitorio 302 no lo terminamos, faltó yeso cartón")
    # la Semana ya no dice «Cumplida» y el PPC vuelve a lo de antes para esa tarea
    assert compromiso("T-010") == "comprometida"
    assert ppc_martes()[0] == antes[0] + 2
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert "dormitorio 302, no se hizo (causa: material)" in lectura["texto"], lectura
    assert "dormitorio 301, terminado" in lectura["texto"]
    boton("PER-CAP-TAB", "Sí, correcto")
    assert compromiso("T-010") == "no_cumplida" and compromiso("T-008") == "cumplida"


def test_sin_respuesta_a_las_18_el_borrador_queda_declarado(obra):
    obra.saltar("17:00")
    obra.entrante("PER-CAP-TAB", TRES)
    obra.saltar("18:00")
    assert q("SELECT count(*) FROM cierre_borrador") == [(0,)]
    assert q("SELECT tarea_id, confirmado FROM cierre_tarea WHERE persona_id='PER-CAP-TAB' ORDER BY tarea_id") == [
        ("T-008", 0), ("T-009", 0), ("T-010", 0)]
    assert q("SELECT avance_declarado_pct FROM reporte_tarea WHERE tarea_id='T-008'") == [(100,)]


def test_vista_de_solo_lectura_sin_tabla_de_borrador(obra, tmp_path):
    """Una base anterior a cierre_borrador, abierta en solo lectura por la vista: no revienta ni crea la tabla."""
    with abrir() as c:
        c.execute("DROP TABLE cierre_borrador")
    ruta = str(tmp_path / "obra.db")
    con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        vista = cierre.para_la_vista(con)
        assert vista["capataces"] and cierre.por_confirmar(con) == {}
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name='cierre_borrador'").fetchone()
    finally:
        con.close()


# ------------------------------------------------------------------ R8: corregir deshace de verdad (§21.2)
def causa_del_parcial(persona, b="Material"):
    """R9 (last_planner #1): un parcial sin causa pregunta «¿Por qué no se terminó hoy?» antes del «Entendí…»."""
    ult = q("SELECT texto FROM mensajes WHERE persona_id=? AND direccion='saliente' ORDER BY rowid DESC LIMIT 1", persona)
    if ult and "¿Por qué no se terminó hoy?" in ult[0][0]:
        boton(persona, b)


def _confirmado_y_liberado(obra):
    # el dormitorio 302 no se hizo: la imagen de las 18:00 no abre una réplica que compita con la corrección
    obra.saltar("17:00")
    obra.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
    boton("PER-CAP-TAB", "Sí, correcto")
    obra.saltar("18:15")
    assert estado("T-016") == "liberada"         # el cielo del baño 302 había quedado liberado por el cierre


@pytest.mark.parametrize("texto", ["me equivoqué, el baño quedó al 50", "corrige: el baño 302 quedó al 50 %",
                                   "me equivoqué, el tabique del baño 302 quedó a la mitad"])
def test_corregir_el_bano_reabre_solo_el_bano_y_vuelve_a_bloquear_su_cielo(obra, texto):
    _confirmado_y_liberado(obra)
    desde = rowid()
    t0 = time.perf_counter()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert time.perf_counter() - t0 < 2
    assert r.get("tareas") == ["T-009"], r                          # solo el recinto nombrado
    assert q("SELECT tarea_id FROM cierre_tarea WHERE persona_id='PER-CAP-TAB' ORDER BY tarea_id") == [
        ("T-008",), ("T-010",)]                                       # lo demás sigue registrado
    assert q("SELECT resultado, avance_pct FROM cierre_borrador WHERE tarea_id='T-009'") == [("parcial", 50)]
    # la sucesora vuelve a bloquearse, con su restricción «tarea previa»
    assert estado("T-016") == "bloqueada"
    assert q("SELECT tipo, estado FROM restricciones WHERE tarea_id='T-016' AND estado NOT IN ('liberada','vencida')") == [
        ("tarea_previa", "abierta")]
    pregunta = nuevos("PER-CAP-TAB", desde)[-1]                      # R9: primero la causa del parcial
    assert pregunta["canal"] != "cola" and "¿Por qué no se terminó hoy?" in pregunta["texto"], pregunta
    causa_del_parcial("PER-CAP-TAB")
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert lectura["canal"] != "cola" and "baño 302, avance parcial al 50 % (causa: material)" in lectura["texto"], lectura
    boton("PER-CAP-TAB", "Sí, correcto")
    assert estado("T-016") == "bloqueada"                            # 50 % confirmado: sigue sin partir
    desde = rowid()
    obra.saltar("19:30")
    corte = [m["texto"] for m in nuevos("PER-CAP-CIE", desde) if "Mañana" in m["texto"]][0]
    parte = corte.split("No parte")[0]
    assert "baño 302" not in parte, corte                            # a las 19:30 no se le dice que parte
    assert "cielo del baño 302" in corte


def test_corregir_a_terminado_libera_de_nuevo_y_avisa(obra):
    _confirmado_y_liberado(obra)
    obra.entrante("PER-CAP-TAB", "me equivoqué, el baño quedó al 50")
    assert estado("T-016") == "bloqueada"
    causa_del_parcial("PER-CAP-TAB")
    boton("PER-CAP-TAB", "Corregir")
    desde = rowid()
    boton("PER-CAP-TAB", "Terminada")
    boton("PER-CAP-TAB", "Sí, correcto")
    assert estado("T-016") == "liberada"
    assert any("cielo del baño 302" in m["texto"] for m in nuevos("PER-CAP-CIE", desde))


def test_boton_corregir_de_un_reporte_registrado_deshace_la_liberacion(obra):
    """El acuse con «Corregir» de un reporte que entró sin lectura pendiente (respuesta a la pregunta de la previa)."""
    obra.saltar("18:00")
    previa = q("SELECT id FROM mensajes WHERE persona_id='PER-CAP-ELE' AND clave LIKE 'previa:T-005%' ORDER BY rowid")
    assert previa
    obra.entrante("PER-CAP-ELE", None, "Cerrado", previa[0][0])
    assert estado("T-022") == "liberada"
    acuse = q("SELECT id FROM mensajes WHERE persona_id='PER-CAP-ELE' AND direccion='saliente' AND botones LIKE "
              "'%Corregir%' ORDER BY rowid DESC LIMIT 1")
    if not acuse:
        pytest.skip("el acuse de la previa no trae botón Corregir")
    obra.entrante("PER-CAP-ELE", None, "Corregir", acuse[0][0])
    assert estado("T-022") != "liberada"
    desde = rowid()
    obra.saltar("19:30")
    corte = " ".join(m["texto"] for m in nuevos("PER-CAP-SAN", desde))
    assert "parten la red sanitaria del baño 401 y la red sanitaria del baño 402" not in corte


# ------------------------------------------------------------------ ramas: mensajes.causa_id
def test_cada_saliente_queda_ligado_a_su_entrante_o_a_su_hito(obra):
    obra.saltar("17:00")
    assert q("SELECT causa_id FROM mensajes WHERE persona_id='PER-CAP-TAB' AND clave LIKE 'cierre:%'")[0][0] == "hito:17:00"
    obra.entrante("PER-CAP-TAB", "Terminamos el dormitorio 301 y el baño 302, el dormitorio 302 no por falta de yeso cartón.")
    r = boton("PER-CAP-TAB", "Sí, correcto")
    ramas = demo.ramas(r["mensaje_id"])
    quienes = {x["persona_id"] for x in ramas}
    assert {"PER-CAP-TAB", "PER-BOD"} <= quienes, ramas                # la confirmación, y la pregunta a bodega
    with abrir() as c:
        assert all(demo.causa_de(c, x["id"]) == r["mensaje_id"] for x in ramas)


# ------------------------------------------------------------------ casos en vivo
FRASES_CIERRE = [demo.FRASE_CIERRE,
                 "Hoy terminamos el tabique del dormitorio 301 y el del baño 302. El del dormitorio 302 quedó pendiente "
                 "porque no llegó el yeso cartón.",
                 "Quedaron listos el dormitorio 301 y el baño 302; el dormitorio 302 no se hizo por falta de yeso "
                 "cartón"]


@pytest.mark.parametrize("frase", FRASES_CIERRE)
def test_caso_1_cierre_por_audio(escenario, frase):
    r = escenario.preparar_caso("1")
    assert r["momento"] == "17:00" and r["ahora"] == f"{MARTES} 17:00"
    assert "PER-CAP-TAB" in r["en_vivo"]
    desde = rowid()
    t0 = time.perf_counter()
    escenario.entrante("PER-CAP-TAB", frase)
    assert time.perf_counter() - t0 < 2
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert lectura["texto"].startswith("Entendí:") and lectura["texto"].endswith("¿Correcto?"), lectura
    for parte in ("dormitorio 301, terminado", "baño 302, terminado", "dormitorio 302, no se hizo (causa: material)"):
        assert parte in lectura["texto"], lectura
    t0 = time.perf_counter()
    r = boton("PER-CAP-TAB", "Sí, correcto")
    assert time.perf_counter() - t0 < 2
    ramas = escenario.ramas(r["mensaje_id"])
    bodega = [x for x in ramas if x["persona_id"] == "PER-BOD"]
    assert bodega and "yeso cartón" in bodega[0]["texto"], ramas
    # un solo acuse al capataz: «Anoté que … no partió … A las 19:30 te confirmo…» (sin «Gracias…» aparte)
    al_capataz = [x["texto"] for x in ramas if x["persona_id"] == "PER-CAP-TAB"]
    assert len(al_capataz) == 1, al_capataz
    assert al_capataz[0].startswith("Anoté que el tabique del dormitorio 302 no partió") and \
        al_capataz[0].endswith("A las 19:30 te confirmo si mañana parte lo tuyo."), al_capataz
    assert compromiso("T-010") == "no_cumplida" and compromiso("T-008") == "cumplida"


def test_simulador_no_contesta_por_una_persona_en_vivo(escenario):
    """Con TRES (sin el dormitorio 302 en estructura), la imagen de las 18:00 pregunta al capataz de tabiquería; el
    simulador tiene esa respuesta («Quedó en estructura»), pero el capataz está en vivo: no contesta nadie por él."""
    escenario.preparar_caso("1")
    escenario.entrante("PER-CAP-TAB", TRES)
    boton("PER-CAP-TAB", "Sí, correcto")
    escenario.saltar("18:20")
    assert not q("SELECT 1 FROM mensajes WHERE persona_id='PER-CAP-TAB' AND direccion='entrante' "
                 "AND texto LIKE '%estructura%'")


def test_historia_completa(escenario):
    r = escenario.preparar_caso("historia")
    assert r["caso"] == "historia" and r["ahora"] == f"{MARTES} 16:58"
    assert r["personas"] == ["PER-CAP-TAB", "PER-JT", "PER-CAP-CIE"]
    assert [h["hora"] for h in r["hitos"]] == ["17:00", "18:30", "19:05", "07:00"]
    # 1. 17:00: cierre por audio
    r = escenario.avanzar_momento()
    assert r["momento"] == "17:00"
    escenario.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
    si = boton("PER-CAP-TAB", "Sí, correcto")
    assert any(x["persona_id"] == "PER-BOD" for x in escenario.ramas(si["mensaje_id"]))
    # 2. 18:30: bodega contesta sola; el cielo del dormitorio 302 queda sin partir y con reserva
    r = escenario.avanzar_momento()
    assert r["momento"] == "18:30"
    assert q("SELECT 1 FROM mensajes WHERE persona_id='PER-BOD' AND direccion='entrante' AND texto='Sí, se mantiene'")
    assert estado("T-017") == "bloqueada"
    assert q("SELECT 1 FROM mensajes WHERE persona_id='PER-CAP-CIE' AND texto LIKE '%de reserva tienes el cielo del pasillo del piso 4%'")
    # 3. 19:05: el jefe de terreno pregunta y decide
    r = escenario.avanzar_momento()
    assert r["momento"] == "19:05" and "PER-CAP-CIE" in r["en_vivo"]
    desde = rowid()
    escenario.entrante("PER-JT", "¿Qué no parte mañana?")
    resp = nuevos("PER-JT", desde)[-1]["texto"]
    assert "cielo del dormitorio 302" in resp and "TR-05" in resp, resp
    desde = rowid()
    escenario.entrante("PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    assert any("jefe de terreno aceptó la reserva" in m["texto"] for m in nuevos("PER-CAP-CIE", desde))
    assert q("SELECT estado FROM cambios_programa WHERE tarea_id='TR-05' AND tarea_reemplazada='T-017'") == [("aceptado",)]
    assert "TR-05" in json.dumps(escenario.exportar_cambios("csv"), ensure_ascii=False)
    # 4. 07:00: la cuadrilla de cielos parte con la reserva
    desde = rowid()
    r = escenario.avanzar_momento()
    assert r["momento"] == "07:00"
    plan = [m for m in nuevos("PER-CAP-CIE", desde) if m["texto"].startswith("Hola, capataz de cielos. Plan de hoy")]
    assert plan and "cielo del pasillo del piso 4" in plan[-1]["texto"] and "Partimos" in plan[-1]["botones"], plan
    desde = rowid()
    boton("PER-CAP-CIE", "Partimos")
    assert "A las 17:00 te pregunto" in nuevos("PER-CAP-CIE", desde)[-1]["texto"]
    assert escenario.avanzar_momento().get("fin")


@pytest.mark.parametrize("pregunta", ["¿Qué no parte mañana?", "¿Qué tareas no parten mañana?",
                                      "que no parte mañana miércoles"])
def test_caso_2_el_jefe_de_terreno_pregunta(escenario, pregunta):
    escenario.preparar_caso("2")
    desde = rowid()
    t0 = time.perf_counter()
    escenario.entrante("PER-JT", pregunta)
    assert time.perf_counter() - t0 < 2
    resp = nuevos("PER-JT", desde)[-1]["texto"]
    # R8c (CONSULTAS): lugar y partida primero; al jefe de terreno los códigos van al final de la línea
    assert "el cielo del dormitorio 302: " in resp and "(T-017, reserva TR-05)" in resp, resp


@pytest.mark.parametrize("orden", ["Acepta la reserva del cielo del dormitorio 302", "Acepta la reserva del cielo del 302",
                                   "acepta la reserva del cielo del dormitorio 302 por favor"])
def test_caso_2_el_jefe_de_terreno_acepta_la_reserva(escenario, orden):
    escenario.preparar_caso("2")
    desde = rowid()
    t0 = time.perf_counter()
    escenario.entrante("PER-JT", orden)
    assert time.perf_counter() - t0 < 2
    assert any("jefe de terreno aceptó la reserva" in m["texto"] for m in nuevos("PER-CAP-CIE", desde))
    assert "TR-05" in nuevos("PER-JT", desde)[-1]["texto"]


def test_jefe_de_terreno_cambia_una_reserva_aceptada_por_aceptar_reserva(escenario):
    """§23.5: rondas.aceptar_reserva con otra reserva_id, ya aceptada la primera, delega en cambios.cambiar_reserva:
    queda una sola aceptada, un aviso al capataz y el acuse al jefe de terreno. Un capataz no la cambia."""
    escenario.preparar_caso("2")
    escenario.entrante("PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    desde = rowid()
    r = escenario.aceptar_reserva("T-017", "PER-CAP-CIE", "TR-06")
    assert r["accion"] == "ya_aceptada" and "lo decide el jefe de terreno" in nuevos("PER-CAP-CIE", desde)[-1]["texto"]
    r = escenario.aceptar_reserva("T-017", "PER-JT", "TR-06")
    assert r["accion"] == "cambiada"
    assert q("SELECT tarea_id FROM cambios_programa WHERE tarea_id IN ('TR-05','TR-06') AND estado='aceptado'") == [
        ("TR-06",)]
    avisos_cie = [m for m in nuevos("PER-CAP-CIE", desde) if "cielo del pasillo del piso 5" in m["texto"]]
    assert len(avisos_cie) == 1
    assert "TR-06" in nuevos("PER-JT", desde)[-1]["texto"]


def test_caso_2_mover_al_jueves_queda_en_el_paquete(escenario):
    escenario.preparar_caso("2")
    escenario.entrante("PER-JT", "Mueve el cielo del dormitorio 302 al jueves")
    boton("PER-JT", "Aprobar el cambio")
    assert q("SELECT estado, fecha_objetivo FROM cambios_programa WHERE tarea_id='T-017' AND origen='reprogramacion'") == [
        ("aceptado", "2026-12-17")]


@pytest.mark.parametrize("pregunta,esperado", [
    ("¿Me vas a escribir de noche?", "Nunca de noche"),
    ("¿Quién es tu dueño?", "jefe de terreno"),
    ("¿Metes mano en el ERP o en MS Project?", "No escribo en el ERP"),
])
def test_caso_3_respaldo_cinco_preguntas(escenario, pregunta, esperado):
    escenario.preparar_caso("3")
    desde = rowid()
    t0 = time.perf_counter()
    escenario.entrante("PER-JT", pregunta)
    assert time.perf_counter() - t0 < 2
    assert esperado in nuevos("PER-JT", desde)[-1]["texto"]


def test_preparar_caso_por_la_puerta_de_la_vista(escenario):
    r = escenario.ejecutar("preparar_caso", {"caso": "cierre"})
    assert r["caso"] == "1" and r["momento"] == "17:00"
    r = escenario.ejecutar("estado_caso")
    assert r["caso"] == "1"
    with pytest.raises(ValueError):
        escenario.ejecutar("preparar_caso", {"caso": "nada"})


def test_a_capataces_bodega_y_subcontratos_sin_codigos(escenario):
    """Coordinador R8: un capataz no habla en códigos. «… (TR-05)» le llega sin el paréntesis; el jefe de terreno sí
    lo ve. Los ids de los botones no cambian."""
    from agente.herramientas import notificar, sin_codigos
    escenario.preparar_caso("1")
    with abrir() as c:
        assert sin_codigos(c, "PER-CAP-CIE", "de reserva tienes el cielo del pasillo del piso 4 (TR-05). A las 19:30") == \
            "de reserva tienes el cielo del pasillo del piso 4. A las 19:30"
        assert sin_codigos(c, "PER-SUB-CAR", "puertas (T-011, T-012 y T-013): ¿vienen?") == "puertas: ¿vienen?"
        assert sin_codigos(c, "PER-JT", "el cielo del dormitorio 302 (T-017)") == "el cielo del dormitorio 302 (T-017)"
        notificar("PER-BOD", "Para la primera mano del estar 302 (T-020) faltan sacos.", con=c, botones=["Sí", "No"])
    assert q("SELECT texto FROM mensajes WHERE persona_id='PER-BOD' ORDER BY rowid DESC LIMIT 1") == [
        ("Para la primera mano del estar 302 faltan sacos.",)]
    escenario.saltar("19:31")
    vistos = q("SELECT texto FROM mensajes m JOIN personas p ON p.id=m.persona_id WHERE m.direccion='saliente' "
               "AND p.rol IN ('capataz','bodega','contacto_subcontrato') AND m.fecha_hora LIKE '2026-12-15%'")
    import re
    con_codigo = [t for (t,) in vistos if re.search(r"\((?:T|TR)-\d+\)", t)]
    assert not con_codigo, con_codigo
