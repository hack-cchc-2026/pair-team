"""Ronda 5 · STOCK: bloqueantes de VERIFICACION_R4 en stock, seguimiento y escenarios de la demo.

Cada prueba parte de una foto del camino del guion (martes 13:05, 18:00, 18:15 y miércoles 07:00) y usa los textos
exactos de la evidencia.
"""
import os
import re
import shutil
import sqlite3

import pytest

from agente import demo, stock
from agente.db import abrir
from agente.seguimiento import cantidad_de_equipo


def _guardar(base, destino):
    src, dst = sqlite3.connect(base), sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    """El camino del guion una sola vez: martes con «No hay nada pedido» de bodega, hasta el miércoles 07:00."""
    carpeta = tmp_path_factory.mktemp("fotos_stock_r5")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    try:
        demo.reiniciar("demo")
        demo.avanzar("2026-12-15 12:40")
        demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
        demo.entrante("PER-CAP-TAB", boton="Dormitorio")
        demo.saltar("13:05")
        _guardar(base, carpeta / "t1305.db")
        demo.saltar("18:00")
        _guardar(base, carpeta / "t1800.db")
        demo.entrante("PER-CAP-TAB", boton="Quedó en estructura")
        demo.entrante("PER-BOD", "No hay nada pedido.")
        demo.saltar("18:15")
        _guardar(base, carpeta / "t1815.db")
        demo.saltar("19:30")
        demo.entrante("PER-CAP-CIE", boton="Acepto la reserva")
        demo.entrante("PER-CAP-PIN", boton="Acepto la reserva")
        demo.saltar("manana_07:00")
        _guardar(base, carpeta / "x0700.db")
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return carpeta


@pytest.fixture
def foto(fotos, tmp_path, monkeypatch):
    def cargar(nombre):
        destino = tmp_path / f"{nombre}.db"
        shutil.copy(fotos / f"{nombre}.db", destino)
        monkeypatch.setenv("OBRA_DB", str(destino))
        monkeypatch.setenv("IA_APAGADA", "1")
        monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
        return destino
    return cargar


def _uno(sql, *args):
    with abrir() as c:
        f = c.execute(sql, args).fetchone()
        return f[0] if f and len(f) == 1 else (tuple(f) if f else f)


def _todas(sql, *args):
    with abrir() as c:
        return [tuple(f) for f in c.execute(sql, args).fetchall()]


def _ultimo():
    return _uno("SELECT COALESCE(MAX(rowid),0) FROM mensajes")


def _salientes(desde, persona=None):
    sql = "SELECT persona_id, texto FROM mensajes WHERE direccion='saliente' AND rowid>?"
    return [t for p, t in _todas(sql, desde) if persona in (None, p)]


# ---------------------------------------------------------------- en_vivo_adversarial #7: «libero uno del piso 2»
@pytest.mark.parametrize("texto, n", [("Sí, libero uno del piso 2", 1), ("Sí, libero uno", 1),
                                      ("libero 2 andamios del piso 3", 2), ("Sí, conseguí dos andamios", 2),
                                      ("sí, queda uno libre en el depto 402", 1), ("Sí", 1)])
def test_cantidad_de_equipo_ignora_el_piso(texto, n):
    assert cantidad_de_equipo(texto) == n


def test_libero_uno_del_piso_2_deja_un_andamio(foto):
    foto("t1815")
    assert _uno("SELECT disponibles FROM disponibilidad_equipo WHERE equipo_id='EQ-AND' AND fecha='2026-12-17'") == 0
    demo.entrante("PER-JT", "Sí, libero uno del piso 2")
    assert _uno("SELECT disponibles FROM disponibilidad_equipo WHERE equipo_id='EQ-AND' AND fecha='2026-12-17'") == 1
    nota = _uno("SELECT nota FROM disponibilidad_equipo WHERE equipo_id='EQ-AND' AND fecha='2026-12-17'")
    assert "Los dos andamios están ocupados" not in (nota or "")
    assert "libero uno del piso 2" in nota


# ---------------------------------------------------------------- ui_ux #2: «Bodega repone pasta muro» tras el «no»
def test_stock_repone_tras_el_no_libera_por_dato(foto):
    foto("t1815")
    desde = _ultimo()
    por_respuesta = _uno("SELECT count(*) FROM restricciones WHERE liberada_como='respuesta'")
    demo.escenario("stock_repone")
    # «Liberadas por WhatsApp» no sube: el dato de stock no es una respuesta de nadie
    assert _uno("SELECT count(*) FROM restricciones WHERE liberada_como='respuesta'") == por_respuesta
    filas = _todas("SELECT tarea_id, estado, liberada_como FROM restricciones WHERE tipo='material' "
                   "AND tarea_id IN ('T-030','T-036','T-042') AND origen='revision_plan'")
    assert {t for t, _, _ in filas} == {"T-030", "T-036", "T-042"}
    assert all(e == "liberada" and como == "dato" for _, e, como in filas), filas
    assert _uno("SELECT count(*) FROM restricciones WHERE liberada_como='respuesta' AND liberada_por='PER-BOD'") == 0
    al_jt = " ".join(_salientes(desde, "PER-JT"))
    assert "respondió" not in al_jt
    assert "cambió un dato" in al_jt


# ---------------------------------------------------------------- ui_ux #1 (parte motor): la restricción de arrastre
def test_arrastre_de_t020_queda_a_cargo_de_quien_se_le_aviso(foto):
    foto("t1815")
    r = _uno("SELECT id, responsable_id, estado FROM restricciones WHERE tarea_id='T-020' AND tipo='tarea_previa'")
    assert r is not None
    rid, responsable, estado = r
    assert responsable == "PER-CAP-PIN"                  # el capataz de pintura recibió el aviso; el de cielos no
    assert estado != "abierta"
    assert not _uno("SELECT 1 FROM ajustes WHERE clave=?", f"esperando:{rid}")      # nadie «esperando respuesta»
    avisos_a_cielos = _todas("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CIE' AND direccion='saliente' "
                             "AND texto LIKE '%primera mano del estar 302%'")
    assert not avisos_a_cielos


