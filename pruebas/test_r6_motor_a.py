"""VERIFICACION_R5, bloqueantes con dueño MOTOR-A (decisiones D1–D5 del orquestador). Una prueba por bloqueante.

- D1 (§20 «¿Cómo se corrige?», ui_ux #1, en_vivo #2): lo leído de un texto queda POR CONFIRMAR; solo «Sí, correcto»
  lo registra, entra al PPC y avisa a terceros. Sin respuesta, la revisión de las 18:00 lo toma como declarado.
- D2 (jefe_terreno #3, arquitectura #1e/f): corregir después de confirmar reabre, deshace lo liberado y avisa.
- D3 (arquitectura #1, en_vivo #12): un avance parcial nunca se lee como terminado.
- D5 (jefe_terreno #1): la decisión del jefe de terreno la leen el corte de las 19:30 y el plan de las 07:00.
- erp #3: el jefe de obra no acepta reservas.
- en_vivo #2: «electricista» y «maestros» son mano de obra, escrito completo.
"""
import json

import pytest

from agente import cierre, demo, rondas
from agente.db import abrir, guardar_ajuste
from voz import extraer


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    return demo


def q(sql, *args):
    with abrir() as c:
        return [tuple(r) for r in c.execute(sql, args)]


def ultimo():
    return q("SELECT max(id) FROM mensajes")[0][0] or ""


def salientes(persona, desde=""):
    return q("SELECT texto, botones, clave FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? ORDER BY id",
             persona, desde)


def declarado(tarea, desde="2026-12-15"):
    return q("""SELECT rt.avance_declarado_pct FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                 WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? ORDER BY r.fecha_hora DESC, r.id DESC""", tarea, desde)


# ------------------------------------------------------------------ D1: confirmar antes de registrar
def test_d1_texto_queda_por_confirmar_y_solo_si_correcto_registra(obra):
    obra.avanzar("12:35")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "terminamos la placa del dormitorio 301 y del dormitorio 302")
    lectura = salientes("PER-CAP-TAB", antes)
    assert any("Entendí" in t and "¿Correcto?" in t and b and "Sí, correcto" in b for t, b, _ in lectura), lectura
    assert not declarado("T-008") and not declarado("T-010")         # nada registrado todavía
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-008") == [(100,)] and declarado("T-010") == [(100,)]
    nuevos = [t for t, _, _ in salientes("PER-CAP-TAB", antes)]
    assert any("queda registrado" in t for t in nuevos), nuevos
    assert not any("anotado como declarado" in t.lower() for t in nuevos), nuevos     # sin el acuse viejo duplicado
    assert q("SELECT tipo FROM acciones_agente WHERE tipo='reporte'")


def test_d1_corregir_antes_de_confirmar_no_registra(obra):
    obra.avanzar("12:35")
    obra.entrante("PER-CAP-TAB", "terminamos la placa del dormitorio 301")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Corregir")
    assert not declarado("T-008")
    assert salientes("PER-CAP-TAB", antes)


def test_d1_sin_respuesta_se_toma_como_declarado_a_las_18(obra):
    obra.avanzar("12:35")
    r = obra.entrante("PER-CAP-TAB", "terminamos la placa del dormitorio 301")
    assert r["accion"] == "por_confirmar"
    assert not declarado("T-008")
    with abrir() as c:
        hechos = extraer.consolidar_sin_confirmar(c)
    assert hechos == [r["reporte_id"]]
    assert declarado("T-008") == [(100,)]
    assert q("SELECT valor FROM ajustes WHERE clave=?", f"reporte_confirmado:{r['reporte_id']}") == [("sin_confirmar",)]


def test_d1_causa_del_cierre_no_avisa_a_terceros_antes_de_confirmar(obra):
    """en_vivo R5 #2: «no se hizo, no llegó el electricista» no avisa a nadie antes del «Sí, correcto»; con «Corregir»
    no queda restricción ni tarea bloqueada."""
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-CAP-ELE", "no se hizo, no llegó el electricista")
    lectura = salientes("PER-CAP-ELE", antes)
    assert any("Entendí" in t and "mano de obra" in t.lower() or "cuadrilla" in t.lower() for t, _, _ in lectura), lectura
    assert not [x for x in q("SELECT persona_id FROM mensajes WHERE direccion='saliente' AND id>?", antes)
                if x[0] not in ("PER-CAP-ELE",)]
    assert not q("SELECT id FROM restricciones WHERE tarea_id='T-005' AND origen='reporte'")
    obra.entrante("PER-CAP-ELE", boton="Corregir")
    assert not q("SELECT id FROM restricciones WHERE tarea_id='T-005' AND origen='reporte'")
    assert q("SELECT estado FROM tareas WHERE id='T-005'")[0][0] != "bloqueada"


