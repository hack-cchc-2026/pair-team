"""Ronda 8 · MOTOR-C: la escalada de las 19:00 (ESPEC §21.5) y los reportes del guion sin «¿Correcto?» (§23.7).

VERIFICACION_R7: jefe_terreno #1, last_planner #3, datos_simulados #2 y en_vivo_adversarial #3.

- La carga de «júntalas» no cuenta lo que no parte (la tarea bloqueada o en riesgo que motivó la escalada): la misma
  cuenta a las 19:00, a las 19:30 y a las 07:00.
- Si cabe una sola, se le dice al jefe de terreno cuál entra (no se pregunta); si no cabe ninguna, no se ofrece juntar.
- Tomada la decisión, el corte y el plan ya no dicen «lo ve el jefe de terreno»; lo que entra queda en el plan y el
  cierre del miércoles lo pregunta.
- Los reportes del guion (13:05 cielos, 16:30 pintura, 16:45 sanitario) entran como WhatsApp del capataz, se leen de
  vuelta con «¿Correcto?» y quedan registrados recién con el «Sí, correcto» de la persona simulada.
- R8c: lo que sale a capataces, bodega y subcontratos va en lenguaje de obra (lugares y «un par de horas»), sin
  códigos ni jornadas con decimales; se recorre el día completo de la historia del escenario.
"""
import json
import os
import re
import shutil
import sqlite3

import pytest

from agente import demo, rondas
from agente.db import abrir, guardar_ajuste

MIE = "2026-12-16"
JUNTAR = ["T-032", "T-033", "TR-09", "TR-12"]


def _guardar(base, destino):
    src, dst = sqlite3.connect(base), sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    """El camino de la demo hasta la escalada de las 19:00 del martes, sin respuestas simuladas solas."""
    carpeta = tmp_path_factory.mktemp("fotos_motor_c_r8")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    try:
        demo.reiniciar("demo")
        demo.avanzar("2026-12-15 12:40")
        demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
        demo.entrante("PER-CAP-TAB", boton="Dormitorio")
        demo.entrante("PER-CAP-TAB", boton="Sí, correcto")
        demo.saltar("18:00")
        demo.entrante("PER-CAP-TAB", boton="Quedó en estructura")
        demo.entrante("PER-CAP-CER", "El jueves y el viernes vamos los 3")
        demo.entrante("PER-CAP-TAB", boton="Cerrado")
        demo.entrante("PER-CAP-ELE", "Sí, quedó lista la canalización del baño 402.")
        demo.entrante("PER-BOD", "No hay nada pedido.")
        demo.entrante("PER-OT", boton="Sí, es el mismo")
        demo.entrante("PER-BOD", "Sí, están")
        demo.saltar("18:15")
        demo.entrante("PER-JT", "Sí, libero uno del piso 2")
        demo.saltar("18:40")
        demo.entrante("PER-SUB-CAR", boton="Sí, vienen")
        demo.saltar("19:00")
        _guardar(base, carpeta / "t1900.db")
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return carpeta


@pytest.fixture
def t1900(fotos, tmp_path, monkeypatch):
    destino = tmp_path / "t1900.db"
    shutil.copy(fotos / "t1900.db", destino)
    monkeypatch.setenv("OBRA_DB", str(destino))
    monkeypatch.setenv("IA_APAGADA", "1")
    return destino


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    return demo


def q(sql, *args):
    with abrir() as c:
        return [tuple(r) for r in c.execute(sql, args)]


def fila_max():
    return q("SELECT max(rowid) FROM mensajes")[0][0] or 0


def salientes(persona, desde=0):
    return [r[0] for r in q("SELECT texto FROM mensajes WHERE persona_id=? AND direccion='saliente' AND rowid>? "
                            "ORDER BY rowid", persona, desde)]


def fecha(tarea):
    return q("SELECT fecha_inicio FROM tareas WHERE id=?", tarea)[0][0]


