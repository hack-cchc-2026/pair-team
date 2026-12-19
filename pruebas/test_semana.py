"""Semana del Last Planner: PPC diario y semanal, Pareto de causas con las variables de la receta, horas protegidas
y el mensaje del viernes 17:00 al jefe de obra y al jefe de terreno."""
import pytest

from agente import cambios, demo, semana
from agente.db import abrir, avanzar_reloj

def _avanzar(hasta, con):
    """Mueve el reloj sin pasar por la agenda, pero con los reportes del guion que ya llegaron (REP-003 13:05, REP-004
    16:30 y REP-005 16:45 entran con el reloj desde R8 de MOTOR-C, ESPEC §23.7)."""
    from agente import guion
    avanzar_reloj(hasta, con=con)
    guion.inyectar(con)


NOMBRES = ("Carla", "Juan", "Rodrigo", "Héctor", "Luis", "Marcela", "Tomás", "Felipe", "Patricio", "Sergio", "Miguel")


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def test_el_plan_semanal_esta_comprometido_y_el_lunes_cerrado(obra):
    n = obra.execute("SELECT count(*) FROM compromisos WHERE origen='plan_semanal'").fetchone()[0]
    assert n == 42
    p = semana.ppc(obra)
    lunes = p["por_dia"][0]
    assert (lunes["comprometidas"], lunes["cumplidas"], lunes["ppc"]) == (3, 3, 100)
    assert p["semana"]["ppc"] == 100 and p["por_dia"][1]["ppc"] is None      # el martes aún no cierra a las 12:35


def test_un_dia_que_pasa_sin_cierre_no_se_da_por_hecho(obra):
    _avanzar("2026-12-16 07:00", con=obra)
    p = semana.ppc(obra)
    martes = next(d for d in p["por_dia"] if d["fecha"] == "2026-12-15")
    assert martes["por_cerrar"] == 0 and martes["no_cumplidas"] >= 1
    t004 = next(x for x in p["no_cumplidas"] if x["tarea_id"] == "T-004")
    assert t004["causa"] == "material"                       # «faltó yeso cartón» (REP-003)


def test_cierre_y_pareto_usan_las_variables_de_la_receta(obra):
    _avanzar("2026-12-16 17:30", con=obra)
    semana.registrar_cierre(obra, "2026-12-16", "T-014", "terminada", "PER-CAP-CER")
    semana.registrar_cierre(obra, "2026-12-16", "T-011", "no_se_hizo", "PER-CAP-CAR", "subcontrato", "No vinieron")
    semana.registrar_cierre(obra, "2026-12-16", "T-012", "no_se_hizo", "PER-CAP-CAR", "subcontrato", "No vinieron")
    semana.registrar_cierre(obra, "2026-12-16", "T-023", "no_se_hizo", "PER-CAP-TAB", "protocolo", "Sin protocolo")
    semana.registrar_cierre(obra, "2026-12-16", "T-015", "parcial", "PER-CAP-CIE", "cuadrilla", "Faltó uno", 60)
    p = semana.ppc(obra, "2026-12-16", "2026-12-16")
    mie = p["por_dia"][0]
    assert (mie["cumplidas"], mie["no_cumplidas"]) == (1, 4) and mie["ppc"] == 20
    pareto = {x["causa"]: x["n"] for x in p["pareto"]}
    assert pareto["subcontrato"] == 2 and pareto["protocolo"] == 1 and pareto["cuadrilla"] == 1
    assert p["pareto"][0]["causa"] == "subcontrato"
    assert all(x["causa"] in semana.CAUSAS for x in p["pareto"])