def test_d1_causa_del_cierre_avisa_con_si_correcto(obra):
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-ELE", "no se hizo, faltaron maestros")
    antes = ultimo()
    obra.entrante("PER-CAP-ELE", boton="Sí, correcto")
    r = q("SELECT tipo FROM restricciones WHERE tarea_id='T-005' AND origen='reporte'")
    assert r == [("mano_obra",)]
    avisos_ = [t for t, _, _ in salientes("PER-JT", antes)]
    assert any("mano de obra" in t for t in avisos_), avisos_
    assert not any("mano obra" in t for t in avisos_)


# ------------------------------------------------------------------ causas: personas = mano de obra
@pytest.mark.parametrize("texto", ["no llegó el electricista", "no llegaron los maestros", "faltaron maestros",
                                   "no vino el maestro"])
def test_causa_de_personas_es_mano_de_obra(texto):
    assert cierre.clasificar_causa(texto) == "mano_obra"
    assert extraer._causa(extraer.plano(texto)) == "mano_obra"


# ------------------------------------------------------------------ D3: avance parcial
@pytest.mark.parametrize("texto,esperado", [
    ("el tabique del dormitorio 302 quedó al 70%", {"T-010": 70}),
    ("la placa del dormitorio 302 va en 60 por ciento", {"T-010": 60}),
    ("terminamos el dormitorio 301, el dormitorio 302 quedó al 50%", {"T-008": 100, "T-010": 50}),
])
def test_d3_avance_parcial_nunca_es_terminada(obra, texto, esperado):
    obra.avanzar("12:35")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    lectura = " ".join(t for t, _, _ in salientes("PER-CAP-TAB", antes))
    for tid, pct in esperado.items():
        if pct < 100:
            assert f"{pct} %" in lectura, lectura
    if 100 not in esperado.values():
        assert "terminad" not in lectura, lectura
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    for tid, pct in esperado.items():
        assert declarado(tid)[0][0] == pct


def test_d3_listo_el_302_pero_el_bano_no_en_el_cierre(obra):
    """en_vivo R5 #12: «listo el 302 pero el baño no» en el cierre: el baño no queda terminado."""
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-TAB", "listo el dormitorio 302 pero el baño no")
    filas = {t: r for t, r in q("SELECT tarea_id, resultado FROM cierre_tarea WHERE persona_id='PER-CAP-TAB'")}
    assert filas.get("T-009") != "terminada", filas


# ------------------------------------------------------------------ D2: corregir después de confirmar
def test_d2_me_equivoque_despues_de_confirmar_reabre_y_vuelve_a_leer(obra):
    obra.avanzar("12:35")
    obra.entrante("PER-CAP-TAB", "terminamos la placa del dormitorio 301 y del dormitorio 302")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    antes = ultimo()
    with abrir() as c:
        r = cierre.corregir_por_texto(c, "PER-CAP-TAB", "me equivoqué, el 302 no lo terminamos")
    assert r["accion"] == "por_confirmar" and r["tareas"] == ["T-010"]
    nuevos = salientes("PER-CAP-TAB", antes)
    assert any("Entendí" in t and "dormitorio 302" in t and "sin terminar" in t for t, _, _ in nuevos), nuevos
    assert not any("302" in t and "terminad" in t.replace("sin terminar", "") for t, _, _ in nuevos), nuevos
    assert (100,) not in declarado("T-010")                            # lo de antes ya no cuenta
    assert declarado("T-008") == [(100,)]                              # el 301 no se toca
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert q("SELECT resultado, confirmado FROM cierre_tarea WHERE tarea_id='T-010'") == [("no_se_hizo", 1)]
    assert q("SELECT 1 FROM acciones_agente WHERE tipo='correccion'")       # quién, cuándo y por qué


