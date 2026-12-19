"""Ronda 6 · CONVERSACION: bloqueantes de VERIFICACION_R5 en canal/entrantes.py (y lo compartido con MOTOR-A/B/STOCK).

Cada prueba parte de una foto del ensayo y escribe lo que escribiría el jurado. Un bloqueante, al menos una prueba.
"""
import json
import os
import shutil
import sqlite3

import pytest

from agente import demo
from agente.db import abrir
from canal import conversacion


def _guardar(base, destino):
    src, dst = sqlite3.connect(base), sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("fotos_r6")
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
        demo.entrante("PER-CAP-CER", "El jueves y el viernes vamos los 3")
        demo.entrante("PER-CAP-TAB", boton="Cerrado")
        demo.entrante("PER-CAP-ELE", "Sí, quedó lista la canalización del baño 402.")
        demo.entrante("PER-BOD", "No hay nada pedido.")
        demo.entrante("PER-OT", boton="Sí, es el mismo")
        demo.entrante("PER-BOD", "Sí, están")
        demo.saltar("18:15")
        _guardar(base, carpeta / "t1815.db")
        demo.entrante("PER-JT", "Sí, libero uno del piso 2")
        demo.saltar("18:40")
        demo.entrante("PER-SUB-CAR", boton="Sí, vienen")
        demo.saltar("19:30")
        _guardar(base, carpeta / "t1930.db")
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
        return destino
    return cargar


def _fila_max():
    with abrir() as c:
        return c.execute("SELECT max(rowid) FROM mensajes").fetchone()[0] or 0


def _dice(persona, texto=None, boton=None):
    antes = _fila_max()
    demo.entrante(persona, texto, boton)
    with abrir() as c:
        filas = c.execute("SELECT persona_id, texto, botones FROM mensajes WHERE direccion='saliente' AND rowid>? "
                          "ORDER BY rowid", (antes,)).fetchall()
    salida = {}
    for f in filas:
        salida.setdefault(f["persona_id"], []).append(f["texto"])
    assert salida.get(persona), f"sin respuesta a «{texto or boton}»"
    return salida


def _uno(sql, *args):
    with abrir() as c:
        return c.execute(sql, args).fetchone()


def _estados():
    with abrir() as c:
        return {f["id"]: f["estado"] for f in c.execute("SELECT id, estado FROM restricciones")}


def _abierta(persona):
    with abrir() as c:
        from agente.herramientas import pregunta_abierta
        a = pregunta_abierta(c, persona)
        return c.execute("SELECT * FROM mensajes WHERE id=?", (a[0],)).fetchone() if a else None


# ---------------------------------------------------------------- 1. en_vivo #1: «no entiendo» es una duda, no un «no»
@pytest.mark.parametrize("foto_,persona", [("t1305", "PER-BOD"), ("t1800", "PER-SUB-CAR"), ("t1800", "PER-CAP-TAB"),
                                           ("t1930", "PER-CAP-CIE")])
@pytest.mark.parametrize("texto", ["no entiendo", "no comprendo", "no cacho"])
def test_no_entiendo_repite_la_pregunta_y_no_actua(foto, foto_, persona, texto):
    foto(foto_)
    antes = _estados()
    abierta = _abierta(persona)
    assert abierta, "la foto debería tener una pregunta abierta"
    salida = _dice(persona, texto)
    assert _estados() == antes
    todo = " ".join(salida[persona])
    assert "Te lo digo de nuevo" in todo
    assert "queda anotado que no" not in todo.lower()
    nueva = _abierta(persona)
    assert nueva and nueva["botones"] == abierta["botones"]
    assert set(salida) == {persona}          # no se le avisa a nadie en nombre de la persona


# ---------------------------------------------------------------- 2. en_vivo #3 / jefe_terreno #3: corregir escribiendo
def _reporta_y_confirma(confirmar=True):
    salida = _dice("PER-CAP-TAB", "terminamos la placa del dormitorio 301 y del dormitorio 302")
    assert "¿Correcto?" in " ".join(salida["PER-CAP-TAB"])
    if confirmar:
        salida = _dice("PER-CAP-TAB", boton="Sí, correcto")
        assert "queda registrado" in " ".join(salida["PER-CAP-TAB"])


