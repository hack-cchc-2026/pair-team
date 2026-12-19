"""Ronda 9, MOTOR-A (VERIFICACION_R8):

- escenario_vivo #6: con el «Sí, correcto», una tarea terminada pasa a «cumplida» (ESPEC §3: estado = el del cierre
  confirmado); parcial o no hecha quedan con su estado real. «Corregir» la devuelve a en ejecución. La imagen de las
  18:00 igual se revisa (§17.4).
- last_planner #1: un avance parcial de una tarea que debía terminar hoy pregunta su causa (mismos botones que «No se
  hizo») y la lleva en «Entendí… ¿Correcto?»; nunca queda «sin cierre». No abre restricción: la tarea sí partió.
- erp_msproject #1: al jefe de terreno, «Si prefieres otra, escríbeme «cambia la reserva de …»», y esa frase funciona.
"""
import pytest

from agente import cierre, demo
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
    return [dict(zip(("id", "texto", "botones"), r)) for r in q(
        "SELECT id, texto, botones FROM mensajes WHERE persona_id=? AND direccion='saliente' AND rowid>? ORDER BY rowid",
        persona, desde)]


def boton(persona, texto_boton):
    m = q("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND botones LIKE ? ORDER BY rowid DESC "
          "LIMIT 1", persona, f"%{texto_boton}%")
    assert m, f"{persona} no tiene un mensaje con el botón {texto_boton}"
    return demo.entrante(persona, None, texto_boton, m[0][0])


def estado(tarea):
    return q("SELECT estado FROM tareas WHERE id=?", tarea)[0][0]


def compromiso(tarea):
    return q("SELECT estado, causa, origen_causa FROM compromisos WHERE tarea_id=? AND fecha=?", tarea, MARTES)[0]


def test_si_correcto_deja_cumplidas_las_terminadas_y_corregir_las_reabre(escenario):
    escenario.preparar_caso("historia")
    escenario.avanzar_momento()                                    # 17:00
    escenario.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
    assert estado("T-008") == estado("T-009") == "en_ejecucion"    # borrador: nada cambia hasta el «Sí»
    boton("PER-CAP-TAB", "Sí, correcto")
    assert (estado("T-008"), estado("T-009"), estado("T-010")) == ("cumplida", "cumplida", "bloqueada")
    ev = q("SELECT estado_anterior, estado_nuevo, motivo FROM eventos_tarea WHERE tarea_id='T-008' ORDER BY rowid")[-1]
    assert ev[:2] == ("en_ejecucion", "cumplida") and ev[2].startswith("Cierre de jornada confirmado (REP-")
    assert not q("SELECT 1 FROM eventos_tarea WHERE tarea_id IN ('T-008','T-009') AND estado_anterior=estado_nuevo")
    # lo de hoy sigue siendo de hoy para la vista y para corregir
    with abrir() as c:
        assert {t["id"] for t in cierre.tareas_de_hoy(c, "PER-CAP-TAB")} >= {"T-008", "T-009", "T-010"}
    desde = rowid()
    escenario.entrante("PER-CAP-TAB", "me equivoqué, el tabique del baño 302 quedó a la mitad")
    assert estado("T-009") == "en_ejecucion" and estado("T-008") == "cumplida"
    pregunta = nuevos("PER-CAP-TAB", desde)[-1]
    assert "quedó a la mitad. ¿Por qué no se terminó hoy?" in pregunta["texto"], pregunta
    assert "Material" in pregunta["botones"] and "Otra causa" in pregunta["botones"]
    desde = rowid()
    boton("PER-CAP-TAB", "Material")
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert "el tabique del baño 302, avance parcial al 50 % (causa: material)" in lectura["texto"], lectura
    boton("PER-CAP-TAB", "Sí, correcto")
    assert estado("T-009") == "en_ejecucion"
    assert compromiso("T-009") == ("no_cumplida", "material", "cierre")
    assert compromiso("T-008")[0] == "cumplida"
    # un parcial no abre restricción ni bloquea: la tarea sí partió
    assert not q("SELECT 1 FROM restricciones WHERE tarea_id='T-009' AND origen='reporte'")


def test_parcial_con_botones_pregunta_la_causa_antes_de_leer_de_vuelta(obra):
    obra.saltar("17:00")
    boton("PER-CAP-TAB", "Terminada")
    boton("PER-CAP-TAB", "Avance parcial")
    boton("PER-CAP-TAB", "50 %")
    boton("PER-CAP-TAB", "Terminada")                              # la tercera tarea
    desde = rowid()
    ult = nuevos("PER-CAP-TAB", desde)
    assert not ult or "¿Correcto?" not in ult[-1]["texto"]
    pregunta = q("SELECT texto, botones FROM mensajes WHERE persona_id='PER-CAP-TAB' AND direccion='saliente' "
                 "ORDER BY rowid DESC LIMIT 1")[0]
    assert "¿Por qué no se terminó hoy?" in pregunta[0] and "Tarea previa" in pregunta[1]
    desde = rowid()
    escenario_texto = "faltó pasta, se acabó en bodega"
    obra.entrante("PER-CAP-TAB", escenario_texto)                  # texto libre a la pregunta con botones
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert "avance parcial al 50 % (causa: material)" in lectura["texto"], lectura
    boton("PER-CAP-TAB", "Sí, correcto")
    filas = q("SELECT resultado, avance_pct, causa FROM cierre_tarea WHERE persona_id='PER-CAP-TAB' AND resultado='parcial'")
    assert filas == [("parcial", 50, "material")]
    assert not q("SELECT 1 FROM compromisos WHERE fecha=? AND origen_causa IN ('sin_cierre','cierre_sin_causa')", MARTES)


def test_parcial_que_ya_dice_la_causa_no_se_pregunta(escenario):
    escenario.preparar_caso("historia")
    escenario.avanzar_momento()
    escenario.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
    boton("PER-CAP-TAB", "Sí, correcto")
    desde = rowid()
    escenario.entrante("PER-CAP-TAB", "me equivoqué, el baño 302 quedó a la mitad porque faltó yeso cartón")
    lectura = nuevos("PER-CAP-TAB", desde)[-1]
    assert "Entendí" in lectura["texto"] and "avance parcial al 50 % (causa: material)" in lectura["texto"], lectura


@pytest.mark.parametrize("texto, causa", [
    ("quedó a la mitad porque faltó yeso cartón", "material"),
    ("el baño al 50, no llegó el maestro", "mano_obra"),
    ("la pasta del estar quedó a la mitad", None),                # el nombre de la tarea no es una causa
    ("quedó al 80, falta poco", None),
])
def test_causa_dicha_solo_lee_lo_que_viene_despues_del_porque(texto, causa):
    assert cierre.causa_dicha(texto) == causa


def test_al_jefe_de_terreno_le_dice_como_cambiar_la_reserva_por_whatsapp(escenario):
    escenario.preparar_caso("2")
    desde = rowid()
    escenario.aceptar_reserva("T-017", persona="PER-CAP-CIE")
    aviso = nuevos("PER-JT", desde)[-1]["texto"]
    assert "Si prefieres otra, escríbeme «cambia la reserva del cielo del dormitorio 302»." in aviso, aviso
    assert "desde la lista" not in aviso
    desde = rowid()
    escenario.entrante("PER-JT", "cambia la reserva del cielo del dormitorio 302")
    assert "cámbiala por TR-06" in nuevos("PER-JT", desde)[-1]["texto"]
    escenario.entrante("PER-JT", "cámbiala por TR-06")
    assert q("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id='T-017' AND estado='aceptada'") == [
        ("TR-06", "aceptada")]
