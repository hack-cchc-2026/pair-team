"""Ronda 8 · CONVERSACION: bloqueantes de VERIFICACION_R7 (ESPEC §23) en canal/entrantes.py y canal/conversacion.py.

Cada prueba parte de una foto del ensayo y escribe lo que escribiría el jurado. Un caso, una prueba.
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
    carpeta = tmp_path_factory.mktemp("fotos_r8")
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


def _dice(persona, texto=None, boton=None, mensaje_id=None):
    antes = _fila_max()
    demo.entrante(persona, texto, boton, mensaje_id)
    with abrir() as c:
        filas = c.execute("SELECT persona_id, texto, botones, clave FROM mensajes WHERE direccion='saliente' AND rowid>? "
                          "ORDER BY rowid", (antes,)).fetchall()
    salida = {}
    for f in filas:
        salida.setdefault(f["persona_id"], []).append(f["texto"])
    assert salida.get(persona), f"sin respuesta a «{texto or boton}»"
    return salida


def _uno(sql, *args):
    with abrir() as c:
        return c.execute(sql, args).fetchone()


def _tareas(*ids):
    with abrir() as c:
        return {f["id"]: f["estado"] for f in c.execute(
            f"SELECT id, estado FROM tareas WHERE id IN ({','.join('?' * len(ids))})", ids)}


def _decision(cuadrilla="CUA-TAB"):
    with abrir() as c:
        from agente import agenda
        from agente.db import ajuste
        from agente.herramientas import fecha_hoy
        fecha = agenda.dia_habil(fecha_hoy(c), 1).strftime("%Y-%m-%d")
        return json.loads(ajuste(c, f"decision_jt:{cuadrilla}:{fecha}") or "null")


def _ultimo_saliente(persona):
    with abrir() as c:
        return c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' ORDER BY rowid DESC LIMIT 1",
                         (persona,)).fetchone()


# ---------------------------------------------------------------- §23.1: red de seguridad (bloqueante 1)
def test_falla_interna_contesta_y_no_toca_el_estado(foto, monkeypatch):
    foto("t1800")
    from canal import entrantes
    antes_r = _uno("SELECT group_concat(id||estado) FROM restricciones")[0]
    antes_t = _uno("SELECT group_concat(id||estado) FROM tareas")[0]

    def revienta(c, *a, **k):
        c.execute("UPDATE tareas SET estado='liberada'")          # lo que alcanzó a tocar se deshace
        raise RuntimeError("falla de prueba")
    monkeypatch.setattr(entrantes, "_dentro", revienta)
    salida = _dice("PER-SUB-CAR", "sí vienen pero ojo")
    assert salida["PER-SUB-CAR"] == [entrantes.SIN_SILENCIO]
    assert _uno("SELECT group_concat(id||estado) FROM restricciones")[0] == antes_r
    assert _uno("SELECT group_concat(id||estado) FROM tareas")[0] == antes_t
    assert _uno("SELECT texto FROM mensajes WHERE direccion='entrante' ORDER BY rowid DESC LIMIT 1")[0] == "sí vienen pero ojo"


# ---------------------------------------------------------------- escalada de las 19:00 (bloqueante 2)
@pytest.mark.parametrize("texto", ["reasígnala", "la reasigno", "reasigna la cuadrilla"])
def test_jt_reasigna_tras_la_escalada(foto, texto):
    foto("t1930")
    salida = _dice("PER-JT", texto)
    assert any("reasign" in m for m in salida["PER-CAP-TAB"])
    assert "Anotado como decisión tuya" in " ".join(salida["PER-JT"])
    assert _decision()["tipo"] == "reasignar"


def test_jt_que_apoyen_a_otra_cuadrilla(foto):
    foto("t1930")
    salida = _dice("PER-JT", "que apoyen a cielos")
    assert any("cuadrilla de cielos" in m for m in salida["PER-CAP-TAB"])
    d = _decision()
    assert d["tipo"] == "reasignar" and d["apoyo"] == "CUA-CIE"


def test_jt_que_vengan_igual(foto):
    foto("t1930")
    salida = _dice("PER-JT", "que vengan igual")
    assert any("viene igual" in m for m in salida["PER-CAP-TAB"])
    d = _decision()
    assert d["tipo"] == "reasignar" and d["viene_igual"] is True


def test_jt_si_a_la_escalada_pregunta_con_botones_y_decide(foto):
    foto("t1930")
    salida = _dice("PER-JT", "sí")
    assert "¿Qué decides para la cuadrilla de tabiquería" in salida["PER-JT"][-1]
    m = _ultimo_saliente("PER-JT")
    assert set(json.loads(m["botones"])) >= {"Júntalas", "Reasígnala"}
    salida = _dice("PER-JT", boton="Reasígnala", mensaje_id=m["id"])
    assert any("reasign" in x for x in salida["PER-CAP-TAB"])
    assert _decision()["tipo"] == "reasignar"


def test_jt_ok_a_la_escalada_pide_la_decision_y_despues_es_acuse(foto):
    foto("t1930")
    salida = _dice("PER-JT", "ok")
    assert salida["PER-JT"][-1].startswith("Para dejarlo anotado")
    assert _decision() is None
    _dice("PER-JT", "reasígnala")
    assert _dice("PER-JT", "ok")["PER-JT"] == ["Anotado."]


def test_jt_juntalas_deja_pendiente_que_priorizas_y_acepta_el_recinto(foto):
    foto("t1930")
    salida = _dice("PER-JT", "júntalas")
    m = _ultimo_saliente("PER-JT")
    assert m["clave"].startswith("juntar_prioriza:"), salida
    assert "Respóndeme con el código o el recinto" in m["texto"]
    salida = _dice("PER-JT", "el estar 402")
    assert any("estar 402" in x for x in salida["PER-CAP-TAB"])
    assert _decision()["tareas"][0] == "T-033"


@pytest.mark.parametrize("texto,primera", [("T-033", "T-033"), ("la primera", "T-032")])
def test_jt_prioriza_por_codigo_u_orden(foto, texto, primera):
    foto("t1930")
    _dice("PER-JT", "júntalas")
    _dice("PER-JT", texto)
    assert _decision()["tareas"][0] == primera


def test_jt_prioriza_sin_nombrar_repregunta(foto):
    foto("t1930")
    _dice("PER-JT", "júntalas")
    salida = _dice("PER-JT", "prioriza lo más urgente")
    assert salida["PER-JT"][-1].startswith("¿Cuál priorizas?")


# ---------------------------------------------------------------- Corregir (bloqueante 3)
def _msg(persona, prefijo):
    return _uno("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND clave LIKE ? ORDER BY rowid DESC",
                persona, prefijo + "%")[0]


def test_corregir_con_mensaje_id_despues_de_si_correcto_reabre(foto):
    foto("t1815")
    mid = _msg("PER-CAP-TAB", "confirmar:")
    _dice("PER-CAP-TAB", boton="Sí, correcto", mensaje_id=mid)
    salida = _dice("PER-CAP-TAB", boton="Corregir", mensaje_id=mid)
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "ya la contestaste" not in todo
    assert "Dejé sin efecto" in todo and "dormitorio" in todo


def test_corregir_el_anotado_como_declarado_rebloquea_la_dependiente(foto):
    foto("t1815")
    assert _tareas("T-022")["T-022"] == "liberada"
    salida = _dice("PER-CAP-ELE", boton="Corregir", mensaje_id=_msg("PER-CAP-ELE", "corregir:"))
    assert "Dejé sin efecto" in " ".join(salida["PER-CAP-ELE"])
    assert _tareas("T-022")["T-022"] != "liberada"


def test_corregir_sin_mensaje_id_toma_el_ultimo_y_no_dice_ya_la_contestaste(foto):
    foto("t1815")
    salida = _dice("PER-CAP-TAB", boton="Corregir")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "ya la contestaste" not in todo and "baño 302" in todo
    demo.saltar("19:30")
    assert _tareas("T-016")["T-016"] != "liberada"


def test_me_equivoque_sin_decir_que_pregunta_cual_y_no_reabre_nada(foto):
    foto("t1815")
    mid = _msg("PER-CAP-TAB", "confirmar:")
    _dice("PER-CAP-TAB", boton="Sí, correcto", mensaje_id=mid)
    antes = _uno("SELECT count(*) FROM reporte_tarea")[0]
    salida = _dice("PER-CAP-TAB", "me equivoqué")
    assert salida["PER-CAP-TAB"][-1].startswith("¿Qué corriges?")
    assert _uno("SELECT count(*) FROM reporte_tarea")[0] == antes
    salida = _dice("PER-CAP-TAB", "el baño quedó a medias")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "baño 302" in todo and "dormitorio" not in todo


# ---------------------------------------------------------------- oficina técnica 18:13-18:30 (bloqueante 4)
@pytest.mark.parametrize("texto,esperado", [("no todavía", "anotado que no"), ("no", "anotado que no"),
                                            ("no sabría decirte", "todavía no lo sabes"),
                                            ("se aprueba mañana", "¿Quedó aprobado")])
def test_ot_despues_del_codigo_contesta_lo_que_dice(foto, texto, esperado):
    foto("t1815")
    salida = _dice("PER-OT", texto)
    todo = " ".join(salida["PER-OT"])
    assert esperado in todo
    assert "No te entendí" not in todo and "No entendí bien esa pregunta" not in todo


def test_ot_si_despues_del_codigo_no_es_no_te_entendi(foto):
    foto("t1815")
    todo = " ".join(_dice("PER-OT", "sí")["PER-OT"])
    assert "No te entendí" not in todo and "No entendí bien esa pregunta" not in todo


# ---------------------------------------------------------------- duda ≠ no (bloqueante 5)
@pytest.mark.parametrize("texto", ["no sabemos aún", "todavía no sé", "aún no sé", "no tengo confirmación todavía",
                                   "no lo sé todavía"])
def test_frases_de_duda_son_no_sabe(texto):
    assert conversacion.interpretar_respuesta(texto, None)["intencion"] == "no_sabe"


@pytest.mark.parametrize("texto", ["no todavía", "no"])
def test_no_sigue_siendo_no(texto):
    assert conversacion.interpretar_respuesta(texto, None)["intencion"] == "niega"


def test_subcontrato_sin_confirmacion_no_libera_ni_niega(foto):
    foto("t1800")
    salida = _dice("PER-SUB-CAR", "no tengo confirmación todavía")
    assert "todavía no lo sabes" in " ".join(salida["PER-SUB-CAR"])
    assert set(_tareas("T-011", "T-012", "T-013").values()) == {"en_riesgo"}


def test_jefe_de_terreno_todavia_no_se(foto):
    foto("t1800")
    salida = _dice("PER-JT", "todavía no sé")
    assert "todavía no lo sabes" in " ".join(salida["PER-JT"])


def test_bodega_no_sabemos_aun_repregunta(foto):
    foto("t1305")
    antes = _uno("SELECT group_concat(id||estado) FROM restricciones")[0]
    salida = _dice("PER-BOD", "no sabemos aún")
    assert "anotado que no" not in " ".join(salida["PER-BOD"])
    assert _uno("SELECT group_concat(id||estado) FROM restricciones")[0] == antes


# ---------------------------------------------------------------- confirmación parcial del subcontrato (bloqueante 6)
@pytest.mark.parametrize("texto", ["vienen a las puertas, las ventanas no", "sí, pero sin las ventanas", "solo las puertas"])
def test_subcontrato_parcial_libera_solo_lo_confirmado(foto, texto):
    foto("t1800")
    salida = _dice("PER-SUB-CAR", texto)
    assert _tareas("T-011", "T-012", "T-013") == {"T-011": "liberada", "T-012": "liberada", "T-013": "en_riesgo"}
    assert any("confirma solo una parte" in m for m in salida["PER-JT"])
    demo.saltar("19:30")
    assert _tareas("T-013")["T-013"] == "bloqueada"
    assert _tareas("T-011")["T-011"] == "liberada"


def test_subcontrato_si_entero_libera_todo(foto):
    foto("t1800")
    _dice("PER-SUB-CAR", "sí, vienen")
    assert set(_tareas("T-011", "T-012", "T-013").values()) == {"liberada"}


# ---------------------------------------------------------------- el jefe de terreno cambia la reserva (bloqueante 7)
def test_como_cambio_la_reserva_explica(foto):
    foto("t1930")
    salida = _dice("PER-JT", "¿cómo cambio la reserva?")
    assert "cambia la reserva del cielo del dormitorio 302" in salida["PER-JT"][-1]


@pytest.mark.parametrize("texto", ["cambia la reserva del cielo del dormitorio 302",
                                   "prefiero otra reserva para el cielo del 302"])
def test_jt_pide_cambiar_la_reserva_y_elige(foto, texto):
    foto("t1930")
    salida = _dice("PER-JT", texto)
    assert "Puedo cambiarla por" in salida["PER-JT"][-1] and "Reprogramar" not in salida["PER-JT"][-1]
    _dice("PER-JT", "cámbiala por TR-06")
    with abrir() as c:
        estados = {f[0]: f[1] for f in c.execute("SELECT tarea_id, estado FROM cambios_programa WHERE tarea_reemplazada='T-017'")}
    assert estados.get("TR-06") == "aceptado" and estados.get("TR-05") != "aceptado"


def test_jt_cambia_la_reserva_en_un_mensaje(foto):
    foto("t1930")
    salida = _dice("PER-JT", "cambia la reserva TR-05 por TR-06")
    assert any("cambió la reserva" in m for m in salida["PER-CAP-CIE"])
    assert _uno("SELECT estado FROM cambios_programa WHERE tarea_id='TR-06' AND tarea_reemplazada='T-017'")[0] == "aceptado"


# ---------------------------------------------------------------- menores R7 baratos
def test_reporte_nuevo_con_a_medias_no_se_lee_como_correccion(foto):
    foto("t1305")
    salida = _dice("PER-CAP-TAB", "Terminamos el dormitorio 302, el baño quedó a medias")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "Dejé sin efecto" not in todo and "baño 302" in todo


def test_en_realidad_sigue_siendo_correccion(foto):
    foto("t1305")
    salida = _dice("PER-CAP-TAB", "en realidad el 302 quedó a medias")
    assert "Dejé sin efecto" in " ".join(salida["PER-CAP-TAB"])


def test_no_entiendo_despues_del_corte_explica_lo_ultimo(foto):
    foto("t1930")
    salida = _dice("PER-JT", "no entiendo")
    assert salida["PER-JT"][-1].startswith("Lo último que te mandé, a las 19:30")


def test_bodega_llegada_sin_cantidad_pregunta(foto):
    foto("t1930")
    salida = _dice("PER-BOD", "llegó la guía 38561")
    assert "?" in salida["PER-BOD"][-1] and "No lo anoté todavía" in salida["PER-BOD"][-1]


def test_simulador_no_confirma_una_lectura_vieja(fotos, tmp_path, monkeypatch):
    destino = tmp_path / "sim.db"
    monkeypatch.setenv("OBRA_DB", str(destino))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)
    demo.reiniciar("demo")
    demo.avanzar("2026-12-15 12:40")
    demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    demo.entrante("PER-CAP-TAB", boton="Dormitorio")
    with abrir() as c:
        lectura = c.execute("SELECT id FROM mensajes WHERE persona_id='PER-CAP-TAB' AND clave LIKE 'confirmar:%' "
                            "ORDER BY rowid DESC").fetchone()[0]
        from canal import simulador
        assert lectura in [m["id"] for m in simulador._lecturas_sin_contestar(c)]          # recién leída: sí
        c.execute("INSERT INTO mensajes (id, persona_id, direccion, canal, texto, fecha_hora, clave) VALUES "
                  "('MSG-T-R8', 'PER-CAP-TAB', 'saliente', 'bandeja', 'otro mensaje', '2026-12-15 17:00', 'prueba:r8')")
        from canal import simulador
        assert lectura not in [m["id"] for m in simulador._lecturas_sin_contestar(c)]


def test_partida_con_falta_de_personal_avisa_al_jefe_de_terreno(foto):
    foto("x0700")
    salida = _dice("PER-CAP-CIE", "vamos con 2 nomás, faltó uno")
    assert any("van 2 de 3" in m for m in salida.get("PER-JT", []))


# ---------------------------------------------------------------- IA-VIVO R8 (P2): frases del escenario
def test_prioriza_directo_tras_la_escalada_junta_con_esa_primero(foto):
    foto("t1930")
    salida = _dice("PER-JT", "prioriza el estar 402")
    assert any("estar 402" in m for m in salida["PER-CAP-TAB"])
    assert _decision()["tareas"][0] == "T-033"
    assert "¿Qué priorizas?" not in " ".join(salida["PER-JT"])


def test_si_dios_quiere_no_libera(foto):
    foto("t1800")
    _dice("PER-SUB-CAR", "si dios quiere")
    assert _tareas("T-011")["T-011"] == "en_riesgo"


def test_subcontrato_llegamos_a_las_10_confirma_con_hora(foto):
    foto("t1800")
    salida = _dice("PER-SUB-CAR", "llegamos a las 10")
    assert _tareas("T-011")["T-011"] == "liberada"
    assert any("a las 10" in m for m in salida["PER-JT"])


def test_capataz_medio_equipo_es_falta_de_gente(foto):
    foto("x0700")
    salida = _dice("PER-CAP-CIE", "medio equipo")
    assert any("van 2 de 3" in m for m in salida.get("PER-JT", []))


def test_capataz_llegamos_a_las_10_avisa_al_jefe_de_terreno(foto):
    foto("x0700")
    salida = _dice("PER-CAP-CIE", "llegamos a las 10")
    assert any("llega a las 10" in m for m in salida.get("PER-JT", []))


def test_falta_material_con_garabato_no_se_repite(foto):
    foto("t1305")
    salida = _dice("PER-CAP-CER", "puta la weá, se nos acabó el adhesivo")
    assert all("puta" not in m for ms in salida.values() for m in ms)
    assert "falta adhesivo" in salida["PER-CAP-CER"][-1]


# ---------------------------------------------------------------- R8b (pedidos de CONSULTAS)
def test_jefe_de_obra_no_cambia_reservas(foto):
    foto("t1930")
    salida = _dice("PER-JO", "cambia la reserva del cielo del dormitorio 302")
    todo = " ".join(salida["PER-JO"])
    assert "Puedo cambiarla" not in todo and "lo decide el jefe de terreno" in todo
    assert _uno("SELECT count(*) FROM cambios_programa WHERE tarea_id='TR-06'")[0] == 0


@pytest.mark.parametrize("texto", ["gracias crack", "muchas gracias jefe", "gracias"])
def test_gracias_con_pregunta_abierta_es_de_nada_y_la_pregunta_sigue(foto, texto):
    foto("t1815")
    demo.saltar("19:00")
    salida = _dice("PER-JT", texto)
    assert salida["PER-JT"][0].startswith("De nada")
    assert "No sé a qué me respondes" not in " ".join(salida["PER-JT"])
    assert _uno("SELECT estado FROM restricciones WHERE id='RES-0008'")[0] not in ("liberada", "vencida")
    todo = " ".join(_dice("PER-JT", "sí")["PER-JT"])
    assert "andamio" in todo          # la pregunta del andamio sigue abierta


# ---------------------------------------------------------------- R8c (frases de MOTOR-A en los casos del escenario)
@pytest.fixture(scope="module")
def casos(tmp_path_factory):
    """Caso 2 (19:05, el jefe de terreno decide) y caso 1 ya cerrado y confirmado por el capataz de tabiquería."""
    carpeta = tmp_path_factory.mktemp("casos_r8c")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    try:
        demo.preparar_caso("2")
        _guardar(base, carpeta / "caso2.db")
        demo.preparar_caso("1")
        demo.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
        with abrir() as c:
            mid, boton = demo._con_boton(c, "PER-CAP-TAB", r"s[ií], correcto")
        assert boton, "el cierre del caso 1 no pidió confirmación"
        demo.entrante("PER-CAP-TAB", boton=boton, mensaje_id=mid)
        _guardar(base, carpeta / "caso1_cerrado.db")
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return carpeta


@pytest.fixture
def caso(casos, tmp_path, monkeypatch):
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)

    def decir(nombre, persona, texto):
        """La frase en una copia limpia del caso: ruta, lo que salió por persona y el estado de cambios y tareas."""
        destino = tmp_path / f"{nombre}_{len(list(tmp_path.iterdir()))}.db"
        shutil.copy(casos / f"{nombre}.db", destino)
        monkeypatch.setenv("OBRA_DB", str(destino))
        antes = _fila_max()
        r = demo.entrante(persona, texto)
        with abrir() as c:
            filas = c.execute("SELECT persona_id, texto FROM mensajes WHERE direccion='saliente' AND rowid>? "
                              "ORDER BY rowid", (antes,)).fetchall()
            cambios = sorted(tuple(f) for f in c.execute(
                "SELECT tarea_id, tarea_reemplazada, estado FROM cambios_programa"))
            tareas = sorted(tuple(f) for f in c.execute("SELECT id, estado FROM tareas"))
        salida = {}
        for f in filas:
            salida.setdefault(f["persona_id"], []).append(f["texto"])
        return {"ruta": (r or {}).get("ruta"), "salida": salida, "cambios": cambios, "tareas": tareas}
    return decir


@pytest.mark.parametrize("texto", ["Dale, acepta la reserva del cielo del dormitorio 302",
                                   "acepto la reserva para el cielo del dormitorio 302",
                                   "ya, acepto la reserva del cielo del 302"])
def test_r8c_acepta_reserva_con_muletilla_es_igual_a_la_canonica(caso, texto):
    canonica = caso("caso2", "PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    assert any("aceptó la reserva" in m for m in canonica["salida"].get("PER-CAP-CIE", []))
    variante = caso("caso2", "PER-JT", texto)
    assert variante["salida"] == canonica["salida"]
    assert variante["cambios"] == canonica["cambios"]
    assert "No sé a qué me respondes" not in " ".join(variante["salida"]["PER-JT"])


@pytest.mark.parametrize("texto", ["acepto la reserva para el jueves", "dale, acepta la reserva del jueves"])
def test_r8c_acepta_la_unica_reserva_del_dia_nombrado(caso, texto):
    r = caso("caso2", "PER-JT", texto)
    assert ("TR-01", "T-030", "aceptado") in r["cambios"]
    todo = " ".join(r["salida"]["PER-JT"])
    assert "No sé a qué me respondes" not in todo and "¿Cuál?" not in todo


def test_r8c_acepto_la_reserva_sin_decir_cual_pregunta_cual(caso):
    r = caso("caso2", "PER-JT", "acepto la reserva para mañana")
    assert all(e != "aceptado" for _, _, e in r["cambios"])
    assert "¿Cuál?" in " ".join(r["salida"]["PER-JT"])


@pytest.mark.parametrize("texto, canonica", [
    ("por q no parte el cielo del 302", "¿Por qué no parte el cielo del 302?"),
    ("por q no parte el cielo del dormitorio 302", "¿Por qué no parte el cielo del dormitorio 302?"),
])
def test_r8c_por_q_no_parte_es_igual_a_por_que(caso, texto, canonica):
    a = caso("caso2", "PER-JT", canonica)
    b = caso("caso2", "PER-JT", texto)
    assert b["salida"] == a["salida"]
    assert b["salida"]["PER-JT"][0].startswith("El cielo del dormitorio 302 (T-017) no parte")


@pytest.mark.parametrize("perdon, canonica", [
    ("perdón, el baño quedó a la mitad", "me equivoqué, el baño quedó a la mitad"),
    ("perdón, el tabique del baño 302 quedó a la mitad", "me equivoqué, el tabique del baño 302 quedó a la mitad"),
    ("perdón, el tabique del 302 quedó a la mitad", "me equivoqué, el tabique del 302 quedó a la mitad"),
])
def test_r8c_perdon_al_inicio_corrige_igual(caso, perdon, canonica):
    a = caso("caso1_cerrado", "PER-CAP-TAB", canonica)
    b = caso("caso1_cerrado", "PER-CAP-TAB", perdon)
    assert a["ruta"] == b["ruta"] == "correccion"
    assert b["salida"] == a["salida"]
    assert b["tareas"] == a["tareas"]


def test_r8c_perdon_sin_estado_no_es_correccion(caso):
    r = caso("caso1_cerrado", "PER-CAP-TAB", "perdón, no entendí")
    assert r["ruta"] != "correccion"
    assert "Dejé sin efecto" not in " ".join(r["salida"].get("PER-CAP-TAB", []))


@pytest.mark.parametrize("texto, canonica", [
    ("dale, mueve el cielo del dormitorio 302 al jueves", "Mueve el cielo del dormitorio 302 al jueves"),
    ("dale, cambia la reserva del cielo del dormitorio 302", "cambia la reserva del cielo del dormitorio 302"),
])
def test_r8c_muletilla_en_otras_ordenes_sigue_su_camino(caso, texto, canonica):
    a = caso("caso2", "PER-JT", canonica)
    b = caso("caso2", "PER-JT", texto)
    assert b["ruta"] == a["ruta"] and b["salida"] == a["salida"]


def test_r8c_si_con_respuesta_sigue_contestando_el_andamio(caso):
    r = caso("caso2", "PER-JT", "Sí, libero uno del piso 2")
    assert r["ruta"] == "restriccion"
    assert "Anotado el andamio" in r["salida"]["PER-JT"][0]


# ---------------------------------------------------------------- R9 (VERIFICACION_R8: bloqueantes de CONVERSACION)
@pytest.fixture
def copia(casos, tmp_path, monkeypatch):
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)

    def cargar(nombre):
        destino = tmp_path / f"{nombre}_{len(list(tmp_path.iterdir()))}.db"
        shutil.copy(casos / f"{nombre}.db", destino)
        monkeypatch.setenv("OBRA_DB", str(destino))
        return destino
    return cargar


def _cambio(reserva):
    fila = _uno("SELECT estado, decidido_por FROM cambios_programa WHERE origen='reserva' AND tarea_id=?", reserva)
    return tuple(fila) if fila else None


def _ppc_martes():
    from agente import semana
    with abrir() as c:
        return next(d for d in semana.ppc(c, cerrar=False)["por_dia"] if d["fecha"] == "2026-12-15")


@pytest.mark.parametrize("con_id", [True, False])
def test_r9_corregir_del_cierre_despues_del_si_reabre(copia, con_id):
    copia("caso1_cerrado")
    assert _ppc_martes()["cumplidas"] == 4
    lectura = _uno("SELECT id FROM mensajes WHERE clave LIKE 'cierre:%:PER-CAP-TAB:lectura%' ORDER BY rowid DESC LIMIT 1")[0]
    salida = _dice("PER-CAP-TAB", boton="Corregir", mensaje_id=lectura if con_id else None)
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "ya la contestaste" not in todo
    assert "Dejé sin efecto" in todo and "¿cómo quedó?" in todo
    assert _uno("SELECT count(*) FROM cierre_tarea WHERE fecha='2026-12-15' AND persona_id='PER-CAP-TAB'")[0] == 0
    assert _ppc_martes()["cumplidas"] == 2          # T-008 y T-009 ya no cuentan: 2 de 7


@pytest.mark.parametrize("texto", ["No, llega mañana a las 10", "se atrasó, llega mañana a las 10"])
def test_r9_no_llega_manana_a_las_10_es_atraso_de_hora(foto, texto):
    foto("t1305")
    salida = _dice("PER-BOD", texto)
    ped = _uno("SELECT estado, fecha_llegada, hora_llegada FROM pedidos WHERE id='PED-01'")
    assert (ped["fecha_llegada"], ped["hora_llegada"]) == ("2026-12-16", "10:00")
    jt = " ".join(salida.get("PER-JT", []))
    assert "queda en tus manos" not in jt and "no se mantiene" not in jt
    assert "a las 10:00, no mañana miércoles a las 07:15" in jt
    assert "llega mañana miércoles a las 10:00" in salida["PER-BOD"][-1]


def test_r9_parcial_del_subcontrato_se_mantiene_hasta_el_plan(foto):
    foto("t1800")
    salida = _dice("PER-SUB-CAR", "sí, pero sin las ventanas")
    assert "Las ventanas del estar 202 (T-013) quedan sin confirmar" in " ".join(salida["PER-JT"])
    antes = _fila_max()
    demo.saltar("19:30")
    with abrir() as c:
        al_sub = [f[0] for f in c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-SUB-CAR' "
                                          "AND direccion='saliente' AND rowid>?", (antes,))]
        corte = c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CAR' AND direccion='saliente' "
                          "AND rowid>? ORDER BY rowid DESC LIMIT 1", (antes,)).fetchone()[0]
    assert not any("¿Vienen?" in m for m in al_sub)          # no se vuelve a preguntar lo confirmado
    assert _tareas("T-011", "T-012", "T-013") == {"T-011": "liberada", "T-012": "liberada", "T-013": "bloqueada"}
    assert "parten las puertas del dormitorio 201 y las puertas del dormitorio 202" in corte
    assert "No parten las ventanas del estar 202" in corte
    demo.saltar("manana_07:00")
    plan = _ultimo_saliente("PER-CAP-CAR")["texto"]
    assert "parten las puertas del dormitorio 201" in plan and "No parten las ventanas del estar 202" in plan


def test_r9_que_no_venga_no_dice_que_partia_lo_que_esta_en_riesgo(foto):
    foto("t1815")
    _dice("PER-JT", "Sí, libero uno del piso 2")
    demo.saltar("18:40")
    _dice("PER-SUB-CAR", boton="Sí, vienen")
    demo.saltar("19:00")
    assert _tareas("T-023", "T-024") == {"T-023": "en_riesgo", "T-024": "liberada"}
    salida = _dice("PER-JT", "que no venga")
    jt = " ".join(salida["PER-JT"])
    assert "el tabique del estar 401 (T-024), que sí partía" in jt
    assert "T-023" not in jt


@pytest.mark.parametrize("texto", ["acepta la reserva TR-05", "acepta TR-05", "que la cuadrilla de cielos tome la reserva",
                                   "ok con la reserva del cielo del 302", "acepta T-017"])
def test_r9_ordenes_de_aceptar_con_codigo_o_cuadrilla(caso, texto):
    canonica = caso("caso2", "PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    variante = caso("caso2", "PER-JT", texto)
    assert ("TR-05", "T-017", "aceptado") in variante["cambios"]
    assert variante["salida"] == canonica["salida"]


@pytest.mark.parametrize("texto, canonica", [
    ("pasa el cielo del dormitorio 302 para el jueves", "Mueve el cielo del dormitorio 302 al jueves"),
    ("cambia la fecha del cielo del 302 al jueves", "mueve el cielo del 302 al jueves"),
])
def test_r9_ordenes_de_mover_con_otras_palabras(caso, texto, canonica):
    a = caso("caso2", "PER-JT", canonica)
    b = caso("caso2", "PER-JT", texto)
    assert b["ruta"] == a["ruta"] == "reprogramar"
    assert b["salida"] == a["salida"]


def test_r9_si_libera_uno_del_piso_2_contesta_el_andamio(caso):
    r = caso("caso2", "PER-JT", "Sí, libera uno del piso 2")
    assert r["ruta"] == "restriccion"
    assert "Anotado el andamio" in r["salida"]["PER-JT"][0]


def test_r9_capataz_pide_otra_con_la_reserva_aceptada(copia):
    copia("caso2")
    _dice("PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    salida = _dice("PER-CAP-CIE", "¿hay otra?")
    cap = " ".join(salida["PER-CAP-CIE"])
    assert "No hay otra" not in cap and "el cielo del pasillo del piso 5" in cap and "TR-" not in cap
    assert "cámbiala por TR-06" in " ".join(salida["PER-JT"])
    salida = _dice("PER-CAP-CIE", "Prefiero esperar")
    assert "No te entendí" not in " ".join(salida["PER-CAP-CIE"])
    assert _cambio("TR-05") == ("aceptado", "PER-JT")          # la aceptada solo la cambia el jefe de terreno
    salida = _dice("PER-JT", "cámbiala por TR-06")
    assert _cambio("TR-06") == ("aceptado", "PER-JT")


def test_r9_capataz_de_otra_cuadrilla_no_toca_la_reserva_ajena(copia):
    copia("caso2")
    _dice("PER-JT", "Acepta la reserva del cielo del dormitorio 302")
    salida = _dice("PER-CAP-PIN", "cambia la reserva del cielo del dormitorio 302 por TR-06")
    assert "Esa reserva es de la cuadrilla de cielos" in salida["PER-CAP-PIN"][0]
    salida = _dice("PER-CAP-PIN", "Prefiero esperar")
    assert "¿Cuál prefieres no tomar?" in salida["PER-CAP-PIN"][0]
    assert _cambio("TR-05") == ("aceptado", "PER-JT")
    assert _cambio("T-035")[0] == "propuesto" and _cambio("TR-01")[0] == "propuesto"
    assert "PER-JT" not in salida


def test_r9_prefiero_esperar_escrito_es_el_boton(copia):
    copia("caso2")
    salida = _dice("PER-CAP-CIE", "Prefiero esperar")
    assert salida["PER-CAP-CIE"][0].startswith("Anotado: prefieres esperar")
    assert _cambio("TR-05") == ("rechazado", "PER-CAP-CIE")


# ---------------------------------------------------------------- R9 (pedidos de IA-VIVO, 19:06)
@pytest.mark.parametrize("args", [{"texto": ""}, {"texto": None, "voz": True}])
def test_r9_nota_de_voz_sin_voz_pide_repetir_el_audio(copia, args):
    from canal.entrantes import registrar_entrante
    copia("caso1_cerrado")
    r = registrar_entrante("PER-CAP-TAB", **args)
    assert r["ruta"] == "vacio"
    assert _ultimo_saliente("PER-CAP-TAB")["texto"] == "No alcancé a escuchar bien tu audio. ¿Me lo repites o me lo escribes?"


@pytest.mark.parametrize("texto", [None, "   "])
def test_r9_mensaje_vacio_de_verdad_sigue_igual(copia, texto):
    from canal.entrantes import registrar_entrante
    copia("caso1_cerrado")
    registrar_entrante("PER-CAP-TAB", texto)
    assert _ultimo_saliente("PER-CAP-TAB")["texto"].startswith("No alcancé a escuchar ni leer nada")


def test_r9_correccion_de_pintura_al_70_pasa_por_correcto(casos, tmp_path, monkeypatch):
    destino = tmp_path / "caso1.db"
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("TELEFONOS_REALES", raising=False)
    monkeypatch.setenv("OBRA_DB", str(destino))
    demo.preparar_caso("1")          # martes 17:00; pintura declaró a las 16:30 la segunda mano del estar 301
    salida = _dice("PER-CAP-PIN", "la segunda mano del estar 301 quedó al 70 por ciento")
    assert "70 %" in " ".join(salida["PER-CAP-PIN"])
    def registrada():
        return (_uno("SELECT count(*) FROM cierre_tarea WHERE tarea_id='T-006' AND fecha='2026-12-15'")[0],
                _uno("SELECT estado FROM compromisos WHERE tarea_id='T-006' AND fecha='2026-12-15'")[0])
    assert registrada() == (0, "comprometida")          # el 70 % no entra al registro sin el «Sí, correcto»
    if "¿Correcto?" not in " ".join(salida["PER-CAP-PIN"]):
        salida = _dice("PER-CAP-PIN", "faltó material")          # primero la causa del avance parcial
    lectura = " ".join(salida["PER-CAP-PIN"])
    assert "Entendí:" in lectura and "al 70 %" in lectura and "¿Correcto?" in lectura
    assert registrada() == (0, "comprometida")
    _dice("PER-CAP-PIN", boton="Sí, correcto")
    assert registrada() == (1, "no_cumplida")
