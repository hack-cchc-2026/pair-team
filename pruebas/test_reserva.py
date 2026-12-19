"""Tarea de reserva (ESPEC §6): candidatas, filtros duros, orden lexicográfico y embudo explicable.

Se prueba sobre la demo del martes (12:35) para el miércoles 16, con los datos de seed.sql.
"""
import pytest

from agente import demo, reserva
from agente.db import abrir

NOMBRES = ("Carla", "Juan", "Rodrigo", "Héctor", "Luis", "Marcela", "Tomás", "Felipe", "Patricio", "Sergio", "Miguel")


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def _cand(e, cid):
    return next(x for x in e["candidatas"] if x["id"] == cid)


def test_t017_propone_tr05_y_guarda_tr06_por_cercania(obra):
    e = reserva.embudo(obra, "T-017")
    assert e["fecha"] == "2026-12-16"
    assert e["propuesta_id"] == "TR-05" and e["siguiente_id"] == "TR-06"
    assert e["pasan"] == ["TR-05", "TR-06"]
    assert e["propuesta"]["criterio"]["criterio"] == "cercania"          # 1 piso contra 2
    assert "1 piso" in e["propuesta"]["criterio"]["detalle"]
    # Del plan de cielos ninguna se puede adelantar: secuencia o recinto ocupado.
    assert "tarea_previa" in _cand(e, "T-029")["fallas"]
    assert _cand(e, "T-041")["descarte"]["filtro"] == "tarea_previa"
    assert "recinto_libre" in _cand(e, "T-034")["fallas"]
    assert e["botones"] == ["Sí, la tomo", "Ver otra"]
    assert "TR-05" in e["mensaje"] and "media jornada" in e["mensaje"]


def test_tr05_pasa_los_seis_chequeos_con_valores(obra):
    tr05 = reserva.embudo(obra, "T-017")["propuesta"]
    chequeos = {c["filtro"]: c for c in tr05["chequeos"]}
    assert all(c["pasa"] for c in chequeos.values())
    assert "yeso cartón: pide 6 planchas" in chequeos["material"]["valor"]
    assert "3 de 3" in chequeos["cuadrilla"]["valor"]
    assert "andamio" in chequeos["equipo"]["valor"]
    assert "0,50 jornada" in chequeos["tamano"]["valor"]


def test_pintura_adelanta_t035_del_viernes(obra):
    e = reserva.embudo(obra, "T-020")
    assert e["propuesta_id"] == "T-035" and e["siguiente_id"] == "T-031"
    assert e["propuesta"]["grupo"] == "plan"
    assert e["propuesta"]["criterio"]["criterio"] == "destraba"          # holgura 1 contra 2
    assert _cand(e, "T-031")["criterio"]["criterio"] == "origen"         # plan antes que la bolsa (TR-01)
    assert e["pasan"] == ["T-035", "T-031", "TR-01"]
    for tr in ("TR-02", "TR-03", "TR-04"):
        assert _cand(e, tr)["descarte"]["filtro"] == "tamano"
    assert "es de tu plan" in e["explicacion"] and "viernes" in e["explicacion"]


def test_tabiqueria_no_tiene_reserva_y_lo_dice(obra):
    e = reserva.embudo(obra, "T-023")
    assert e["propuesta"] is None and e["pasan"] == []
    assert _cand(e, "T-032")["descarte"]["filtro"] == "tamano"           # 0,35 jornada
    assert _cand(e, "T-033")["descarte"]["filtro"] == "tamano"           # 0,48 jornada
    for tr in ("TR-07", "TR-10"):
        assert _cand(e, tr)["descarte"]["filtro"] == "material"          # montante: pide 20, hay 10
    assert "no hay reserva" in e["explicacion"] and "jefe de terreno" in e["explicacion"]
    assert e["botones"] == []


