"""LECTURA R8 (voz/extraer.py): la lectura del texto o la nota de voz de un reporte de avance.

Una prueba por bloqueante de VERIFICACION_R7, con la frase exacta de la evidencia y dos variantes:
- en_vivo #1 (P0): con el modelo encendido, una salida incompleta del modelo nunca rompe (KeyError 'parciales').
- jefe_terreno #3 / §21.3: un avance parcial nunca se lee como terminado; cada recinto lleva su propio estado.
- jefe_terreno #2b: «el 301 sí, el 302 no» en la respuesta a «1/2 · X: ¿cómo quedó?» se lee recinto por recinto.
- en_vivo #4: «el baño» sin número: con un solo baño hoy se toma ese; con dos, «¿Cuál baño: el del … o el del …?».
- en_vivo #5 / arquitectura menor 1: «listo el 302 pero el baño no» no deja el baño terminado.
- en_vivo #6 / bloqueante 5 del orquestador: corregir con un porcentaje deja la tarea parcial con ese porcentaje.
- arquitectura #1: «Corregir» sobre el acuse viejo deshace lo que eso liberó (pasa por cierre.corregir_por_texto).
"""
import json

import pytest

import ia
from agente import demo
from agente.db import abrir
from voz import extraer


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.setenv("RESPUESTAS_SIMULADAS", "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    return demo


def q(sql, *args):
    with abrir() as c:
        return [tuple(r) for r in c.execute(sql, args)]


def ultimo():
    return q("SELECT max(id) FROM mensajes")[0][0] or ""


def salientes(persona, desde=""):
    return q("SELECT texto, botones, clave FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? ORDER BY id",
             persona, desde)


def textos_de(persona, desde=""):
    return " | ".join(t for t, _, _ in salientes(persona, desde))


def declarado(tarea, dia="2026-12-15"):
    return [r[0] for r in q("""SELECT rt.avance_declarado_pct FROM reporte_tarea rt JOIN reportes r ON r.id=rt.reporte_id
                                WHERE rt.tarea_id=? AND substr(r.fecha_hora,1,10)=? ORDER BY r.fecha_hora DESC, r.id DESC""",
                            tarea, dia)]


def cuanto(obra, persona, valor):
    """Si la última pregunta es «¿Cuánto quedó…?» (un «a medias» sin porcentaje), la contesta."""
    ult = salientes(persona)[-1]
    assert (ult[2] or "").startswith("cantidad:") and "¿Cuánto quedó" in ult[0] or "¿cuánto quedó" in ult[0], ult
    return obra.entrante(persona, valor)


def causa_del_parcial(obra, persona, boton="Material"):
    """MOTOR-A R9: un parcial del cierre sin causa pregunta «… quedó al N %. ¿Por qué no se terminó hoy?» antes del
    «Entendí…». Si esa es la última pregunta, la contesta (una vez por parcial)."""
    for _ in range(4):
        ult = salientes(persona)[-1]
        if "¿Por qué no se terminó hoy?" not in ult[0]:
            return
        obra.entrante(persona, boton=boton)


def cierre_de(persona):
    """Lo leído en el cierre de hoy (por confirmar o ya registrado): {tarea: (resultado, avance)}."""
    filas = {}
    for tabla in ("cierre_tarea", "cierre_borrador"):
        try:
            for t, r, p in q(f"SELECT tarea_id, resultado, avance_pct FROM {tabla} WHERE persona_id=? AND fecha='2026-12-15'",
                             persona):
                filas[t] = (r, p)
        except Exception:
            pass
    return filas


# ------------------------------------------------------------------ P0: el modelo encendido nunca rompe la lectura
SALIDAS_DEL_MODELO = [
    {"tareas": []},
    {"tareas": [{"tarea_id": "T-010"}]},
    {"tareas": [{"tarea_id": "T-010", "avance_declarado_pct": None, "causa": None}]},
    {"texto_original": "x"},
    {"tareas": [{"tarea_id": "T-999", "avance_declarado_pct": 100}]},
    {"tareas": "no es lista"},
    None,
    "basura",
]


@pytest.fixture
def modelo(monkeypatch):
    """El modelo «encendido» con una respuesta fija, sin red: así se prueba la normalización de su salida."""
    monkeypatch.delenv("IA_APAGADA", raising=False)
    respuesta = {"valor": None}
    monkeypatch.setattr(ia, "llamar", lambda *a, **k: respuesta["valor"])
    return respuesta


@pytest.mark.parametrize("salida", SALIDAS_DEL_MODELO)
@pytest.mark.parametrize("texto", ["quedó bien lo de arriba, jefe", "ya está lo del segundo piso", "listo lo que me tocaba"])
def test_p0_modelo_encendido_con_salida_incompleta_no_revienta(obra, modelo, salida, texto):
    """en_vivo R7 #1: _con_modelo devolvía la lectura sin «parciales» → KeyError y silencio en WhatsApp."""
    obra.avanzar("13:05")
    modelo["valor"] = salida
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-TAB", texto)
    assert r["accion"] in ("no_identificada", "por_confirmar", "pregunta_cantidad", "repregunta", "no_es_de_hoy"), r
    assert salientes("PER-CAP-TAB")                                  # nunca en silencio


@pytest.mark.parametrize("texto", ["terminé el baño", "el baño quedó al 50", "ya cerraron el tabique del 302 jajaja"])
def test_p0_frases_de_la_evidencia_con_el_modelo_encendido(obra, modelo, texto):
    """Las tres frases de en_vivo R7 #1 con el modelo encendido: se contestan, sin la red de seguridad del canal."""
    obra.avanzar("13:05")
    modelo["valor"] = {"tareas": []}
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert t and "No alcancé a leer bien" not in t, t


def test_p0_un_cero_del_modelo_no_es_cien(obra, modelo):
    obra.avanzar("13:05")
    modelo["valor"] = {"tareas": [{"tarea_id": "T-010", "avance_declarado_pct": 0, "causa": "material"}]}
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-TAB", "lo de arriba no salió, jefe")
    assert r["accion"] == "por_confirmar"
    t = textos_de("PER-CAP-TAB")
    assert "no partió (causa: material)" in t and "terminad" not in t, t


@pytest.mark.parametrize("texto", ["lo de arriba quedó a medias", "vamos a medias con lo del segundo", "quedó a medias, jefe"])
def test_p0_el_modelo_no_deja_terminado_un_parcial(obra, modelo, texto):
    """§21.3: si la nota dice «a medias», un 100 del modelo no se acepta: se pregunta cuánto."""
    obra.avanzar("13:05")
    modelo["valor"] = {"tareas": [{"tarea_id": "T-010", "avance_declarado_pct": 100}]}
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB")
    assert "terminad" not in t and "lista en" not in t, t
    assert r["accion"] in ("pregunta_cantidad", "repregunta", "no_identificada"), r


def test_p0_normalizar_salida_del_modelo_trae_todas_las_claves():
    cat = [{"id": "T-010"}]
    r = extraer._desde_modelo({"tareas": [{"tarea_id": "T-010", "avance_declarado_pct": "70"}]}, cat, "quedó así")
    assert set(r) >= {"fijas", "pendientes", "parciales", "desconocidas", "frases", "nombro"}
    assert r["fijas"] == [{"tarea_id": "T-010", "avance_pct": 70, "causa": None}]
    assert extraer._desde_modelo({"tareas": []}, cat, "x") is None
    # las claves que procesar necesita siempre están (puede haber más, como «causas_medias» de R9)
    assert set(extraer._completa({"fijas": []})) >= {"fijas", "pendientes", "parciales", "desconocidas", "frases", "nombro"}
    assert extraer._completa({"fijas": []}) == extraer._vacia()


# ------------------------------------------------------------------ §21.3: un parcial nunca es terminado (mediodía)
@pytest.mark.parametrize("texto,pct", [
    ("el 301 listo, el 302 a medias", None),                     # jefe_terreno R7 #3, frase exacta (se pregunta cuánto)
    ("terminamos el 301, el 302 vamos en la mitad", 50),         # frase exacta
    ("el 301 terminado y el 302 al 50%", 50),                    # frase exacta
    ("el 301 listo y el 302 quedó al 60 %", 60),                 # variante
    ("terminamos el dormitorio 301; el 302 a la mitad", 50),     # variante
])
def test_parcial_al_mediodia_cada_recinto_con_su_estado(obra, texto, pct):
    obra.avanzar("12:35")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r["accion"] == "repregunta", r
    (t, botones, _), = salientes("PER-CAP-TAB", antes)
    assert "terminados en el 301 y en el 302" not in t and "¿Cuál terminaron?" not in t, t
    assert "placa terminada en el dormitorio 301" in t and "¿Cuál quedó" in t, t
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Baño")
    if pct is None:                  # «a medias» no es un 50 % inventado (batería B03): se pregunta cuánto
        assert "placa terminada en el baño" not in textos_de("PER-CAP-TAB", antes)
        cuanto(obra, "PER-CAP-TAB", "40 %")
        pct = 40
    lectura = textos_de("PER-CAP-TAB", antes)
    assert f"baño 302 al {pct} %" in lectura and "placa terminada en el baño" not in lectura, lectura
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-008") == [100] and declarado("T-009") == [pct] and not declarado("T-010")


@pytest.mark.parametrize("respuesta,bano", [
    ("el dormitorio, el baño quedó a medias", None),             # jefe_terreno R7 #3 (12:40), frase exacta
    ("el dormitorio, el baño al 70 %", 70),                      # variante
    ("el dormitorio sí, el baño quedó a la mitad", 50),          # variante
])
def test_1240_respuesta_por_recinto_a_cual_terminaron(obra, respuesta, bano):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", respuesta)
    if bano is None:
        cuanto(obra, "PER-CAP-TAB", "50")
        bano = 50
    lectura = textos_de("PER-CAP-TAB", antes)
    assert "placa terminada en el dormitorio 301 y el dormitorio 302" in lectura, lectura
    assert f"baño 302 al {bano} %" in lectura and "placa terminada en el baño" not in lectura, lectura
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-009") == [bano] and declarado("T-010") == [100]


def test_1240_el_guion_no_cambia(obra):
    """El texto de la repregunta del guion (12:40) no cambia cuando todo lo dicho es «terminado»."""
    obra.avanzar("12:40")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    (t, botones, _), = salientes("PER-CAP-TAB", antes)
    assert "tabiques terminados en el 301 y en el 302" in t and "¿Cuál terminaron?" in t, t
    assert json.loads(botones) == ["Dormitorio", "Baño", "Los dos"], botones


@pytest.mark.parametrize("texto", ["listo el 302 pero el baño no",            # en_vivo R7 #5, frase exacta
                                   "terminamos el 302 menos el baño",          # frase de la evidencia (mismo hallazgo)
                                   "el 302 listo, el baño no"])                # variante
def test_listo_el_302_pero_el_bano_no_al_mediodia(obra, texto):
    obra.avanzar("12:35")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r["accion"] == "por_confirmar" and r["tareas"] == ["T-010"], r
    t = textos_de("PER-CAP-TAB", antes)
    assert "placa terminada en el dormitorio 302" in t and "terminada en el baño" not in t, t
    assert "baño 302, todavía no" in t, t
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-010") == [100] and not declarado("T-009")          # el baño se pregunta a las 17:00


@pytest.mark.parametrize("texto,bano", [("el 302 listo, el baño quedó al 50", 50),
                                        ("el dormitorio 302 listo y el baño a la mitad", 50),
                                        ("terminamos el 302 pero el baño quedó al 70%", 70)])
def test_listo_el_302_y_el_bano_parcial(obra, texto, bano):
    obra.avanzar("12:35")
    obra.entrante("PER-CAP-TAB", texto)
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-010") == [100] and declarado("T-009") == [bano]


# ------------------------------------------------------------------ 17:00: la nota de voz del cierre (demo en vivo)
def _cierre(obra):
    obra.saltar("17:00")
    assert any("¿cómo quedó?" in t for t, _, _ in salientes("PER-CAP-TAB"))


@pytest.mark.parametrize("texto,esperado", [
    ("terminamos el dormitorio 301 y el 302, el baño quedó a la mitad",
     {"T-008": ("terminada", 100), "T-010": ("terminada", 100), "T-009": ("parcial", 50)}),
    ("el 301 terminado y el 302 al 50%",                         # jefe_terreno R7 #3 a las 17:00: el 301 no queda al 50
     {"T-008": ("terminada", 100)}),
    ("terminamos los tabiques del 301 y del 302 pero el baño quedó al 60 %",
     {"T-008": ("terminada", 100), "T-010": ("terminada", 100), "T-009": ("parcial", 60)}),
])
def test_cierre_por_nota_de_voz_cada_recinto_con_su_estado(obra, texto, esperado):
    _cierre(obra)
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    filas = cierre_de("PER-CAP-TAB")
    for tid, est in esperado.items():
        assert filas.get(tid) == est, (filas, textos_de("PER-CAP-TAB", antes))
    if len(esperado) == 3:
        causa_del_parcial(obra, "PER-CAP-TAB")
        t = textos_de("PER-CAP-TAB", antes)
        assert "Entendí:" in t and "¿Correcto?" in t and "avance parcial al" in t, t
        obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
        assert q("SELECT resultado FROM cierre_tarea WHERE tarea_id='T-009' AND fecha='2026-12-15'") == [("parcial",)]


@pytest.mark.parametrize("texto", ["listo el 302 pero el baño no",
                                   "terminamos los tabiques del 301 y del 302 pero el baño no",
                                   "terminamos el 302 menos el baño"])
def test_cierre_listo_el_302_pero_el_bano_no(obra, texto):
    """en_vivo R7 #5 a las 17:00: el baño nunca queda terminado; el dormitorio 302 sí. Del baño se pregunta si quedó a
    medias o no se hizo (un «no» sin verbo, como en el cierre con texto de MOTOR-A)."""
    _cierre(obra)
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    filas = cierre_de("PER-CAP-TAB")
    assert filas.get("T-010") == ("terminada", 100), filas
    assert filas.get("T-009", ("", 0))[0] != "terminada", filas
    t = textos_de("PER-CAP-TAB", antes)
    # «pero el baño no» es «no se hizo» (se pregunta la causa); «menos el baño», sin verbo, ¿a medias o no se hizo?
    assert "¿Por qué no se hizo el tabique del baño 302?" in t or "el tabique del baño 302 no quedó terminado hoy" in t, t


@pytest.mark.parametrize("texto", ["terminé el baño", "listo el baño", "el baño quedó listo"])
def test_cierre_el_bano_no_se_le_atribuye_a_la_tarea_preguntada(obra, texto):
    """«terminé el baño» ante «1/3 · El tabique del dormitorio 301: ¿cómo quedó?» es del baño, no del 301."""
    _cierre(obra)
    obra.entrante("PER-CAP-TAB", texto)
    filas = cierre_de("PER-CAP-TAB")
    assert filas.get("T-009") == ("terminada", 100) and "T-008" not in filas, filas


# ------------------------------------------------------------------ «X sí, Y no» en la respuesta a «1/2 · X»
@pytest.mark.parametrize("texto", ["el 301 sí, el 302 no",            # jefe_terreno R7 #2b, frase exacta
                                   "solo el 301, el 302 no",          # frase exacta
                                   "el 301 listo, el 302 no"])        # variante
def test_x_si_y_no_despues_de_corregir(obra, texto):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    obra.entrante("PER-CAP-TAB", boton="Corregir")
    assert any("1/2 · El tabique del dormitorio 301" in t for t, _, _ in salientes("PER-CAP-TAB"))
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert "dormitorio 301" not in t, t                                     # el 301 quedó terminado: no se pregunta
    # R9: «no» después del recinto es «no se hizo» (VERIFICACION_R8): se pregunta la causa
    assert "¿Por qué no se hizo el tabique del dormitorio 302?" in t, t
    obra.entrante("PER-CAP-TAB", boton="Material")
    filas = cierre_de("PER-CAP-TAB")
    assert filas["T-008"] == ("terminada", 100) and filas["T-010"] == ("no_se_hizo", 0), filas
    lectura = textos_de("PER-CAP-TAB", antes)
    assert "dormitorio 301, terminado" in lectura and "dormitorio 302, no se hizo" in lectura, lectura


@pytest.mark.parametrize("respuesta,esperado", [
    ("terminé el baño", {"T-009": 100, "T-010": 60}),          # IA-VIVO R8 #2, frase exacta (a «¿Cuál quedó a medias?»)
    ("el baño quedó listo", {"T-009": 100, "T-010": 60}),       # variante
    ("Dormitorio", {"T-010": 60}),                              # el botón: el dormitorio es el que quedó a medias
])
def test_terminado_en_respuesta_a_cual_quedo_a_medias(obra, respuesta, esperado):
    obra.avanzar("12:35")
    obra.entrante("PER-CAP-TAB", "el 301 listo, el 302 a medias")
    if respuesta[0].isupper():
        obra.entrante("PER-CAP-TAB", boton=respuesta)
    else:
        obra.entrante("PER-CAP-TAB", respuesta)
    cuanto(obra, "PER-CAP-TAB", "60 %")                         # del que quedó a medias se pregunta cuánto
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    for tid, pct in esperado.items():
        assert declarado(tid) == [pct], (tid, declarado(tid))
    assert declarado("T-008") == [100]


def test_a_medias_en_respuesta_a_cual_terminaron(obra):
    """El reverso: a «¿Cuál terminaron?» (12:40), «el baño quedó a medias» deja el dormitorio 302 terminado."""
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.entrante("PER-CAP-TAB", "el baño quedó a medias")
    cuanto(obra, "PER-CAP-TAB", "4,55 m2")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-010") == [100] and declarado("T-009") == [50]


# ------------------------------------------------------------------ «el baño» sin número
@pytest.mark.parametrize("texto", ["terminé el baño", "terminamos el baño", "el baño quedó listo", "baño listo",
                                   "terminamos la placa del baño", "listo el baño"])
def test_bano_sin_numero_con_un_solo_bano_hoy(obra, texto):
    """en_vivo R7 #4: a las 13:05 el capataz de tabiquería tiene un solo baño (302): se toma y se confirma. Nada de
    «No pude identificar» (REP fantasma) ni de «Anotado» sin registrar."""
    obra.avanzar("13:05")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert r.get("accion") == "por_confirmar" and r.get("tareas") == ["T-009"], (r, t)
    assert "placa terminada en el baño 302" in t and "No pude identificar" not in t and "Anotado" not in t, t


@pytest.mark.parametrize("texto", ["el baño quedó al 50", "no, el baño quedó al 50", "el baño va en el 50 por ciento"])
def test_bano_sin_numero_con_porcentaje(obra, texto):
    obra.avanzar("13:05")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert "el tabique del baño 302 al 50 %" in t and "No pude identificar" not in t, t


@pytest.mark.parametrize("texto,verbo", [("terminé el baño", "¿Cuál baño: el del 202 o el del 301?"),
                                         ("el baño quedó a medias", "¿Cuál baño quedó a medias: el del 202 o el del 301?"),
                                         ("listo el baño", "¿Cuál baño: el del 202 o el del 301?")])
def test_bano_sin_numero_con_dos_banos_hoy_repregunta(obra, texto, verbo):
    """Miércoles: el capataz de pintura tiene el baño 202 y el baño 301. Se repregunta con botones; no se crea nada."""
    obra.saltar("manana_07:00")
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-PIN", texto)
        preg = c.execute("SELECT * FROM mensajes WHERE persona_id='PER-CAP-PIN' AND clave LIKE 'repregunta:%' "
                         "ORDER BY id DESC").fetchone()
        assert r["accion"] == "repregunta", r
        assert verbo in preg["texto"], preg["texto"]
        assert json.loads(preg["botones"])[:2] == ["Baño 202", "Baño 301"]
        assert not c.execute("SELECT 1 FROM reporte_tarea WHERE reporte_id=?", (r["reporte_id"],)).fetchone()
        r2 = extraer.al_responder(c, "PER-CAP-PIN", preg, None, "Baño 301")
    assert r2["accion"] in ("por_confirmar", "pregunta_cantidad") and r2["tareas"] == ["T-019"], r2


def test_los_banos_en_plural_son_todos(obra):
    obra.saltar("manana_07:00")
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-PIN", "terminamos los baños")
    assert r["accion"] == "por_confirmar" and sorted(r["tareas"]) == ["T-018", "T-019"], r


# ------------------------------------------------------------------ corregir con porcentaje
@pytest.mark.parametrize("texto,pct", [("me equivoqué, quedó al 60 %", 60),      # bloqueante 5 del orquestador
                                       ("me equivoqué, quedó al 60", 60),         # variante sin «%»
                                       ("corrige: quedó al 75 por ciento", 75)])   # variante
def test_corregir_con_porcentaje_una_sola_tarea(obra, texto, pct):
    obra.saltar("17:00")
    obra.entrante("PER-CAP-ELE", boton="Terminada")
    obra.entrante("PER-CAP-ELE", boton="Sí, correcto")
    obra.entrante("PER-CAP-ELE", texto)
    causa_del_parcial(obra, "PER-CAP-ELE")
    obra.entrante("PER-CAP-ELE", boton="Sí, correcto")
    assert q("SELECT resultado, avance_pct FROM cierre_tarea WHERE tarea_id='T-005' AND fecha='2026-12-15'") == \
        [("parcial", pct)]


@pytest.mark.parametrize("texto,pct", [("me equivoqué, el baño quedó al 50", 50),     # en_vivo R7 #6, frase exacta
                                       ("me confundí, el baño quedó al 70 %", 70),    # variante
                                       ("me equivoqué, el baño va en el 40", 40)])    # variante
def test_corregir_el_bano_solo_reabre_el_bano(obra, texto, pct):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    obra.entrante("PER-CAP-TAB", "terminé el baño")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r.get("tareas") == ["T-009"], r
    causa_del_parcial(obra, "PER-CAP-TAB")
    assert f"baño 302, avance parcial al {pct} %" in textos_de("PER-CAP-TAB", antes)
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-008")[0] == 100 and declarado("T-010")[0] == 100          # el resto no se toca
    assert q("SELECT resultado, avance_pct FROM cierre_tarea WHERE tarea_id='T-009' AND fecha='2026-12-15'") == \
        [("parcial", pct)]


@pytest.mark.parametrize("texto,pct", [("quedó al 60", 60), ("avanzamos el 50%", 50), ("vamos en el 40 por ciento", 40)])
def test_una_sola_tarea_hoy_el_porcentaje_va_a_esa(obra, texto, pct):
    """arquitectura R7 #1.2 y menor 4: con una sola tarea hoy, «quedó al 60» se aplica a esa tarea."""
    obra.avanzar("13:05")
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-ELE", texto)
    assert r["accion"] == "por_confirmar" and r["tareas"] == ["T-005"], r
    assert f"al {pct} %" in textos_de("PER-CAP-ELE")


def test_corregir_sobre_el_acuse_viejo_deshace_la_liberacion(obra):
    """arquitectura R7 #1: «Corregir» sobre «Anotado como declarado… toca Corregir» (un reporte que entró confirmado por
    otro camino) va por cierre.corregir_por_texto: la red sanitaria del baño 402, liberada a las 18:00, vuelve a quedar
    bloqueada y se pregunta de nuevo cómo quedó la canalización."""
    from agente.herramientas import registrar_reporte
    obra.avanzar("16:00")
    items = [{"tarea_id": "T-005", "avance_pct": 100, "causa": None}]
    with abrir() as c:
        rid = registrar_reporte({"persona_id": "PER-CAP-ELE", "transcripcion": "Cerrado", "items": items}, con=c)
        extraer._confirmar(c, "PER-CAP-ELE", rid, items)
    assert "toca Corregir" in textos_de("PER-CAP-ELE")
    obra.saltar("18:15")
    assert q("SELECT estado FROM tareas WHERE id='T-022'")[0][0] == "liberada"
    antes = ultimo()
    obra.entrante("PER-CAP-ELE", boton="Corregir")
    assert q("SELECT estado FROM tareas WHERE id='T-022'")[0][0] != "liberada"
    t = textos_de("PER-CAP-ELE", antes)
    assert "Dejé sin efecto lo que había anotado" in t and "¿cómo quedó?" in t and "borré lo que anoté" not in t, t


# ------------------------------------------------------------------ la lectura por frases (unidad)
@pytest.mark.parametrize("texto,esperado", [
    ("el 301 terminado y el 302 al 50%", [("el 301 terminado", False), ("el 302 al 50%", False)]),
    ("terminamos el dormitorio 301 y el 302, el baño quedó a la mitad",
     [("terminamos el dormitorio 301, el 302", False), ("el bano quedo a la mitad", False)]),
    ("los tabiques del 301, 302 y 303 terminados", [("los tabiques del 301, 302, 303 terminados", False)]),
    ("terminamos el 302 menos el baño", [("terminamos el 302", False), ("el bano", True)]),
])
def test_clausulas(texto, esperado):
    assert extraer._clausulas(extraer.numeros_hablados(extraer.plano(texto))) == esperado


@pytest.mark.parametrize("texto", ["no sé si quedó el baño", "creo que el baño quedó", "a lo mejor el 302 quedó listo"])
def test_una_duda_no_es_un_estado(texto):
    """§15.5: una duda nunca se lee como terminado."""
    t = extraer.numeros_hablados(extraer.plano(texto))
    assert all(extraer._estado(f) is None for f, _ in extraer._clausulas(t))


# ------------------------------------------------------------------ la nota de voz de la demo en vivo (caso 1, 17:00)
@pytest.fixture
def caso1(obra):
    obra.preparar_caso("1")
    return obra


DEMO = {"T-008": ("terminada", 100), "T-009": ("terminada", 100), "T-010": ("no_se_hizo", 0)}


@pytest.mark.parametrize("texto", [
    # MOTOR-A 16:07, las cuatro que preguntaban la causa ya dicha o no tomaban «el 301»
    "Terminamos el tabique del dormitorio 301 y el del baño 302; el del dormitorio 302 no, faltó yeso cartón.",
    "Terminamos el dormitorio 301 y el baño 302; el dormitorio 302 no, porque faltó yeso cartón.",
    "Listo el 301 y el baño del 302; el dormitorio del 302 no se hizo, faltó yeso cartón",
    "Terminamos el 301 y el baño del 302. El dormitorio 302 no lo terminamos porque faltó yeso cartón.",
    # IA-VIVO 16:16 #1: «pieza» y «también»
    "Jefe, buenas tardes. Le cuento: el 301 quedó listo, el baño del 302 también, y la pieza del 302 no, faltó yeso cartón.",
    # variantes habladas: un saludo antes, otro orden, números dichos con palabras
    "Hola, terminamos el dormitorio 301 y el baño del 302. El dormitorio del 302 no alcanzamos, no llegó el yeso cartón.",
    "Hola jefe, buenas tardes. Terminamos el tabique del dormitorio 301 y el del baño 302; el del dormitorio 302 no, "
    "faltó yeso cartón.",
    "Listo el 301, listo el baño del 302, y el dormitorio del 302 quedó pendiente porque faltó material",
    "El 301 y el baño del 302 terminados. La pieza del 302 no se hizo por falta de planchas.",
    "terminamos todo menos el dormitorio del 302, faltó yeso cartón",
    "Jefe, el dormitorio 301 listo, el baño 302 listo, y el dormitorio 302 no partió porque no llegaron las planchas",
    "terminamos el trescientos uno y el baño del trescientos dos, el dormitorio del trescientos dos no, faltó yeso cartón",
])
def test_nota_de_voz_de_la_demo_se_lee_entera_con_su_causa(caso1, texto):
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert t.count("¿") == 1 and "¿Correcto?" in t and "¿Por qué" not in t, t
    assert "dormitorio 302, no se hizo (causa: material)" in t, t
    assert cierre_de("PER-CAP-TAB") == DEMO
    assert q("SELECT causa FROM cierre_borrador WHERE tarea_id='T-010'") == [("material",)]
    caso1.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert q("SELECT tarea_id, resultado FROM cierre_tarea WHERE fecha='2026-12-15' AND persona_id='PER-CAP-TAB' "
             "ORDER BY tarea_id") == [("T-008", "terminada"), ("T-009", "terminada"), ("T-010", "no_se_hizo")]


@pytest.mark.parametrize("texto,pct", [
    ("Terminamos el 301 y el baño del 302, el dormitorio del 302 quedó a medias, vamos en el 60 por ciento", 60),
    ("listo el 301 y el baño del 302; el dormitorio del 302 quedó al 70 %", 70),
    ("el 301 y el baño del 302 terminados, el dormitorio del 302 a la mitad", 50),
])
def test_nota_de_voz_con_un_parcial_lleva_su_porcentaje(caso1, texto, pct):
    caso1.entrante("PER-CAP-TAB", texto)
    assert cierre_de("PER-CAP-TAB") == {"T-008": ("terminada", 100), "T-009": ("terminada", 100),
                                       "T-010": ("parcial", pct)}


@pytest.mark.parametrize("texto", ["el baño no, mañana lo terminamos", "el baño todavía no", "el baño aún no"])
def test_cierre_un_no_sin_verbo_pregunta_a_medias_o_no_se_hizo(obra, texto):
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    assert "el tabique del baño 302 no quedó terminado hoy" in textos_de("PER-CAP-TAB", antes)
    obra.entrante("PER-CAP-TAB", boton="Avance parcial")
    obra.entrante("PER-CAP-TAB", boton="75 %")
    assert cierre_de("PER-CAP-TAB")["T-009"] == ("parcial", 75)


# ------------------------------------------------------------------ saludo + reporte, números dichos, «nada»
@pytest.mark.parametrize("texto", ["Hola, terminamos el tabique del dormitorio 301",
                                   "Buenas tardes jefe, terminamos el dormitorio 301",
                                   "hola! el 301 quedó listo"])
def test_un_saludo_con_reporte_es_un_reporte(obra, texto):
    obra.avanzar("12:35")
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r.get("accion") == "por_confirmar" and r.get("tareas") == ["T-008"], r


@pytest.mark.parametrize("texto,pct", [("ochenta por ciento", 80), ("quedó al setenta y cinco por ciento", 75),
                                       ("vamos en el cincuenta por ciento", 50)])
def test_porcentaje_dicho_con_palabras_una_sola_tarea(obra, texto, pct):
    """IA-VIVO R8 #3: «ochenta por ciento» (capataz eléctrico, una sola tarea hoy) ya no es «No pude identificar»."""
    obra.avanzar("13:05")
    r = obra.entrante("PER-CAP-ELE", texto)
    assert r.get("accion") == "por_confirmar" and r.get("tareas") == ["T-005"], r
    assert f"al {pct} %" in textos_de("PER-CAP-ELE")


@pytest.mark.parametrize("texto,causa", [("ninguno, estuvimos esperando que secara la pasta", "tarea_previa"),
                                         ("no hicimos nada, no llegó el material", "material"),
                                         ("nada, se cortó la luz", "equipo")])
def test_nada_avanzo_con_su_causa(obra, texto, causa):
    """IA-VIVO R8 #4: «ninguno, …» es «no se hizo» con la causa que dijo, no «No pude identificar»."""
    obra.avanzar("13:05")
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-TAB", texto)
        borr = json.loads(c.execute("SELECT valor FROM ajustes WHERE clave=?", (f"borrador:{r['reporte_id']}",)).fetchone()[0])
    assert r["accion"] == "por_confirmar", r
    assert {i["tarea_id"] for i in borr} == {"T-008", "T-009", "T-010"}
    assert all(i["avance_pct"] == 0 and i["causa"] == causa for i in borr), borr


@pytest.mark.parametrize("texto,esperado", [("trescientos uno", "301"), ("tres cero dos", "302"),
                                            ("el cuatrocientos dos", "el 402"), ("ochenta por ciento", "80 por ciento"),
                                            ("setenta y cinco por ciento", "75 por ciento"), ("cien por ciento", "100 por ciento")])
def test_numeros_hablados(texto, esperado):
    assert extraer.numeros_hablados(texto) == esperado


def test_lo_de_otro_capataz_no_llama_al_modelo(obra, monkeypatch):
    """IA-VIVO R8 #6: «la red del baño 401 va al 60%» se contesta (es de mañana) sin esperar al modelo."""
    monkeypatch.delenv("IA_APAGADA", raising=False)
    llamadas = []
    monkeypatch.setattr(ia, "llamar", lambda *a, **k: llamadas.append(a) or None)
    obra.avanzar("13:05")
    with abrir() as c:
        r = extraer.procesar(c, "PER-CAP-TAB", "el tabique del dormitorio 401 va al 60%")
    assert r["accion"] == "no_es_de_hoy" and not llamadas, (r, llamadas)


def test_un_solo_acuse_cuando_el_registro_ya_contesto(obra):
    """MOTOR-C R8: con «Anoté que … no partió … Aviso a bodega» no va además «Gracias…: queda registrado»."""
    obra.avanzar("13:05")
    obra.entrante("PER-CAP-TAB", "el dormitorio 302 no partió, faltó yeso cartón")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    t = textos_de("PER-CAP-TAB", antes)
    assert "Anoté que el tabique del dormitorio 302 no partió" in t and "queda registrado" not in t, t


def test_el_aviso_de_varias_tareas_no_afirma_lo_que_no_es(caso1):
    """«En el 301 tienes hoy más de una tarea» era falso (el 301 tiene una): la ambigüedad es de tipo."""
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", "quedó todo como le dije, menos lo del dormitorio de arriba que no llegó el material")
    t = textos_de("PER-CAP-TAB", antes)
    assert "En el 301 tienes hoy más de una tarea" not in t, t
    assert "Tienes hoy más de un dormitorio" in t, t


@pytest.mark.parametrize("texto", [
    "Cerramos el dormitorio del 301 y el baño del 302; el dormitorio del 302 quedó a medias.",   # batería B03
    "terminamos el dormitorio 301 y el baño 302, el dormitorio 302 a medias",
    "el 301 y el baño del 302 listos y el dormitorio del 302 casi",
])
def test_a_medias_no_es_un_50_inventado(obra, texto):
    """Batería B03: «quedó a medias» se pregunta («¿Cuánto quedó del dormitorio 302? Lo planificado son 15,6 m²»), con
    lo demás de la nota guardado; después se lee de vuelta todo junto."""
    obra.avanzar("12:50")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r["accion"] == "pregunta_cantidad" and r["tareas"] == ["T-010"], r
    t = textos_de("PER-CAP-TAB", antes)
    assert "dormitorio 302" in t and "¿Cuánto quedó" in t and "50 %" not in t, t
    assert "placa terminada en el dormitorio 301 y el baño 302" in t, t
    obra.entrante("PER-CAP-TAB", "60")                          # 60 > 15,6 m²: es un porcentaje
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-008") == [100] and declarado("T-009") == [100] and declarado("T-010") == [60]


def test_otra_tarea_dicha_mientras_se_repregunta_se_suma(obra):
    """«el baño quedó al 50» mientras se pregunta «¿Cuál dormitorio…?»: se suma a lo entendido y se vuelve a preguntar
    lo mismo, sin repetir la pregunta en blanco ni perder el baño."""
    obra.avanzar("13:05")
    obra.entrante("PER-CAP-TAB", "la placa del segundo dormitorio quedó lista")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "el baño quedó al 50")
    t = textos_de("PER-CAP-TAB", antes)
    assert "el tabique del baño 302 al 50 %" in t and "¿Cuál dormitorio" in t, t
    obra.entrante("PER-CAP-TAB", "el del 302")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert declarado("T-009") == [50] and declarado("T-010") == [100] and not declarado("T-008")