# ---------------------------------------------------------------- last_planner #3 y datos_simulados #2: el desglose
def _cierre(tarea_id, pct, hora):
    with abrir() as c:
        cap = c.execute("SELECT cu.capataz_id FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?",
                        (tarea_id,)).fetchone()[0]
        c.execute("INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, hora, "
                  "confirmado) VALUES(?,?,?,?,?,?,1)", (hora[:10], tarea_id, cap, "terminada" if pct >= 100 else "parcial",
                                                         pct, hora))


def test_detalle_de_t036_sigue_el_desglose_vigente(foto):
    foto("x0700")
    antes = _uno("SELECT detalle FROM restricciones WHERE tarea_id='T-036' AND tipo='material' AND origen='revision_plan'")
    assert "26 en bodega − 8 para T-018 (mié) − 18 para T-020 (mié, hoy bloqueada) = 0" in antes
    demo.saltar("17:00")
    _cierre("T-018", 100, "2026-12-16 17:05")          # el cierre de las 17:00: T-018 gastó sus 8 sacos
    demo.saltar("18:15")
    detalle = _uno("SELECT detalle FROM restricciones WHERE tarea_id='T-036' AND tipo='material' AND origen='revision_plan'")
    assert "hoy bloqueada" not in detalle
    assert "quedan 5 libres para el viernes" in detalle
    assert "18 en bodega − 13 para T-030 (jue) = 5 para el viernes" in detalle
    # y es el mismo desglose que calcula el motor ahora (Mañana): uno solo en vista y mensajes
    from agente.motor import revisar_recetas
    with abrir() as c:
        rev = revisar_recetas(con=c)
    vigente = [h["detalle"] for h in rev["restricciones"] if h["tarea_id"] == "T-036" and h["tipo"] == "material"]
    assert vigente == [detalle]


# ---------------------------------------------------------------- last_planner #5: sin cierre no se libera T-036
def test_sin_cierre_no_libera_t036(foto):
    """Con motor._retienen_hoy de MOTOR-A (12:3x): sin cierre, T-018 sigue reteniendo sus 8 sacos."""
    foto("x0700")
    desde = _ultimo()
    demo.saltar("18:00")
    assert _uno("SELECT estado FROM restricciones WHERE tarea_id='T-036' AND tipo='material' "
                "AND origen='revision_plan'") != "liberada"
    todo = " ".join(_salientes(desde))
    assert "T-036 ya puede partir" not in todo and "T-036) ya puede partir" not in todo
    assert "la de T-020 queda libre" not in " ".join(_salientes(desde, "PER-CAP-PIN"))


# ---------------------------------------------------------------- datos_simulados #1: las 120 planchas
def test_llegada_de_las_planchas_entra_al_stock(foto):
    foto("x0700")
    assert _uno("SELECT estado FROM pedidos WHERE id='PED-01'") == "confirmado"
    demo.saltar("08:30")
    assert _uno("SELECT estado FROM pedidos WHERE id='PED-01'") == "recibido"
    recs = _todas("SELECT cantidad, fecha_hora, persona_id FROM recepciones WHERE material_id='MAT-YC'")
    assert recs == [(120.0, "2026-12-16 07:15", None)]       # por dato del pedido: nadie de bodega lo avisó
    with abrir() as c:
        e = stock.esperado(c, "MAT-YC")
    assert e["fuente"] == "por_regularizar" and e["dato"] >= 120
    assert abs(e["cantidad"] - max(0.0, e["dato"] - sum(x[1] for x in e["consumos"]))) < 1e-9
    assert e["cantidad"] > 0                                  # ya no «0 planchas»
    # el aviso al capataz salió una sola vez
    assert _uno("SELECT count(*) FROM mensajes WHERE texto LIKE '%llegaron 120 planchas%'") >= 1
    demo.saltar("09:00")
    assert _uno("SELECT count(*) FROM recepciones WHERE material_id='MAT-YC'") == 1


def test_llegada_de_las_planchas_no_se_suma_como_que_llegan(foto):
    """Con motor._llegadas sin 'recibido' (MOTOR-A, 12:3x): lo que llegó está en el stock, no «que llegan»."""
    foto("x0700")
    demo.saltar("08:30")
    from agente.motor import revisar_recetas
    with abrir() as c:
        rev = revisar_recetas(con=c)
    llegan = [d["llegan"] for t in rev["desglose"].values() for m, d in t.items() if m == "MAT-YC"]
    assert llegan and all(x == 0 for x in llegan)


def test_bodega_avisa_las_planchas_y_el_pedido_queda_recibido(foto):
    foto("t1305")
    demo.entrante("PER-BOD", "Llegaron 120 planchas de yeso cartón")
    assert _uno("SELECT estado FROM pedidos WHERE id='PED-01'") == "recibido"
    demo.saltar("manana_08:30")
    assert _uno("SELECT count(*) FROM recepciones WHERE material_id='MAT-YC'") == 1    # no se cuenta dos veces


# ---------------------------------------------------------------- datos_simulados #3: stock sospechoso por conteo
def test_conteo_con_mas_de_15_por_ciento_dispara_stock_sospechoso(foto):
    foto("t1800")
    desde = _ultimo()
    demo.entrante("PER-BOD", "No, hay 20")
    assert _uno("SELECT cantidad FROM conteos ORDER BY rowid DESC LIMIT 1") == 20
    alertas = _todas("SELECT persona_id, texto FROM mensajes WHERE direccion='saliente' AND rowid>? "
                     "AND clave LIKE 'stock_sospechoso_conteo:%'", desde)
    assert {p for p, _ in alertas} == {"PER-BOD", "PER-OT"}
    texto = alertas[0][1]
    assert "20 sacos de pasta muro" in texto and "esperado era 26" in texto and "23 %" in texto
    assert "No acusa" in texto
    with abrir() as c:
        vista = {m["material_id"]: m for m in stock.para_la_vista(c)}
    assert vista["MAT-PASTA"]["sospechoso"]["diferencia_pct"] == 23