def _reportes_tab():
    with abrir() as c:
        return c.execute("SELECT count(*) FROM reportes WHERE persona_id='PER-CAP-TAB'").fetchone()[0]


@pytest.mark.parametrize("texto", ["me equivoqué, el 302 no lo terminamos", "corrige: solo el 301, el 302 no",
                                   "perdón, me equivoqué, en realidad el 302 quedó a medias"])
def test_correccion_por_texto_despues_de_confirmar(foto, texto):
    foto("t1305")
    _reporta_y_confirma()
    salida = _dice("PER-CAP-TAB", texto)
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "No pude identificar" not in todo and "queda registrado" not in todo
    assert "302" in todo          # vuelve a leer lo corregido o pregunta cómo quedó
    with abrir() as c:            # el 302 (T-010) ya no cuenta como terminado: se deshizo, no se sumó otro reporte
        assert not c.execute("""SELECT 1 FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                                WHERE r.persona_id='PER-CAP-TAB' AND rt.tarea_id='T-010'
                                AND rt.avance_declarado_pct=100""").fetchone()


def test_correccion_antes_de_confirmar_relee(foto):
    foto("t1305")
    _reporta_y_confirma(confirmar=False)
    salida = _dice("PER-CAP-TAB", "solo el 301, el 302 no")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "¿Correcto?" in todo and "301" in todo


def test_boton_corregir_despues_de_confirmar_reabre(foto):
    foto("t1305")
    _reporta_y_confirma()
    salida = _dice("PER-CAP-TAB", boton="Corregir")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "Esa pregunta ya la contestaste" not in todo


def test_si_correcto_registra_la_lectura(foto):
    foto("t1305")
    _reporta_y_confirma(confirmar=False)
    salida = _dice("PER-CAP-TAB", "sí, correcto")
    assert "queda registrado" in " ".join(salida["PER-CAP-TAB"])


# ---------------------------------------------------------------- 3. en_vivo #4: bodega avisa un atraso
def _pregunta_pedido():
    m = _abierta("PER-BOD")
    assert m and "Sí, se mantiene" in (m["botones"] or ""), "la foto de las 13:05 pregunta si se mantiene el pedido"
    return m


def test_atraso_del_pedido_anota_la_fecha_nueva(foto):
    foto("t1305")
    _pregunta_pedido()
    salida = _dice("PER-BOD", "se atrasó, llega el jueves")
    assert _uno("SELECT fecha_llegada FROM pedidos WHERE id='PED-01'")[0] == "2026-12-17"
    jt = " ".join(salida.get("PER-JT", []))
    assert "se atrasa" in jt and "jueves" in jt
    assert "se mantiene" not in " ".join(salida["PER-BOD"]).lower()


def test_atraso_sin_dia_pregunta_el_dia(foto):
    foto("t1305")
    _pregunta_pedido()
    antes = _uno("SELECT fecha_llegada FROM pedidos WHERE id='PED-01'")[0]
    salida = _dice("PER-BOD", "se atrasó")
    assert _uno("SELECT fecha_llegada FROM pedidos WHERE id='PED-01'")[0] == antes
    assert "?" in " ".join(salida["PER-BOD"])


def test_pedido_cancelado_es_un_no(foto):
    foto("t1305")
    m = _pregunta_pedido()
    _dice("PER-BOD", "lo cancelaron")
    assert _uno("SELECT estado FROM restricciones WHERE id=?", m["restriccion_id"])[0] != "liberada"


def test_llega_manana_sigue_siendo_se_mantiene(foto):
    foto("t1305")
    _pregunta_pedido()
    antes = _uno("SELECT fecha_llegada FROM pedidos WHERE id='PED-01'")[0]
    _dice("PER-BOD", "sí, llega mañana")
    assert _uno("SELECT fecha_llegada FROM pedidos WHERE id='PED-01'")[0] == antes


