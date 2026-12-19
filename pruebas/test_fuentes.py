"""Fuentes: frescura por fuente, la regla de las 17:30, homologación de códigos y stock sospechoso."""
import pytest

from agente import demo, fuentes
from agente.db import abrir, avanzar_reloj


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def _estado(c):
    return {f["fuente"]: f["estado"] for f in fuentes.frescura(c)}


def test_frescura_a_las_12_35_todo_al_dia(obra):
    e = _estado(obra)
    assert set(e) == set(fuentes.FUENTES)
    assert all(v == "al_dia" for v in e.values()), e
    assert fuentes.preguntas_1730(obra) == []                # antes de las 17:30 no se pregunta nada


def test_a_las_17_30_las_bases_semanales_estan_al_dia_y_no_se_pide_nada(obra):
    """ESPEC §19: programa, stock, órdenes de compra y protocolos se cargan una vez por semana. El martes 17:31 todas
    tienen 8 días o menos: no se pide ningún archivo (nada de «no me llegó la exportación de hoy»)."""
    avanzar_reloj("17:31", con=obra)
    f = {x["fuente"]: x for x in fuentes.frescura(obra)}
    for k in fuentes.SEMANALES:
        assert f[k]["estado"] == "al_dia" and f[k]["frecuencia"] == "semanal", (k, f[k])
    assert f["protocolos"]["ultima"] == "2026-12-14 17:30"            # planilla semanal del lunes
    assert f["stock"]["ultima"] == "2026-12-15 17:30"                 # kárdex semanal del martes
    assert "8 días" in f["stock"]["regla"]
    p = fuentes.preguntas_1730(obra)
    assert not [x for x in p if x["fuente"] in fuentes.SEMANALES]
    assert not any("No me llegó" in x["texto"] or "de hoy" in x["texto"] for x in p)


def test_las_cargas_semanales_de_la_semilla(obra):
    """Solo cargas semanales de stock, órdenes y protocolos (más la de la semana anterior); ninguna diaria."""
    filas = obra.execute("SELECT fuente, cargado_en FROM cargas WHERE fuente IN "
                         "('stock','ordenes_compra','protocolos') ORDER BY cargado_en, fuente").fetchall()
    assert [tuple(f) for f in filas] == [("ordenes_compra", "2026-12-09 17:30"), ("stock", "2026-12-09 17:30"),
                                         ("protocolos", "2026-12-14 17:30"),
                                         ("ordenes_compra", "2026-12-15 17:30"), ("stock", "2026-12-15 17:30")]


def test_el_viernes_las_bases_siguen_al_dia_sin_cargas_diarias(obra):
    avanzar_reloj("2026-12-18 17:31", con=obra)
    e = _estado(obra)
    assert all(e[k] == "al_dia" for k in fuentes.SEMANALES), e
    assert not [x for x in fuentes.preguntas_1730(obra) if x["fuente"] in fuentes.SEMANALES]


def test_la_carga_de_stock_del_martes_trae_una_fila_en_cuarentena(obra):
    avanzar_reloj("17:31", con=obra)
    stock = next(f for f in fuentes.frescura(obra) if f["fuente"] == "stock")
    assert stock["en_cuarentena"] == 1 and "40-118" in stock["motivo_cuarentena"]


def test_una_carga_semanal_de_stock_atrasada_se_pide_al_bodeguero_en_su_mensaje(obra):
    """Si la última carga de stock tiene más de 8 días, se pide al bodeguero (en su mensaje de las 18:00)."""
    obra.execute("DELETE FROM cargas WHERE fuente='stock'")
    obra.execute("INSERT INTO cargas(id, fuente, origen, nivel, cargado_en, filas, en_cuarentena) "
                 "VALUES('CAR-0901', 'stock', 'EXIST_EMI_2026-12-05.csv', 1, '2026-12-05 17:30', 15, 0)")
    avanzar_reloj("17:31", con=obra)
    assert _estado(obra)["stock"] == "atrasada"
    p = fuentes.preguntas_1730(obra)
    bod = [x for x in p if x["persona_id"] == "PER-BOD"]
    assert bod and bod[0]["fuente"] == "stock"
    assert "kárdex" in bod[0]["texto"] and "sábado 5" in bod[0]["texto"] and "más de 8 días" in bod[0]["texto"]
    assert "de hoy" not in bod[0]["texto"]