def test_si_solo_falla_el_tamano_lo_dice_exactamente(obra):
    """ESPEC §15.6: nunca «no tengo reserva que pase la receta» si hay tareas que pasan todo menos el tamaño."""
    e = reserva.embudo(obra, "T-023")
    chicas = {x["id"]: x["jornadas"] for x in e["solo_tamano"]}
    assert chicas["T-032"] == 0.35 and chicas["T-033"] == 0.48
    assert all(j < reserva.MEDIA_JORNADA for j in chicas.values())
    f = reserva.frase_sin_reserva(e)
    assert f.startswith(f"tengo {len(chicas)} tareas que pasan la receta (T-032 de 0,35 jornada, T-033 de 0,48")
    assert "cada una es de menos de media jornada" in f and f.endswith("lo ve el jefe de terreno")
    assert "no tengo reserva" not in f.lower() and "media jornada, T-033" not in f
    assert "pasan toda la receta, pero cada una es de menos de media jornada" in e["explicacion"]
    t = reserva.tarjeta(e)
    assert t["frase_sin_reserva"] == f and t["solo_tamano"] == e["solo_tamano"]
    # si nada pasa la receta, lo dice de otra forma (y no inventa tareas chicas)
    e2 = dict(e, solo_tamano=[])
    assert reserva.frase_sin_reserva(e2).startswith("ninguna tarea adelantable ni de la bolsa pasa la receta")


def test_el_mensaje_dice_hoy_si_la_decision_es_del_mismo_dia(obra):
    """ESPEC §15.4: la reserva sin decidir entra al plan de las 07:00; ese día el texto dice «hoy», no «mañana»."""
    from agente.db import avanzar_reloj
    assert reserva.embudo(obra, "T-017")["mensaje"].startswith("Mañana miércoles no puede partir")
    avanzar_reloj("2026-12-16 07:00", con=obra)
    assert reserva.embudo(obra, "T-017")["mensaje"].startswith("Hoy no puede partir")


def test_bolsa_pasan_tres_de_doce(obra):
    b = reserva.resumen_bolsa(obra, "2026-12-16")
    assert b["total"] == 12
    assert b["pasan"] == ["TR-01", "TR-05", "TR-06"]


def test_orden_lexicografico_es_reproducible(obra):
    a = reserva.embudo(obra, "T-020")
    b = reserva.embudo(obra, "T-020")
    assert [x["id"] for x in a["candidatas"]] == [x["id"] for x in b["candidatas"]]
    claves = [tuple(x["clave"]) for x in a["candidatas"] if x["pasa"]]
    assert claves == sorted(claves)


def test_elegir_reservas_no_repite_candidatas(obra):
    r = reserva.elegir_reservas(obra, ["T-017", "T-020", "T-023", "T-030", "T-036"], mantener=False)
    assert r["T-017"] == "TR-05" and r["T-020"] == "T-035" and r["T-023"] is None
    usadas = [v for v in r.values() if v]
    assert len(usadas) == len(set(usadas))
    assert r["T-030"] == "TR-01"                     # T-035 ya está tomada por T-020


def test_media_jornada_es_filtro_duro(obra):
    e = reserva.embudo(obra, "T-020")
    tr02 = _cand(e, "TR-02")
    assert not tr02["pasa"] and "0,39 jornada" in tr02["descarte"]["valor"]


def test_describir_sirve_para_plan_y_bolsa(obra):
    assert reserva.describir(obra, "TR-05") == "el cielo del pasillo del piso 4 (TR-05)"
    assert reserva.describir(obra, "T-035") == "la segunda mano del pasillo del piso 2 (T-035)"


def test_vista_y_textos_sin_nombres(obra):
    v = reserva.para_la_vista(obra)
    assert {"fecha", "embudos", "bolsa", "criterios", "filtros"} <= set(v)
    texto = reserva.texto_embudo(reserva.embudo(obra, "T-017")) + reserva.embudo(obra, "T-023")["mensaje"]
    assert not any(n in texto for n in NOMBRES)
