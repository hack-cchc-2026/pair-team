"""Texto libre: lo que podría escribir el jurado (o cualquier persona de la obra) en el chat del agente.

La regla: nadie queda sin respuesta, nada se cae, nada se libera por un mensaje ambiguo, sin nombres propios, sin
jerga de software y sin mencionar cosas que no se muestran. Se prueba la sustancia, no la redacción exacta.
"""
import re

import pytest

from agente import demo
from agente.db import abrir

PROHIBIDO = re.compile(r"traceback|none\b|null\b|error|exception|\{|\}|360|sql|json|python|marcela|francisco|tomás|"
                       r"andrés|jefa\b", re.I)


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    return demo


def _salientes(persona, desde_id=""):
    with abrir() as c:
        return [dict(r) for r in c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? "
                                           "ORDER BY id", (persona, desde_id))]


def _ultimo_id():
    with abrir() as c:
        return c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""


def _estados():
    with abrir() as c:
        return dict(c.execute("SELECT id, estado FROM tareas").fetchall()), \
            dict(c.execute("SELECT id, estado FROM restricciones").fetchall())


def _dice(obra, persona, texto):
    antes = _ultimo_id()
    obra.entrante(persona, texto)
    resp = _salientes(persona, antes)
    assert resp, f"sin respuesta a «{texto}»"
    for m in resp:
        assert not PROHIBIDO.search(m["texto"]), (texto, m["texto"])
        assert m["texto"].strip() and m["texto"][0].isupper() or m["texto"][0] in "¿«👍", m["texto"]
    return " ".join(m["texto"] for m in resp)


# (persona, texto, fragmentos que deben aparecer en la respuesta, en minúsculas; cualquiera de los grupos sirve)
FRASES_MEDIODIA = [
    ("PER-CAP-TAB", "hola", ["dormitorio 301"]),
    ("PER-CAP-TAB", "Buenos días", ["baño 302"]),
    ("PER-JT", "wena", ["ayudo"]),
    ("PER-CAP-TAB", "¿a qué hora juega la selección?", ["obra"]),
    ("PER-CAP-CIE", "¿quién eres?", ["agente", "no soy una persona"]),
    ("PER-CAP-CIE", "eres un bot?", ["agente"]),
    ("PER-JT", "¿qué puedes hacer?", ["seis cosas"]),
    ("PER-JT", "ayuda", ["agente"]),
    ("PER-CAP-PIN", "¿a qué hora me escribes?", ["07:00", "18:00", "19:30"]),
    ("PER-CAP-PIN", "cada cuánto revisas?", ["18:00"]),
    ("PER-CAP-TAB", "qué hago mañana", ["miércoles"]),
    ("PER-CAP-TAB", "oye y mañana que hago", ["miércoles"]),
    ("PER-CAP-CIE", "¿qué me toca mañana?", ["cielo"]),
    ("PER-CAP-CER", "mi plan de mañana", ["cerámica"]),
    ("PER-BOD", "¿qué sale mañana de bodega?", ["bodega"]),
    ("PER-OT", "¿qué hay para mañana?", ["protocolo"]),
    ("PER-SUB-CAR", "¿qué tenemos mañana?", ["puertas"]),
    ("PER-JT", "¿cómo estamos?", ["problema", "no hay"]),
    ("PER-BOD", "¿cuánta pasta muro hay?", ["pasta muro", "erp"]),
    ("PER-JT", "¿hay yeso cartón en bodega?", ["yeso"]),
    ("PER-JT", "¿cuántos sacos de pasta quedan?", ["pasta"]),
    ("PER-CAP-TAB", "👍", ["anotado"]),
    ("PER-CAP-TAB", "🙂", ["palabras"]),
    ("PER-CAP-TAB", "?", []),
    ("PER-CAP-TAB", "gracias", ["de nada"]),
    ("PER-CAP-TAB", "ok", []),
    ("PER-CAP-TAB", "chao", ["hasta mañana"]),
    ("PER-CAP-ELE", "bot culiao", ["molesta"]),
    ("PER-CAP-ELE", "eres un inútil", ["molesta"]),
    ("PER-CAP-SAN", "está lloviendo fuerte", ["clima"]),
    ("PER-CAP-SAN", "no entiendo", []),
    ("PER-JT", "¿escribes en el ERP?", ["no escribo"]),
    ("PER-JT", "¿cambiaste algo en MS Project?", ["no escribo", "ms project"]),
    ("PER-JO", "¿tú modificas el programa oficial?", ["no escribo"]),
    ("PER-CAP-PIN", "cambia mi tarea al viernes", ["no cambio"]),
    ("PER-CAP-TAB", "apruébame el estado de pago", ["no apruebo"]),
    ("PER-CAP-TAB", "levanta el bloqueo del cielo del 302", ["jefe de terreno"]),          # §23.4: solo el JT
    ("PER-JO", "¿por qué me escribes?", []),
    ("PER-CAP-CIE", "por qué?", []),
    ("PER-JT", "asdfgh", ["no tengo", "no te entendí"]),
    ("PER-JT", "x" * 3000, []),
    ("PER-CAP-TAB", "   ", ["escuchar"]),
    ("PER-CAP-TAB", "¿el 302 está terminado?", []),
    ("PER-JT", "¿Qué tareas de mañana no pueden partir?", []),
    ("PER-CAP-CER", "¿cuántos van el jueves?", []),
]