# ================================================================ bloqueante 1: la escalada de las 19:00
def test_carga_no_cuenta_lo_que_no_parte(t1900):
    with abrir() as c:
        carga = rondas.carga_que_parte(c, "CUA-TAB", MIE)
        entran, fuera, ya = rondas.juntar_en_jornada(c, "CUA-TAB", MIE, JUNTAR)
    assert [t["id"] for t in carga["tareas"]] == ["T-024"]          # T-023 (protocolo escalado) no parte
    assert carga["jornadas"] == ya == 0.48                            # antes: 0,83 con T-023 adentro
    assert entran == ["T-032"] and fuera == ["T-033", "TR-09", "TR-12"]


def test_escalada_dice_cuanto_le_queda_libre(t1900):
    esc = [t for t in salientes("PER-JT") if "tabique del dormitorio 401" in t and "Tú decides" in t]
    assert esc, salientes("PER-JT")
    assert "Con lo que ya parte (el tabique del estar 401) le queda 0,52 jornada libre." in esc[-1]
    assert "si las juntas" in esc[-1]
    assert "(T-024)" not in esc[-1]                                  # entrantes toma de ahí solo los códigos a juntar


def test_juntalas_cabe_una_no_pregunta_y_es_lo_mismo_hasta_el_cierre(t1900):
    with abrir() as c:
        r = rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
    assert r["entran"] == ["T-032"] and r["fuera"] == ["T-033", "TR-09", "TR-12"] and r["pregunta"] is False
    assert "entra solo el tabique del dormitorio 402 (T-032)" in r["texto_jt"]
    assert "no caben en la jornada" in r["texto_jt"] and "¿Qué priorizas?" not in r["texto_jt"]
    assert "0,48" in r["texto_jt"]
    assert "tabique del dormitorio 402" in r["texto_capataz"] and "pregunté" not in r["texto_capataz"]
    assert "estar 402" not in r["texto_capataz"]                     # no promete lo que no cabe
    assert "T-0" not in r["texto_capataz"] and "TR-" not in r["texto_capataz"]   # al capataz, sin códigos
    # queda en el plan como reserva aceptada por el jefe de terreno, en lugar de T-023
    assert fecha("T-032") == MIE
    assert q("SELECT estado, tarea_reemplazada, decidido_por FROM cambios_programa WHERE id=?", r["cambios"][0]) == \
        [("aceptado", "T-023", "PER-JT")]
    assert q("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id='T-023'") == [("T-032", "aceptada")]
    with abrir() as c:                                               # idempotente: llamarla de nuevo no cambia nada
        assert rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")["cambios"] == r["cambios"]

    antes = fila_max()
    demo.saltar("19:30")
    cap = " ".join(salientes("PER-CAP-TAB", antes))
    jt = " ".join(salientes("PER-JT", antes))
    assert "en lugar del tabique del dormitorio 401, tu cuadrilla junta el tabique del dormitorio 402." in cap
    assert "lo ve el jefe de terreno" not in cap and "estar 402" not in cap and "T-0" not in cap
    assert "decidiste juntar: entra el tabique del dormitorio 402 (T-032)" in jt
    assert "lo ve el jefe de terreno" not in jt

    antes = fila_max()
    demo.saltar("manana_07:00")
    plan = " ".join(salientes("PER-CAP-TAB", antes))
    assert "tu cuadrilla junta el tabique del dormitorio 402." in plan and "lo ve el jefe de terreno" not in plan
    assert "T-0" not in plan

    antes = fila_max()
    demo.saltar("17:00")
    cierre = " ".join(salientes("PER-CAP-TAB", antes))
    assert "tabique del dormitorio 402" in cierre                    # el cierre del miércoles pregunta lo que se movió


def test_el_corte_aplica_la_decision_aunque_nadie_llame_aplicar(t1900):
    with abrir() as c:
        guardar_ajuste(c, "decision_jt:CUA-TAB:2026-12-16", json.dumps(
            {"tipo": "juntar", "tareas": JUNTAR, "persona": "PER-JT", "capataz": "PER-CAP-TAB", "hora": "19:05"}))
    antes = fila_max()
    demo.saltar("19:30")
    assert fecha("T-032") == MIE and fecha("T-033") != MIE
    cap = " ".join(salientes("PER-CAP-TAB", antes))
    assert "junta el tabique del dormitorio 402" in cap and "lo ve el jefe de terreno" not in cap