def test_la_reserva_aceptada_entra_al_ppc_y_protege_horas(obra):
    cambios.aceptar_reserva(obra, "T-017")                   # TR-05
    cambios.aceptar_reserva(obra, "T-020")                   # T-035 adelantada
    h = semana.hh_protegidas(obra)
    assert h["reservas_aceptadas"] == 2
    # cielos: 3 × 8 × min(10,5/30; 15/30) = 8,4 · pintura: 3 × 8 × min(43,2/90; 55,2/110) = 11,5
    assert h["hh"] == pytest.approx(8.4 + 11.5, abs=0.11)
    _avanzar("2026-12-16 17:30", con=obra)
    semana.registrar_cierre(obra, "2026-12-16", "TR-05", "terminada", "PER-CAP-CIE")
    semana.registrar_cierre(obra, "2026-12-16", "T-035", "terminada", "PER-CAP-PIN")
    p = semana.ppc(obra)
    k = {(x["tarea_id"]): x for x in p["no_cumplidas"]}
    assert "T-017" in k and "T-020" in k
    assert k["T-017"]["origen_causa"] == "restriccion"       # la deduje de la restricción (no la confirmó nadie)
    mie = next(d for d in p["por_dia"] if d["fecha"] == "2026-12-16")
    assert mie["reservas"] == 2 and mie["reservas_bolsa"] == 1 and mie["adelantadas"] == 1


def test_ppc_cuenta_solo_el_plan_semanal_y_la_bolsa_va_aparte(obra):
    """ESPEC §15.7: la reserva de la bolsa (TR-05) no es un compromiso del plan; la adelantada (T-035) sí."""
    cambios.aceptar_reserva(obra, "T-017")                   # TR-05, de la bolsa
    cambios.aceptar_reserva(obra, "T-020")                   # T-035, del plan del viernes
    _avanzar("2026-12-16 17:30", con=obra)
    for t, cap in (("TR-05", "PER-CAP-CIE"), ("T-035", "PER-CAP-PIN"), ("T-014", "PER-CAP-CER")):
        semana.registrar_cierre(obra, "2026-12-16", t, "terminada", cap)
    p = semana.ppc(obra, "2026-12-16", "2026-12-16")
    mie = p["por_dia"][0]
    contadas = {r[0] for r in obra.execute("SELECT tarea_id FROM compromisos WHERE fecha='2026-12-16' "
                                           "AND origen IN ('plan_semanal','adelantada')")}
    assert "TR-05" not in contadas and "T-035" in contadas
    assert mie["comprometidas"] == len(contadas)             # TR-05 no está en el denominador
    assert p["trabajo_de_reserva"]["bolsa"]["ejecutadas"] == 1
    assert [x["tarea_id"] for x in p["trabajo_de_reserva"]["bolsa"]["tareas"]] == ["TR-05"]
    assert p["trabajo_de_reserva"]["adelantadas"]["cumplidas"] == 1
    ref = p["si_se_contaran_las_reservas_de_la_bolsa"]
    assert ref["comprometidas"] == p["semana"]["comprometidas"] + 1 and ref["cumplidas"] == p["semana"]["cumplidas"] + 1
    # el viernes original de T-035 no cuenta dos veces
    assert obra.execute("SELECT estado FROM compromisos WHERE fecha='2026-12-18' AND tarea_id='T-035'").fetchone()[0] \
        == "reprogramada"


def test_reserva_de_la_bolsa_aceptada_para_manana_se_cuenta_como_comprometida(obra):
    """Detalle de PRESENTACIÓN 08:37: `bolsa.comprometidas` daba 0 con TR-05 aceptada para el miércoles."""
    cambios.aceptar_reserva(obra, "T-017")                   # el martes: TR-05 entra al miércoles
    b = semana.ppc(obra)["trabajo_de_reserva"]["bolsa"]
    assert (b["comprometidas"], b["cerradas"], b["por_cerrar"], b["ejecutadas"]) == (1, 0, 1, 0)
    _avanzar("2026-12-16 17:30", con=obra)
    semana.registrar_cierre(obra, "2026-12-16", "TR-05", "terminada", "PER-CAP-CIE")
    b = semana.ppc(obra)["trabajo_de_reserva"]["bolsa"]
    assert (b["comprometidas"], b["cerradas"], b["por_cerrar"], b["ejecutadas"]) == (1, 1, 0, 1)


