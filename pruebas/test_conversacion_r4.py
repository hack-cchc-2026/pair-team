"""Ronda 4 · CONVERSACION: texto libre (ESPEC §15.5 y §17.8) con los hallazgos de VERIFICACION_R2.

Cada prueba parte de una foto del ensayo (martes 13:05, 18:00, 18:15, 18:40, 19:30 y miércoles 07:00), escribe lo que
escribiría el jurado y revisa la sustancia: a qué pregunta fue, qué cambió en la base y qué recibió cada persona.
"""
import os
import shutil
import sqlite3

import pytest

from agente import demo
from agente.db import abrir
from canal import conversacion, entrantes

FOTOS = ("t1305", "t1800", "t1815", "t1840", "t1930", "x0700")


def _guardar(base, destino):
    src, dst = sqlite3.connect(base), sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    """Recorre el ensayo una vez y guarda las fotos; cada prueba trabaja sobre una copia."""
    carpeta = tmp_path_factory.mktemp("fotos_r4")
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
        _guardar(base, carpeta / "t1840.db")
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


def _ultimo():
    with abrir() as c:
        return c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""


def _dice(persona, texto=None, boton=None):
    """Manda un mensaje y devuelve {persona: [textos]} de todo lo que salió en ese turno."""
    antes = _ultimo()
    demo.entrante(persona, texto, boton)
    with abrir() as c:
        filas = c.execute("SELECT persona_id, texto, botones FROM mensajes WHERE direccion='saliente' AND id>? "
                          "ORDER BY id", (antes,)).fetchall()
    salida = {}
    for f in filas:
        salida.setdefault(f["persona_id"], []).append(f["texto"])
    assert salida.get(persona), f"sin respuesta a «{texto or boton}»"
    return salida


def _uno(c, sql, *args):
    return c.execute(sql, args).fetchone()


# ---------------------------------------------------------------- B1 / JT-B3: la réplica escrita va a la imagen
@pytest.mark.parametrize("texto", ["Quedó en estructura", "quedo en estructura", "QUEDO EN ESTRUCTURA", "quedó así",
                                   "quedó así no más", "faltó yeso", "no lo cerramos", "está a medias"])
def test_replica_escrita_va_a_la_imagen_y_bloquea(foto, texto):
    foto("t1800")
    salida = _dice("PER-CAP-TAB", texto)
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM tareas WHERE id='T-017'")[0] == "bloqueada"
        assert not _uno(c, "SELECT 1 FROM cierre_tarea WHERE tarea_id='T-009' AND resultado='terminada'")
    todo = " ".join(salida["PER-CAP-TAB"])
    assert "terminada. ¿Correcto?" not in todo
    assert "Anoté que" not in todo          # nunca dos mensajes contradictorios en el mismo turno
    assert any("quedó en estructura" in m for m in salida.get("PER-JT", []))


def test_replica_ya_cerrado_pasa_las_dos_versiones(foto):
    foto("t1800")
    salida = _dice("PER-CAP-TAB", "ya lo cerramos")
    assert any("dices que está cerrado" in m for m in salida["PER-CAP-TAB"])
    assert any("lo decides tú" in m for m in salida["PER-JT"])


def test_replica_duda_repregunta_con_botones(foto):
    foto("t1800")
    salida = _dice("PER-CAP-TAB", "sí")
    assert any("¿quedó en estructura o ya está cerrado?" in m for m in salida["PER-CAP-TAB"])
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM tareas WHERE id='T-017'")[0] != "bloqueada"


# ---------------------------------------------------------------- B2 / JT-B6: no vuelve a preguntar lo contestado
@pytest.mark.parametrize("persona", ["PER-CAP-TAB", "PER-CAP-ELE"])
@pytest.mark.parametrize("texto", ["gracias", "ok gracias", "ok"])
def test_cierre_contestado_no_vuelve_a_preguntar(foto, persona, texto):
    foto("t1930")
    with abrir() as c:
        antes = _uno(c, "SELECT count(*) FROM cierre_tarea")[0]
    salida = _dice(persona, texto)
    todo = " ".join(salida[persona])
    assert "¿cómo quedó?" not in todo and "¿Correcto?" not in todo and "¿Está bien lo que anoté?" not in todo
    with abrir() as c:
        assert _uno(c, "SELECT count(*) FROM cierre_tarea")[0] == antes