@pytest.mark.parametrize("persona,texto,fragmentos", FRASES_MEDIODIA)
def test_texto_libre_al_mediodia(obra, persona, texto, fragmentos):
    tareas, restr = _estados()
    obra.avanzar("12:40")
    resp = _dice(obra, persona, texto).lower()
    if fragmentos:
        assert any(f in resp for f in fragmentos), (texto, resp)
    tareas2, restr2 = _estados()
    assert {k: v for k, v in tareas2.items() if v == "liberada"} == {k: v for k, v in tareas.items() if v == "liberada"} \
        or persona in ("PER-CAP-TAB",)          # un reporte de avance puede mover estados; nada se libera por charla


FRASES_TARDE = [
    ("PER-CAP-CIE", "¿por qué no parte el cielo del baño 302?", ["baño 302"]),
    ("PER-CAP-CIE", "qué hago mañana", ["no parte", "reserva", "parte"]),
    ("PER-JT", "¿qué hay que mirar?", ["orden de impacto", "vence"]),
    ("PER-JT", "¿por qué está bloqueado el cielo del 302?", ["302"]),
    ("PER-SUB-CAR", "hola", ["esperando", "ayudo"]),
    ("PER-SUB-CAR", "¿quién eres?", ["agente"]),
    ("PER-BOD", "no entiendo", ["de nuevo"]),
    ("PER-CAP-PIN", "¿por qué me preguntas eso?", []),
]


@pytest.mark.parametrize("persona,texto,fragmentos", FRASES_TARDE)
def test_texto_libre_despues_de_la_revision(obra, persona, texto, fragmentos):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.avanzar("12:41")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.avanzar("18:00")
    _, restr = _estados()
    resp = _dice(obra, persona, texto).lower()
    if fragmentos:
        assert any(f in resp for f in fragmentos), (texto, resp)
    _, restr2 = _estados()
    assert [k for k, v in restr2.items() if v == "liberada"] == [k for k, v in restr.items() if v == "liberada"], \
        "una charla no libera restricciones"


def test_un_saludo_no_contesta_la_pregunta_pendiente(obra):
    obra.avanzar("18:00")
    _, antes = _estados()
    _dice(obra, "PER-SUB-CAR", "hola")
    _dice(obra, "PER-SUB-CAR", "gracias")
    _, despues = _estados()
    assert antes == despues


def test_emoji_si_confirma_y_emoji_no_niega(obra):
    obra.avanzar("18:00")
    _dice(obra, "PER-SUB-CAR", "👍")
    with abrir() as c:
        assert {r[0] for r in c.execute("SELECT estado FROM restricciones WHERE tipo='subcontrato'")} == {"liberada"}