def test_una_planilla_de_protocolos_atrasada_se_pide_a_oficina_tecnica(obra):
    obra.execute("UPDATE cargas SET cargado_en='2026-12-04 17:30' WHERE fuente='protocolos'")
    avanzar_reloj("17:31", con=obra)
    p = [x for x in fuentes.preguntas_1730(obra) if x["fuente"] == "protocolos"]
    assert p and p[0]["persona_id"] == "PER-OT"
    assert "planilla semanal de protocolos" in p[0]["texto"] and "dormitorio 401" in p[0]["texto"]
    assert "PRO-20" in p[0]["texto"]


def test_homologacion_propone_con_conversion_y_confirma_una_vez(obra):
    assert fuentes.factor_de_conversion("PASTA MURO INTERIOR SACO 25KG", "kg", "saco") == 25
    assert fuentes.factor_de_conversion("PLANCHA YESO CARTON 15MM 1,2X2,4", "m2", "plancha") == pytest.approx(2.88)
    h = fuentes.proponer_equivalencia(obra, "material", "40-200", "LATEX VINILICO BLANCO TINETA 4 GALONES", "gl")
    assert (h["codigo_apu"], h["factor"], h["estado"]) == ("MAT-LATEX", 4.0, "propuesta")
    assert fuentes.traducir(obra, "material", "40-200", 8) is None            # en cuarentena hasta confirmar
    assert fuentes.proponer_equivalencia(obra, "material", "40-200", "otro nombre", "gl")["id"] == h["id"]
    preg = fuentes.pregunta_homologacion(obra, h)
    assert preg["persona_id"] == "PER-OT" and "una sola vez" in preg["texto"]
    assert h["id"] not in [x["id"] for x in fuentes.por_preguntar(obra)]       # ya se preguntó
    with pytest.raises(PermissionError):
        fuentes.confirmar_equivalencia(obra, h["id"], "PER-BOD")
    fuentes.confirmar_equivalencia(obra, h["id"], "PER-OT")
    assert fuentes.traducir(obra, "material", "40-200", 8) == ("MAT-LATEX", 2.0)


def test_homologacion_en_vivo_a_las_18(obra):
    """ESPEC §15.11: el código nuevo 40-118 se pregunta una vez a oficina técnica en su mensaje de las 18:00, con
    los botones «Sí, es el mismo» y «No». La respuesta queda en `homologacion` y el código sale de cuarentena."""
    assert fuentes.pregunta_homologacion_1800(obra) is None                  # 12:35: todavía no aparece
    avanzar_reloj("18:00", con=obra)
    q = fuentes.pregunta_homologacion_1800(obra)
    assert q["homologacion_id"] == "HOM-028" and q["persona_id"] == "PER-OT"
    assert q["botones"] == ["Sí, es el mismo", "No"] and q["clave"] == "homologacion:HOM-028"
    assert "40-118" in q["texto"] and "1 saco = 25 kg" in q["texto"] and "una sola vez" in q["texto"]
    assert fuentes.pregunta_homologacion_1800(obra) is None                  # se pregunta una sola vez
    mid = fuentes.enviar_pregunta_homologacion(obra)
    assert mid is None                                                        # ya no queda nada por preguntar
    r = fuentes.responder_homologacion(obra, "PER-OT", {"clave": q["clave"]}, boton="Sí, es el mismo")
    assert r["accion"] == "homologacion_confirmada" and r["estado"] == "confirmada"
    assert fuentes.traducir(obra, "material", "40-118", 50) == ("MAT-PASTA", 2.0)     # 50 kg = 2 sacos
    stock = next(f for f in fuentes.frescura(obra) if f["fuente"] == "stock")
    assert stock["en_cuarentena"] == 0 and "confirmado por oficina técnica" in stock["motivo_cuarentena"]
    m = obra.execute("SELECT texto FROM mensajes WHERE persona_id='PER-OT' AND clave='homologacion_respuesta:HOM-028'").fetchone()
    assert m and "no te lo vuelvo a preguntar" in m[0]
    again = fuentes.responder_homologacion(obra, "PER-OT", {"clave": q["clave"]}, boton="No")
    assert again["accion"] == "ya_decidida" and again["estado"] == "confirmada"