# ------------------------------------------------------------------ sin puntuación (la transcripción puede llegar así)
@pytest.mark.parametrize("texto", [
    # IA-VIVO R8 P1: el «no» va solo con el recinto que tiene justo antes
    "el 301 quedó listo el baño del 302 la pieza del 302 no faltó yeso cartón",
    "Jefe buenas tardes le cuento el 301 quedó listo el baño del 302 también y la pieza del 302 no faltó yeso cartón",
    "terminamos el dormitorio 301 y el baño 302 el dormitorio 302 no faltó yeso cartón",
    "terminamos el tabique del dormitorio 301 y el del baño 302 el del dormitorio 302 no faltó yeso cartón",
    "listo el 301 y el baño del 302 el dormitorio del 302 no se hizo faltó yeso cartón",
    "terminamos el 301 y el baño del 302 el dormitorio 302 no lo terminamos porque faltó yeso cartón",
    "hola terminamos el dormitorio 301 y el baño del 302 el dormitorio del 302 no alcanzamos no llegó el yeso cartón",
])
def test_nota_de_voz_sin_puntuacion(caso1, texto):
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert cierre_de("PER-CAP-TAB") == DEMO, t
    assert "dormitorio 302, no se hizo (causa: material)" in t and "baño 302, terminado" in t, t