def test_conteo_que_cuadra_no_alerta(foto):
    foto("t1800")
    desde = _ultimo()
    demo.entrante("PER-BOD", "No, hay 24")                     # 8 %: dentro del margen
    assert not _todas("SELECT 1 FROM mensajes WHERE rowid>? AND clave LIKE 'stock_sospechoso_conteo:%'", desde)


# ---------------------------------------------------------------- en_vivo_adversarial #5 (parte de stock.interpretar)
@pytest.mark.parametrize("texto, n", [("No, hay dieciocho", 18), ("no, hay diecisiete", 17), ("No, hay 18", 18),
                                      ("están los 26", 26)])
def test_conteo_en_palabras_es_un_conteo(foto, texto, n):
    foto("t1800")
    desde = _ultimo()
    demo.entrante("PER-BOD", texto)
    assert _uno("SELECT cantidad FROM conteos ORDER BY rowid DESC LIMIT 1") == n
    assert "no hay pedido" not in " ".join(_salientes(desde, "PER-JT"))
    assert not _todas("SELECT 1 FROM restricciones WHERE estado='escalada' AND tipo='material'")


# ================================================================ Ronda 6 · bloqueantes de VERIFICACION_R5 (STOCK)
# ---------------------------------------------------------------- datos_simulados #1: «hay N <otro material>»
@pytest.mark.parametrize("texto, material", [("Hay 10 artefactos", "MAT-ART"),
                                             ("conté 10 artefactos sanitarios", "MAT-ART"),
                                             ("tenemos 12 planchas", "MAT-YC"),
                                             ("de cerámica hay 76 m2", "MAT-CERAM")])
def test_conteo_de_otro_material_no_es_el_de_pasta(foto, texto, material):
    foto("t1800")
    desde = _ultimo()
    with abrir() as c:
        assert "MAT-PASTA" in [m["id"] for m in stock._conteos_pedidos(c)]
    demo.entrante("PER-BOD", texto)
    assert _uno("SELECT material_id FROM conteos ORDER BY rowid DESC LIMIT 1") == material
    assert not _todas("SELECT 1 FROM conteos WHERE material_id='MAT-PASTA' AND fecha_hora>='2026-12-15 18:00'")
    with abrir() as c:
        assert "MAT-PASTA" in [m["id"] for m in stock._conteos_pedidos(c)]     # el conteo de pasta sigue pendiente
    assert not _todas("SELECT 1 FROM ajustes WHERE clave LIKE 'stock_sospechoso_conteo:%:MAT-PASTA'")
    assert not _todas("SELECT tarea_id FROM restricciones WHERE tarea_id IN ('T-030','T-036','T-042') AND tipo='material' "
                      "AND estado='liberada'")
    al_jt = " ".join(_salientes(desde, "PER-JT"))
    assert "sacos" not in al_jt and "El bodeguero respondió" not in al_jt, al_jt


@pytest.mark.parametrize("hora", ["17:30", "18:05"])
def test_la_alerta_de_stock_sospechoso_deja_su_conteo_pedido(foto, hora):
    """El aviso de bodega pide contar el material de la alerta (artefactos en el camino del guion): queda como conteo
    pedido, venga dentro del mensaje de las 18:00 o suelto después."""
    foto("t1305")
    demo.saltar(hora)
    r = (demo.escenario("salida_sin_registrar") or {}).get("resultado") or {}
    if not r.get("alerta"):
        pytest.skip("el escenario no dejó alerta en este camino")
    demo.saltar("18:10")
    mat = r["material_id"]
    assert _uno("SELECT valor FROM ajustes WHERE clave=?", f"conteo_pedido:2026-12-15:{mat}")
    with abrir() as c:
        m = c.execute("SELECT * FROM materiales WHERE id=?", (mat,)).fetchone()
        pedidos = [x["id"] for x in stock._conteos_pedidos(c)]
    assert mat in pedidos
    if "MAT-PASTA" in pedidos:
        # «Sí, están» contesta la pregunta de conteo (pasta), no el «¿cuánto hay?» de la alerta
        demo.entrante("PER-BOD", "Sí, están")
        assert _uno("SELECT material_id FROM conteos ORDER BY rowid DESC LIMIT 1") == "MAT-PASTA"
    from agente import avisos
    demo.entrante("PER-BOD", f"Hay 10 {avisos.material_corto(m['nombre'])}")
    assert _uno("SELECT material_id, cantidad FROM conteos ORDER BY rowid DESC LIMIT 1") == (mat, 10)


# ---------------------------------------------------------------- datos_simulados #2: el consumo del día no se resta dos veces
def test_esperado_del_martes_es_el_del_erp(foto):
    foto("t1815")
    with abrir() as c:
        for mat, erp in [("MAT-YC", 0), ("MAT-COND", 10), ("MAT-CAJA", 10), ("MAT-TORN", 25)]:
            e = stock.esperado(c, mat)
            assert e["cantidad"] == erp and not e["consumos"], (mat, e)


@pytest.mark.parametrize("texto, material", [("conté 10 cajas eléctricas", "MAT-CAJA"),
                                             ("hay 10 tiras de conduit", "MAT-COND")])
def test_conteo_igual_al_erp_no_alerta(foto, texto, material):
    foto("t1815")
    desde = _ultimo()
    demo.entrante("PER-BOD", texto)
    assert _uno("SELECT material_id, cantidad FROM conteos ORDER BY rowid DESC LIMIT 1") == (material, 10)
    assert not _todas("SELECT 1 FROM mensajes WHERE rowid>? AND clave LIKE 'stock_sospechoso_conteo:%'", desde)


def test_tras_la_llegada_hay_120_planchas(foto):
    foto("x0700")
    demo.saltar("08:30")
    with abrir() as c:
        assert stock.esperado(c, "MAT-YC")["cantidad"] == 120