def test_d2_sin_nada_anotado_devuelve_none(obra):
    obra.avanzar("12:35")
    with abrir() as c:
        assert cierre.corregir_por_texto(c, "PER-CAP-TAB", "me equivoqué") is None


def test_d2_corregir_despues_de_la_revision_deshace_la_liberacion_y_avisa(obra):
    """arquitectura R5 #1f: la canalización del baño 402 (T-005) se cerró terminada y liberó la red sanitaria (T-022).
    «me equivoqué, quedó a medias» la deja por confirmar, avisa al capataz sanitario y, con 50 %, la frena."""
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-ELE", boton="Terminada")
    obra.entrante("PER-CAP-ELE", boton="Sí, correcto")
    obra.avanzar("19:35")
    assert q("SELECT estado FROM tareas WHERE id='T-022'")[0][0] == "liberada"
    antes = ultimo()
    with abrir() as c:
        r = cierre.corregir_por_texto(c, "PER-CAP-ELE", "me equivoqué, quedó a medias")
    assert r["accion"] == "corrigiendo"
    assert q("SELECT estado FROM tareas WHERE id='T-022'")[0][0] != "liberada"
    assert any("Corrección" in t and "red sanitaria del baño 402" in t for t, _, _ in salientes("PER-CAP-SAN", antes))
    assert any(b and "50 %" in b for _, b, _ in salientes("PER-CAP-ELE", antes))       # pregunta cuánto
    obra.entrante("PER-CAP-ELE", boton="50 %")
    # R9 (last_planner #1): después del cierre, un parcial pregunta su causa antes del «Entendí…»
    assert "¿Por qué no se terminó hoy?" in salientes("PER-CAP-ELE", antes)[-1][0]
    # como WhatsApp: el botón llega con el id del mensaje que lo trae (después de la revisión de las 18:00)
    for b in ("Material", "Sí, correcto"):
        mid = q("SELECT id FROM mensajes WHERE persona_id='PER-CAP-ELE' AND direccion='saliente' AND botones LIKE ? "
                "ORDER BY rowid DESC LIMIT 1", f"%{b}%")[0][0]
        obra.entrante("PER-CAP-ELE", boton=b, mensaje_id=mid)
    assert q("SELECT resultado, avance_pct FROM cierre_tarea WHERE tarea_id='T-005'") == [("parcial", 50)]
    assert q("SELECT estado FROM tareas WHERE id='T-022'")[0][0] == "bloqueada"


def test_d2_ninguno_en_la_repregunta(obra):
    """jefe_terreno R5 #3: al volver a preguntar «¿Cuál terminaron?» hay salida «Ninguno»."""
    obra.avanzar("12:35")
    obra.entrante("PER-CAP-TAB", "terminamos el 302")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "el living")                          # no calza: se vuelve a preguntar
    nuevos = salientes("PER-CAP-TAB", antes)
    assert any(b and "Ninguno" in b for _, b, _ in nuevos), nuevos
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Ninguno")
    assert any("no anoto nada" in t for t, _, _ in salientes("PER-CAP-TAB", antes))
    assert not declarado("T-009") and not declarado("T-010")


# ------------------------------------------------------------------ D5: la decisión del jefe de terreno
def _decidir(tipo, tareas=()):
    with abrir() as c:
        guardar_ajuste(c, "decision_jt:CUA-CIE:2026-12-16",
                       json.dumps({"tipo": tipo, "tareas": list(tareas), "persona": "PER-JT", "hora": "19:05"}))


def test_d5_no_viene_lo_leen_el_corte_y_el_plan(obra):
    obra.saltar("19:00")
    _decidir("no_viene")
    antes = ultimo()
    obra.saltar("19:30")
    corte = salientes("PER-CAP-CIE", antes)
    assert any("Mañana miércoles tu cuadrilla no viene (decisión del jefe de terreno)" in t for t, _, _ in corte), corte
    assert not any(b for _, b, _ in corte)
    antes = ultimo()
    obra.saltar("manana_07:00")
    plan = salientes("PER-CAP-CIE", antes)
    assert any("no viene (decisión del jefe de terreno)" in t for t, _, _ in plan), plan
    assert not any("¿Parte la cuadrilla?" in t for t, _, _ in plan), plan