@pytest.mark.parametrize("texto,esperado", [
    ("el 301 sí el 302 no", {"T-008": 100, "T-009": 0, "T-010": 0}),
    ("el 301 listo el 302 no", {"T-008": 100, "T-009": 0, "T-010": 0}),
    ("el 301 listo, el baño y el dormitorio del 302 no", {"T-008": 100, "T-009": 0, "T-010": 0}),
    ("el 301 quedó listo, el baño del 302, la pieza del 302 no", {"T-008": 100, "T-009": 100, "T-010": 0}),
])
def test_lectura_sin_puntuacion_cada_recinto_con_su_estado(obra, texto, esperado):
    obra.avanzar("12:35")
    with abrir() as c:
        r = extraer.leer(c, "PER-CAP-TAB", texto)
    assert {i["tarea_id"]: i["avance_pct"] for i in r["fijas"]} == esperado, r


def test_sin_puntuacion_el_parcial_queda_aparte(obra):
    obra.avanzar("12:35")
    with abrir() as c:
        r = extraer.leer(c, "PER-CAP-TAB", "el 301 listo el 302 a medias")
    assert [i["tarea_id"] for i in r["fijas"]] == ["T-008"] and r["pendientes"][0]["candidatas"] == ["T-009", "T-010"]
    assert r["pendientes"][0]["item"]["medias"] is True