def test_conteo_y_despues_no_hay_no_repregunta(foto):
    foto("t1800")
    _dice("PER-BOD", "hay 20 no más")
    salida = _dice("PER-BOD", "No hay nada pedido.")
    assert not any("¿Sale algo para la obra?" in m for m in salida["PER-BOD"])
    with abrir() as c:
        assert not _uno(c, "SELECT 1 FROM mensajes WHERE persona_id='PER-BOD' AND canal='cola'")


# ---------------------------------------------------------------- B3 / LP-B5 / JT-B5: preguntas sobre la obra
CONSULTAS = [
    ("t1305", "PER-CAP-TAB", "¿parto mañana?", "tabique"),
    ("t1305", "PER-CAP-TAB", "oye mañana parto o no?", "tabique"),
    ("t1305", "PER-CAP-CIE", "¿cuándo llegan las planchas?", "PED-01"),
    ("t1815", "PER-JT", "¿qué falta?", "problema"),
    ("t1815", "PER-JT", "¿qué pasa con la pasta muro?", "pasta muro"),
    ("t1815", "PER-JT", "¿hay andamio el jueves?", "andamio"),
    ("t1815", "PER-JT", "¿cuántas horas hombre se pierden?", "horas-hombre"),
    ("t1815", "PER-JT", "¿por qué el cielo del 302 tiene reserva TR-05 y no otra?", "TR-05"),
    ("t1815", "PER-JT", "¿qué parte mañana?", "parten"),
    ("t1930", "PER-CAP-PIN", "¿por qué esa?", "pasan los filtros"),
    ("t1930", "PER-CAP-PIN", "¿por qué me das el pasillo del piso 2?", "segunda mano del pasillo del piso 2"),  # sin códigos (R8)
    ("t1930", "PER-CAP-CIE", "¿qué es TR-05?", "bolsa de reservas"),
    ("t1930", "PER-CAP-CIE", "¿llegó la plancha?", "PED-01"),
    ("t1930", "PER-JT", "¿Por qué no parte T-030?", "pasta muro"),
    ("t1930", "PER-JT", "¿Qué hace la cuadrilla de cielos mañana?", "cielo"),
    ("t1930", "PER-JT", "¿Cuáles son las causas de no cumplimiento?", "Causas de no cumplimiento"),
    ("t1930", "PER-JT", "¿Cuál es la causa más común?", "más pesa"),
    ("t1305", "PER-JT", "¿Cuál fue la causa de T-004?", "material"),
    ("t1305", "PER-CAP-TAB", "¿Por qué no se hizo el cielo del estar 302?", "material"),
    ("t1305", "PER-CAP-TAB", "OYE A QUE HORA ES EL CIERRE", "17:00"),
]


@pytest.mark.parametrize("hora,persona,texto,esperado", CONSULTAS)
def test_preguntas_de_obra_se_contestan_con_datos(foto, hora, persona, texto, esperado):
    foto(hora)
    salida = _dice(persona, texto)
    todo = " ".join(salida[persona])
    assert "Eso no lo sé" not in todo and "No tengo una pregunta abierta" not in todo, todo
    assert "Escribo a horas fijas" not in todo or esperado == "17:00", todo
    assert esperado.lower() in todo.lower(), todo


def test_pregunta_fuera_de_la_obra_sigue_diciendo_que_solo_maneja_la_obra(foto):
    foto("t1305")
    salida = _dice("PER-CAP-TAB", "¿a qué hora juega la selección?")
    assert "obra" in " ".join(salida["PER-CAP-TAB"])