def _guion_hasta(hora):
    """El guion de la demo: tabiquería declara a las 12:40, el capataz responde «Quedó en estructura» a las 18:03."""
    demo.reiniciar("demo")
    demo.avanzar("12:40")
    demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    demo.avanzar("12:41")
    demo.entrante("PER-CAP-TAB", boton="Dormitorio")
    demo.avanzar("18:00")
    demo.avanzar("18:03")
    demo.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    demo.avanzar(hora)


def test_hh_destrabadas_cuentan_las_tareas_que_libero_una_respuesta(tmp_path, monkeypatch):
    """Pedido del coordinador (ronda 3): «HH destrabadas: 0» toda la semana. Una respuesta que libera una tarea
    (cuadrilla completa, andamio, tarea previa confirmada por su capataz) destraba sus horas; una reserva aceptada
    no (esas son horas protegidas, otra cifra) y una tarea que sigue bloqueada tampoco."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "destrabadas.db"))
    monkeypatch.delenv("RESPUESTAS_SIMULADAS", raising=False)       # eléctrico confirma T-005, tabiquería «Cerrado»
    _guion_hasta("18:20")
    demo.entrante("PER-CAP-CER", "El jueves y el viernes vamos los 3")     # cuadrilla completa: libera T-028
    demo.avanzar("18:25")
    demo.entrante("PER-JT", "Sí, libero uno del piso 2")                    # andamio: T-029 igual espera a T-023
    demo.avanzar("19:32")
    cambios.aceptar_reserva(None, "T-017")
    with abrir() as c:
        ids = {x["tarea_id"]: x for x in semana.liberadas_por_respuesta(c)}
        d = semana.hh_destrabadas(c)
    assert {"T-016", "T-022", "T-028"} <= set(ids)
    assert ids["T-028"]["como"].startswith("restricción resuelta (mano_obra")
    assert ids["T-016"]["como"] == "tarea previa confirmada por su capataz"
    assert "T-029" not in ids and "TR-05" not in ids                         # sigue bloqueada · es una reserva
    # ESPEC §16.4: cuentan las tareas que partieron. A las 19:32 del martes todavía no parte ninguna.
    assert d["tareas"] == len(d["detalle"]) == 0 and d["hh"] == 0
    with abrir() as c:
        c.execute("UPDATE tareas SET estado='en_ejecucion' WHERE id IN ('T-016','T-028')")
        d = semana.hh_destrabadas(c)
    assert {x["tarea_id"] for x in d["detalle"]} == {"T-016", "T-028"} and d["hh"] > 0


def test_martes_1930_t010_en_estructura_no_cuenta_como_cumplida(tmp_path, monkeypatch):
    """Bloqueante de la verificación 1: a las 19:30 el martes daba 86 % (6 de 7) porque T-010 seguía cumplida.
    Con las personas simuladas de la demo (eléctrico confirma T-005, tabiquería dice «Cerrado» por T-009)."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "guion.db"))
    monkeypatch.delenv("RESPUESTAS_SIMULADAS", raising=False)
    _guion_hasta("19:30")
    with abrir() as c:
        p = semana.ppc(c)
        martes = next(d for d in p["por_dia"] if d["fecha"] == "2026-12-15")
        assert (martes["cumplidas"], martes["comprometidas"], martes["ppc"]) == (5, 7, 71)
        assert (p["semana"]["cumplidas"], p["semana"]["comprometidas"], p["semana"]["ppc"]) == (8, 10, 80)
        t010 = next(x for x in p["no_cumplidas"] if x["tarea_id"] == "T-010")
        assert t010["origen_causa"] == "imagen" and "estructura" in t010["detalle"]
        assert "Declarada" not in t010["detalle"] and "foto" not in t010["detalle"]     # sin juicio sobre la persona
        assert not p["semana"]["completa"]