def test_cierre_de_cielos_dice_que_el_301_es_de_manana(obra):
    """IA-VIVO R8 #5: «terminamos los cielos del 301, el del 302 no alcanzamos…»: lo del 302 ya estaba anotado y el
    cielo del 301 es de mañana; se dice, en vez de solo «ya estaba anotado»."""
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-CAP-CIE", "terminamos los cielos del 301, el del 302 no alcanzamos porque faltaban perfiles")
    t = textos_de("PER-CAP-CIE", antes)
    assert "El cielo del dormitorio 301 está planificado para mañana" in t and "tabique" not in t, t



# ================================================================== R9 (VERIFICACION_R8): el «no» de la nota de voz
LECTURA_DEMO = ("Entendí: el tabique del dormitorio 301, terminado; el tabique del baño 302, terminado; el tabique del "
                "dormitorio 302, no se hizo (causa: material). ¿Correcto?")


@pytest.mark.parametrize("texto", [
    # escenario_vivo #3, frase exacta, y su pariente
    "Terminamos el dormitorio 301 y el baño 302. El dormitorio 302 quedó sin hacer, faltó yeso cartón.",
    "Terminamos el dormitorio 301 y el baño 302. En el dormitorio 302 no avanzamos, no llegó el yeso cartón.",
    # variantes: «quedó pendiente», «no se tocó», «nada» con causa, «cero» con causa, sin puntuación
    "Terminamos el 301 y el baño. El dormitorio 302 quedó pendiente porque no llegó el yeso cartón.",
    "Terminamos el 301 y el baño 302, el dormitorio 302 no se tocó, faltó yeso cartón",
    "301 listo, baño listo, dormitorio 302 nada, faltó yeso cartón",
    "301 ok baño ok dormitorio 302 cero no llegó el yeso cartón",
    "terminamos el dormitorio 301 y el baño 302 el dormitorio 302 quedó sin hacer faltó yeso cartón",
])
def test_r9_sin_hacer_no_avanzamos_nada_cero_le_ganan_a_quedo(caso1, texto):
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert LECTURA_DEMO in t, t
    assert cierre_de("PER-CAP-TAB") == DEMO


