"""Ronda 4 (ESPEC §17 y verificación ronda 2), parte de MOTOR-B: material comprometido, fecha sugerida que pasa la
revisión, reserva atada a su día, un solo mensaje sin reserva, ninguna cuadrilla sin carga, horas-hombre y cierre."""
import pytest

from agente import cambios, demo, reserva, semana
from agente.db import abrir


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def test_material_comprometido_retiene_el_de_las_bloqueadas_en_orden_de_fecha(obra):
    """§17.1: T-020 (miércoles) retiene sus 18 sacos aunque esté bloqueada; T-030 (jueves) queda con 0."""
    obra.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-020'")
    mc = reserva.material_comprometido(obra)
    pasta = mc["compromisos"]["MAT-PASTA"]
    assert [t for _, _, t in pasta][:3] == ["T-018", "T-020", "T-030"]
    assert mc["stock"]["MAT-PASTA"] == 26
    dia = reserva._Dia(obra, "2026-12-17")
    assert sum(n for f, n in dia.consumos()["MAT-PASTA"] if f <= "2026-12-16") == 26     # 8 de T-018 + 18 de T-020


def test_la_fecha_sugerida_pasa_la_propia_revision_o_no_se_sugiere(obra):
    """erp B2: para T-030 no hay día en 5 días hábiles con pasta muro; no se ofrece el viernes 18."""
    fecha, descartes = cambios.sugerir_fecha(obra, "T-030")
    assert fecha is None and descartes and descartes[0].startswith("viernes: pasta muro")
    assert cambios.texto_sin_fecha(descartes).startswith("No hay un día en los próximos 4 días hábiles")


def test_reprogramar_no_acepta_fechas_pasadas_ni_domingos(obra):
    with pytest.raises(ValueError):
        cambios.proponer_reprogramacion(obra, "T-017", "2026-12-14", "x")         # ya pasó
    with pytest.raises(ValueError):
        cambios.proponer_reprogramacion(obra, "T-017", "2026-12-20", "x")         # domingo


