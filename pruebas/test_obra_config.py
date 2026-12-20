"""/obra, «Configuración de la obra» (ESPEC §24): la ruta responde, ningún teléfono completo sale en /obra.json, las
acciones exigen la cabecera propia y cada sección tiene al menos una acción que escribe en la base del agente."""
import csv
import io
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


def test_portada_de_configuracion_y_panel_secundario(cliente):
    portada = cliente.get("/").text
    assert portada == cliente.get("/obra").text
    assert "Configuración de la obra" in portada and "/web/js/obra.js" in portada
    assert "/web/js/app.js" in cliente.get("/panel").text
    nav = cliente.get("/web/js/nucleo.js").text
    for ruta in ("/obra", "/simulador", "/panel"):
        assert f'href="{ruta}' in nav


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


def test_consulta_de_archivos_coincide_con_la_descarga(cliente):
    _con_backend()
    for f in _obra(cliente)["fuentes"]:
        url = f"/obra/plantilla/{f['fuente']}"
        r = cliente.get(url + ".json")
        assert r.status_code == 200 and "content-disposition" not in r.headers
        assert r.headers["cache-control"] == "no-store"
        datos = r.json()
        descarga = cliente.get(url + ".csv")
        assert "attachment" in descarga.headers["content-disposition"]
        columnas, *filas = csv.reader(io.StringIO(descarga.content.decode("utf-8-sig")), delimiter=";")
        assert datos["columnas"] == columnas == f["columnas"]
        assert [[str(x) if x is not None else "" for x in fila] for fila in datos["filas"]] == filas
    assert cliente.get("/obra/plantilla/equipo.json").status_code == 404
    assert cliente.get("/obra/plantilla/programa.txt").status_code == 404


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


def test_escenario_y_equipo_comparten_destinos_sin_exponer_numeros(cliente, monkeypatch):
    import config
    from agente import db, configuracion as cfg

    numeros = {"PER-CAP-TAB": "56911112222", "PER-BOD": "56911113333", "PER-JT": "56911114444"}
    monkeypatch.setenv("TELEFONOS_REALES", ",".join(f"{pid}:{n}" for pid, n in numeros.items()))
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    monkeypatch.setattr(config, "EN_VIVO", True)
    monkeypatch.setattr(config, "CANAL", "bandeja")
    db.aplicar_telefonos()
    assert "PER-BOD" in demo.en_vivo()
    obra = cliente.get("/obra.json")
    mapa = cliente.get("/escenario.json")
    equipo = {p["id"]: p for p in obra.json()["equipo"]}
    personas = {p["id"]: p for p in mapa.json()["personas"]}
    assert set(numeros).issubset(mapa.json()["en_vivo_personas"])
    assert not personas["PER-JO"]["real"]
    for pid, n in numeros.items():
        assert n not in obra.text and n not in mapa.text
        assert equipo[pid]["telefono_sufijo"] == "···" + n[-4:]
        assert equipo[pid]["whatsapp_origen"] == "entorno"
        assert equipo[pid]["estado_whatsapp_clave"] == "falta_hola"
        assert personas[pid]["real"] and personas[pid]["etiqueta"].endswith(n[-4:])
    with db.abrir() as c:
        cfg.editar_persona(c, "PER-JT", "PER-JT", telefono="+56 9 2222 5555")
        p = cfg.autorizar_whatsapp(c, "PER-JT", True, "PER-JT")
        assert p["whatsapp_origen"] == "obra" and p["telefono"] == "···5555"
        p = cfg.autorizar_whatsapp(c, "PER-JT", False, "PER-JT")
        assert p["telefono"] == "···4444" and p["telefono_obra_sufijo"] == "···5555"
        assert "TELEFONOS_REALES" in p["texto"]
    monkeypatch.delenv("TELEFONOS_REALES")
    with db.abrir() as c:
        assert cfg.persona(c, "PER-JT")["estado_whatsapp_clave"] == "pendiente_sync"
    db.aplicar_telefonos()
    assert "PER-BOD" not in demo.en_vivo()


def test_configuracion_en_vivo_deja_decision_al_jefe_de_terreno(tmp_path, monkeypatch):
    import os
    import runpy
    from pathlib import Path
    import config

    archivo = tmp_path / "config.py"
    archivo.write_bytes(Path(config.__file__).read_bytes())
    (tmp_path / ".env.whatsapp").write_text("TELEFONOS_REALES=PER-BOD:56911113333\n")
    monkeypatch.setenv("DESTINO_LISTA", "PER-JO")
    monkeypatch.setenv("TELEFONOS_REALES", "")
    monkeypatch.setenv("CANCHA_EN_VIVO", "0")
    runpy.run_path(str(archivo))
    assert not os.environ["TELEFONOS_REALES"]
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    assert runpy.run_path(str(archivo))["DESTINO_LISTA"] == "PER-JT"
    assert os.environ["TELEFONOS_REALES"] == "PER-BOD:56911113333"