# ---------------------------------------------------------------- 4. en_vivo #9 / arquitectura #3: aviso, no avance
@pytest.mark.parametrize("persona,texto", [("PER-CAP-PIN", "se nos acabó la pintura"),
                                           ("PER-CAP-CIE", "nos falta pasta para el cielo"),
                                           ("PER-CAP-CIE", "no tenemos andamio")])
def test_falta_material_no_es_reporte(foto, persona, texto):
    foto("t1305")
    with abrir() as c:
        n = c.execute("SELECT count(*) FROM reportes").fetchone()[0]
    salida = _dice(persona, texto)
    todo = " ".join(salida[persona])
    assert "No pude identificar" not in todo
    assert "jefe de terreno" in todo
    assert salida.get("PER-JT")
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM reportes").fetchone()[0] == n


@pytest.mark.parametrize("persona,texto,dueno", [
    ("PER-CAP-CIE", "el capataz de tabiquería dice que el tabique del 302 ya está listo", "PER-CAP-TAB"),
    ("PER-CAP-TAB", "la ITO ya aprobó el protocolo del 401", "PER-OT")])
def test_dato_de_un_tercero_va_a_su_dueno(foto, persona, texto, dueno):
    foto("t1305")
    with abrir() as c:
        n = c.execute("SELECT count(*) FROM reportes").fetchone()[0]
    salida = _dice(persona, texto)
    assert "No pude identificar" not in " ".join(salida[persona])
    assert "confírmamelo" in " ".join(salida.get(dueno, []))
    with abrir() as c:
        assert c.execute("SELECT count(*) FROM reportes").fetchone()[0] == n


# ---------------------------------------------------------------- 5. en_vivo #10: «estamos parados» no es «partimos»
@pytest.mark.parametrize("texto", ["estamos parados", "estamos esperando material"])
def test_parados_a_las_7_no_partieron(foto, texto):
    foto("x0700")
    persona = next(p for p in ("PER-CAP-TAB", "PER-CAP-CER", "PER-CAP-CIE", "PER-CAP-PIN")
                   if _abierta(p) and (_abierta(p)["clave"] or "").startswith(("plan:", "partio:")))
    salida = _dice(persona, texto)
    todo = " ".join(salida[persona])
    assert "A las 17:00 te pregunto" not in todo and "Bien." not in todo
    if "material" in texto:          # la causa ya viene dicha: va al jefe de terreno con la causa
        assert "material" in " ".join(salida.get("PER-JT", []))
    else:                            # sin causa: se pregunta por qué
        assert "causa" in todo.lower() or "por qué" in todo.lower()


# ---------------------------------------------------------------- 6. datos #4: el mensaje de bodega va antes que sus avisos
def test_conteo_de_bodega_queda_antes_que_sus_avisos(foto):
    foto("t1800")
    antes = _fila_max()
    demo.entrante("PER-BOD", "No, hay 20")
    with abrir() as c:
        entrante = c.execute("SELECT rowid FROM mensajes WHERE direccion='entrante' AND persona_id='PER-BOD' AND rowid>? "
                             "ORDER BY rowid LIMIT 1", (antes,)).fetchone()
        salientes = c.execute("SELECT rowid FROM mensajes WHERE direccion='saliente' AND rowid>?", (antes,)).fetchall()
    assert entrante and salientes
    assert all(s[0] > entrante[0] for s in salientes)


# ---------------------------------------------------------------- 7. arquitectura #2: oficina técnica a las 18:15
@pytest.mark.parametrize("texto", ["no todavía", "sí", "no", "no sabría decirte"])
def test_oficina_tecnica_contesta_el_protocolo(foto, texto):
    foto("t1815")
    salida = _dice("PER-OT", texto)
    assert "no tengo una pregunta pendiente" not in " ".join(salida["PER-OT"]).lower()
    assert _uno("SELECT estado FROM restricciones WHERE id='RES-0006'")[0] != "liberada"