@pytest.mark.parametrize("texto", [
    # en_vivo_adversarial #3, las 6 frases del log
    "301 listo, baño listo, dormitorio 302 nada",
    "301 ok, baño ok, dormitorio 302 cero",
    "el 301 listo, el baño listo y el dormitorio 302 nada",
    "301 terminado, baño terminado, dormitorio 302 nada",
    "301 y baño listos, dormitorio 302 nada",
    "301 ok baño ok dormitorio 302 no",
])
def test_r9_nada_o_cero_sin_causa_pregunta_por_que(caso1, texto):
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert "¿Por qué no se hizo el tabique del dormitorio 302?" in t and "dormitorio 302, terminado" not in t, t
    assert cierre_de("PER-CAP-TAB") == {"T-008": ("terminada", 100), "T-009": ("terminada", 100)}
    caso1.entrante("PER-CAP-TAB", boton="Material")
    assert LECTURA_DEMO in textos_de("PER-CAP-TAB", antes)
    assert cierre_de("PER-CAP-TAB") == DEMO


@pytest.mark.parametrize("texto", ["el baño 302 terminado, el dormitorio 302 no, faltó yeso cartón",   # JT menor 1
                                   "el baño 302 listo y el dormitorio 302 no porque faltó yeso cartón",
                                   "baño 302 terminado dormitorio 302 no faltó yeso cartón"])