# ---------------------------------------------------------------- B4: avisos de ausencia
@pytest.mark.parametrize("hora,persona,texto,confirmados", [
    ("t1930", "PER-CAP-CIE", "mañana no vamos, se enfermaron dos", 0),
    ("t1815", "PER-CAP-CAR", "mañana faltan dos maestros", 0),
    ("t1815", "PER-CAP-SAN", "mañana no vamos, se enfermó uno", 0),
    ("t1815", "PER-CAP-TAB", "mañana vamos 2 no más", 2),
])
def test_ausencia_se_anota_y_avisa(foto, hora, persona, texto, confirmados):
    foto(hora)
    salida = _dice(persona, texto)
    todo = " ".join(salida[persona])
    assert "qué tarea terminaste" not in todo and "Le avisé al jefe de terreno" in todo
    assert any("avisa" in m for m in salida["PER-JT"])
    with abrir() as c:
        cu = _uno(c, "SELECT id FROM cuadrillas WHERE capataz_id=?", persona)[0]
        assert _uno(c, "SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id=? AND fecha='2026-12-16'",
                    cu)[0] == confirmados


# ---------------------------------------------------------------- B5 / arq-B5: retractación del subcontrato
@pytest.mark.parametrize("hora", ["t1840", "t1930"])
@pytest.mark.parametrize("texto", ["perdón, al final mañana no vienen", "No vienen", "al final no vamos, se nos cayó el camión"])
def test_retractacion_reabre_y_avisa(foto, hora, texto):
    foto(hora)
    salida = _dice("PER-SUB-CAR", texto)
    with abrir() as c:
        estados = {r[0] for r in c.execute("SELECT estado FROM restricciones WHERE tarea_id IN ('T-011','T-012','T-013') "
                                           "AND tipo='subcontrato'")}
        assert "liberada" not in estados
        assert {r[0] for r in c.execute("SELECT estado FROM tareas WHERE id IN ('T-011','T-012','T-013')")} == {"bloqueada"}
    assert any("retractó" in m for m in salida["PER-JT"])
    assert any("Corrección" in m for m in salida["PER-CAP-CAR"])
    assert "Le avisé al jefe de terreno" in " ".join(salida["PER-SUB-CAR"])


def test_condicion_del_subcontrato_vuelve_a_riesgo(foto):
    foto("t1840")
    salida = _dice("PER-SUB-CAR", "sí, pero van solo 2 maestros")
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0002'")[0] != "liberada"
    assert any("condición" in m for m in salida["PER-JT"])


def test_llegar_tarde_es_una_condicion(foto):
    foto("t1840")
    salida = _dice("PER-SUB-CAR", "llegamos a las 10")
    assert any("condición" in m for m in salida["PER-JT"])
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0002'")[0] != "liberada"


def test_la_tomo_sin_reserva_lo_dice(foto):
    foto("t1815")
    salida = _dice("PER-CAP-TAB", "ya, la tomo")
    assert "No tienes una reserva por decidir" in " ".join(salida["PER-CAP-TAB"])


def test_la_tomo_con_reserva_la_acepta(foto):
    foto("t1930")
    _dice("PER-CAP-CIE", "ya, la tomo")
    with abrir() as c:
        assert "aceptada" in (_uno(c, "SELECT estado FROM propuestas_reserva WHERE tarea_id='T-017'")[0] or "")


def test_que_es_tr05_no_repite_el_codigo(foto):
    foto("t1930")
    salida = _dice("PER-CAP-CIE", "¿qué es TR-05?")
    assert " ".join(salida["PER-CAP-CIE"]).count("(TR-05)") == 0


def test_reconfirmar_no_reabre(foto):
    foto("t1840")
    salida = _dice("PER-SUB-CAR", "Sí, vienen")
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0002'")[0] == "liberada"
    assert "ya lo tenía anotado" in " ".join(salida["PER-SUB-CAR"])


# ---------------------------------------------------------------- B6: «👍», «sipo», «partiendo» a las 07:00
@pytest.mark.parametrize("texto", ["👍", "sipo", "partiendo", "sí po", "vamos", "ya"])
def test_si_chileno_a_las_7_es_partimos(foto, texto):
    foto("x0700")
    salida = _dice("PER-CAP-CER", texto)
    assert "PER-JT" not in salida
    assert any(m.startswith("Bien.") or "Bien." in m for m in salida["PER-CAP-CER"])