def test_ya_esta_cerrado_no_resuelve_la_diferencia(tmp_path, monkeypatch):
    """Si el capataz dice «Ya está cerrado», hay dos versiones: tampoco cuenta como cumplida hasta verlo."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "cerrado.db"))
    demo.reiniciar("demo")
    demo.avanzar("12:40")
    demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    demo.avanzar("12:41")
    demo.entrante("PER-CAP-TAB", boton="Dormitorio")
    demo.avanzar("18:00")
    with abrir() as c:
        p = semana.ppc(c)
        assert next(x for x in p["no_cumplidas"] if x["tarea_id"] == "T-010")["origen_causa"] == "imagen"
    demo.avanzar("18:03")
    demo.entrante("PER-CAP-TAB", boton="Ya está cerrado")
    with abrir() as c:
        p = semana.ppc(c)
        t010 = next(x for x in p["no_cumplidas"] if x["tarea_id"] == "T-010")
        assert "Ya está cerrado" in t010["detalle"] and "terreno" in t010["detalle"]


def test_causas_dicen_de_donde_salen(obra):
    """Nunca se afirma una confirmación que no existe: cierre del capataz, su reporte o la restricción."""
    _avanzar("2026-12-16 17:30", con=obra)
    semana.registrar_cierre(obra, "2026-12-16", "T-011", "no_se_hizo", "PER-CAP-CAR", "subcontrato", "No vinieron")
    p = semana.ppc(obra)
    o = {x["tarea_id"]: x["origen_causa"] for x in p["no_cumplidas"]}
    assert o["T-011"] == "cierre"
    assert o["T-004"] == "reporte"                           # «faltó yeso cartón», escrito por el capataz
    assert sum(x["n"] for x in p["causas_por_origen"]) == len(p["no_cumplidas"])
    texto = semana.mensaje_viernes(obra)
    assert "falta que el capataz las confirme" not in texto and "las propuse yo" not in texto
    assert "De dónde sale cada causa" in texto


def test_confirmar_causa_no_se_pisa(obra):
    _avanzar("2026-12-16 07:00", con=obra)
    semana.ppc(obra)
    semana.confirmar_causa(obra, "2026-12-15", "T-010", "material", "PER-CAP-TAB", "Faltó plancha de yeso cartón")
    semana.cerrar_dias(obra)
    f = obra.execute("SELECT causa, causa_confirmada FROM compromisos WHERE fecha='2026-12-15' AND tarea_id='T-010'").fetchone()
    assert tuple(f) == ("material", "PER-CAP-TAB")
    with pytest.raises(ValueError):
        semana.confirmar_causa(obra, "2026-12-15", "T-010", "mala suerte", "PER-CAP-TAB")


def test_simular_cierre_respeta_restricciones_y_secuencia(obra):
    _avanzar("2026-12-16 17:00", con=obra)
    hechos = dict((t, (r, c)) for t, r, c in semana.simular_cierre(obra, "2026-12-16"))
    assert hechos["T-014"] == ("terminada", None)
    # Martes sin cerrar: T-010 no está cumplida, así que su sucesora T-017 no se pudo hacer.
    assert hechos["T-017"] == ("no_se_hizo", "tarea_previa")
    assert hechos["T-011"][1] == "subcontrato"               # sin confirmación del subcontrato


def test_mensaje_del_viernes_por_rol_y_sin_nombres(obra):
    _avanzar("2026-12-18 17:00", con=obra)
    jo = semana.mensaje_viernes(obra, "jefe_obra")
    jt = semana.mensaje_viernes(obra, "jefe_terreno")
    assert jo.startswith("Hola, jefe de obra.") and jt.startswith("Hola, jefe de terreno.")
    assert "PPC" in jo and "Causas de no cumplimiento" in jo and "Semana anterior: 62 %." in jo
    assert "PPC de la semana: " in jo and not any(x in jo + jt for x in ("sube", "baja", "puntos", "→", "↑"))
    assert "compromisos del plan semanal" in jo
    assert "programa de la semana siguiente" in jt
    assert not any(n in jo + jt for n in NOMBRES)
    ids = semana.enviar_mensaje_viernes(obra)
    assert len(ids) == 2
    assert semana.enviar_mensaje_viernes(obra) == ids        # un mensaje por persona y semana


def test_vista(obra):
    v = semana.para_la_vista(obra)
    assert {"ppc", "hh_protegidas", "hh_destrabadas", "anteriores", "causas", "compromisos"} <= set(v)
    assert [a["ppc"] for a in v["anteriores"]] == [58, 60, 62]