# ---------------------------------------------------------------- 8. jefe_terreno #1: la decisión y la respuesta del capataz
def test_decision_del_jt_queda_guardada_y_la_respuesta_vuelve(foto):
    foto("t1930")
    _dice("PER-JT", "que no venga")
    with abrir() as c:
        filas = c.execute("SELECT clave, valor FROM ajustes WHERE clave LIKE 'decision_jt:%'").fetchall()
    assert filas
    d = json.loads(filas[-1]["valor"])
    assert d["tipo"] == "no_viene" and d["persona"] == "PER-JT" and d["capataz"] == "PER-CAP-TAB"
    assert filas[-1]["clave"] == f"decision_jt:{d['cuadrilla']}:{d['fecha']}"
    salida = _dice("PER-CAP-TAB", "no podemos, ya tenemos todo listo para mañana")
    assert "responde a tu decisión" in " ".join(salida.get("PER-JT", []))
    assert "jefe de terreno" in " ".join(salida["PER-CAP-TAB"])


def test_acuse_del_capataz_a_la_decision(foto):
    foto("t1930")
    _dice("PER-JT", "sí, júntalas")
    salida = _dice("PER-CAP-TAB", "ok")
    assert "recibió tu decisión" in " ".join(salida.get("PER-JT", []))


# ---------------------------------------------------------------- MOTOR-B #1: «¿se puede mover…?» es pregunta
def test_se_puede_mover_contesta_sin_proponer(foto):
    foto("t1305")
    salida = _dice("PER-JT", "¿se puede mover T-017 al viernes?")
    todo = " ".join(salida["PER-JT"])
    assert "receta" in todo
    with abrir() as c:
        assert not c.execute("SELECT 1 FROM mensajes WHERE clave LIKE 'aprobar_cambio:%'").fetchone()


def test_mueve_sigue_proponiendo(foto):
    foto("t1305")
    _dice("PER-JT", "mueve T-017 al viernes")
    with abrir() as c:
        assert c.execute("SELECT 1 FROM mensajes WHERE clave LIKE 'aprobar_cambio:%'").fetchone()


# ---------------------------------------------------------------- STOCK R6
def test_pasado_manana_no_es_manana():
    assert conversacion._fecha("llega pasado manana", "2026-12-15")[0] == "2026-12-17"
    assert conversacion._fecha("llega manana", "2026-12-15")[0] == "2026-12-16"


def test_bodega_avisa_un_pedido_sin_pregunta(foto):
    foto("t1815")
    salida = _dice("PER-BOD", "llegan ciento veinte planchas pasado mañana a las diez")
    assert _uno("SELECT fecha_llegada, hora_llegada FROM pedidos WHERE id='PED-01'")[:] == ("2026-12-17", "10:00")
    todo = " ".join(salida["PER-BOD"])
    assert "PED-01" in todo and "No te entendí" not in todo


def test_bodega_no_hay_26_hay_22(foto):
    foto("t1815")
    _dice("PER-BOD", "no hay 26, hay como 22")
    assert _uno("SELECT cantidad FROM conteos WHERE material_id='MAT-PASTA' ORDER BY rowid DESC LIMIT 1")[0] == 22


# ---------------------------------------------------------------- CONSULTAS R6 (adversarial 8): la reserva escrita
@pytest.mark.parametrize("texto", ["la tomo", "tomo la reserva", "me la llevo", "dale con esa", "ya, esa",
                                   "bueno, la acepto"])
def test_reserva_aceptada_por_texto(foto, texto):
    foto("t1930")
    salida = _dice("PER-CAP-CIE", texto)
    assert "¿Tomas la reserva?" not in " ".join(salida["PER-CAP-CIE"])
    assert any(m.startswith("Listo:") for m in salida["PER-CAP-CIE"])
    assert "aceptó la reserva" in " ".join(salida.get("PER-JT", []))


@pytest.mark.parametrize("texto", ["mejor no", "nah", "no gracias"])
def test_reserva_rechazada_por_texto_como_prefiero_esperar(foto, texto):
    foto("t1930")
    salida = _dice("PER-CAP-CIE", texto)
    assert "Anotado: prefieres esperar" in " ".join(salida["PER-CAP-CIE"])
    assert "prefiere no tomar la reserva" in " ".join(salida.get("PER-JT", []))