def test_duda_a_las_7_repregunta_sin_avisar_problema(foto):
    foto("x0700")
    salida = _dice("PER-CAP-CER", "no sé")
    assert "PER-JT" not in salida
    with abrir() as c:
        m = _uno(c, "SELECT botones FROM mensajes WHERE persona_id='PER-CAP-CER' ORDER BY id DESC LIMIT 1")
    assert "Partimos" in (m[0] or "")


def test_problema_claro_a_las_7_va_al_jefe_de_terreno(foto):
    foto("x0700")
    salida = _dice("PER-CAP-CER", "no llegó el adhesivo")
    assert any("avisa al partir" in m for m in salida["PER-JT"])


# ---------------------------------------------------------------- B7: «¿Se mantiene?» del pedido
@pytest.mark.parametrize("texto", ["ok", "se mantiene", "sipo", "llega mañana", "llega mañana a las 10", "sigue"])
def test_se_mantiene_confirma_el_pedido(foto, texto):
    foto("t1305")
    salida = _dice("PER-BOD", texto)
    todo = " ".join(salida["PER-BOD"])
    assert "se mantiene el pedido PED-01" in todo
    assert "¿Cuántos llegan" not in todo


def test_se_mantiene_con_duda_repite_la_misma_pregunta(foto):
    foto("t1305")
    salida = _dice("PER-BOD", "creo que sí")
    todo = " ".join(salida["PER-BOD"])
    assert "¿Se mantiene el pedido?" in todo and "¿Cuántos llegan" not in todo


# ---------------------------------------------------------------- B8, arq-B1, arq-B2, arq-B3
def test_groseria_del_jefe_de_terreno_no_le_ofrece_pasarselo_a_si_mismo(foto):
    foto("t1815")
    salida = _dice("PER-JT", "weón no entiendo nada")
    assert "se lo paso al jefe de terreno" not in " ".join(salida["PER-JT"])


@pytest.mark.parametrize("texto", ["¿qué hay que mirar?", "¿cuál es el PPC?", "hola", "¿quién no ha respondido?"])
def test_misma_consulta_dos_veces_tiene_dos_respuestas(foto, texto):
    foto("t1815")
    _dice("PER-JT", texto)
    _dice("PER-JT", texto)          # _dice exige respuesta


def test_quien_decidio_no_dice_que_el_modelo_redacto(foto):
    foto("t1815")
    salida = _dice("PER-JT", "¿quién decidió el bloqueo, tú o el modelo?")
    todo = " ".join(salida["PER-JT"])
    assert "redactó" not in todo and "plantillas" in todo


@pytest.mark.parametrize("texto,esperado", [
    ("reprograma el tabique del dormitorio 401 para el jueves", "Propuse mover el tabique del dormitorio 401 (T-023)"),
    ("acepta la reserva del cielo del dormitorio 302", "TR-05"),
    ("pon 2 maestros más en cerámica", "no compro ni asigno gente"),
])
def test_ordenes_del_jefe_de_terreno(foto, texto, esperado):
    foto("t1815")
    salida = _dice("PER-JT", texto)
    todo = " ".join(salida["PER-JT"])
    assert "No tengo una pregunta abierta" not in todo
    assert esperado in todo


def test_orden_de_un_capataz_no_se_lee_como_reporte(foto):
    foto("t1815")
    salida = _dice("PER-CAP-PIN", "reprograma la primera mano del estar 302 para el viernes")
    assert "qué tarea terminaste" not in " ".join(salida["PER-CAP-PIN"])
    assert any("Reprogramar es decisión tuya" in m for m in salida["PER-JT"])


# ---------------------------------------------------------------- arq-B4: no atribuir lo que no se dijo
@pytest.mark.parametrize("texto", ["creo que sí", "supongo", "me parece que sí", "no estoy seguro", "puede que sí"])
def test_duda_no_libera(foto, texto):
    foto("t1800")
    _dice("PER-SUB-CAR", texto)
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0002'")[0] != "liberada"


