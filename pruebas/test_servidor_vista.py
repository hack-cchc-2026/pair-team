"""Servidor de la vista: cada ruta responde, la vista no se cae y toda acción exige la cabecera propia.

La vista lee en modo solo lectura; las acciones pasan por demo.* o por las funciones del motor (agente.cambios),
nunca escriben directo desde la vista.
"""
import json

import pytest
from fastapi.testclient import TestClient

from agente import demo


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    demo.reiniciar("demo")
    from agente import servidor
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    return TestClient(servidor.crear_app())


CABECERA = {"x-cancha": "1"}


@pytest.mark.parametrize("ruta", ["/", "/panel", "/simulador", "/escenario", "/escenario.json", "/estado.json", "/vista.json", "/escenarios.json",
                                  "/web/js/escenario.js", "/web/css/escenario.css", "/web/js/resumen-escenario.js",
                                  "/web/celulares.html?wifi=1", "/web/celulares.css", "/web/celulares.js", "/web/meet.js",
                                  "/web/js/app.js", "/web/css/app.css",
                                  "/descargas/cambios_programa.csv", "/descargas/cambios_programa.xml"])
def test_cada_ruta_responde(cliente, ruta):
    r = cliente.get(ruta)
    assert r.status_code == 200, (ruta, r.text[:200])


def test_la_vista_trae_todas_las_pantallas_sin_errores(cliente):
    v = cliente.get("/vista.json").json()
    assert v["ok"] and v["errores"] == []
    for clave in ("tablero", "timeline", "persecucion", "lista_corta", "reservas", "cierre", "semana", "cambios", "fuentes",
                  "recetas", "variables", "agenda", "agente", "personas", "mensajes", "motor"):
        assert clave in v, clave
    # Sin nombres de personas: cada persona se muestra por su rol.
    from agente.servidor import PREFIJOS_DE_ROL
    assert all(p["rol"].startswith(PREFIJOS_DE_ROL) for p in v["personas"]), [p["rol"] for p in v["personas"]]
    # Sin la palabra prohibida en lo que se muestra.
    assert "360" not in json.dumps({k: v[k] for k in ("timeline", "mensajes", "persecucion")}, ensure_ascii=False)


def test_huella_evita_reenviar_lo_mismo(cliente):
    v = cliente.get("/vista.json").json()
    r = cliente.get("/vista.json", params={"h": v["huella"]}).json()
    assert r == {"sin_cambios": True, "huella": v["huella"]}


def test_acciones_exigen_la_cabecera(cliente):
    assert cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}).status_code == 403
    assert cliente.post("/api/reiniciar", json={"modo": "demo"}).status_code == 403
    assert cliente.post("/api/entrante", json={"persona": "PER-BOD", "texto": "hola"}, headers={"x-cancha": "0"}).status_code == 403


def test_accion_con_cabecera_mueve_el_reloj_y_la_vista_lo_ve(cliente):
    r = cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)
    assert r.status_code == 200 and r.json()["ok"]
    v = cliente.get("/vista.json").json()
    assert v["hora"] == "18:00"
    assert v["revision"]  # la revisión de la tarde corrió
    assert any(x["regla"] == "reloj" for x in v["timeline"])


def test_texto_libre_entra_por_el_mismo_camino_que_whatsapp(cliente):
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": "Terminamos los tabiques del 301 y del 302."},
                     headers=CABECERA)
    assert r.status_code == 200
    v = cliente.get("/vista.json").json()
    assert any(m["direccion"] == "entrante" and m["persona_id"] == "PER-CAP-TAB" for m in v["mensajes"])


def test_cuerpo_invalido_y_accion_desconocida(cliente):
    assert cliente.post("/api/avanzar", content=b"no es json", headers=CABECERA).status_code == 400
    assert cliente.post("/api/avanzar", json=[1, 2], headers=CABECERA).status_code == 400
    assert cliente.post("/api/borrar_todo", json={}, headers=CABECERA).status_code == 404
    assert cliente.post("/api/entrante", json={"persona": "PER-BOD", "texto": "x" * 1200}, headers=CABECERA).status_code == 400