# ---------------------------------------------------------------- datos_simulados #3: «Llegaron las 120 planchas»
def test_bodega_confirma_la_llegada_por_dato_sin_duplicar(foto):
    foto("x0700")
    demo.saltar("08:30")
    desde = _ultimo()
    demo.entrante("PER-BOD", "Llegaron las 120 planchas")
    assert _todas("SELECT cantidad, persona_id FROM recepciones WHERE material_id='MAT-YC'") == [(120.0, "PER-BOD")]
    with abrir() as c:
        assert stock.esperado(c, "MAT-YC")["cantidad"] == 120
    demo.entrante("PER-JT", "¿cuántas planchas hay?")
    al_jt = " ".join(_salientes(desde, "PER-JT"))
    assert "236" not in al_jt and "240" not in al_jt, al_jt


# ---------------------------------------------------------------- en_vivo_adversarial #11
def test_no_hay_26_hay_como_22_es_22(foto):
    foto("t1800")
    demo.entrante("PER-BOD", "no hay 26, hay como 22")
    assert _uno("SELECT material_id, cantidad FROM conteos ORDER BY rowid DESC LIMIT 1") == ("MAT-PASTA", 22)


def test_pasado_manana_son_dos_dias():
    from agente.seguimiento import fecha_escrita
    assert fecha_escrita("llega pasado mañana a las 9", "2026-12-15", "2026-12-16") == "2026-12-17"
    assert fecha_escrita("llega mañana a las 9", "2026-12-15", "2026-12-16") == "2026-12-16"


def test_bodega_avisa_hora_del_pedido_en_palabras(foto):
    foto("t1305")
    with abrir() as c:
        r = stock.aviso_de_pedido(c, "PER-BOD", "llegan ciento veinte planchas mañana a las diez")
    assert r and r["pedido"] == "PED-01" and r["cantidad"] == 120
    assert _uno("SELECT fecha_llegada, hora_llegada, estado FROM pedidos WHERE id='PED-01'") == \
        ("2026-12-16", "10:00", "confirmado")
    assert "planchas de plancha" not in r["texto"] and "10:00" in r["texto"]
    with abrir() as c:
        r = stock.aviso_de_pedido(c, "PER-BOD", "las planchas llegan pasado mañana a las 9")
    assert _uno("SELECT fecha_llegada, hora_llegada FROM pedidos WHERE id='PED-01'") == ("2026-12-17", "09:00")
    with abrir() as c:                                  # no dice el material y hay dos pedidos abiertos: no se adivina
        assert stock.aviso_de_pedido(c, "PER-BOD", "llega pasado mañana a las 9") is None
        assert stock.aviso_de_pedido(c, "PER-BOD", "¿llegan mañana las planchas?") is None


# ---------------------------------------------------------------- menores
def test_conteo_de_dos_materiales_con_un_solo_signo():
    m1 = {"unidad": "saco", "nombre": "Pasta muro (saco de 25 kg)"}
    m2 = {"unidad": "tira", "nombre": "Perfil para cielo"}
    texto = stock.linea_de_conteo(None, [(m1, 18, "crítico"), (m2, 66, "margen estrecho")])
    assert texto.count("¿") == 1 and "¿hay 18 sacos de pasta muro y 66 tiras" in texto, texto


def test_stock_repone_despues_del_conteo_manda_el_erp(foto):
    foto("t1800")
    demo.entrante("PER-BOD", "Sí, están")
    with abrir() as c:
        assert stock.dato(c, "MAT-PASTA")[1] == "conteo"
    demo.saltar("19:00")
    demo.escenario("stock_repone")
    with abrir() as c:
        cantidad, fuente, _ = stock.dato(c, "MAT-PASTA")
    assert fuente == "erp" and cantidad == 60


def test_si_estan_anota_los_dos_materiales_de_la_pregunta(foto):
    foto("t1800")
    with abrir() as c:
        from agente.db import guardar_ajuste
        guardar_ajuste(c, "conteo_pedido:2026-12-15:MAT-PCIE", "margen estrecho")
    demo.entrante("PER-BOD", "Sí, están")
    assert {m for (m,) in _todas("SELECT material_id FROM conteos WHERE fecha_hora>='2026-12-15 18:00'")} == \
        {"MAT-PASTA", "MAT-PCIE"}


# ================================================================ Ronda 8 · VERIFICACION_R7 (STOCK)
# ---------------------------------------------------------------- datos #1: la cantidad de una llegada escrita
@pytest.mark.parametrize("texto, material, cantidad", [
    ("llegó el camión a las 6 con 40 sacos de pasta", "MAT-PASTA", 40),
    ("Llegaron 2 pallets de pasta muro, 40 sacos", "MAT-PASTA", 40),
    ("llegó la guía 38561 con 30 m2 de cerámica", "MAT-CERAM", 30),
    ("Llegaron las planchas, la guía es la 40211", "MAT-YC", 120),            # la del pedido PED-01, nunca la guía
    ("recibimos 30 m2 de cerámica de la guía 38561", "MAT-CERAM", 30),        # controles de la evidencia
    ("llegaron 40 sacos de pasta, guía 77120", "MAT-PASTA", 40)])
def test_la_cantidad_de_la_llegada_no_es_la_hora_ni_la_guia(foto, texto, material, cantidad):
    foto("t1815")
    with abrir() as c:
        antes = stock.disponible(c, material)[0]
    demo.entrante("PER-BOD", texto)
    assert _todas("SELECT material_id, cantidad FROM recepciones WHERE persona_id='PER-BOD'") == [(material, cantidad)]
    with abrir() as c:
        assert stock.disponible(c, material)[0] == antes + cantidad


def test_llego_el_camion_a_las_7_con_las_120_planchas_confirma_120(foto):
    foto("x0700")
    demo.saltar("08:30")
    desde = _ultimo()
    demo.entrante("PER-BOD", "llegó el camión a las 7 con las 120 planchas")
    assert _todas("SELECT cantidad, persona_id FROM recepciones WHERE material_id='MAT-YC'") == [(120.0, "PER-BOD")]
    with abrir() as c:
        assert stock.esperado(c, "MAT-YC")["cantidad"] == 120
    todo = " ".join(_salientes(desde))
    assert "7 planchas" not in todo and "hay 7" not in todo, todo