def test_d5_juntar_solo_lo_que_cabe_en_una_jornada(obra):
    with abrir() as c:
        entran, fuera, ya = rondas.juntar_en_jornada(c, "CUA-CIE", "2026-12-16", ["T-016", "T-017", "T-015"])
        assert ya == 0
        total = sum(rondas._jornadas(c, x) for x in entran)
        assert total <= 1.0 + 1e-6
        if fuera:
            assert rondas.texto_juntar_para_jt(c, "CUA-CIE", "2026-12-16", ["T-016", "T-017", "T-015"])


def test_d5_no_se_ofrece_que_no_venga_si_la_cuadrilla_tiene_otra_tarea_que_parte(obra):
    from agente.seguimiento import _sin_no_venga_si_parte
    texto = "Para la cuadrilla de cielos no hay reserva el miércoles. Tú decides si la reasignas o si le avisas que no venga."
    with abrir() as c:
        c.execute("UPDATE tareas SET estado='liberada' WHERE id IN ('T-015','T-016')")
        nuevo = _sin_no_venga_si_parte(c, "T-017", texto)
    assert "no venga" not in nuevo and nuevo.endswith("Tú decides si la reasignas.")


# ------------------------------------------------------------------ erp #3: el jefe de obra no acepta reservas
def test_erp3_jefe_de_obra_no_decide_reservas(obra):
    with abrir() as c:
        assert not rondas.puede_decidir(c, "T-017", "PER-JO")
        assert rondas.puede_decidir(c, "T-017", "PER-JT")


def test_d2_boton_corregir_despues_de_confirmar_reabre(obra):
    """jefe_terreno R5 #3b: el botón «Corregir» después de «Sí, correcto» ya no contesta «Esa pregunta ya la
    contestaste»: reabre la tarea y pregunta cómo quedó; la respuesta nueva se lee de vuelta y se confirma."""
    obra.avanzar("12:35")
    rid = obra.entrante("PER-CAP-TAB", "terminamos la placa del dormitorio 302")["reporte_id"]
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    antes = ultimo()
    with abrir() as c:
        r = extraer.al_corregir(c, "PER-CAP-TAB", rid)
    assert r["accion"] == "corrigiendo" and r["tareas"] == ["T-010"]
    nuevos = salientes("PER-CAP-TAB", antes)
    assert any(b and "Avance parcial" in b for _, b, _ in nuevos), nuevos
    obra.entrante("PER-CAP-TAB", boton="Avance parcial")
    obra.entrante("PER-CAP-TAB", boton="50 %")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert q("SELECT resultado, avance_pct, confirmado FROM cierre_tarea WHERE tarea_id='T-010'") == [("parcial", 50, 1)]
    assert any("queda registrado" in t for t, _, _ in salientes("PER-CAP-TAB", antes))


@pytest.mark.parametrize("texto,esperado", [
    ("Corregir: era el baño del 302, no el dormitorio.", {"T-009": "terminada", "T-010": "no_se_hizo"}),
    ("solo el 301, el 302 no", {"T-010": "no_se_hizo"}),
    ("perdón, el dormitorio 302 quedó al 60%", {"T-010": "parcial"}),
])
def test_d2_formas_de_corregir_escribiendo(obra, texto, esperado):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    with abrir() as c:
        r = cierre.corregir_por_texto(c, "PER-CAP-TAB", texto)
    assert r["accion"] == "por_confirmar", r
    assert set(r["tareas"]) == set(esperado), r
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    filas = dict(q("SELECT tarea_id, resultado FROM cierre_tarea WHERE persona_id='PER-CAP-TAB'"))
    for tid, res in esperado.items():
        assert filas[tid] == res, filas
    assert declarado("T-008") == [(100,)]                      # el 301 no se toca


def test_erp3_jefe_de_obra_que_acepta_recibe_sin_permiso_y_no_cambia_nada(obra):
    """erp R5 #3: «Acepto la reserva» del jefe de obra no queda en el plan ni le avisa a nadie más."""
    with abrir() as c:
        rondas._guardar_propuesta(c, "T-017", "TR-05")
        antes = c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""
        r = rondas.aceptar_reserva(c, "T-017", "PER-JO")
        assert r["accion"] == "sin_permiso"
        assert c.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()[0] != "aceptada"
        otros = c.execute("SELECT persona_id FROM mensajes WHERE direccion='saliente' AND id>? AND persona_id!='PER-JO'",
                          (antes,)).fetchall()
    assert not otros