def test_r9_el_recinto_negado_y_su_causa_no_se_pierden(caso1, texto):
    caso1.entrante("PER-CAP-TAB", boton="Terminada")             # 1/3 · el dormitorio 301
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    assert LECTURA_DEMO in textos_de("PER-CAP-TAB", antes)
    assert cierre_de("PER-CAP-TAB") == DEMO


@pytest.mark.parametrize("respuesta", ["nada, no llegó el yeso cartón", "cero, faltó yeso cartón",
                                       "nada, no llegaron las planchas"])
def test_r9_nada_a_cuanto_quedo_es_no_se_hizo_con_su_causa(caso1, respuesta):
    """escenario_vivo #3: «nada, no llegó el yeso cartón» a «¿Cuánto quedó…?» perdía la causa («sin terminar»)."""
    caso1.entrante("PER-CAP-TAB", boton="Avance parcial")        # 1/3 · el dormitorio 301 → ¿cuánto?
    caso1.entrante("PER-CAP-TAB", respuesta)
    assert cierre_de("PER-CAP-TAB")["T-008"] == ("no_se_hizo", 0)
    assert q("SELECT causa FROM cierre_borrador WHERE tarea_id='T-008'") == [("material",)]


def test_r9_nada_a_cuanto_quedo_al_mediodia(obra):
    obra.avanzar("12:50")
    obra.entrante("PER-CAP-TAB", "el dormitorio 302 quedó a medias")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "nada, no llegó el yeso cartón")
    t = textos_de("PER-CAP-TAB", antes)
    assert "el tabique del dormitorio 302 no partió (causa: material)" in t and "sin terminar" not in t, t