@pytest.mark.parametrize("texto, motivo", [("llegaron 1000 sacos de pasta", "dudosa"),
                                           ("llegaron 3 pallets de pasta", "ambigua"),
                                           ("llegaron 40 sacos y 20 sacos de pasta", "ambigua"),
                                           ("llegó la guía 38561", "sin_material")])
def test_llegada_dudosa_se_pregunta_y_no_se_anota(foto, texto, motivo):
    foto("t1815")
    with abrir() as c:
        r = stock.interpretar(c, "PER-BOD", texto, preguntar=True)
    assert r["tipo"] == "pregunta" and r["motivo"] == motivo and "No lo anoté" in r["texto"] or "no lo anoté" in r["texto"]
    assert "38561" not in r["texto"]
    assert not _todas("SELECT 1 FROM recepciones WHERE persona_id='PER-BOD'")
    demo.entrante("PER-BOD", texto)                       # por la ruta de siempre tampoco se anota nada
    assert not _todas("SELECT 1 FROM recepciones WHERE persona_id='PER-BOD'")


def test_si_llegaron_1000_despues_de_la_pregunta_se_anota(foto):
    foto("t1815")
    with abrir() as c:
        assert stock.interpretar(c, "PER-BOD", "llegaron 1000 sacos de pasta", preguntar=True)["tipo"] == "pregunta"
        r = stock.interpretar(c, "PER-BOD", "Sí, llegaron 1000", preguntar=True)
    assert r["tipo"] == "recepcion" and r["cantidad"] == 1000


def test_conteo_de_la_alerta_vuelve_sobre_la_alerta(foto):
    foto("t1305")
    demo.saltar("17:30")
    r = (demo.escenario("salida_sin_registrar") or {}).get("resultado") or {}
    if not r.get("alerta"):
        pytest.skip("el escenario no dejó alerta en este camino")
    demo.saltar("18:10")
    a_bod = " ".join(_salientes(0, "PER-BOD"))
    a_ot = " ".join(_salientes(0, "PER-OT"))
    assert "¿Lo puedes contar" in a_bod and "contar en bodega" not in a_ot and "Le pedí a bodega" in a_ot
    desde = _ultimo()
    demo.entrante("PER-BOD", "Hay 10 artefactos")
    a_ot = " ".join(_salientes(desde, "PER-OT"))
    assert "bodega contó 10 artefactos" in a_ot, a_ot


# ---------------------------------------------------------------- erp #1 y menor 6: cambiar una reserva ya aceptada
def test_el_jefe_de_terreno_cambia_la_reserva_aceptada_por_la_vista(foto):
    foto("x0700")
    from agente import cambios
    with abrir() as c:
        previa = cambios.aceptada_de(c, "T-017")
    assert previa and previa["tarea_id"] == "TR-05"
    with pytest.raises(PermissionError):
        demo.cambiar_reserva("T-017", "TR-06", "PER-JO")
    desde = _ultimo()
    r = demo.cambiar_reserva("T-017", "TR-06", "PER-JT")
    assert r["accion"] == "cambiada"
    filas = _todas("""SELECT tarea_id, estado FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada='T-017'
                      AND estado='aceptado'""")
    assert filas == [("TR-06", "aceptado")]
    avisos_cap = _todas("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CIE' AND direccion='saliente' AND rowid>?",
                        desde)
    assert len(avisos_cap) == 1, avisos_cap


def test_el_dato_separa_lo_contado_de_lo_que_llego_despues(foto):
    foto("t1800")
    demo.entrante("PER-BOD", "Sí, están")
    demo.entrante("PER-BOD", "Llegaron 40 sacos de pasta muro")
    with abrir() as c:
        e = stock.esperado(c, "MAT-PASTA")
    assert e["fuente"] == "conteo" and e["cantidad"] == 66 and e["contado"] == 26 and e["llegadas_despues"] == 40


# ================================================================ R8 menores (coordinador 16:1x)
# ---------------------------------------------------------------- en_vivo_adversarial menor 9: mensajes de las 07:00
def _capataz_con_plan():
    f = _uno("SELECT persona_id FROM mensajes WHERE clave LIKE 'plan:2026-12-16:%' ORDER BY id LIMIT 1")
    if not f:
        pytest.skip("nadie recibió «¿Parte la cuadrilla?» el miércoles en este camino")
    return f


def test_partimos_pero_sin_andamio_no_es_partio(foto):
    foto("x0700")
    cap = _capataz_con_plan()
    desde = _ultimo()
    demo.entrante(cap, "partimos pero sin andamio")
    assert _uno("SELECT valor FROM ajustes WHERE clave=?", f"partio_con_problema:2026-12-16:{cap}")
    al_cap = " ".join(_salientes(desde, cap))
    al_jt = " ".join(_salientes(desde, "PER-JT"))
    assert "Bien. A las 17:00" not in al_cap and "partieron, pero con ese problema" in al_cap, al_cap
    assert "partió, pero avisa" in al_jt and "sin andamio" in al_jt and "equipo" in al_jt, al_jt


def test_no_vino_nadie_es_cuadrilla(foto):
    foto("x0700")
    cap = _capataz_con_plan()
    desde = _ultimo()
    demo.entrante(cap, "no vino nadie")
    al_jt = " ".join(_salientes(desde, "PER-JT"))
    assert "no vino nadie" in al_jt and "causa probable: cuadrilla" in al_jt and "causa probable: otra" not in al_jt, al_jt


def test_manana_no_vamos_a_las_22_no_pregunta_si_parte(foto):
    foto("t1815")
    demo.saltar("22:00")
    demo.entrante("PER-CAP-CIE", "mañana no vamos")
    assert _uno("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id='CUA-CIE' AND fecha='2026-12-16'") == 0
    desde = _ultimo()
    demo.saltar("manana_07:00")
    al_cap = _todas("SELECT texto, botones FROM mensajes WHERE persona_id='PER-CAP-CIE' AND direccion='saliente' AND rowid>?",
                    desde)
    todo = " ".join(t for t, _ in al_cap)
    assert "¿Parte la cuadrilla?" not in todo and "¿La tomas?" not in todo, todo
    assert "hoy tu cuadrilla no viene" in todo, todo