def test_prioridad_cambia_lo_que_entra_y_devuelve_lo_anterior(t1900):
    with abrir() as c:
        rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
        r = rondas.aplicar_prioridad(c, "CUA-TAB", MIE, ["T-033"], "PER-JT")
    assert r["entran"] == ["T-033"] and r["pregunta"] is False and r["elegidas"] == ["T-033"]
    assert "T-032" in r["fuera"]
    assert fecha("T-033") == MIE and fecha("T-032") == "2026-12-17"  # T-032 vuelve a su día
    assert q("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id='T-023'") == [("T-033", "aceptada")]
    assert q("SELECT estado FROM cambios_programa WHERE tarea_id='T-032' AND tarea_reemplazada='T-023'") == [("rechazado",)]
    antes = fila_max()
    demo.saltar("19:30")
    cap = " ".join(salientes("PER-CAP-TAB", antes))
    assert "tu cuadrilla junta el tabique del estar 402." in cap and "dormitorio 402" not in cap


def test_prioridad_con_tareas_de_la_bolsa_entran_al_plan_y_al_cierre(t1900):
    with abrir() as c:
        rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
        r = rondas.aplicar_prioridad(c, "CUA-TAB", MIE, ["TR-09", "TR-12"], "PER-JT")
    assert r["entran"] == ["TR-09", "TR-12"] and "T-032" in r["fuera"]
    assert fecha("TR-09") == fecha("TR-12") == MIE and fecha("T-032") == "2026-12-17"
    assert q("SELECT campo, estado FROM cambios_programa WHERE tarea_id='TR-09' AND tarea_reemplazada='T-023'") == \
        [("alta", "aceptado")]
    demo.saltar("manana_07:00")
    antes = fila_max()
    demo.saltar("17:00")
    cierre = " ".join(salientes("PER-CAP-TAB", antes))
    assert "baño 501" in cierre and "baño 502" in cierre


@pytest.mark.parametrize("apoyo,igual,capataz,jt", [
    (None, False, "tu cuadrilla viene y él la reasigna el resto de la jornada", "decidiste reasignar la cuadrilla"),
    ("CUA-CIE", False, "tu cuadrilla apoya a la cuadrilla de cielos el resto de la jornada",
     "decidiste que apoye a la cuadrilla de cielos"),
    (None, True, "tu cuadrilla viene igual: hace lo que parte", "decidiste que venga igual"),
])
def test_reasignar_lo_leen_el_corte_y_el_plan(t1900, apoyo, igual, capataz, jt):
    with abrir() as c:
        r = rondas.aplicar_reasignar(c, "CUA-TAB", MIE, "PER-JT", apoyo=apoyo, viene_igual=igual)
        d = rondas.decision_jt(c, "PER-CAP-TAB", MIE)
    assert r["tipo"] == d["tipo"] == "reasignar" and d["apoyo"] == apoyo and d["viene_igual"] is igual
    assert r["texto_jt"].startswith("Anotado como decisión tuya") and r["texto_capataz"]
    antes = fila_max()
    demo.saltar("19:30")
    corte_cap = " ".join(salientes("PER-CAP-TAB", antes))
    corte_jt = " ".join(salientes("PER-JT", antes))
    assert capataz in corte_cap and "lo ve el jefe de terreno" not in corte_cap
    assert jt in corte_jt
    antes = fila_max()
    demo.saltar("manana_07:00")
    plan = salientes("PER-CAP-TAB", antes)
    assert any(capataz in t and "¿Parte la cuadrilla?" in t for t in plan), plan


def test_reasignar_despues_de_juntar_devuelve_lo_juntado(t1900):
    with abrir() as c:
        rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
    assert fecha("T-032") == MIE
    with abrir() as c:
        rondas.aplicar_reasignar(c, "CUA-TAB", MIE, "PER-JT")
    assert fecha("T-032") == "2026-12-17"
    assert q("SELECT 1 FROM propuestas_reserva WHERE tarea_id='T-023' AND reserva_id='T-032'") == []