def test_reprogramar_la_original_saca_la_reserva_del_dia_nuevo(obra):
    """erp B1: la reserva TR-05 era para el miércoles; al mover T-017 al viernes, no reaparece el viernes."""
    cambios.aceptar_reserva(obra, "T-017")
    assert obra.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    r = cambios.aceptar_cambio(obra, cid, "PER-JT")
    assert r["estado"] == "aceptado"
    assert obra.execute("SELECT 1 FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone() is None
    m = obra.execute("SELECT texto FROM mensajes WHERE id=?", (r["avisado"],)).fetchone()[0]
    assert "sigue en pie para el miércoles 16" in m


def test_propuesta_de_un_dia_pasado_queda_vencida(obra):
    """erp M2: una propuesta para un día que ya pasó no se puede aprobar (hoy es martes 15)."""
    cid = cambios.proponer(obra, "T-017", "fecha_inicio", "2026-12-14", "x", "reprogramacion", "agente", "2026-12-16",
                           None, "2026-12-14", "jefe_terreno")
    cambios.vencer_propuestas(obra)
    f = obra.execute("SELECT estado, nota_decision FROM cambios_programa WHERE id=?", (cid,)).fetchone()
    assert f[0] == "rechazado" and f[1].startswith(cambios.VENCIDA)
    with pytest.raises(ValueError):
        cambios.aceptar(obra, cid, "PER-JT")


def test_un_solo_mensaje_sin_reserva_para_capataz_y_jefe_de_terreno(obra):
    """jefe_terreno B10 y §15.6: las mismas 4 candidatas chicas y su suma, al capataz y al jefe de terreno."""
    e = reserva.embudo(obra, "T-023")
    capataz, jt = reserva.frase_sin_reserva(e), reserva.linea_sin_reserva(obra, "T-023")
    for texto in (capataz, jt):
        assert "T-032 de 0,35 jornada" in texto and "juntas suman" in texto
    assert "No hay tarea de reserva" not in jt and "Tú decides" in jt


def test_cuadrilla_sin_carga_recibe_la_bolsa_y_su_capataz_la_toma(obra):
    """§17.7: si una adelantada deja a cielos sin carga el viernes, en el corte se le propone la bolsa."""
    obra.execute("UPDATE tareas SET fecha_inicio='2026-12-17', fecha_fin='2026-12-17' WHERE id='T-034'")
    hechos = cambios.proponer_bolsa_sin_carga(obra, "2026-12-18")
    cie = next(x for x in hechos if x["cuadrilla_id"] == "CUA-CIE")
    assert cie["jornadas"] < 0.5 and cie["propuesta"] and cie["propuesta"].startswith("TR-")
    assert cambios.proponer_bolsa_sin_carga(obra, "2026-12-18")[0]["nuevo"] is False         # idempotente
    m = obra.execute("SELECT * FROM mensajes WHERE clave LIKE 'bolsa:%' AND persona_id='PER-CAP-CIE'").fetchone()
    assert "no alcanza a media jornada" in m["texto"] and "Tú decides" in m["texto"]
    r = cambios.responder_bolsa(obra, "PER-CAP-CIE", {"clave": m["clave"]}, boton="Sí, la tomo")
    assert r["accion"] == "bolsa_aceptada"
    k = obra.execute("SELECT origen, estado FROM compromisos WHERE tarea_id=? AND fecha='2026-12-18'",
                     (cie["propuesta"],)).fetchone()
    assert tuple(k) == ("reserva", "comprometida")                                   # trabajo de reserva: fuera del PPC
    assert all(d["tarea_bloqueada"] for d in semana.hh_protegidas(obra)["detalle"])   # no se cuenta como protegida


def test_una_sola_formula_de_horas_hombre():
    """§17.6: trabajadores × 8 h × min(1, jornadas)."""
    assert reserva.horas_hombre(3, 0.5) == 12.0 and reserva.horas_hombre(3, 2.4) == 24.0
    assert semana.redondear(82.5) == 83 and semana.redondear(0.25, 1) == 0.3


def test_el_cierre_simulado_no_inventa_un_cierre_para_una_tarea_con_restriccion(obra):
    """last_planner B2: el cierre real no le pregunta al capataz por una tarea con restricción abierta; el simulado
    tampoco registra un cierre a su nombre. La causa queda «deducida de la restricción»."""
    from agente.db import siguiente_id
    rid = siguiente_id(obra, "restricciones", "RES-")
    obra.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, responsable_id, estado, creada, actualizada,
                    origen) VALUES(?, 'T-023', 'protocolo', 'Protocolo pendiente', 'PER-OT', 'escalada',
                    '2026-12-15 18:00', '2026-12-15 18:00', 'revision_plan')""", (rid,))
    hechos = dict((t, r) for t, r, _ in semana.simular_cierre(obra, "2026-12-16", "2026-12-16 17:10"))
    assert hechos.get("T-023") == "no_se_hizo"
    assert obra.execute("SELECT 1 FROM cierre_tarea WHERE tarea_id='T-023' AND fecha='2026-12-16'").fetchone() is None


def test_la_causa_raiz_sigue_la_cadena_de_tareas_previas(obra):
    """last_planner M5: «tarea previa» no es la raíz. T-020 no partió porque T-004 no terminó, y T-004 por material."""
    semana.sincronizar(obra)
    n = obra.execute("""UPDATE compromisos SET estado='no_cumplida', causa='material'
                        WHERE tarea_id='T-004' AND fecha='2026-12-15'""").rowcount
    assert n == 1
    assert semana.causa_raiz(obra, "T-020", "tarea_previa", "2026-12-16") == ("material", ["T-004"])
    assert semana.causa_raiz(obra, "T-020", "protocolo", "2026-12-16") == ("protocolo", [])


def test_una_reserva_ya_decidida_se_dice_en_femenino_y_con_quien():
    """erp M7: «Esa reserva ya está aceptada por el jefe de terreno.», y una vencida dice que venció."""
    class C:
        def execute(self, *_):
            class R:
                def fetchone(self_):
                    return {"nombre": "Jefe de terreno", "rol": "jefe_terreno", "empresa_id": None}
            return R()
    f = {"estado": "aceptado", "decidido_por": "PER-JT", "nota_decision": None}
    assert cambios._ya_decidida_txt(C(), f) == "Esa reserva ya está aceptada por el jefe de terreno."
    v = {"estado": "rechazado", "decidido_por": "agente", "nota_decision": cambios.VENCIDA + "el día ya pasó."}
    assert cambios._ya_decidida_txt(C(), v, "Esa propuesta") == "Esa propuesta venció: el día ya pasó."


def test_una_reserva_pendiente_queda_sin_efecto_si_la_tarea_se_libera(obra):
    """§17.1/§17.2: T-030 se libera por dato el miércoles; la reserva TR-01 que la cubría no queda colgando hasta el
    viernes, se cierra con la hora de la liberación."""
    from agente.db import siguiente_id
    rid = siguiente_id(obra, "restricciones", "RES-")
    obra.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-030'")
    obra.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, responsable_id, estado, creada, actualizada,
                    origen) VALUES(?, 'T-030', 'material', 'Sin pasta muro', 'PER-BOD', 'en_seguimiento',
                    '2026-12-15 09:00', '2026-12-15 09:00', 'revision_plan')""", (rid,))
    cid = cambios.proponer_reserva(obra, "T-030", "TR-01")
    assert cambios.vencer_propuestas(obra) == []
    obra.execute("""UPDATE restricciones SET estado='liberada', liberada_en='2026-12-15 11:40', liberada_como='dato',
                    liberada_por='agente', actualizada='2026-12-15 11:40' WHERE id=?""", (rid,))
    obra.execute("UPDATE tareas SET estado='liberada' WHERE id='T-030'")
    assert cid in cambios.vencer_propuestas(obra)
    f = obra.execute("SELECT estado, decidido_en, nota_decision FROM cambios_programa WHERE id=?", (cid,)).fetchone()
    assert f[0] == "rechazado" and f[1] == "2026-12-15 11:40" and "ya no hace falta" in f[2]
    with pytest.raises(ValueError, match="ya no hace falta"):
        cambios.aceptar(obra, cid, "PER-CAP-PIN")


def test_material_comprometido_con_lo_que_retiene_hoy_es_opcional(obra):
    """PEDIDO de MOTOR-A: antes de la revisión de las 18:00, las tareas de hoy sin cerrar retienen su material
    (motor._retienen_hoy). Con incluir_hoy=True esas filas van primero, con la fecha de hoy."""
    sin = reserva.material_comprometido(obra)
    con = reserva.material_comprometido(obra, incluir_hoy=True)
    hoy = [x for filas in con["compromisos"].values() for x in filas if x[0] == "2026-12-15"]
    assert hoy and not [x for filas in sin["compromisos"].values() for x in filas if x[0] == "2026-12-15"]