# ---------------------------------------------------------------- last_planner menor 8: «ya se puede reprogramar»
def test_reprogramar_solo_si_algun_dia_pasa_la_receta(foto):
    foto("x0700")
    demo.saltar("08:30")
    desde = _ultimo()
    demo.saltar("18:15")
    from agente import lista
    with abrir() as c:
        fecha, falta = lista._dia_para_reprogramar(c, "T-004")
        items = {r["tarea_id"]: r for r in lista.reprogramables(c)}
    assert fecha is None or fecha > "2026-12-16"            # nunca hoy miércoles a las 18:15
    jt = " ".join(_salientes(desde, "PER-JT"))
    if "T-004" in items and fecha is None:
        assert "Ya se puede reprogramar el cielo del estar 302 (T-004)" not in jt, jt
        assert "Todavía no se puede reprogramar el cielo del estar 302 (T-004)" in jt and falta and falta in jt, jt
        cie = " ".join(_salientes(0, "PER-CAP-CIE"))
        assert "ya tiene material y se puede reprogramar" not in cie
    elif "T-004" in items:
        assert "Ya se puede reprogramar el cielo del estar 302 (T-004)" in jt and "miércoles" not in \
            jt.split("(T-004)")[1].split(".")[0], jt


def test_dia_para_reprogramar_descarta_hoy_despues_de_las_17(foto, monkeypatch):
    foto("x0700")
    demo.saltar("18:15")
    from agente import cambios, lista
    monkeypatch.setattr(cambios, "sugerir_fecha", lambda c, t, dias=5: ("2026-12-16", []))
    with abrir() as c:
        assert lista._dia_para_reprogramar(c, "T-004")[0] is None
    monkeypatch.setattr(cambios, "sugerir_fecha", lambda c, t, dias=5: ("2026-12-17", []))
    with abrir() as c:
        assert lista._dia_para_reprogramar(c, "T-004") == ("2026-12-17", None)


def test_sin_dia_que_pase_la_receta_dice_lo_que_falta(foto, monkeypatch):
    foto("x0700")
    demo.saltar("08:30")
    demo.saltar("18:10")
    from agente import cambios, lista
    falta = "perfil para cielo: pide 22 tiras y quedan 20 (no alcanza)"
    monkeypatch.setattr(cambios, "sugerir_fecha", lambda c, t, dias=5: (None, [f"jueves: {falta}"]))
    with abrir() as c:
        items = {r["tarea_id"]: r for r in lista.reprogramables(c)}
        texto = lista.texto_de_lista(c, "PER-JT")
    assert items["T-004"]["fecha_sugerida"] is None and items["T-004"]["falta"] == falta
    assert "ya se puede reprogramar" not in items["T-004"]["texto"]
    assert "Ya se puede reprogramar el cielo del estar 302" not in texto
    assert f"Todavía no se puede reprogramar el cielo del estar 302 (T-004)" in texto and falta in texto, texto


@pytest.mark.parametrize("texto", ["partimos sin problema", "sí, vamos sin novedad", "partimos"])
def test_partimos_sin_problema_es_partio(foto, texto):
    foto("x0700")
    cap = _capataz_con_plan()
    desde = _ultimo()
    demo.entrante(cap, texto)
    assert not _uno("SELECT valor FROM ajustes WHERE clave=?", f"partio_con_problema:2026-12-16:{cap}")
    assert "partió, pero avisa" not in " ".join(_salientes(desde, "PER-JT"))


# ---------------------------------------------------------------- R8c: «120 planchas de plancha de yeso cartón»
def _palabra_repetida(texto):
    """La primera palabra que aparece dos veces seguidas (sin contar «de», y «planchas» = «plancha»), o None."""
    from voz.extraer import plano
    palabras = [p for p in re.findall(r"[a-z0-9]+", plano(texto)) if p != "de"]
    raices = [re.sub(r"(es|s)$", "", p) if len(p) > 3 else p for p in palabras]
    return next((palabras[i] for i in range(1, len(raices)) if raices[i] == raices[i - 1]), None)


def test_cantidad_unidad_de_material_nunca_repite_una_palabra(foto):
    """Todos los materiales de la semilla, en singular y plural, por el armado común (`stock.cuantos`) y por los que
    lo usan: el acuse «se mantiene el pedido», la línea de conteo de las 18:00 y el aviso de pedido de bodega."""
    from agente import seguimiento
    foto("t1800")
    with abrir() as c:
        materiales = c.execute("SELECT * FROM materiales ORDER BY id").fetchall()
        assert materiales
        for m in materiales:
            for n in (1, 2, 120, 0.5):
                for texto in (stock.cuantos(m, n), seguimiento._cuantos(m, n),
                              stock.linea_de_conteo(c, [(m, n, None)])):
                    assert _palabra_repetida(texto) is None, texto
        yc = c.execute("SELECT * FROM materiales WHERE id='MAT-YC'").fetchone()
        assert stock.cuantos(yc, 120) == "120 planchas de yeso cartón"
        assert stock.cuantos(yc, 1) == "1 plancha de yeso cartón"
    assert _palabra_repetida("120 planchas de plancha de yeso cartón") == "plancha"
    assert _palabra_repetida("40 sacos de pasta muro") is None


def test_aviso_de_pedido_de_planchas_sin_repetir(foto):
    foto("t1800")
    with abrir() as c:
        r = stock.aviso_de_pedido(c, "PER-BOD", "llegan 120 planchas mañana a las 10")
    assert r and "(120 planchas de yeso cartón)" in r["texto"], r


# ================================================================ Ronda 9 · VERIFICACION_R8 (STOCK)
def _frases(texto):
    """Las frases que el agente le sugiere escribir o tocar: lo que va entre «…»."""
    return re.findall(r"«([^»]+)»", texto or "")