def test_dos_entran_y_algo_queda_fuera_pregunta_que_prioriza(t1900):
    with abrir() as c:
        c.execute("UPDATE tareas SET cantidad=0 WHERE id='T-024'")     # nada más parte: queda la jornada entera
        r = rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
    assert r["entran"] == ["T-032", "T-033"] and r["fuera"] == ["TR-09", "TR-12"] and r["pregunta"] is True
    assert "¿Qué priorizas?" in r["texto_jt"] and "Si no me dices otra cosa, queda" in r["texto_jt"]
    assert "no caben" in r["texto_jt"]


def test_si_no_cabe_ninguna_no_se_ofrece_juntar(t1900):
    with abrir() as c:
        p = c.execute("SELECT p.rendimiento_dia FROM tareas t JOIN partidas p ON p.id=t.partida_id "
                      "WHERE t.id='T-024'").fetchone()[0]
        c.execute("UPDATE tareas SET cantidad=? WHERE id='T-024'", (p * 0.9,))   # le queda 0,1 jornada
        texto = ("Para la cuadrilla de tabiquería no hay reserva de media jornada el miércoles: 4 tareas pasan la receta "
                 "(T-032 de 0,35 jornada, T-033 de 0,48, TR-09 de 0,23 y TR-12 de 0,23). Tú decides si las juntas o "
                 "si reasignas la cuadrilla.")
        nuevo = rondas.oferta_juntar(c, "T-023", texto)
        r = rondas.aplicar_juntar(c, "CUA-TAB", MIE, JUNTAR, "PER-JT")
    assert "si las juntas" not in nuevo
    assert "No caben en lo que le queda de jornada (0,1 jornada). Tú decides si reasignas la cuadrilla." in nuevo
    assert r["entran"] == [] and r["pregunta"] is False
    assert "no cabe ninguna" in r["texto_jt"] and "¿Qué priorizas?" not in r["texto_jt"]
    assert fecha("T-032") != MIE


def test_al_capataz_sin_codigos_ni_decimales_sin_decision(t1900):
    """Pedido del coordinador (R8, 17:09): el corte y el plan del capataz nombran la tarea por su recinto; las cifras
    y los códigos quedan para el jefe de terreno."""
    antes = fila_max()
    demo.saltar("19:30")
    corte = salientes("PER-CAP-TAB", antes)[-1]
    # R8c (coordinador 17:58): en lenguaje de obra, nombrando los lugares y con la duración en palabras
    assert ("Tengo 4 trabajos cortos que pueden partir si hace falta: el tabique del dormitorio 402 (unas tres horas), "
            "el tabique del estar 402 (casi media jornada), la estructura del tabique del baño 501 (un par de horas) y "
            "la estructura del tabique del baño 502 (un par de horas). Ninguno llega a media jornada: si conviene "
            "juntarlos lo decide el jefe de terreno.") in corte
    assert "T-0" not in corte and "TR-" not in corte and "0," not in corte and "receta" not in corte
    antes = fila_max()
    demo.saltar("manana_07:00")
    planes = q("SELECT persona_id, texto FROM mensajes WHERE rowid>? AND direccion='saliente' AND "
               "(clave LIKE 'plan%' OR clave LIKE 'decision_reserva:%')", antes)
    assert len(planes) >= 3
    for persona, t in planes:
        assert "T-0" not in t and "TR-" not in t, (persona, t)
    plan = salientes("PER-CAP-TAB", antes)[-1]
    assert plan.endswith("¿Parte la cuadrilla?")                     # el tabique del estar 401 sí parte
    assert "Tengo 4 trabajos cortos que pueden partir si hace falta: el tabique del dormitorio 402" in plan
    assert _con_codigo_o_decimal() == []                             # nada de lo que salió a obra en todo el camino


# ================================================================ R8c: a capataz, bodega y subcontrato, sin códigos
CODIGO = re.compile(r"\b(T|TR|R|REP|PRO|OC)-\d")
DECIMAL_JORNADA = re.compile(r"\b\d+,\d+\s*(?:de\s+)?jornadas?\b")
ROLES_DE_OBRA = ("capataz", "bodega", "contacto_subcontrato")