def test_no_se_a_la_previa_repregunta_y_no_dice_que_no_esta_lista(foto):
    foto("t1800")
    salida = _dice("PER-CAP-ELE", "no sé")
    assert "PER-JT" not in salida
    assert any("¿Quedó lista" in m for m in salida["PER-CAP-ELE"])


@pytest.mark.parametrize("texto", ["creo que sí", "supongo que sí", "no estoy seguro", "puede que sí"])
def test_reglas_duda_es_ambigua(texto):
    assert conversacion.interpretar_respuesta(texto, None, "2026-12-15")["intencion"] in ("ambigua", "no_sabe")


# ---------------------------------------------------------------- B9 / JT-B4: números en palabras y bodega espontánea
def test_hay_veinte_es_conteo(foto):
    foto("t1800")
    salida = _dice("PER-BOD", "hay veinte")
    assert "Anoté el conteo: 20" in " ".join(salida["PER-BOD"])
    assert not any("no hay pedido" in m for m in salida.get("PER-JT", []))


@pytest.mark.parametrize("texto,numero", [("hay veinte", "hay 20"), ("treinta y cuatro sacos", "34 sacos"),
                                          ("ciento veinte planchas", "120 planchas"), ("van los dos", "van los dos"),
                                          ("veinticinco", "25")])
def test_numeros_en_palabras(texto, numero):
    assert conversacion.numeros_en_palabras(texto) == numero


def test_el_modelo_no_puede_negar_sin_negacion():
    assert entrantes._modelo_con_reglas("hay veinte", {"intencion": "niega"})["intencion"] == "ambigua"
    assert entrantes._modelo_con_reglas("creo que vienen", {"intencion": "confirma"})["intencion"] == "ambigua"
    assert entrantes._modelo_con_reglas("no hay nada", {"intencion": "niega"})["intencion"] == "niega"


def test_bodega_avisa_una_promesa_sin_pregunta(foto):
    foto("t1815")
    salida = _dice("PER-BOD", "ah no, me equivoqué: mañana llegan 40 sacos a las 9")
    assert "No tengo una pregunta abierta" not in " ".join(salida["PER-BOD"])
    assert any("40 sacos de pasta muro" in m for m in salida["PER-JT"])


def test_si_suelto_a_dos_preguntas_repregunta(foto):
    """En vivo M2: «sí» al mensaje de las 18:00 de bodega (pedido y conteo) no se asigna a una sola pregunta."""
    foto("t1800")
    salida = _dice("PER-BOD", "sí")
    assert "Te hice dos preguntas" in " ".join(salida["PER-BOD"])
    with abrir() as c:
        assert not _uno(c, "SELECT 1 FROM conteos_fisicos LIMIT 1") if _uno(
            c, "SELECT 1 FROM sqlite_master WHERE name='conteos_fisicos'") else True
        m = _uno(c, "SELECT canal, botones FROM mensajes WHERE persona_id='PER-BOD' ORDER BY id DESC LIMIT 1")
    assert m["canal"] != "cola" and "No hay" in (m["botones"] or "")
    salida = _dice("PER-BOD", "Sí, están")
    assert "Anoté el conteo" in " ".join(salida["PER-BOD"])


def test_firmado_es_aprobado():
    assert conversacion.interpretar_respuesta("firmado", None, "2026-12-15")["intencion"] == "confirma"


def test_bodega_avisa_una_llegada_en_plural(foto):
    foto("x0700")
    salida = _dice("PER-BOD", "llegaron las 120 planchas")
    assert "llegaron 120 planchas" in " ".join(salida["PER-BOD"])


# ---------------------------------------------------------------- ronda 4b
def test_que_hago_manana_antes_de_la_revision_da_el_plan(foto):
    """En vivo M10: antes de las 18:00 «¿qué hago mañana?» es el plan semanal y cuándo se confirma."""
    foto("t1305")
    salida = _dice("PER-CAP-CIE", "¿qué hago mañana?")
    todo = " ".join(salida["PER-CAP-CIE"])
    assert "Mañana miércoles tienes:" in todo and "el cielo del dormitorio 302" in todo
    assert "A las 18:00 reviso que estén listas y a las 19:30 te confirmo" in todo