def _alerta_de_artefactos_pendiente(foto):
    """El camino del verificador: alerta de stock sospechoso de artefactos (17:30), revisión de las 18:00, «No hay nada
    pedido», y bodega ya contestó el conteo de pasta: solo queda pendiente el conteo que pidió la alerta."""
    foto("t1305")
    demo.saltar("17:30")
    r = (demo.escenario("salida_sin_registrar") or {}).get("resultado") or {}
    if r.get("material_id") != "MAT-ART":
        pytest.skip("el escenario no dejó la alerta de artefactos en este camino")
    demo.saltar("18:00")
    demo.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    demo.entrante("PER-BOD", "No hay nada pedido.")
    demo.saltar("18:10")
    demo.entrante("PER-BOD", "Sí, están")
    with abrir() as c:
        assert [m["id"] for m in stock._conteos_pedidos(c)] == ["MAT-ART"]


def _conteos_de_hoy(material):
    return _todas("SELECT cantidad FROM conteos WHERE material_id=? AND fecha_hora>='2026-12-15'", material)


def _ultima_a(persona):
    return _uno("SELECT id, texto, botones FROM mensajes WHERE persona_id=? AND direccion='saliente' "
                "ORDER BY rowid DESC LIMIT 1", persona)


# ---------------------------------------------------------------- datos_simulados #1: un «Sí» no es un conteo
@pytest.mark.parametrize("texto", ["Sí", "sí.", "Correcto", "Sí, están"])
def test_si_suelto_no_anota_el_conteo_de_la_alerta(foto, texto):
    _alerta_de_artefactos_pendiente(foto)
    desde = _ultimo()
    demo.entrante("PER-BOD", texto)
    assert _conteos_de_hoy("MAT-ART") == []                                 # nada anotado
    assert not _todas("SELECT 1 FROM ajustes WHERE clave LIKE 'stock_sospechoso_contado:%'")   # la alerta sigue abierta
    assert _salientes(desde, "PER-OT") == []                                # a oficina técnica no se le dice nada
    _, pregunta, botones = _ultima_a("PER-BOD")
    assert "¿cuántos artefactos sanitarios contaste?" in pregunta and "No anoté nada" in pregunta, pregunta
    assert "Anoté el conteo" not in " ".join(_salientes(desde, "PER-BOD"))
    import json
    assert json.loads(botones) == ["Sí, son 10", "Otro número"]
    with abrir() as c:                                                      # sin `preguntar`, nada
        assert stock.interpretar(c, "PER-BOD", texto) is None
    assert _conteos_de_hoy("MAT-ART") == []


def test_boton_si_son_10_anota_el_conteo_y_cierra_la_alerta_con_el_origen(foto):
    _alerta_de_artefactos_pendiente(foto)
    demo.entrante("PER-BOD", "Sí")
    mid, pregunta, _ = _ultima_a("PER-BOD")
    desde = _ultimo()
    demo.entrante("PER-BOD", None, "Sí, son 10", mid)                       # el botón vuelve con el id del mensaje
    assert _conteos_de_hoy("MAT-ART") == [(10.0,)]
    a_ot = " ".join(_salientes(desde, "PER-OT"))
    # R9 menor: el «cuadra» dice con qué cuadra y de dónde sale el esperado
    assert "bodega contó 10 artefactos sanitarios" in a_ot and "según la carga semanal del martes 17:30" in a_ot, a_ot
    assert "Cuadra con el avance" in a_ot and "se usaron 3 y bodega registró 1 salida" in a_ot, a_ot
    assert "falten 2 vales de salida" in a_ot, a_ot
    assert "Anoté el conteo: 10 artefactos sanitarios" in " ".join(_salientes(desde, "PER-BOD"))


@pytest.mark.parametrize("como", ["boton", "texto"])
def test_otro_numero_pide_el_numero_y_la_frase_sugerida_se_anota(foto, como):
    _alerta_de_artefactos_pendiente(foto)
    demo.entrante("PER-BOD", "Sí")
    mid, _, _ = _ultima_a("PER-BOD")
    if como == "boton":
        demo.entrante("PER-BOD", None, "Otro número", mid)
    else:
        demo.entrante("PER-BOD", "Otro número")
    _, pregunta, botones = _ultima_a("PER-BOD")
    assert pregunta.startswith("¿Cuántos artefactos sanitarios hay en bodega?") and not botones, pregunta
    assert _conteos_de_hoy("MAT-ART") == []
    frase = next(f for f in _frases(pregunta) if "__" in f)                 # «Hay __», tal cual lo sugiere
    demo.entrante("PER-BOD", frase.replace("__", "7"))
    assert _conteos_de_hoy("MAT-ART") == [(7.0,)]


def test_repregunta_de_conteo_sugiere_frases_que_se_anotan(foto):
    """Las frases de la repregunta («Sí, son 10» y «Hay __»), escritas a mano, también se anotan."""
    _alerta_de_artefactos_pendiente(foto)
    demo.entrante("PER-BOD", "Sí")
    _, pregunta, _ = _ultima_a("PER-BOD")
    frases = _frases(pregunta)
    assert "Sí, son 10" in frases and "Hay __" in frases, frases
    demo.entrante("PER-BOD", "Sí, son 10")
    assert _conteos_de_hoy("MAT-ART") == [(10.0,)]


# ---------------------------------------------------------------- datos_simulados #3: lo que sugiere el agente funciona
def _llegada_dudosa(foto):
    """Martes 18:15, bodega ya contestó el conteo de pasta: no queda conteo pendiente que adivine el material."""
    foto("t1815")
    demo.entrante("PER-BOD", "Sí, están")
    with abrir() as c:
        assert not [m for m in stock._conteos_pedidos(c) if not stock._pedido_por_alerta(c, m["id"])]
    demo.entrante("PER-BOD", "llegaron 1000 sacos de pasta")
    assert not _todas("SELECT 1 FROM recepciones WHERE persona_id='PER-BOD'")
    _, pregunta, _ = _ultima_a("PER-BOD")
    assert "¿Llegaron 1000 sacos de pasta muro?" in pregunta, pregunta
    return pregunta


def _recepciones():
    return _todas("SELECT material_id, cantidad FROM recepciones WHERE persona_id='PER-BOD'")