def _con_codigo_o_decimal():
    """Los mensajes salientes a capataces, bodega y subcontratos que traen un código o una jornada con decimales."""
    filas = q("SELECT m.fecha_hora, m.persona_id, m.clave, m.texto FROM mensajes m JOIN personas p ON p.id=m.persona_id "
              "WHERE m.direccion='saliente' AND p.rol IN (%s) ORDER BY m.rowid" % ",".join("?" * len(ROLES_DE_OBRA)),
              *ROLES_DE_OBRA)
    assert filas
    return [f for f in filas if CODIGO.search(f[3] or "") or DECIMAL_JORNADA.search(f[3] or "")]


def test_duracion_en_palabras():
    assert [rondas.duracion_obra(j) for j in (0.1, 0.17, 0.23, 0.35, 0.48, 0.5, 0.75, 1.0)] == [
        "una hora", "un par de horas", "un par de horas", "unas tres horas", "casi media jornada", "media jornada",
        "casi una jornada", "una jornada"]
    uno = rondas.frase_capataz_sin_reserva(None, {"solo_tamano": [
        {"id": "TR-09", "descripcion": "la estructura del tabique del baño 501 (TR-09)", "jornadas": 0.23}]})
    nada = rondas.frase_capataz_sin_reserva(None, {"solo_tamano": [], "candidatas": []})
    assert uno == ("tengo 1 trabajo corto que puede partir si hace falta: la estructura del tabique del baño 501 (un par "
                   "de horas), pero no llega a media jornada; si conviene usarlo lo decide el jefe de terreno")
    assert nada == "no tengo otro trabajo que tu cuadrilla pueda adelantar: lo ve el jefe de terreno"