def test_de_noche_se_contesta_a_quien_escribe(obra):
    obra.saltar("20:30")
    resp = _dice(obra, "PER-CAP-TAB", "oye y mañana qué hago")
    assert "miércoles" in resp.lower()
    with abrir() as c:
        assert not c.execute("SELECT 1 FROM mensajes WHERE canal='pendiente'").fetchone()


def test_nunca_sin_respuesta_a_una_pregunta_vieja(obra):
    obra.saltar("19:00")
    for texto in ("sí", "no", "ya", "mañana", "5"):
        _dice(obra, "PER-CAP-TAB", texto)


# ------------------------------------------------------------------ respuestas a las preguntas de las 18:00
def _a_las_18(obra):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.avanzar("12:41")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.avanzar("18:00")


def _restr(tipo, responsable):
    with abrir() as c:
        return {r[0]: (r[1], c.execute("SELECT estado FROM tareas WHERE id=?", (r[0],)).fetchone()[0])
                for r in c.execute("SELECT tarea_id, estado FROM restricciones WHERE tipo=? AND responsable_id=? "
                                   "AND tarea_id IN ('T-030','T-036','T-042','T-011','T-012','T-013','T-028','T-023')",
                                   (tipo, responsable))}


@pytest.mark.parametrize("texto", ["No hay nada pedido.", "no hay", "No llega", "no, no hay pedido", "nada todavía"])
def test_bodega_dice_que_no_escala_al_tiro_y_acusa_recibo(obra, texto):
    """ESPEC_FINAL §5: un «no» escala al tiro al jefe de terreno; bodega recibe un acuse útil, no el genérico."""
    _a_las_18(obra)
    antes = _ultimo_id()
    resp = _dice(obra, "PER-BOD", texto).lower()
    assert "jefe de terreno" in resp and "anotado que no" in resp, resp
    assert all(v == ("escalada", "bloqueada") for v in _restr("material", "PER-BOD").values())
    jt = " ".join(m["texto"] for m in _salientes("PER-JT", antes)).lower()
    assert "pasta muro" in jt and "no hay pedido" in jt


@pytest.mark.parametrize("persona,texto", [("PER-SUB-CAR", "no sé"), ("PER-SUB-CAR", "No sé si vienen"),
                                           ("PER-SUB-CAR", "ni idea"), ("PER-BOD", "no sé"), ("PER-OT", "no sabría decirte"),
                                           ("PER-OT", "lo estoy viendo con el ITO, todavía no me dicen nada"),
                                           ("PER-CAP-CER", "consulto y te aviso"), ("PER-SUB-CAR", "no me han confirmado")])
def test_no_se_escala_al_tiro_pero_dice_que_no_sabe(obra, persona, texto):
    """ESPEC_FINAL §5: un «no sé» escala al tiro, pero el jefe de terreno lee que no se sabe, no que no hay.
    La tarea queda en riesgo hasta el corte de las 19:30; ahí, si nadie lo resolvió, se bloquea."""
    _a_las_18(obra)
    antes = _ultimo_id()
    resp = _dice(obra, persona, texto).lower()
    assert "no lo sabes" in resp and "19:30" in resp
    jt = " ".join(m["texto"] for m in _salientes("PER-JT", antes)).lower()
    assert "no sabe" in jt and "no viene" not in jt and "no hay pedido" not in jt, jt
    tipo = {"PER-SUB-CAR": "subcontrato", "PER-BOD": "material", "PER-OT": "protocolo", "PER-CAP-CER": "mano_obra"}[persona]
    estados = _restr(tipo, persona)
    assert estados and all(v == ("escalada", "en_riesgo") for v in estados.values()), estados
    obra.avanzar("19:30")
    vencen_hoy = {"material": ["T-030"], "mano_obra": []}.get(tipo, list(estados))   # lo del viernes y sábado vence después
    assert all(_restr(tipo, persona)[t][1] == "bloqueada" for t in vencen_hoy)