@pytest.mark.parametrize("texto", ["el dormitorio 302 quedó sin hacer, faltó yeso cartón",
                                   "en el dormitorio 302 no avanzamos, no llegó el yeso cartón",
                                   "el dormitorio 302 no se tocó por falta de yeso cartón"])
def test_r9_al_mediodia_no_se_hizo_con_causa(obra, texto):
    obra.avanzar("13:05")
    antes = ultimo()
    r = obra.entrante("PER-CAP-TAB", texto)
    assert r.get("accion") == "por_confirmar" and r.get("tareas") == ["T-010"], r
    assert "el tabique del dormitorio 302 no partió (causa: material)" in textos_de("PER-CAP-TAB", antes)


@pytest.mark.parametrize("texto,esperado", [
    ("el 301 listo nada más", {"T-008": 100}),                 # «nada más» no es «nada»
    ("avanzamos en el baño pero no terminamos", None),          # a medias (se pregunta cuánto), no 0
    ("no sé si quedó el baño", {}),                              # una duda no es un estado
])
def test_r9_controles(obra, texto, esperado):
    obra.avanzar("12:35")
    with abrir() as c:
        r = extraer.leer(c, "PER-CAP-TAB", texto)
    if esperado is None:
        assert r["parciales"] == ["T-009"] and not r["fijas"], r
    else:
        assert {i["tarea_id"]: i["avance_pct"] for i in r["fijas"]} == esperado, r