@pytest.fixture
def historia(tmp_path, monkeypatch):
    """Como en el escenario: con las respuestas simuladas del guion (bodega, oficina técnica, otras cuadrillas)."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "historia.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    for k in ("RESPUESTAS_SIMULADAS", "GEMINI_API_KEY", "CANCHA_EN_VIVO", "TELEFONOS_REALES"):
        monkeypatch.delenv(k, raising=False)
    return demo


def _tocar(persona, texto_boton):
    m = q("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND botones LIKE ? ORDER BY rowid DESC "
          "LIMIT 1", persona, f"%{texto_boton}%")
    assert m, f"{persona} no tiene un mensaje con el botón {texto_boton}"
    return demo.entrante(persona, None, texto_boton, m[0][0])


def test_historia_a_obra_sin_codigos_ni_decimales_de_jornada(historia):
    """R8c (coordinador 17:58): todo lo que sale a capataces, bodega y subcontratos en el día de la historia (17:00 →
    18:30 → 19:05 → 07:00, y hasta el cierre del miércoles) va sin códigos T-/TR-/R-/REP-/PRO-/OC- y sin jornadas con
    decimales. Los códigos y las cifras quedan para el jefe de terreno y la oficina técnica."""
    historia.preparar_caso("historia")
    for h in historia.HITOS_HISTORIA:
        historia.avanzar_momento()
        for frase in h["decir"]:
            if frase in ("Sí, correcto", "Partimos"):
                _tocar(h["persona"], frase)
            else:
                historia.entrante(h["persona"], frase)
    historia.saltar("17:00")                                        # el cierre del miércoles
    assert q("SELECT count(*) FROM mensajes m JOIN personas p ON p.id=m.persona_id WHERE m.direccion='saliente' "
             "AND p.rol IN ('capataz','bodega','contacto_subcontrato')")[0][0] >= 30
    assert _con_codigo_o_decimal() == []


def test_si_nada_propio_parte_no_se_pregunta_si_parte(t1900):
    with abrir() as c:
        c.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-024'")   # tampoco parte lo otro de la cuadrilla
    demo.saltar("19:30")
    antes = fila_max()
    demo.saltar("manana_07:00")
    plan = salientes("PER-CAP-TAB", antes)[-1]
    assert "¿Parte la cuadrilla?" not in plan
    assert plan.endswith("Te aviso apenas el jefe de terreno decida.")
    assert q("SELECT botones FROM mensajes WHERE persona_id='PER-CAP-TAB' ORDER BY rowid DESC LIMIT 1") == [(None,)]


def test_concordancia_no_cabe_no_caben(t1900):
    with abrir() as c:
        assert rondas._no_cabe(c, ["T-033"]).endswith(" no cabe")
        assert rondas._no_cabe(c, ["T-033", "TR-09"]).endswith(" no caben")


# ================================================================ bloqueante 2: reportes del guion con «¿Correcto?»
def _chat(persona):
    return q("SELECT fecha_hora, direccion, texto, botones, clave FROM mensajes WHERE persona_id=? ORDER BY rowid",
             persona)


def test_reporte_del_guion_pasa_por_correcto(obra):
    assert q("SELECT id FROM reportes ORDER BY id") == [("REP-001",)]       # REP-003..005 no están antes de su hora
    obra.avanzar("13:00")
    assert _chat("PER-CAP-CIE") == [] and q("SELECT 1 FROM reportes WHERE id='REP-003'") == []
    obra.avanzar("13:05")
    chat = _chat("PER-CAP-CIE")
    assert chat[0][1:3] == ("entrante", "No partimos el cielo falso del 302: faltó yeso cartón.")
    assert chat[1][1] == "saliente" and "Entendí" in chat[1][2] and "¿Correcto?" in chat[1][2]
    assert json.loads(chat[1][3]) == ["Sí, correcto", "Corregir"] and chat[1][4] == "confirmar:REP-003"
    assert chat[2][1:3] == ("entrante", "Sí, correcto")
    assert any("Anoté que el cielo del estar 302 no partió" in m[2] for m in chat[3:])
    assert q("SELECT tarea_id, avance_declarado_pct, causa FROM reporte_tarea WHERE reporte_id='REP-003'") == \
        [("T-004", 0, "material")]
    assert q("SELECT estado FROM tareas WHERE id='T-004'") == [("bloqueada",)]
    assert any("yeso cartón" in t for t in salientes("PER-BOD"))
    obra.avanzar("16:45")
    for persona in ("PER-CAP-CIE", "PER-CAP-PIN", "PER-CAP-SAN"):
        assert not any("notado como declarado" in (m[2] or "") for m in _chat(persona))
    assert q("SELECT r.id, rt.tarea_id FROM reportes r JOIN reporte_tarea rt ON rt.reporte_id=r.id "
             "WHERE r.id IN ('REP-004','REP-005') ORDER BY 1") == [("REP-004", "T-006"), ("REP-005", "T-007")]


def test_saltar_se_detiene_a_la_hora_del_guion(obra):
    obra.saltar("17:00")
    for persona, hora in (("PER-CAP-CIE", "13:05"), ("PER-CAP-PIN", "16:30"), ("PER-CAP-SAN", "16:45")):
        chat = _chat(persona)
        assert chat[0][0] == f"2026-12-15 {hora}" and chat[0][1] == "entrante"
        assert chat[1][0] == f"2026-12-15 {hora}" and "¿Correcto?" in chat[1][2]


def test_guion_no_le_inventa_un_mensaje_a_un_telefono_real(obra):
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='56900000000' WHERE id='PER-CAP-CIE'")
    obra.avanzar("13:05")
    assert _chat("PER-CAP-CIE") == []
    assert q("SELECT 1 FROM reportes WHERE persona_id='PER-CAP-CIE' AND fecha_hora LIKE '2026-12-15%'") == []


def test_guion_no_duplica_lo_que_ya_conto_el_capataz(obra):
    obra.avanzar("13:00")
    obra.entrante("PER-CAP-CIE", "No partimos el cielo falso del 302: faltó yeso cartón.")
    obra.entrante("PER-CAP-CIE", boton="Sí, correcto")
    obra.avanzar("13:05")
    assert q("SELECT count(*) FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id "
             "WHERE r.persona_id='PER-CAP-CIE' AND rt.tarea_id='T-004'") == [(1,)]
    assert sum("¿Correcto?" in (m[2] or "") for m in _chat("PER-CAP-CIE")) == 1