def test_llega_manana_a_las_10_pregunta_solo_la_cantidad(obra):
    """«llega mañana a las 10»: se entiende el día y la hora (la hora no es una cantidad); se pregunta solo cuántos,
    con el faltante como botón. Nada se libera por una promesa."""
    _a_las_18(obra)
    resp = _dice(obra, "PER-BOD", "llega mañana a las 10")
    assert "mañana miércoles a las 10:00" in resp and "¿Cuántos sacos" in resp and "34" in resp
    with abrir() as c:
        botones = c.execute("SELECT botones FROM mensajes WHERE persona_id='PER-BOD' ORDER BY id DESC LIMIT 1").fetchone()[0]
        assert "Llegan los 34" in botones and "No sé" in botones
        assert not c.execute("SELECT 1 FROM pedidos WHERE estado='solicitado'").fetchone()
    resp = _dice(obra, "PER-BOD", "34")
    assert "34 sacos" in resp and "promesa" in resp
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT cantidad, fecha_llegada, hora_llegada FROM pedidos "
                                            "WHERE estado='solicitado'")] == [(34.0, "2026-12-16", "10:00")]
    assert all(v[1] == "en_riesgo" for v in _restr("material", "PER-BOD").values()), "una promesa no libera"


def test_llega_el_jueves_a_las_10_no_sirve_para_el_jueves(obra):
    """ESPEC_FINAL §3: una llegada cuenta para las tareas de ese día solo si llega antes de las 07:30."""
    _a_las_18(obra)
    resp = _dice(obra, "PER-BOD", "llegan 34 el jueves a las 10")
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT hora_llegada FROM pedidos WHERE estado='solicitado'")] == [("10:00",)]
    from agente.motor import _llegadas
    with abrir() as c:
        assert ("2026-12-18", 34.0) in _llegadas(c, prometidos=True)["MAT-PASTA"]      # cuenta desde el viernes
    assert "jueves" in resp.lower()


@pytest.mark.parametrize("texto", ["van 3 el jueves y 3 el viernes", "el jueves 3 y el viernes 3", "jueves van 3, viernes 3"])
def test_cuadrilla_por_dia(obra, texto):
    """«van 3 el jueves y 3 el viernes»: se anotan los dos días y la tarea de dos días queda liberada."""
    _a_las_18(obra)
    resp = _dice(obra, "PER-CAP-CER", texto).lower()
    assert "jueves" in resp and "viernes" in resp and "tres" in resp, resp
    with abrir() as c:
        assert [tuple(r) for r in c.execute("SELECT fecha, confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id='CUA-CER' "
                                            "AND fecha IN ('2026-12-17','2026-12-18') ORDER BY fecha")] == \
            [("2026-12-17", 3), ("2026-12-18", 3)]
    assert _restr("mano_obra", "PER-CAP-CER")["T-028"] == ("liberada", "liberada")


@pytest.mark.parametrize("persona,texto", [("PER-SUB-CAR", "puede que sí, depende del camión"),
                                           ("PER-BOD", "déjame revisar el sistema"), ("PER-CAP-CER", "uff, complicado")])
def test_si_no_se_entiende_repregunta_con_botones(obra, persona, texto):
    """ESPEC_FINAL §8: con el modelo apagado, lo que las reglas no entienden se repregunta con botones. Nada se libera."""
    _a_las_18(obra)
    _, antes = _estados()
    _dice(obra, persona, texto)
    with abrir() as c:
        botones = c.execute("SELECT botones FROM mensajes WHERE persona_id=? AND direccion='saliente' ORDER BY id DESC LIMIT 1",
                            (persona,)).fetchone()[0]
    assert botones and "No sé" in botones
    _, despues = _estados()
    assert [k for k, v in despues.items() if v == "liberada"] == [k for k, v in antes.items() if v == "liberada"]