def test_que_parte_manana_del_jt_antes_de_la_revision(foto):
    foto("t1305")
    todo = " ".join(_dice("PER-JT", "¿qué parte mañana?")["PER-JT"])
    assert "el plan tiene 14 tareas" in todo and "A las 18:00 reviso" in todo
    assert "Por confirmar o en riesgo: 14" not in todo


@pytest.mark.parametrize("hora", ["t1815", "t1930"])
def test_que_hago_manana_despues_de_la_revision_da_el_estado(foto, hora):
    foto(hora)
    todo = " ".join(_dice("PER-CAP-CIE", "¿qué hago mañana?")["PER-CAP-CIE"])
    assert "parte el cielo del dormitorio 301" in todo
    assert "No parte el cielo del dormitorio 302" in todo
    todo = " ".join(_dice("PER-JT", "¿qué parte mañana?")["PER-JT"])
    assert "Mañana miércoles parten" in todo and "No parten" in todo


def test_a_que_hora_llegan_los_de_las_puertas(foto):
    """En vivo M9: la gente del subcontrato, no el material «puerta con marco»."""
    foto("t1305")
    todo = " ".join(_dice("PER-CAP-CAR", "¿a qué hora llegan los de las puertas?")["PER-CAP-CAR"])
    assert "subcontrato de puertas y ventanas" in todo
    assert "se la pregunto a las 18:00" in todo and "No tengo hora de llegada confirmada" in todo
    assert "En bodega hay" not in todo


def test_a_que_hora_llegan_sin_signo_no_contesta_otra_pregunta(foto):
    """«a que hora llegan los de carpinteria» sin «?» es una pregunta: no contesta la del andamio que tiene abierta."""
    foto("t1815")
    todo = " ".join(_dice("PER-JT", "a que hora llegan los de carpinteria")["PER-JT"])
    assert "Anotado el andamio" not in todo
    assert "Todavía no confirman" in todo and "lo ves tú" in todo
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0008'")[0] != "liberada"


def test_la_hora_escrita_aparece_en_la_consulta(foto):
    foto("t1840")
    _dice("PER-SUB-CAR", "Vamos, pero llegamos a las 10")
    todo = " ".join(_dice("PER-JT", "¿a qué hora llegan los de las puertas?")["PER-JT"])
    assert "«Vamos, pero llegamos a las 10»" in todo


def test_confirma_solo_del_modelo_no_libera(foto, monkeypatch):
    """Arquitectura M5 / §15.5: si solo el modelo dice «confirma», se repregunta con botones."""
    foto("t1800")
    monkeypatch.setattr(entrantes, "_con_modelo", lambda c, texto, pregunta: {"intencion": "confirma"})
    salida = _dice("PER-SUB-CAR", "eso sigue igual que siempre")
    with abrir() as c:
        assert _uno(c, "SELECT estado FROM restricciones WHERE id='RES-0002'")[0] != "liberada"
        assert _uno(c, "SELECT estado FROM tareas WHERE id='T-011'")[0] != "liberada"
        m = _uno(c, "SELECT botones FROM mensajes WHERE persona_id='PER-SUB-CAR' AND direccion='saliente' "
                    "ORDER BY id DESC LIMIT 1")
    assert m["botones"] and "Sí, vienen" in m["botones"]
    assert "PER-CAP-CAR" not in salida          # nadie recibe «quedó liberada»


def test_modelo_con_reglas_baja_confirma():
    assert entrantes._modelo_con_reglas("eso sigue igual", {"intencion": "confirma"})["intencion"] == "ambigua"
    assert entrantes._modelo_con_reglas("nada de nada", {"intencion": "niega"})["intencion"] == "niega"