def test_homologacion_en_vivo_no_y_texto_ambiguo(obra):
    avanzar_reloj("18:00", con=obra)
    q = fuentes.pregunta_homologacion_1800(obra)
    r = fuentes.responder_homologacion(obra, "PER-OT", {"clave": q["clave"]}, texto="mmm déjame ver")
    assert r["accion"] == "repregunta"
    assert obra.execute("SELECT estado FROM homologacion WHERE id='HOM-028'").fetchone()[0] == "propuesta"
    r = fuentes.responder_homologacion(obra, "PER-OT", {"clave": q["clave"]}, boton="No")
    assert r["accion"] == "homologacion_rechazada"
    assert fuentes.traducir(obra, "material", "40-118", 50) is None
    with pytest.raises(PermissionError):                                       # solo oficina técnica confirma
        fuentes.confirmar_equivalencia(obra, "HOM-027", "PER-JT")


def test_homologacion_de_la_semilla(obra):
    h = fuentes.homologacion(obra)
    # la del martes 17:30 aún no aparece; HOM-027 (cielos ≠ empaste de muros) la rechazó oficina técnica el 11-12
    assert h["confirmadas"] == 41 and h["propuestas"] == 0 and h["rechazadas"] == 1
    # ERP → bodega: misma unidad (el ERP ya maneja sacos y planchas); APU → bodega: con conversión de unidades
    assert fuentes.traducir(obra, "material", "40-105", 3) == ("MAT-PASTA", 3.0)
    mat, cant = fuentes.traducir(obra, "material", "INS-2201", 28.8)          # 28,8 m² del presupuesto
    assert mat == "MAT-YC" and cant == pytest.approx(10.0)                     # = 10 planchas de 2,88 m²
    avanzar_reloj("17:31", con=obra)
    assert fuentes.homologacion(obra)["propuestas"] == 1


def test_el_lunes_bodega_calza_con_el_avance(obra):
    a = fuentes.alertas_stock(obra)
    assert a["dias"] == ["2026-12-14"]
    assert a["alertas"] == [] and a["destinatarios"] == []
    pasta = next(m for m in a["materiales"] if m["material_id"] == "MAT-PASTA")
    assert (pasta["teorico"], pasta["salidas"]) == (22.1, 23.0)              # 49 − 23 = 26 sacos el martes
    assert fuentes.avisar_stock_sospechoso(obra) == []


def test_escenario_salida_sin_registrar(tmp_path, monkeypatch):
    """El reporte del sanitario (REP-005, 16:45) ya no viene registrado en la semilla: llega con el reloj por el guion
    (agente/guion.py, MOTOR-C R8) y se registra con su «Sí, correcto». Por eso se avanza con demo.saltar, que pasa
    por los reportes del guion, y no moviendo solo el reloj."""
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    demo.reiniciar("demo")
    demo.saltar("17:50")
    with abrir() as obra:
        _salida_sin_registrar(obra)


def _salida_sin_registrar(obra):
    r = fuentes.escenario_salida_sin_registrar(obra, "MAT-ART")
    assert r["alerta"] == ("El martes 15, según el avance se debieron usar 3 artefactos sanitarios y bodega registra "
                           "1 salida: revisar.")
    a = fuentes.alertas_stock(obra)
    assert [(x["fecha"], x["material_id"]) for x in a["alertas"]] == [("2026-12-15", "MAT-ART")]
    assert a["destinatarios"] == ["PER-BOD", "PER-OT"]
    assert len(fuentes.avisar_stock_sospechoso(obra)) == 2
    # al día siguiente no se repite el mismo aviso
    avanzar_reloj("2026-12-16 18:00", con=obra)
    assert fuentes.alertas_stock(obra)["alertas"] == []


def test_vista(obra):
    v = fuentes.para_la_vista(obra)
    assert {"frescura", "preguntas_1730", "homologacion", "stock_sospechoso", "escalera"} <= set(v)