def test_un_solo_mensaje_por_persona_y_por_ronda(obra):
    """A las 18:00 el capataz de tabiquería tiene dos preguntas con botones (la imagen y el baño 302): ve una sola,
    que avisa que viene otra; la segunda sale apenas contesta, después de su respuesta."""
    _a_las_18(obra)
    with abrir() as c:
        visibles = c.execute("SELECT texto, botones FROM mensajes WHERE persona_id='PER-CAP-TAB' AND direccion='saliente' "
                             "AND fecha_hora>='2026-12-15 18:00' AND fecha_hora<=(SELECT ahora_simulado FROM obra)").fetchall()
    assert len(visibles) == 1 and "pregunta más" in visibles[0][0]
    antes = _ultimo_id()
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    nuevos = _salientes("PER-CAP-TAB", antes)
    assert any("baño 302" in m["texto"] for m in nuevos)
    assert not any("No te entendí" in m["texto"] for m in nuevos)


def test_la_tarea_previa_se_confirma_una_sola_vez(obra):
    """Al confirmar la tarea previa, un solo «Anotado como declarado» (antes salían dos seguidos)."""
    _a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    antes = _ultimo_id()
    obra.entrante("PER-CAP-TAB", boton="Cerrado")
    textos = [m["texto"] for m in _salientes("PER-CAP-TAB", antes)]
    assert sum("Anotado como declarado" in t for t in textos) == 1, textos
    assert not any(re.search(r"\bel tabique\b[^.]*\blista\b", t) for t in textos)


# ------------------------------------------------------------------ botones de la revisión de las 18:00 (ESPEC §2)
def test_bodega_y_subcontrato_reciben_botones_a_las_18(obra):
    """Bodeguero: «Sí, sale / No hay / No sé». Subcontrato: «Sí, vienen / No vienen / No sé». Hasta 3, de 20 caracteres."""
    _a_las_18(obra)
    import json
    with abrir() as c:
        bod = c.execute("SELECT botones FROM mensajes WHERE persona_id='PER-BOD' AND clave LIKE 'revision:%'").fetchone()[0]
        sub = c.execute("SELECT botones FROM mensajes WHERE persona_id='PER-SUB-CAR' AND clave LIKE 'revision:%'").fetchone()[0]
    assert json.loads(bod) == ["Sí, sale", "No hay", "No sé"]
    assert json.loads(sub) == ["Sí, vienen", "No vienen", "No sé"]
    assert all(len(b) <= 20 for b in json.loads(bod) + json.loads(sub))


@pytest.mark.parametrize("persona,boton,esperado", [
    ("PER-BOD", "No hay", ("escalada", "bloqueada")), ("PER-BOD", "No sé", ("escalada", "en_riesgo")),
    ("PER-SUB-CAR", "No vienen", ("escalada", "bloqueada")), ("PER-SUB-CAR", "No sé", ("escalada", "en_riesgo")),
    ("PER-SUB-CAR", "Sí, vienen", ("liberada", "liberada"))])
def test_los_botones_de_las_18_contestan_la_pregunta(obra, persona, boton, esperado):
    _a_las_18(obra)
    antes = _ultimo_id()
    obra.entrante(persona, boton=boton)
    assert _salientes(persona, antes), "sin respuesta al botón"
    tipo = "material" if persona == "PER-BOD" else "subcontrato"
    estados = _restr(tipo, persona)
    clave = "T-030" if tipo == "material" else "T-011"
    assert estados[clave] == esperado, estados


def test_si_sale_pregunta_cuantos_y_que_dia(obra):
    _a_las_18(obra)
    antes = _ultimo_id()
    obra.entrante("PER-BOD", boton="Sí, sale")
    texto = " ".join(m["texto"] for m in _salientes("PER-BOD", antes)).lower()
    assert "cuántos" in texto and "día" in texto
    assert all(v[1] == "en_riesgo" for v in _restr("material", "PER-BOD").values()), "un «sí» sin datos no libera"