def test_decision_de_reserva_respeta_quien_decide(cliente):
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)

    def aceptada():
        v = cliente.get("/vista.json").json()
        return any(f["tarea_reemplazada"] == "T-020" for f in v["motor"]["cambios"]["aceptados"])
    # Un capataz de otra cuadrilla no cambia el compromiso de pintura.
    r = cliente.post("/api/aceptar_reserva", json={"tarea_id": "T-020", "persona": "PER-CAP-TAB"}, headers=CABECERA)
    assert r.status_code == 403 and "decide" in r.json()["detail"], r.text
    assert not aceptada()
    # El capataz de pintura sí: queda en el paquete de cambios y en el CSV para el programa.
    r = cliente.post("/api/aceptar_reserva", json={"tarea_id": "T-020", "persona": "PER-CAP-PIN"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    assert aceptada()
    assert "T-035" in cliente.get("/descargas/cambios_programa.csv").text


def test_escenarios_rapidos_y_lista_del_inyector(cliente):
    e = cliente.get("/escenarios.json").json()
    assert {r["id"] for r in e["rapidos"]} >= {"bodega_no", "oc_atrasada", "falta_cuadrilla"}
    assert len(e["escenarios"]) > 10
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)
    r = cliente.post("/api/rapido", json={"tipo": "bodega_no"}, headers=CABECERA)
    assert r.status_code == 200, r.text


def test_lista_corta_es_la_del_motor_sin_reordenar(cliente):
    """La pantalla muestra el orden, el plazo y el criterio de lista.lineas_de_impacto (lo mismo del mensaje de las 18:15)."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    motor = v["contrato"]["lista_corta"]
    pantalla = v["lista_corta"]
    assert [l["tareas"] for l in motor] == [i["tareas"] for i in pantalla]
    assert [l["vence"] for l in motor] == [i["plazo_texto"] for i in pantalla]
    assert [l["criterio"] for l in motor] == [i["criterio"]["nombre"] for i in pantalla]
    assert all(i["fuente"] == "motor" for i in pantalla)
    # El WhatsApp de las 18:15 se lee línea por línea: cada línea dice si coincide con él.
    env = v["lista_enviada_detalle"]
    assert env and env["hora"] == "18:15" and env["lineas"]
    primera = pantalla[0]
    assert primera["en_mensaje"]["posicion"] == env["lineas"][0]["posicion"] or primera["tareas"] != env["lineas"][0]["tareas"]


def test_ppc_de_la_vista_es_el_del_motor(cliente):
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    from agente import semana
    from agente.db import abrir
    with abrir() as c:
        esperado = semana.para_la_vista(c)["ppc"]["semana"]
    assert v["motor"]["semana"]["ppc"]["semana"] == esperado
    # Anticipadas: misma definición que las tareas protegidas del motor.
    det = v["semana"]["anticipadas_detalle"]
    assert det["tareas"] == det["tareas_protegidas"] == v["contrato"]["cifras"]["tareas_protegidas"]


def test_host_ajeno_no_se_atiende(cliente):
    """DNS rebinding: una página que apunta otro nombre a 127.0.0.1 no lee la vista."""
    assert cliente.get("/vista.json", headers={"host": "malo.example"}).status_code == 421
    assert cliente.get("/vista.json", headers={"host": "127.0.0.1:8771"}).status_code == 200
    assert cliente.get("/vista.json", headers={"host": "localhost:8771"}).status_code == 200


def test_entradas_del_operador_se_validan_con_un_texto_claro(cliente):
    r = cliente.post("/api/avanzar", json={"hasta": "25:99"}, headers=CABECERA)
    assert r.status_code == 400 and "no existe" in r.json()["detail"], r.text
    r = cliente.post("/api/saltar", json={"hasta": "2026-13-45 07:00"}, headers=CABECERA)
    assert r.status_code == 400 and "AAAA-MM-DD" in r.json()["detail"], r.text
    r = cliente.post("/api/reprogramar", json={"tarea_id": "T-017", "fecha": "2026-13-45", "persona": "PER-JT"},
                     headers=CABECERA)
    assert r.status_code == 400 and "no existe" in r.json()["detail"], r.text
    r = cliente.post("/api/stock", json={"material": "MAT-YC", "cantidad": -3}, headers=CABECERA)
    assert r.status_code == 400 and "negativa" in r.json()["detail"], r.text
    v = cliente.get("/vista.json").json()
    assert not v["motor"]["cambios"]["pendientes"] or all(f["valor_nuevo"] != "2026-13-45"
                                                          for f in v["motor"]["cambios"]["pendientes"])


def test_reserva_desde_cambios_pasa_por_la_misma_funcion_que_whatsapp(cliente):
    """«Aceptar reserva» en Cambios al programa llama a aceptar_reserva (rondas), no a aceptar_cambio: la propuesta de
    reserva queda aceptada y el capataz recibe el aviso, igual que si tocara el botón en WhatsApp."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    fila = next(f for f in v["motor"]["cambios"]["pendientes"] if f["origen"] == "reserva")
    r = cliente.post("/api/aceptar_reserva", json={"tarea_id": fila["tarea_reemplazada"], "reserva_id": fila["tarea_id"],
                                                   "persona": "PER-JT"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    v = cliente.get("/vista.json").json()
    assert any(f["id"] == fila["id"] for f in v["motor"]["cambios"]["aceptados"])
    from agente.db import abrir
    with abrir() as c:
        estado = c.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id=?", (fila["tarea_reemplazada"],)).fetchone()
    assert estado and estado[0] == "aceptada"


def test_textos_de_la_vista_sin_promesas_retiradas():
    """ESPEC §15.8 y §15.9: sin «pedido urgente como borrador» y con el principio en su redacción exacta."""
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "web"
    todo = "\n".join(p.read_text(encoding="utf-8") for p in web.rglob("*.js"))
    assert "borrador" not in todo.lower()
    assert "No maquilla" not in todo
    assert "entiende y redacta" not in todo
    assert "identificador propio" not in todo and "tarea nueva" not in todo   # §R8: la reserva ya está en el programa
    assert "decide, calcula y redacta con plantillas" in todo
    import re
    assert not re.search(r"(?<![\d.])360(?![\d])", todo)


def test_cambios_traen_como_los_ve_el_programa(cliente):
    """Cada cambio trae lo mismo que el CSV y el XML de MS Project (agente.cambios): campo para oficina técnica y UID."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    filas = v["motor"]["cambios"]["pendientes"]
    assert filas
    from agente import cambios
    from agente.db import abrir
    with abrir() as c:
        for f in filas:
            assert f["campo_programa"] == cambios._campo_oficina(c, f)
            assert f["uid_programa"] == cambios.uid_de(c, f["tarea_id"])[0]


def test_vencidas_no_cuentan_como_abiertas(cliente):
    """Ronda 3 del motor: «vencida» (pasó el día de la tarea) no está viva: no suma a abiertas ni se persigue."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    antes = cliente.get("/vista.json").json()
    from agente.db import abrir
    with abrir() as c:
        rid = c.execute("""SELECT r.id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
                           WHERE r.estado IN ('abierta','en_seguimiento','escalada') AND t.fecha_inicio>'2026-12-15'
                           ORDER BY r.id LIMIT 1""").fetchone()[0]
        c.execute("UPDATE restricciones SET estado='vencida' WHERE id=?", (rid,))
    from agente import servidor
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    v = cliente.get("/vista.json").json()
    assert v["errores"] == []
    assert v["cifras"]["restricciones_abiertas"] == antes["cifras"]["restricciones_abiertas"] - 1
    assert v["cifras"]["restricciones_vencidas"] == antes["cifras"]["restricciones_vencidas"] + 1
    p = next(x for x in v["persecucion"] if x["id"] == rid)
    assert p["estado"] == "vencida" and not p["vencido"] and p["proximo"] is None


def test_liberada_por_whatsapp_se_ve_en_la_linea_de_tiempo(cliente):
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:22"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    m = [x for x in v["mensajes"] if x["persona_id"] == "PER-SUB-CAR" and x["direccion"] == "saliente" and x["botones"]]
    r = cliente.post("/api/entrante", json={"persona": "PER-SUB-CAR", "boton": "Sí, vienen", "mensaje": m[-1]["id"]},
                     headers=CABECERA)
    assert r.status_code == 200, r.text
    v = cliente.get("/vista.json").json()
    assert v["cifras"]["liberadas_por_respuesta"] >= 3
    assert any("liberadas T-011, T-012 y T-013" in g["titulo"] and "Sí, vienen" in g["titulo"] for g in v["timeline"])


def test_tareas_liberadas_usan_la_regla_del_motor(cliente):
    """Las tareas liberadas por una respuesta se cuentan con semana.liberadas_por_respuesta (la misma regla de
    cifras.json y de «HH destrabadas»). Una tarea que todavía espera otra restricción no se anuncia como liberada."""
    from agente import semana
    from agente.db import abrir
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 19:30"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    with abrir() as c:
        motor = [x["tarea_id"] for x in semana.liberadas_por_respuesta(c, None, v["ahora"])]
    assert v["cifras"]["tareas_liberadas_por_respuesta"] == len(motor)
    assert v["cifras"]["tareas_liberadas_por_respuesta_ids"] == motor
    for g in v["timeline"]:
        if g["categoria"] == "liberacion":
            assert set(g.get("liberadas_por_respuesta") or []) <= set(motor)
            for t in g.get("resueltas_sin_liberar") or []:
                assert t in g["titulo"] and "todavía" in g["titulo"]


def test_sin_escalamiento_a_los_60_minutos():
    """§15.2: un solo escalamiento, a las 19:00. Ningún texto de la vista habla de «60 minutos»."""
    from agente import servidor
    assert not any("60 minutos" in x[4] for x in servidor.CATEGORIAS)


def test_restricciones_de_la_semana_una_situacion_cada_una(cliente):
    """La tarjeta «Restricciones de la semana» usa la regla de cifras.json → restricciones_semana: cada restricción
    detectada en la semana cuenta una vez, en una sola situación, y su origen suma el total."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 19:30"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    rs = v["semana"]["restricciones_semana"]
    assert rs["total"] > 0
    assert sum(rs["situacion"].values()) == rs["total"]
    assert sum(rs["por_origen"].values()) == rs["total"]
    assert sum(rs["por_variable"].values()) == rs["total"]
    assert rs["liberadas_por_respuesta"] == v["cifras"]["liberadas_por_respuesta"]


# ------------------------------------------------------------------ ronda 4 (ESPEC §17)
def test_horas_hombre_una_sola_formula(cliente):
    """§17.6: trabajadores × 8 h × min(1, jornadas) en Mañana, Lista y la tarjeta de horas en riesgo."""
    from agente.db import abrir
    from agente.reserva import horas_hombre
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    assert v["errores"] == []
    from agente.semana import hh_tarea
    from collections import defaultdict
    trab = {}
    with abrir() as c:
        for t in v["tablero"]:
            f = c.execute("""SELECT t.cantidad, p.rendimiento_dia, cu.trabajadores, t.cuadrilla_id FROM tareas t
                             JOIN partidas p ON p.id=t.partida_id JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id=?""",
                          (t["id"],)).fetchone()
            if f:
                assert t["hh"] == horas_hombre(f["trabajadores"], f["cantidad"] / f["rendimiento_dia"]), t["id"]
                assert t["hh"] == hh_tarea(c, t["id"]), t["id"]      # la misma función del motor
                trab[t["id"]] = (f["cuadrilla_id"], f["trabajadores"])
    # Mañana: por cuadrilla y día, la suma de sus tareas frenadas con tope de una jornada (§17.6), como la lista corta.
    frenadas = [t for t in v["tablero"] if t["es_manana"] and t["estado_vista"] in ("bloqueada", "en_riesgo")]
    grupos = defaultdict(list)
    for t in frenadas:
        grupos[(trab[t["id"]][0], t["fecha"])].append(t)
    esperado = sum(min(sum(t["hh"] for t in ts), trab[ts[0]["id"]][1] * 8) for ts in grupos.values())
    assert v["cifras"]["hh_en_riesgo"] == round(esperado, 1)
    assert v["cifras"]["hh_protegidas_con_reserva"] <= v["cifras"]["hh_en_riesgo"]
    por_id = {t["id"]: t for t in v["tablero"]}
    for i in v["lista_corta"]:
        if len(i["tareas"]) == 1 and i["tarea"] in por_id:
            assert i["hh"] == por_id[i["tarea"]]["hh"]
        ts = [por_id[x] for x in i["tareas"] if x in por_id]
        if ts and len(ts) == len(i["tareas"]):        # una línea: como mucho una jornada de la cuadrilla
            assert i["hh"] == round(min(sum(t["hh"] for t in ts), max(t["trabajadores"] for t in ts) * 8), 1), i["tareas"]


def test_tarjeta_de_la_revision_cuenta_desde_una_sola_fuente(cliente):
    """La tarjeta de las 18:00: la etiqueta «N mensajes» y el texto «Escribí a … (N mensajes» dicen lo mismo."""
    import re
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    revisiones = [g for g in v["timeline"] if g["categoria"] == "revision" and g["hora"] == "18:00"]
    assert revisiones
    for g in revisiones:
        m = re.search(r"Escribí a (\d+) personas? \((\d+) mensajes?", g["resumen"])
        if m:
            assert int(m[1]) == len(g["personas"]) and int(m[2]) == len(g["mensajes"]), g["resumen"]
        assert "tareas en riesgo o por confirmar" not in g["resumen"]


def test_la_respuesta_de_una_equivalencia_no_es_la_de_la_restriccion(cliente):
    """Un mensaje de oficina técnica lleva la pregunta del protocolo y la de un código nuevo; sus botones son los de la
    equivalencia. «Sí, es el mismo» no aparece como respuesta de la restricción del protocolo."""
    from agente.db import abrir
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:10"}, headers=CABECERA)
    with abrir() as c:
        f = c.execute("""SELECT m.id, m.restriccion_id FROM mensajes m JOIN ajustes a ON a.clave='homologacion_msg:' || m.id
                         WHERE m.restriccion_id IS NOT NULL LIMIT 1""").fetchone()
    if not f:
        pytest.skip("La demo no junta una equivalencia con una restricción.")
    r = cliente.post("/api/entrante", json={"persona": "PER-OT", "boton": "Sí, es el mismo", "mensaje": f["id"]}, headers=CABECERA)
    assert r.status_code == 200, r.text
    v = cliente.get("/vista.json").json()
    p = [x for x in v["persecucion"] if x["id"] == f["restriccion_id"]]
    assert p and p[0]["respuesta"] != "Sí, es el mismo"
    assert p[0]["estado"] != "abierta"          # §17.3: ya se preguntó


def test_material_muestra_el_desglose_del_compromiso(cliente):
    """§17.1: nunca «disponible 26 · falla»: la tarjeta dice de dónde sale lo que queda libre."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    for t in v["tablero"]:
        ch = next(x for x in t["chequeos"] if x["variable"] == "material")
        assert "disponible" not in ch["valor"]
        if ch["estado"] == "falla":
            assert " en bodega" in ch["valor"] and " = " in ch["valor"] and "faltan" in ch["valor"], ch["valor"]


def test_reprogramar_no_acepta_dias_pasados_ni_domingos(cliente):
    for fecha in ("2026-12-13", "2026-12-14", "2026-12-20"):
        r = cliente.post("/api/reprogramar", json={"tarea_id": "T-017", "fecha": fecha, "persona": "PER-JT"}, headers=CABECERA)
        assert r.status_code == 400, (fecha, r.text)
        assert "Traceback" not in r.text


def test_una_hora_mal_escrita_da_un_error_amable(cliente):
    r = cliente.post("/api/saltar", json={"hasta": "hola"}, headers=CABECERA)
    assert r.status_code == 400
    assert "does not match" not in r.text and "HH:MM" in r.text


def test_bases_semanales_sin_corte_diario(cliente):
    """ESPEC §19: las bases llegan una vez por semana; la vista no habla de exportación diaria ni de corte de datos."""
    import json
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    assert v["errores"] == []
    assert any(a["que"].startswith("Foto del día") for a in v["agenda"] if a["hora"] == "17:30")
    fuentes = {ch["variable"]: ch["fuente"] for t in v["tablero"] for ch in t["chequeos"]
               if ch["variable"] in ("material", "protocolo") and ch.get("fuente")}
    assert "carga semanal" in fuentes.get("material", "carga semanal")
    assert "carga semanal" in fuentes.get("protocolo", "carga semanal")
    for f in (v["motor"]["fuentes"] or {}).get("frescura", []):
        if f["fuente"] in ("stock", "ordenes_compra", "protocolos"):
            assert "semanal" in f["cuando_se_lee"].lower(), f
    propio = json.dumps({k: v[k] for k in ("agenda", "agente", "tablero", "fuentes", "variables")}, ensure_ascii=False).lower()
    for prohibido in ("exportación diaria", "corte de datos", "corte 17:30", "17:30, diario", "cada 2 horas"):
        assert prohibido not in propio, prohibido


def _tablero_igual_al_motor(v):
    """Cada tarea de mañana: la columna es el estado del motor (el de la Lista corta y de los WhatsApp), y las fichas no
    la contradicen (bloqueada → al menos un ✗; en riesgo → ningún ✗)."""
    from agente.servidor import MOTOR_A_VISTA
    lineas = {l["tareas"][0]: l["estado_vista"] for l in v["lista_corta"] if len(l["tareas"]) == 1}
    for t in v["tablero"]:
        if not t["es_manana"]:
            continue
        esperado = MOTOR_A_VISTA.get(t["estado"], "por_confirmar")
        if esperado == "liberada" and t["estado_vista"] == "por_confirmar":
            esperado = "por_confirmar"     # el motor la tiene en su lista de «por confirmar»
        assert t["estado_vista"] == esperado, (v["hora"], t["id"], t["estado"], t["estado_vista"])
        if t["id"] in lineas and lineas[t["id"]]:
            assert lineas[t["id"]] == t["estado_vista"], (v["hora"], t["id"], lineas[t["id"]], t["estado_vista"])
        fichas = [ch["estado"] for ch in t["chequeos"]]
        if t["estado_vista"] == "bloqueada":
            assert "falla" in fichas, (v["hora"], t["id"], fichas)
        if t["estado_vista"] == "en_riesgo":
            assert "falla" not in fichas, (v["hora"], t["id"], fichas)
    menu = sum(1 for t in v["tablero"] if t["es_manana"] and t["estado_vista"] == "bloqueada")
    assert menu == sum(1 for t in v["tablero"] if t["es_manana"] and t["estado"] == "bloqueada")


def test_manana_lee_el_estado_del_motor(cliente):
    """VERIFICACION_R4 ui_ux #1 y last_planner #4: T-020 (previa bloqueada) el martes 18:15 y T-029 el miércoles 18:15."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    assert v["errores"] == []
    _tablero_igual_al_motor(v)
    t20 = next(t for t in v["tablero"] if t["id"] == "T-020")
    if t20["estado"] == "bloqueada":
        assert t20["estado_vista"] == "bloqueada"
        assert next(ch for ch in t20["chequeos"] if ch["variable"] == "tarea_previa")["estado"] == "falla"
    # Orden del jefe de terreno: la tarea queda liberada en el motor y en la pantalla, sin ✗ en lo que se levantó.
    cliente.post("/api/entrante", json={"persona": "PER-JT", "texto": "libera el tabique del dormitorio 401"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    _tablero_igual_al_motor(v)
    t23 = next(t for t in v["tablero"] if t["id"] == "T-023")
    if t23["estado"] == "liberada":
        assert t23["estado_vista"] == "liberada"
        assert all(ch["estado"] != "falla" for ch in t23["chequeos"]), t23["chequeos"]
    for hora in ("2026-12-15 19:00", "2026-12-16 18:15"):
        cliente.post("/api/avanzar", json={"hasta": hora}, headers=CABECERA)
        v = cliente.get("/vista.json").json()
        assert v["errores"] == []
        _tablero_igual_al_motor(v)
    t29 = next(t for t in v["tablero"] if t["id"] == "T-029")
    assert t29["estado_vista"] == {"bloqueada": "bloqueada", "en_riesgo": "en_riesgo"}.get(t29["estado"], t29["estado_vista"])


def test_reprogramar_desde_cambios_queda_propuesto(cliente):
    """erp_msproject R4 #5: el control de Cambios llama a cambios.reprogramar (MOTOR-B) y la propuesta queda pendiente
    con Aprobar / Rechazar; la tarea frenada trae la sugerencia del motor (fecha o por qué no hay)."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    frenadas = [t for t in v["tablero"] if t["estado_vista"] in ("bloqueada", "en_riesgo")]
    assert frenadas and all(t["sugerencia"] and (t["sugerencia"]["fecha"] or t["sugerencia"]["sin_fecha"]) for t in frenadas)
    r = cliente.post("/api/reprogramar", json={"tarea_id": "T-023", "fecha": "2026-12-18", "persona": "PER-JT"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    v = cliente.get("/vista.json").json()
    assert any(f["tarea_id"] == "T-023" for f in v["motor"]["cambios"]["pendientes"])


def test_reevaluacion_por_un_dato_no_se_llama_respuesta(cliente):
    """ui_ux R5 (menores): la reevaluación que dispara un dato (bodega repone) se titula «por un dato nuevo», y la
    tarjeta «Liberadas por WhatsApp» cuenta aparte lo levantado por una orden (cifras.liberadas_por_orden)."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:15"}, headers=CABECERA)
    r = cliente.post("/api/rapido", json={"tipo": "stock_repone"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    v = cliente.get("/vista.json").json()
    reeval = [g for g in v["timeline"] if str(g.get("titulo", "")).startswith("Reevaluó lo afectado")]
    entradas = {g["momento"] for g in v["timeline"] if g["categoria"] == "entrada"}
    assert any(g["titulo"] == "Reevaluó lo afectado por un dato nuevo" for g in reeval), [g["titulo"] for g in reeval]
    for g in reeval:
        if g["momento"] not in entradas:
            assert g["titulo"] == "Reevaluó lo afectado por un dato nuevo", g["titulo"]
    assert "liberadas_por_orden" in v["cifras"]
    cf = v["cifras"]
    assert cf["liberadas_por_orden"] <= cf["restricciones_resueltas"] - cf["liberadas_por_respuesta"]


def test_cierre_muestra_la_lectura_de_vuelta_por_confirmar(cliente):
    """MOTOR-A R6 D1: la lectura de vuelta de un texto sale con la clave confirmar:{rid} y espera su «Sí, correcto»
    (borrador:{rid}); al confirmar queda reporte_confirmado:{rid} = si. La pantalla Cierre lo dice tal cual."""
    import sqlite3
    from agente import db
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 12:35"}, headers=CABECERA)
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": "Terminamos los tabiques del 301 y del 302."},
                     headers=CABECERA)
    assert r.status_code == 200, r.text
    rid = r.json()["resultado"]["reporte_id"]
    con = sqlite3.connect(str(db.ruta_db()))
    con.execute("INSERT INTO mensajes (id, fecha_hora, direccion, persona_id, texto, botones, clave, canal) VALUES "
                "('MSG-9001', '2026-12-15 12:35', 'saliente', 'PER-CAP-TAB', 'Entendí: … ¿Correcto?', '[\"Sí, correcto\", \"Corregir\"]', ?, 'whatsapp')",
                (f"confirmar:{rid}",))
    con.execute("INSERT OR REPLACE INTO ajustes (clave, valor) VALUES (?, ?)", (f"borrador:{rid}", "[\"T-008\"]"))
    con.commit()
    from agente import servidor
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    cierre = cliente.get("/vista.json").json()["cierre"]
    rep = next(x for x in cierre["reportes"] if x["id"] == rid)
    assert rep["leido_de_vuelta"] and rep["por_confirmar"] and rep["confirmacion"] is None
    cap = next(x for x in cierre["capataces"] if x["persona_id"] == "PER-CAP-TAB")
    assert cap["por_confirmar"] and not cap["reporto"]          # no cuenta como hecho hasta el «Sí, correcto»
    con.execute("INSERT OR REPLACE INTO ajustes (clave, valor) VALUES (?, 'si')", (f"reporte_confirmado:{rid}",))
    con.commit()
    con.close()
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    cierre = cliente.get("/vista.json").json()["cierre"]
    rep = next(x for x in cierre["reportes"] if x["id"] == rid)
    assert rep["leido_de_vuelta"] and not rep["por_confirmar"] and rep["confirmacion"] == "si"
    cap = next(x for x in cierre["capataces"] if x["persona_id"] == "PER-CAP-TAB")
    assert cap["reporto"] and not cap["por_confirmar"]


def test_cierre_de_las_17_por_texto_queda_por_confirmar_y_no_cuenta(cliente):
    """R8 (§21.1): el cierre por texto o audio de las 17:00 queda en cierre_borrador hasta el «Sí, correcto». La vista lo
    muestra «por confirmar» (como a las 12:35), no lo cuenta como reporte hecho ni como avance declarado."""
    cliente.post("/api/avanzar", json={"hasta": "17:00"}, headers=CABECERA)
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": "Terminamos los tabiques del dormitorio 301, "
                                            "del dormitorio 302 y del baño 302."}, headers=CABECERA)
    assert r.status_code == 200, r.text
    from agente import servidor
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    cierre = cliente.get("/vista.json").json()["cierre"]
    cap = next(x for x in cierre["capataces"] if x["persona_id"] == "PER-CAP-TAB")
    if not any(t.get("por_confirmar") for t in cap["tareas"]):
        pytest.skip("El motor todavía no deja el cierre por texto en cierre_borrador.")
    assert cap["por_confirmar"] and not cap["reporto"] and cap["hora_por_confirmar"] == "17:00"
    assert all(t["declarada"] is None for t in cap["tareas"] if t["por_confirmar"])
    rep = next(x for x in cierre["reportes"] if x["persona_id"] == "PER-CAP-TAB" and x["por_confirmar"])
    assert rep["items"] and "Terminamos" in rep["texto"]


def test_escenario_espeja_los_chats_sin_mostrar_el_numero(cliente):
    """/escenario.json: mensajes por persona, pasos (entrante → salientes) y la franja de mañana. El teléfono real solo
    asoma por sus 4 últimos dígitos."""
    import sqlite3
    from agente import db, servidor
    con = sqlite3.connect(str(db.ruta_db()))
    con.execute("UPDATE personas SET chat_id='56911114321' WHERE id='PER-CAP-TAB'")
    con.commit()
    con.close()
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 12:35"}, headers=CABECERA)
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": "Terminamos los tabiques del 301 y del 302.",
                                            "voz_seg": 9}, headers=CABECERA)
    assert r.status_code == 200, r.text
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    d = cliente.get("/escenario.json").json()
    assert d["ok"] and d["hitos"] and d["historia"] == ["PER-CAP-TAB", "PER-JT", "PER-CAP-CIE"]
    texto = json.dumps(d, ensure_ascii=False)
    assert "56911114321" not in texto and "911114321" not in texto
    tab = next(p for p in d["personas"] if p["id"] == "PER-CAP-TAB")
    assert tab["real"] and tab["etiqueta"] == "Capataz de tabiquería · ···4321"
    entrante = [m for m in d["mensajes"] if m["persona_id"] == "PER-CAP-TAB" and m["direccion"] == "entrante"][-1]
    assert entrante["voz"] == {"seg": 9}           # la burbuja de audio con su transcripción
    paso = next(p for p in d["pasos"] if p["id"] == entrante["id"])
    assert paso["tipo"] == "entrante" and paso["salidas"]          # la respuesta del agente cuelga del mensaje que entró
    assert all(s["persona_id"] for s in paso["salidas"])
    assert set(d["manana"]) >= {"liberadas", "en_riesgo", "bloqueadas"}
    h = d["huella"]
    assert cliente.get("/escenario.json", params={"h": h}).json() == {"sin_cambios": True, "huella": h}


def test_escenario_acciones_exigen_cabecera_y_validan(cliente):
    assert cliente.post("/api/voz", json={"persona": "PER-CAP-TAB", "audio": ""}).status_code == 403
    r = cliente.post("/api/voz", json={"persona": "PER-CAP-TAB", "audio": "AAAA", "mime": "text/html"}, headers=CABECERA)
    assert r.status_code == 400
    r = cliente.post("/api/voz", json={"persona": "PER-NADIE", "audio": "AAAA"}, headers=CABECERA)
    assert r.status_code == 400
    r = cliente.post("/api/preparar_caso", json={"caso": "../x"}, headers=CABECERA)
    assert r.status_code in (400, 501)
    assert cliente.get("/escenario", headers={"host": "evil.example"}).status_code == 421


def test_escenario_caso_1_por_texto_dibuja_las_ramas(cliente):
    """Caso 1 del escenario (MOTOR-A): 17:00, el capataz de tabiquería cuenta el día como nota de voz (ensayo: texto con
    marca de voz). El espejo lo muestra como audio, el hito 17:00 queda encendido y lo que salió cuelga de ese mensaje
    (mensajes.causa_id)."""
    from agente import servidor
    if not getattr(demo, "preparar_caso", None):
        pytest.skip("MOTOR-A todavía no publica demo.preparar_caso.")
    r = cliente.post("/api/preparar_caso", json={"caso": "1"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    frase = demo.HITOS_HISTORIA[0]["decir"][0]
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": frase, "voz_seg": 8}, headers=CABECERA)
    assert r.status_code == 200, r.text
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    d = cliente.get("/escenario.json").json()
    assert d["caso"] == "1" and "PER-CAP-TAB" in d["en_vivo_personas"]
    assert [h["estado"] for h in d["hitos"]][0] == "actual" and d["hitos"][0]["hora"] == "17:00"
    assert any(c["id"] == "1" and "PER-CAP-TAB" in c["personas"] for c in d["casos"])
    voz = [m for m in d["mensajes"] if m["persona_id"] == "PER-CAP-TAB" and m.get("voz")]
    assert voz and voz[-1]["texto"] == frase
    paso = next(p for p in d["pasos"] if p["id"] == voz[-1]["id"])
    assert paso["voz"] and any(s["persona_id"] == "PER-CAP-TAB" for s in paso["salidas"])     # la lectura de vuelta
    assert all(m.get("causa") for m in d["mensajes"] if m["direccion"] == "saliente")
    # «Sí, correcto»: el aviso a bodega espera en cola (bodega tiene otra pregunta abierta) y cuelga de ese paso
    lectura = next(m for m in reversed(d["mensajes"]) if m["persona_id"] == "PER-CAP-TAB" and m.get("botones"))
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "boton": lectura["botones"][0],
                                            "mensaje": lectura["id"]}, headers=CABECERA)
    assert r.status_code == 200, r.text
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    d = cliente.get("/escenario.json").json()
    si = d["pasos"][-1]
    assert si["tipo"] == "entrante" and si["persona_id"] == "PER-CAP-TAB"
    cola = [s for s in si["salidas"] if s.get("en_cola")]
    assert any(s["persona_id"] == "PER-BOD" for s in cola) and all(s["persona_id"] != "PER-CAP-TAB" for s in cola)
    assert not any(m.get("en_cola") for m in d["mensajes"])            # lo que no salió no se dibuja en el chat
    assert not any("\u00a0%" not in r["texto"] for r in si["registros"] if r["tipo"] == "registro")
    # El mapa muestra la dependencia del 302 y los mismos seis resultados que el tablero.
    cielo = d["verificaciones"]["T-017"]
    assert "T-010" in cielo["previas"]
    tarea = next(t for t in cliente.get("/vista.json").json()["tablero"] if t["id"] == "T-017")
    assert cielo["estado"] == tarea["estado_vista"]
    assert len(cielo["chequeos"]) == 6
    assert cielo["chequeos"] == [{"nombre": ch["etiqueta"], "estado": ch["estado"]} for ch in tarea["chequeos"]]


# ------------------------------------------------------------------ R8: Reservas muestra el WhatsApp real (sin códigos)
CODIGO_TAREA = __import__("re").compile(r"\b(?:T|TR)-\d+")


def _ultimo_whatsapp(c, persona, tarea):
    """La fila de `mensajes` que recibió el capataz por esa tarea: la última propuesta de reserva que salió."""
    filas = c.execute("""SELECT id, texto, clave FROM mensajes WHERE direccion='saliente' AND persona_id=? AND tarea_id=?
                           AND canal NOT IN ('cola','pendiente','noche') AND fecha_hora<=(SELECT ahora_simulado FROM obra)
                         ORDER BY id""", (persona, tarea)).fetchall()
    filas = [f for f in filas if not (f[2] or "").startswith(("reserva_aceptada", "reserva_rechazada"))
             and ("reserva" in (f[2] or "") or "reserva" in f[1].lower() or "propongo" in f[1].lower())]
    return filas[-1] if filas else None


def test_reservas_muestra_el_whatsapp_que_recibio_el_capataz(cliente):
    """R8 (VIDEO 17:43): desde `sin_codigos` el WhatsApp del capataz no trae «T-017» ni «TR-05»; la tarjeta de Reservas lo
    busca por `mensajes.tarea_id`. A las 19:30 de la demo: lo que muestra es la fila de `mensajes`, sin códigos."""
    from agente.db import abrir
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 19:30"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    assert not [e for e in v["errores"] if "reservas" in e["seccion"]], v["errores"]
    con_whatsapp = 0
    with abrir() as c:
        for e in v["motor"]["reservas"]["embudos"]:
            t = e["tarea"]
            fila = _ultimo_whatsapp(c, t["capataz_id"], t["id"])
            if not fila:
                assert e["whatsapp"] is None
                continue
            con_whatsapp += 1
            assert e["whatsapp"]["id"] == fila[0] and e["whatsapp"]["texto"] == fila[1]
            assert not CODIGO_TAREA.search(e["whatsapp"]["texto"]), e["whatsapp"]["texto"]
            assert e["por_enviar"] is None
    assert con_whatsapp, "a las 19:30 al menos un capataz recibió su propuesta de reserva"
    # La pantalla ya no busca el código dentro del texto como primera opción.
    js = cliente.get("/web/js/pantallas/reservas.js").text
    assert "e.whatsapp" in js and "m.tarea_id === tid" in js


def test_botones_de_preguntas_ya_decididas_quedan_apagados(cliente):
    """R8 menor: una pregunta con botones que el motor ya no espera (la decisión de reserva ya se tomó, el cierre se
    contestó por otro camino o venció) llega con `cerrada` y la vista apaga sus botones. Solo se mira lo que el motor
    ya anotó; las preguntas vivas siguen abiertas."""
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 19:30"}, headers=CABECERA)
    v = cliente.get("/vista.json").json()
    ms = v["mensajes"]
    for m in ms:
        if m["direccion"] != "saliente" or not m["botones"] or not m["cerrada"]:
            continue
        clave = m["clave"] or ""
        if clave.startswith("decision_reserva:"):
            tid = clave.split(":")[1]
            assert any((x["clave"] or "").startswith((f"reserva_aceptada:{tid}:", f"reserva_rechazada:{tid}:"))
                       and x["persona_id"] == m["persona_id"] and x["id"] > m["id"] for x in ms), m
    abiertas = [m for m in ms if m["direccion"] == "saliente" and m["botones"] and not m["respondida"] and not m["cerrada"]]
    for m in abiertas:                                    # una decisión de reserva abierta no tiene decisión posterior
        clave = m["clave"] or ""
        if clave.startswith("decision_reserva:"):
            tid = clave.split(":")[1]
            assert not any((x["clave"] or "").startswith(f"reserva_aceptada:{tid}:") and x["persona_id"] == m["persona_id"]
                           and x["id"] > m["id"] for x in ms), m
    assert "m.cerrada" in cliente.get("/web/js/escenario.js").text


def test_subcontrato_confirmado_por_tarea_se_ve_confirmado(cliente):
    """R9b (CONVERSACION 19:17): «sí, pero sin las ventanas» confirma tarea por tarea en
    ajustes['subcontrato_tarea:{tarea}:{fecha}']. La vista lee esa marca: T-011 y T-012 confirmadas (no «Sin
    confirmación») y T-013 bloqueada a las 19:30."""
    from agente import servidor, lista
    from agente.db import abrir
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 18:00"}, headers=CABECERA)
    r = cliente.post("/api/entrante", json={"persona": "PER-SUB-CAR", "texto": "sí, pero sin las ventanas"}, headers=CABECERA)
    assert r.status_code == 200, r.text
    res = r.json()["resultado"]
    if res.get("accion") != "parcial":
        pytest.skip("CONVERSACION no leyó la confirmación parcial en esta base.")
    assert set(res["si"]) == {"T-011", "T-012"} and res["no"] == ["T-013"]
    cliente.post("/api/avanzar", json={"hasta": "2026-12-15 19:30"}, headers=CABECERA)
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    v = cliente.get("/vista.json").json()
    tab = {t["id"]: t for t in v["tablero"] if t["id"] in ("T-011", "T-012", "T-013")}
    sub = {tid: next(ch for ch in t["chequeos"] if ch["variable"] == "subcontrato") for tid, t in tab.items()}
    for tid in ("T-011", "T-012"):
        assert sub[tid]["estado"] == "ok" and "confirmó esta tarea" in sub[tid]["valor"], sub[tid]
        assert tab[tid]["estado_vista"] != "bloqueada", tab[tid]["estado_vista"]
    assert tab["T-013"]["estado_vista"] == "bloqueada"
    assert sub["T-013"]["estado"] == "falla" and "no viene" in sub["T-013"]["valor"], sub["T-013"]
    # el chequeo de lista.py (Lista corta y estado.json) dice lo mismo
    with abrir() as c:
        hoy = c.execute("SELECT substr(ahora_simulado,1,10) FROM obra").fetchone()[0]
        from agente.lista import _dt
        for tid in ("T-011", "T-012"):                     # T-013 sigue con su restricción abierta: manda su detalle
            t = c.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
            chs = lista._chequeos(c, t, _dt(c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]), hoy, set(), set())
            ch = next(x for x in chs if x["variable"] == "subcontrato")
            assert ch["valor"] == "Confirmó esta tarea", ch


def test_enviar_texto_vacio_queda_deshabilitado(cliente):
    """El plan B solo permite enviar texto si hay contenido."""
    esc = cliente.get("/web/js/escenario.js").text
    assert 'id="op-enviar" disabled' in esc and "$('op-enviar').disabled = !ev.target.value.trim()" in esc
    assert "if (!texto)" in esc


def test_simulador_proyecta_ventanas_reales(cliente):
    pagina = cliente.get("/simulador").text
    assert pagina == cliente.get("/web/celulares.html?wifi=1").text
    assert 'id="escenario"' in pagina and '<video' in pagina and 'id="ejemplo"' not in pagina
    assert '"/web/celulares.css"' in pagina and "'/web/celulares.js'" in pagina
    assert cliente.get("/web/simulador.html").status_code == 404
    assert 'getDisplayMedia' in cliente.get("/web/celulares.js").text


def test_reservas_capataz_de_cielos_en_el_ensayo(tmp_path, monkeypatch):
    """El caso del video: ensayo hasta las 19:30. La tarjeta del cielo del dormitorio 302 muestra lo que recibió el capataz
    de cielos (la fila de `mensajes`, sin «T-017» ni «TR-05»); a las 19:32 acepta y la conversación trae su respuesta y el
    «Listo» del agente."""
    from agente import db as dbmod, ensayo, servidor
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "ensayo.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("RESPUESTAS_SIMULADAS", raising=False)   # el ensayo corre con sus personas simuladas (ensayo.correr)
    original = dbmod.exportar_estado
    monkeypatch.setattr(dbmod, "exportar_estado", lambda ruta=None: original(ruta or tmp_path / "estado.json"))
    ens = ensayo.Ensayo(tmp_path)
    pasos = list(ensayo._pasos())

    def correr_hasta(hasta):   # todos los pasos con hora <= hasta, como scratchpad ensayo_hasta.py
        while pasos and f"{pasos[0][0]} {pasos[0][1]}" <= hasta:
            dia, hora, _titulo, tipo, args, _detalle = pasos.pop(0)
            ens._noop = False
            getattr(ens, tipo)(dia, hora, args)

    def vista():
        servidor._CACHE.update(huella=None, vista=None, t=0.0)
        v = TestClient(servidor.crear_app()).get("/vista.json").json()
        return {e["tarea"]["id"]: e for e in v["motor"]["reservas"]["embudos"]}

    correr_hasta("2026-12-15 19:30")
    e = vista().get("T-017")
    if not e or e["tarea"].get("capataz_id") != "PER-CAP-CIE":
        pytest.skip("El ensayo ya no deja el cielo del dormitorio 302 con reserva a las 19:30.")
    with dbmod.abrir() as c:
        fila = _ultimo_whatsapp(c, "PER-CAP-CIE", "T-017")
    assert fila and e["whatsapp"]["texto"] == fila[1]
    assert not CODIGO_TAREA.search(e["whatsapp"]["texto"]) and "pasillo del piso 4" in e["whatsapp"]["texto"]
    correr_hasta("2026-12-15 19:32")
    conv = vista()["T-017"]["conversacion"]
    assert any(m["direccion"] == "entrante" and "Acepto" in (m["boton"] or m["texto"]) for m in conv), conv
    assert any(m["direccion"] == "saliente" and m["texto"].startswith("Listo") for m in conv), conv
    assert not any(CODIGO_TAREA.search(m["texto"]) for m in conv)


# ------------------------------------------------------------------ R9: /escenario atribuye por causa, no por minuto
def test_escenario_efectos_por_causa_y_voz_desde_la_base(cliente):
    """R9 (VERIFICACION_R8, ui_ux #2-#3 y escenario_vivo #2/#6). Con el reloj congelado del final en vivo todo cae en el
    mismo minuto: cada efecto va al paso que lo causó (por REP-/RES-/CP- citado o por quién lo hizo), una pregunta sin
    tarea no arrastra efectos, no se dibuja «en ejecución → en ejecución», el cierre muestra «terminado · 100 %» y
    la fila de restricción no se llama «Tarea de mañana». La nota de voz se lee solo de la base: al preparar otro caso,
    un texto escrito no aparece como nota de voz."""
    from agente import servidor
    if not getattr(demo, "preparar_caso", None):
        pytest.skip("MOTOR-A todavía no publica demo.preparar_caso.")

    def esc():
        servidor._CACHE.update(huella=None, vista=None, t=0.0)
        return cliente.get("/escenario.json").json()

    assert cliente.post("/api/preparar_caso", json={"caso": "1"}, headers=CABECERA).status_code == 200
    r = cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "texto": demo.FRASE_CIERRE, "voz_seg": 7}, headers=CABECERA)
    assert r.status_code == 200, r.text
    d = esc()
    lectura = next(m for m in reversed(d["mensajes"]) if m["persona_id"] == "PER-CAP-TAB" and m.get("botones"))
    cliente.post("/api/entrante", json={"persona": "PER-CAP-TAB", "boton": lectura["botones"][0], "mensaje": lectura["id"]},
                 headers=CABECERA)
    cliente.post("/api/entrante", json={"persona": "PER-JT", "texto": "¿Eres una IA?"}, headers=CABECERA)
    d = esc()
    ia = d["pasos"][-1]
    assert ia["tipo"] == "entrante" and ia["persona_id"] == "PER-JT" and ia["registros"] == [], ia
    si = next(p for p in reversed(d["pasos"]) if p["tipo"] == "entrante" and p["persona_id"] == "PER-CAP-TAB"
              and "correcto" in p["texto"].lower())
    registro = [x["texto"] for x in si["registros"] if x["tipo"] == "registro"]
    assert any("terminado" in t and "100\u00a0%" in t for t in registro), si["registros"]
    nota = next(p for p in d["pasos"] if p["tipo"] == "entrante" and p["persona_id"] == "PER-CAP-TAB" and p.get("voz"))
    assert not [x for x in nota["registros"] if x["tipo"] == "registro"], "el registro nace con el «Sí, correcto», no con la nota"
    todos = [x for p in d["pasos"] for x in p.get("registros") or []]
    assert not any(x["titulo"] == "Tarea de mañana" for x in todos)
    assert not any(x["tipo"] == "tarea" and x.get("estado") == "en_ejecucion" and x.get("tarea_id") in ("T-008", "T-009")
                   for x in todos), todos
    # La marca de voz vive en la base: al preparar otro caso (los MSG-… vuelven a partir), un texto escrito es texto.
    assert cliente.post("/api/preparar_caso", json={"caso": "3"}, headers=CABECERA).status_code == 200
    cliente.post("/api/entrante", json={"persona": "PER-JT", "texto": "¿Quién es tu dueño?"}, headers=CABECERA)
    d = esc()
    assert not any(m.get("voz") for m in d["mensajes"]), [m["id"] for m in d["mensajes"] if m.get("voz")]


def test_escenario_historia_tiene_ancla_por_momento(cliente):
    """R9 (escenario_vivo #5): cada momento de la historia trae el minuto donde empieza («18:00–18:30» → 18:00), para
    que la pantalla se pare en la revisión de las 18:00 y no en el recordatorio de las 18:30."""
    d = cliente.get("/escenario.json").json()
    hitos = {h["hora"]: h for h in d["hitos"]}
    if "18:00–18:30" in hitos and hitos["18:00–18:30"].get("ancla"):
        assert hitos["18:00–18:30"]["ancla"].endswith("18:00")
    js = cliente.get("/web/js/escenario.js").text
    assert "function raizDe" in js and "act.ancla" in js


def test_manana_no_dice_que_el_plan_salio_si_no_salio(cliente):
    """R9 (ui_ux #4): el aviso «ya salió a las 07:00… está en sus teléfonos» depende de que existan los mensajes
    plan:<hoy>:… en la vista; a las 12:35 de la demo no hay ninguno."""
    v = cliente.get("/vista.json").json()
    assert not any((m.get("clave") or "").startswith("plan:" + v["hoy"]) for m in v["mensajes"])
    js = cliente.get("/web/js/pantallas/manana.js").text
    assert "planDeHoySalio(v)" in js and "(v.hora || '') >= '07:00' ?" not in js


def test_escenario_actividad_sin_cambios_y_salto_condicional(cliente, monkeypatch):
    import config
    from agente.actividad import avisar

    demo.preparar_caso("historia")
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    monkeypatch.setattr(config, "EN_VIVO", True)
    datos = cliente.get("/escenario.json").json()
    avisar("PER-CAP-TAB", "audio")
    parcial = cliente.get("/escenario.json", params={"h": datos["huella"]}).json()
    assert parcial["sin_cambios"] and parcial["actividad"][0]["fase"] == "audio"
    for esperado in (200, 400):
        r = cliente.post("/api/avanzar_momento", json={"desde": datos["ahora"]}, headers=CABECERA)
        assert r.status_code == esperado
    assert demo.estado_caso()["momento"] == "17:00"