# ------------------------------------------------------------------ R9: la causa de un parcial dicha en la nota no se pregunta otra vez
PARCIAL_CON_CAUSA = ("Entendí: el tabique del dormitorio 301, terminado; el tabique del baño 302, terminado; el tabique "
                     "del dormitorio 302, avance parcial al {pct} % (causa: material). ¿Correcto?")


@pytest.mark.parametrize("texto,pct", [
    ("Terminamos el 301 y el baño del 302, el dormitorio del 302 quedó al 60 %, faltó yeso cartón", 60),
    ("terminamos el 301 y el baño, el dormitorio 302 quedó a la mitad porque no llegó el yeso cartón", 50),
    ("301 listo, baño listo, dormitorio 302 al 40 por falta de material", 40),
])
def test_r9_parcial_con_su_causa_en_la_nota(caso1, texto, pct):
    """MOTOR-A R9 pregunta «¿Por qué no se terminó hoy?» de un parcial sin causa; si la nota ya la trae, no se repite."""
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", texto)
    t = textos_de("PER-CAP-TAB", antes)
    assert PARCIAL_CON_CAUSA.format(pct=pct) in t and "¿Por qué no se terminó hoy?" not in t, t
    caso1.entrante("PER-CAP-TAB", boton="Sí, correcto")
    assert q("SELECT resultado, avance_pct, causa FROM cierre_tarea WHERE tarea_id='T-010' AND fecha='2026-12-15'") == \
        [("parcial", pct, "material")]


def test_r9_a_medias_con_causa_y_despues_cuanto(caso1):
    """«quedó a medias, faltó yeso cartón» → «¿Cuánto quedó…?» → «50 %»: la causa dicha queda, no se vuelve a preguntar."""
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", "el 301 y el baño listos. El dormitorio 302 quedó a medias, faltó yeso cartón")
    assert "¿Cuánto quedó del tabique del dormitorio 302?" in salientes("PER-CAP-TAB")[-1][0]
    caso1.entrante("PER-CAP-TAB", boton="50 %")
    t = textos_de("PER-CAP-TAB", antes)
    assert PARCIAL_CON_CAUSA.format(pct=50) in t and "¿Por qué no se terminó hoy?" not in t, t


def test_r9_parcial_sin_causa_se_pregunta(caso1):
    antes = ultimo()
    caso1.entrante("PER-CAP-TAB", "Terminamos el 301 y el baño del 302, el dormitorio del 302 quedó al 60 %")
    assert "El tabique del dormitorio 302 quedó al 60 %. ¿Por qué no se terminó hoy?" in textos_de("PER-CAP-TAB", antes)
    caso1.entrante("PER-CAP-TAB", boton="Material")
    assert PARCIAL_CON_CAUSA.format(pct=60) in textos_de("PER-CAP-TAB", antes)