@pytest.mark.parametrize("texto,dia", [("Vamos, pero llegamos a las 10", "el jueves")])
def test_vamos_pero_llegamos_a_las_10_no_pierde_la_hora(foto, texto, dia):
    foto("t1800")
    salida = _dice("PER-CAP-CER", texto)
    assert any("llegan a las 10" in m and dia in m for m in salida["PER-JT"])
    assert any("Anotada también la hora" in m for m in salida["PER-CAP-CER"])


def test_vamos_pero_llegamos_a_las_10_en_la_repregunta_del_viernes(foto):
    foto("t1800")
    _dice("PER-CAP-CER", "El jueves vamos los 3")
    salida = _dice("PER-CAP-CER", "Vamos, pero llegamos a las 10")
    assert any("el viernes van los tres" in m for m in salida["PER-CAP-CER"])
    assert any("el viernes, pero llegan a las 10" in m for m in salida["PER-JT"])


def test_subcontrato_confirma_con_hora(foto):
    foto("t1800")
    salida = _dice("PER-SUB-CAR", "Sí, vienen, pero llegamos a las 10")
    assert any("llegan a las 10" in m and "T-011, T-012, T-013" in m and "parten más tarde" in m for m in salida["PER-JT"])


@pytest.mark.parametrize("texto", ["llegamos a las 8", "vamos los tres", "sí, vienen"])
def test_sin_hora_tardia_no_hay_aviso(texto):
    assert entrantes._hora_tarde(texto) is None


def test_hora_tardia():
    assert entrantes._hora_tarde("vamos, pero llegamos a las 10") == "a las 10"
    assert entrantes._hora_tarde("llegamos a las 2") == "a las 14"
    assert entrantes._hora_tarde("vamos pero en la tarde") == "en la tarde"


def test_si_pero_en_la_tarde_anota_la_condicion(foto):
    """En vivo M4: «sí, pero en la tarde» no se pierde: se anota y se avisa al jefe de terreno."""
    foto("t1800")
    salida = _dice("PER-SUB-CAR", "sí, pero en la tarde")
    assert any("llegan en la tarde" in m for m in salida["PER-JT"])
    assert any("Anotada también la hora" in m for m in salida["PER-SUB-CAR"])
    assert entrantes._hora_tarde("si pero a las 11") == "a las 11"


def test_que_hago_manana_del_jt_antes_de_la_revision(foto):
    foto("t1305")
    todo = " ".join(_dice("PER-JT", "¿qué hago mañana?")["PER-JT"])
    assert "el plan tiene 14 tareas" in todo and "No hay tareas bloqueadas" not in todo


def test_como_estamos_del_jt_es_el_estado_de_hoy(foto):
    """«¿cómo estamos?» pide el estado (problemas o «no hay»), no el plan de mañana."""
    foto("t1305")
    todo = " ".join(_dice("PER-JT", "¿cómo estamos?")["PER-JT"])
    assert "el plan tiene 14 tareas" not in todo
    assert "problema" in todo.lower() or "no hay" in todo.lower()


# ---------------------------------------------------------------- ronda 5 · ESPEC §19: carga semanal
def test_stock_dice_carga_semanal_y_no_exportacion(foto):
    foto("t1305")
    todo = " ".join(_dice("PER-JT", "¿cuánta pasta muro hay?")["PER-JT"])
    assert "26 sacos (según la carga semanal del ERP del martes 17:30)" in todo
    assert "exportación" not in todo


def test_stock_con_cierres_descontados_lo_dice(foto):
    foto("x0700")
    todo = " ".join(_dice("PER-JT", "¿cuántas planchas hay?")["PER-JT"])
    # STOCK R6 (datos #2): la carga del martes 17:30 ya trae los vales del día; «0 menos 4» era el error
    assert "carga semanal del ERP del martes 17:30" in todo and "menos 4" not in todo


def test_de_donde_sacas_eso(foto):
    foto("t1815")
    _dice("PER-JT", "¿cuándo llegan las planchas?")
    todo = " ".join(_dice("PER-JT", "¿de dónde sacas eso?")["PER-JT"])
    assert "De plancha de yeso cartón:" in todo and "una vez por semana" in todo
    assert "Eso no lo sé" not in todo and "exportación" not in todo and "diari" not in todo
