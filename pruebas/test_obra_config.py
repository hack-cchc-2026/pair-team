"""/obra, «Configuración de la obra» (ESPEC §24): la ruta responde, ningún teléfono completo sale en /obra.json, las
acciones exigen la cabecera propia y cada sección tiene al menos una acción que escribe en la base del agente."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from agente import demo

CABECERA = {"x-cancha": "1"}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    demo.reiniciar("demo")
    from agente import servidor
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    return TestClient(servidor.crear_app())


def _telefonos():
    from agente import db
    with db.abrir() as c:
        return [f[0] for f in c.execute("SELECT telefono FROM personas WHERE telefono IS NOT NULL")]


@pytest.mark.parametrize("ruta", ["/obra", "/obra.json", "/web/js/obra.js", "/web/css/obra.css"])
def test_cada_ruta_de_obra_responde(cliente, ruta):
    r = cliente.get(ruta)
    assert r.status_code == 200, (ruta, r.text[:200])


def test_la_pagina_se_llama_configuracion_de_la_obra_y_el_panel_la_enlaza(cliente):
    assert "Configuración de la obra" in cliente.get("/obra").text
    assert 'href="/obra"' in cliente.get("/web/js/app.js").text
    assert 'href="/"' in cliente.get("/web/js/obra.js").text


def test_obra_json_no_trae_ningun_telefono_completo(cliente):
    texto = cliente.get("/obra.json").text
    d = json.loads(texto)
    assert d["ok"] and d["equipo"], d.get("error")
    for clave in ("equipo", "cuadrillas", "fuentes", "receta", "confirmaciones", "reloj", "bitacora"):
        assert clave in d, clave
    for t in _telefonos():
        assert t not in texto and re.sub(r"\D", "", t) not in texto, t
    assert all("telefono" not in p and "chat_id" not in p for p in d["equipo"])
    assert all(re.fullmatch(r"···\d{4}", p["telefono_sufijo"]) for p in d["equipo"] if p.get("telefono_sufijo"))
    # personas por cargo, nunca por nombre
    from agente.servidor import PREFIJOS_DE_ROL
    assert all(p["cargo"].startswith(PREFIJOS_DE_ROL) for p in d["equipo"]), [p["cargo"] for p in d["equipo"]]


def test_un_numero_real_tampoco_sale_ni_dentro_de_un_texto(cliente):
    from agente.servidor import _enmascarar_telefonos
    d = _enmascarar_telefonos({"bitacora": [{"antes": "+56 9 1111 4321", "despues": "56911114321", "que": "martes 15, 17:30"}],
                               "equipo": [{"telefono": "+56 9 1111 4321", "chat_id": "56911114321"}]})
    texto = json.dumps(d, ensure_ascii=False)
    assert "1111" not in texto and "···4321" in texto and "martes 15, 17:30" in texto


def test_acciones_de_obra_exigen_cabecera_y_validan(cliente):
    assert cliente.post("/api/obra/telefono", json={"persona_id": "PER-JT"}).status_code == 403
    assert cliente.post("/api/obra/telefono", json={"persona_id": "PER-JT"}, headers={"x-cancha": "0"}).status_code == 403
    assert cliente.post("/api/obra/borrar_todo", json={}, headers=CABECERA).status_code == 404
    assert cliente.post("/api/obra/telefono", content="no es json", headers=CABECERA).status_code == 400
    assert cliente.post("/api/obra/telefono", json={"quien": "PER-JT", "persona_id": "PER-NADIE"}, headers=CABECERA).status_code == 404
    assert cliente.get("/obra.json", headers={"host": "evil.example"}).status_code == 421
    # el número completo solo lo pide quien edita el equipo (jefe de terreno); otro rol o sin rol: 403
    assert cliente.post("/api/obra/telefono", json={"persona_id": "PER-JT"}, headers=CABECERA).status_code == 403
    assert cliente.post("/api/obra/telefono", json={"quien": "PER-OT", "persona_id": "PER-JT"}, headers=CABECERA).status_code == 403
    # el formulario de edición sí recibe el número completo (solo con la cabecera, solo desde la propia máquina)
    r = cliente.post("/api/obra/telefono", json={"quien": "PER-JT", "persona_id": "PER-JT"}, headers=CABECERA)
    assert r.status_code == 200 and r.json()["resultado"]["telefono"] in _telefonos()


# ---------------------------------------------------------------- una acción por sección (contrato de STOCK, 17:26)
def _con_backend():
    try:
        from agente import configuracion  # noqa: F401
    except ImportError:
        pytest.skip("Falta agente/configuracion.py (STOCK).")


def _obra(cliente):
    d = cliente.get("/obra.json").json()
    assert d["ok"] and not d.get("respaldo"), d.get("error_backend")
    return d


def _accion(cliente, accion, quien, **datos):
    return cliente.post(f"/api/obra/{accion}", json={"quien": quien, **datos}, headers=CABECERA)


def test_equipo_autorizar_whatsapp_lo_hace_el_jefe_de_terreno_y_queda_en_la_bitacora(cliente):
    _con_backend()
    assert _accion(cliente, "autorizar_whatsapp", "PER-OT", persona_id="PER-CAP-TAB", autorizar=True).status_code == 403
    r = _accion(cliente, "autorizar_whatsapp", "PER-JT", persona_id="PER-CAP-TAB", autorizar=True)
    assert r.status_code == 200, r.text
    d = _obra(cliente)
    p = next(x for x in d["equipo"] if x["id"] == "PER-CAP-TAB")
    assert p["whatsapp_autorizado"] and p["whatsapp"]["tono"] in ("warn", "ok")
    assert d["bitacora"] and "Capataz de tabiquería" in json.dumps(d["bitacora"], ensure_ascii=False)
    for t in _telefonos():
        assert t not in json.dumps(d, ensure_ascii=False)


def test_cuadrillas_cambiar_trabajadores(cliente):
    _con_backend()
    q = _obra(cliente)["cuadrillas"][0]
    nuevo = int(q["trabajadores"] or 2) + 1
    r = _accion(cliente, "guardar_cuadrilla", "PER-JT", cuadrilla_id=q["id"], capataz_id=q["capataz_id"], trabajadores=nuevo)
    assert r.status_code == 200, r.text
    assert next(x for x in _obra(cliente)["cuadrillas"] if x["id"] == q["id"])["trabajadores"] == nuevo


def test_carga_semanal_plantilla_sin_cambios_da_sin_cambios(cliente):
    _con_backend()
    for f in _obra(cliente)["fuentes"]:
        r = cliente.get(f"/obra/plantilla/{f['fuente']}.csv")
        assert r.status_code == 200, (f["fuente"], r.text[:200])
        p = _accion(cliente, "previa_carga", "PER-OT", fuente=f["fuente"], texto=r.content.decode("utf-8-sig"))
        assert p.status_code == 200, p.text
        assert p.json()["resultado"]["sin_cambios"] is True, (f["fuente"], p.json()["resultado"])
    assert _accion(cliente, "aplicar_carga", "PER-JT", fuente="programa", texto="x").status_code == 403


def test_receta_editar_una_cantidad(cliente):
    _con_backend()
    r0 = next(r for r in _obra(cliente)["receta"] if r["materiales"])
    m = r0["materiales"][0]
    nuevo = round(float(m["cantidad_por_unidad"]) * 1.1 + 0.001, 4)
    r = _accion(cliente, "guardar_receta", "PER-OT", partida_id=r0["partida_id"],
                materiales=[{"material_id": m["material_id"], "cantidad_por_unidad": nuevo}])
    assert r.status_code == 200, r.text
    r1 = next(r for r in _obra(cliente)["receta"] if r["partida_id"] == r0["partida_id"])
    assert abs(next(x for x in r1["materiales"] if x["material_id"] == m["material_id"])["cantidad_por_unidad"] - nuevo) < 1e-6


def test_confirmaciones_aprobar_un_protocolo(cliente):
    _con_backend()
    protos = _obra(cliente)["confirmaciones"]["protocolos"]
    if not protos:
        pytest.skip("La obra recién reiniciada no tiene protocolos pendientes.")
    r = _accion(cliente, "aprobar_protocolo", "PER-OT", protocolo_id=protos[0]["id"])
    assert r.status_code == 200, r.text
    assert protos[0]["id"] not in [p["id"] for p in _obra(cliente)["confirmaciones"]["protocolos"]]


def test_reloj_cambiar_una_hora_queda_marcada_y_en_la_bitacora(cliente):
    _con_backend()
    horas = _obra(cliente)["reloj"]["horas"]
    h = next(x for x in horas if x["clave"] == "hora_corte")
    r = _accion(cliente, "guardar_reloj", "PER-JT", horas={"hora_corte": "19:20"}, umbrales={})
    assert r.status_code == 200, r.text
    d = _obra(cliente)
    h2 = next(x for x in d["reloj"]["horas"] if x["clave"] == "hora_corte")
    assert h2["hora"] == "19:20" and h2.get("cambiado") and h["hora"] != "19:20"
    assert any(b.get("seccion") for b in d["bitacora"])