def test_si_llegaron_1000_tal_cual_lo_sugiere_el_agente_se_anota(foto):
    pregunta = _llegada_dudosa(foto)
    frase = next(f for f in _frases(pregunta) if f.startswith("Sí"))
    assert frase == "Sí, llegaron 1000"
    demo.entrante("PER-BOD", frase)                                         # la frase exacta del agente
    assert _recepciones() == [("MAT-PASTA", 1000.0)]
    assert "Anotado: llegaron 1000 sacos de pasta muro" in _ultima_a("PER-BOD")[1]


def test_la_otra_frase_sugerida_tambien_se_anota(foto):
    pregunta = _llegada_dudosa(foto)
    frase = next(f for f in _frases(pregunta) if "__" in f)
    assert frase == "Llegaron __ sacos de pasta muro", frase
    demo.entrante("PER-BOD", frase.replace("__", "100"))
    assert _recepciones() == [("MAT-PASTA", 100.0)]


def test_si_suelto_a_la_llegada_dudosa_pide_el_numero_y_no_anota(foto):
    _llegada_dudosa(foto)
    demo.entrante("PER-BOD", "Sí")
    assert _recepciones() == []
    _, pregunta, _ = _ultima_a("PER-BOD")
    assert "necesito el número" in pregunta and "No lo anoté" in pregunta, pregunta
    assert not _todas("SELECT 1 FROM conteos WHERE fecha_hora>='2026-12-15 18:16'")      # tampoco es un conteo
    frase = next(f for f in _frases(pregunta) if f.startswith("Sí"))
    demo.entrante("PER-BOD", frase)
    assert _recepciones() == [("MAT-PASTA", 1000.0)]


@pytest.mark.parametrize("texto", ["llegaron 3 pallets de pasta", "llegaron 40 sacos y 20 sacos de pasta"])
def test_frase_sugerida_de_una_llegada_ambigua_se_anota(foto, texto):
    foto("t1815")
    demo.entrante("PER-BOD", "Sí, están")
    demo.entrante("PER-BOD", texto)
    _, pregunta, _ = _ultima_a("PER-BOD")
    frase = next(f for f in _frases(pregunta) if "__" in f)
    demo.entrante("PER-BOD", frase.replace("__", "40"))
    assert _recepciones() == [("MAT-PASTA", 40.0)]


# ---------------------------------------------------------------- menores
def test_conteo_dirigido_no_cuenta_lo_que_ya_cerro_hoy(foto, monkeypatch):
    """El esperado ya descuenta lo que cerró hoy: como requerido cuenta solo lo que falta (antes se restaba dos veces y
    el miércoles salía un conteo de perfiles por «margen estrecho» que no hacía falta). Una tarea cerrada a medias
    pide solo su otra mitad."""
    foto("x0700")
    demo.saltar("17:30")
    real = stock.disponible
    monkeypatch.setattr(stock, "disponible", lambda c, m: (60.0, "erp", None) if m == "MAT-PCIE" else real(c, m))

    def motivo():
        with abrir() as c:
            return {m["id"]: mot for m, _, mot in stock.a_contar(c, "2026-12-17")}.get("MAT-PCIE")

    # miércoles + jueves piden 79 tiras de perfil: 60 no alcanza el margen (1,2 × 79)
    assert motivo() == "margen estrecho"
    with abrir() as c:
        for tid, res, pct in (("T-015", "terminada", 100), ("TR-05", "terminada", 100), ("T-016", "parcial", 50)):
            c.execute("INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, hora, "
                      "confirmado) VALUES('2026-12-16', ?, 'PER-CAP-CIE', ?, ?, '2026-12-16 17:02', 1)", (tid, res, pct))
    # cerrado hoy: 12 + 17 + la mitad de 4; quedan 48 y 60 ya cubre 1,2 × 48
    assert motivo() is None


@pytest.mark.parametrize("estado, dice", [("en_ejecucion", "que está en ejecución"),
                                          ("bloqueada", "que está bloqueado"),
                                          ("liberada", "que todavía no se termina")])
def test_la_razon_de_la_tarea_previa_dice_su_estado_real(foto, estado, dice):
    from agente import seguimiento
    foto("t1800")
    with abrir() as c:
        c.execute("UPDATE tareas SET estado=? WHERE id='T-004'", (estado,))
        r = c.execute("SELECT * FROM restricciones WHERE id='RES-0005'").fetchone()
        texto = seguimiento._razon(c, r)
    assert "(T-004)" in texto and texto.endswith(dice), texto
    assert "bloqueada" not in texto, texto


def _pedidos_de_pasta():
    return _todas("SELECT cantidad, fecha_llegada, estado FROM pedidos WHERE material_id='MAT-PASTA'")


def test_bodega_dice_cuantos_sin_dia_se_pregunta_solo_el_dia(foto):
    """«sí, pero llegan 100 no más» a «¿Sale algo para la obra?»: la cantidad queda anotada y solo se pregunta el día
    (antes: «¿Cuántos llegan y para qué día?», como si no lo hubiera dicho)."""
    foto("t1800")
    demo.entrante("PER-BOD", "sí, pero llegan 100 no más")
    _, texto, _ = _ultima_a("PER-BOD")
    assert "anoté que llegan 100 sacos de pasta muro" in texto and "¿Qué día llegan?" in texto, texto
    assert "¿Cuántos llegan" not in texto and _pedidos_de_pasta() == []           # nada cuenta todavía
    demo.entrante("PER-BOD", "el jueves")
    assert _pedidos_de_pasta() == [(100.0, "2026-12-17", "solicitado")]
    assert "anoté 100 sacos de pasta muro el jueves" in _ultima_a("PER-BOD")[1]


def test_sale_el_jueves_40_despues_de_si_sale_es_la_promesa(foto):
    foto("t1800")
    demo.entrante("PER-BOD", boton="Sí, sale")
    demo.entrante("PER-BOD", "sale el jueves 40")
    assert _pedidos_de_pasta() == [(40.0, "2026-12-17", "solicitado")]
    assert "¿Cuántos llegan" not in _ultima_a("PER-BOD")[1]
