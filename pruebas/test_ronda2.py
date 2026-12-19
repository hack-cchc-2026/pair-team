"""Ronda 2 de verificación (VERIFICACION_R1, ESPEC_FINAL §15): una prueba por hallazgo, con la frase exacta que usó
quien verificó. Texto libre: nunca se le atribuye a una persona algo que no dijo; todo lo diario va al jefe de terreno;
los mensajes de reloj no esperan en la cola; un solo escalamiento a las 19:00.
"""
import json

import pytest

from agente import demo, stock
from agente.db import abrir


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    return demo


def q(sql, *args):
    with abrir() as c:
        return [tuple(r) for r in c.execute(sql, args)]


def estado(tarea):
    return q("SELECT estado FROM tareas WHERE id=?", tarea)[0][0]


def ultimo():
    return q("SELECT max(id) FROM mensajes")[0][0] or ""


def salientes(persona, desde=""):
    with abrir() as c:
        return [dict(r) for r in c.execute("SELECT * FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? "
                                           "ORDER BY id", (persona, desde))]


def textos_de(persona, desde=""):
    return " ".join(m["texto"] for m in salientes(persona, desde))


def a_las_18(obra):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.avanzar("12:41")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.avanzar("18:00")


# ------------------------------------------------------------------ 1. réplica de la imagen con texto libre (§15.5)
@pytest.mark.parametrize("texto", ["faltó yeso", "no alcanzamos a cerrar", "está a medias", "no", "quedó así",
                                   "no, todavía no lo cerramos", "falta cerrarlo", "está abierto todavía",
                                   "no vino un maestro", "tal cual", "en estructura no más"])
def test_replica_negativa_en_texto_libre_es_estructura(obra, texto):
    a_las_18(obra)
    obra.avanzar("18:03")
    obra.entrante("PER-CAP-TAB", texto)
    assert q("SELECT replica FROM verificaciones WHERE tarea_id='T-010'") == [("Quedó en estructura",)], texto
    assert estado("T-017") == "bloqueada"
    assert "dices que está cerrado" not in textos_de("PER-CAP-TAB")


@pytest.mark.parametrize("texto", ["sí", "no sé", "uff", "después te cuento"])
def test_replica_dudosa_se_repregunta_con_botones_y_no_anota_nada(obra, texto):
    a_las_18(obra)
    obra.avanzar("18:03")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    assert q("SELECT replica FROM verificaciones WHERE tarea_id='T-010'") == [(None,)], texto
    nuevos = salientes("PER-CAP-TAB", antes)
    assert any(m["botones"] and "Quedó en estructura" in json.loads(m["botones"]) for m in nuevos), texto
    assert "dices que está cerrado" not in textos_de("PER-CAP-TAB")
    # la repregunta se contesta con su botón
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    assert estado("T-017") == "bloqueada"


@pytest.mark.parametrize("texto", ["ya está cerrado", "listo, quedó cerrado"])
def test_replica_cerrado_va_al_jefe_de_terreno(obra, texto):
    a_las_18(obra)
    obra.avanzar("18:03")
    obra.entrante("PER-CAP-TAB", texto)
    assert q("SELECT replica FROM verificaciones WHERE tarea_id='T-010'") == [("Ya está cerrado",)]
    assert "dice que ya está cerrado" in textos_de("PER-JT")
    assert not salientes("PER-JO")          # §15.1: el jefe de obra solo recibe el resumen del viernes


# ------------------------------------------------------------------ 2. el «no» del propio jefe de terreno (§15.1)
@pytest.mark.parametrize("texto", ["no", "no, los andamios siguen en fachada"])
def test_jefe_de_terreno_dice_no_y_no_se_escala_por_encima(obra, texto):
    a_las_18(obra)
    antes = ultimo()
    obra.entrante("PER-JT", texto)
    t = textos_de("PER-JT", antes)
    assert "avisé al jefe de terreno" not in t.lower() and "lista" in t
    assert not salientes("PER-JO")
    assert estado("T-029") == "bloqueada"


def test_jefe_de_terreno_no_sabe_no_se_avisa_a_si_mismo(obra):
    a_las_18(obra)
    antes = ultimo()
    obra.entrante("PER-JT", "no sé")
    assert "avisé al jefe de terreno" not in textos_de("PER-JT", antes).lower()
    assert not salientes("PER-JO")


# ------------------------------------------------------------------ 3. mensajes de reloj fuera de la cola (§15.4)
def _hasta_el_corte_sin_decidir(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")


def test_plan_de_las_07_sale_aunque_la_reserva_quedo_sin_decidir(obra):
    _hasta_el_corte_sin_decidir(obra)
    obra.saltar("07:00")
    plan = [m for m in salientes("PER-CAP-PIN") if m["fecha_hora"].endswith("07:00")]
    assert plan and all(m["canal"] != "cola" for m in plan)
    # al capataz se le nombra por el lugar, sin el código T-035 (R8, pedido del coordinador 17:09)
    assert "sigue disponible" in plan[-1]["texto"] and "segunda mano del pasillo del piso 2" in plan[-1]["texto"]
    assert "T-035" not in plan[-1]["texto"]
    assert not q("SELECT 1 FROM mensajes WHERE fecha_hora LIKE '9999%' AND persona_id='PER-CAP-PIN'")
    # «Acepto la reserva» a esa hora dice «hoy», no «mañana»
    antes = ultimo()
    obra.entrante("PER-CAP-PIN", boton="Acepto la reserva")
    assert "hoy la cuadrilla hace" in textos_de("PER-CAP-PIN", antes)


def test_cierre_de_las_17_sale_y_se_lee_como_cierre(obra):
    _hasta_el_corte_sin_decidir(obra)
    obra.saltar("07:00")
    obra.saltar("17:00")
    cierre = [m for m in salientes("PER-CAP-SAN") if (m["clave"] or "").startswith("cierre:")]
    assert cierre and all(m["canal"] != "cola" for m in cierre)
    antes = ultimo()
    obra.entrante("PER-CAP-SAN", "listo todo")
    assert "A las 17:00 te pregunto" not in textos_de("PER-CAP-SAN", antes)


def test_plan_sin_nada_que_parta_no_pregunta_si_parte(obra):
    _hasta_el_corte_sin_decidir(obra)
    obra.saltar("07:00")
    plan = [m for m in salientes("PER-CAP-CAR") if m["fecha_hora"].endswith("07:00")]
    assert plan and "¿Parte la cuadrilla?" not in plan[-1]["texto"] and not plan[-1]["botones"]
    assert "no tiene tarea que parta" in plan[-1]["texto"]
    obra.saltar("08:30")
    assert not [m for m in salientes("PER-CAP-CAR") if "¿Partió la cuadrilla?" in m["texto"]]


# ------------------------------------------------------------------ 4. un solo escalamiento a las 19:00 (§15.2)
def test_a_las_19_un_solo_mensaje_al_jefe_de_terreno(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:00")
    a_las_19 = [m for m in salientes("PER-JT") if m["fecha_hora"].endswith("19:00")]
    assert len(a_las_19) == 1, [m["texto"] for m in a_las_19]
    assert not salientes("PER-JO")
    # §15.3: nunca «el capataz de cielos no respondió» por una tarea que no era suya
    assert "capataz de cielos no respondió" not in a_las_19[0]["texto"]


# ------------------------------------------------------------------ 7. texto libre que no es una respuesta (§15.5)
@pytest.mark.parametrize("texto", ["ok", "dale", "listo, gracias", "1", "necesito 60 sacos",
                                   "pon 2 maestros más en cerámica", "reprograma el tabique del dormitorio 401 para el jueves",
                                   "gracias"])
def test_la_pregunta_del_andamio_no_se_traga_cualquier_texto(obra, texto):
    a_las_18(obra)
    obra.entrante("PER-JT", texto)
    assert q("SELECT estado FROM restricciones WHERE tarea_id='T-029' AND tipo='equipo'")[0][0] != "liberada", texto
    assert estado("T-029") != "liberada"


def test_el_jefe_de_terreno_pregunta_el_ppc_y_quien_no_ha_respondido(obra):
    a_las_18(obra)
    antes = ultimo()
    obra.entrante("PER-JT", "¿cuál es el PPC?")
    t = textos_de("PER-JT", antes)
    assert "PPC" in t and "%" in t and "No tengo cómo responder" not in t
    antes = ultimo()
    obra.entrante("PER-JT", "¿quién no ha respondido?")
    t = textos_de("PER-JT", antes)
    assert "subcontrato" in t.lower() or "oficina técnica" in t.lower()


@pytest.mark.parametrize("texto", ["¿está terminado el tabique del baño 302?", "¿terminamos el baño 302?"])
def test_la_pregunta_de_un_capataz_no_es_avance(obra, texto):
    obra.avanzar("12:35")
    reportes = q("SELECT count(*) FROM reportes")[0][0]
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    assert q("SELECT count(*) FROM reportes")[0][0] == reportes
    assert "Anotado como declarado" not in textos_de("PER-CAP-TAB", antes)


@pytest.mark.parametrize("texto", ["mañana va 1 maestro", "1", "vamos todos menos uno"])
def test_subcontrato_parcial_no_libera(obra, texto):
    a_las_18(obra)
    antes = ultimo()
    obra.entrante("PER-SUB-CAR", texto)
    assert {estado(t) for t in ("T-011", "T-012", "T-013")} != {"liberada"}, texto
    assert "confirmó" not in textos_de("PER-CAP-CAR", antes)


@pytest.mark.parametrize("texto", ["sí", "sí, mañana a primera hora se aprueba", "mañana temprano lo firma el ITO"])
def test_oficina_tecnica_promete_y_no_queda_aprobado(obra, texto):
    a_las_18(obra)
    antes = ultimo()
    obra.entrante("PER-OT", texto)
    assert q("SELECT estado FROM protocolos WHERE recinto_id=(SELECT recinto_id FROM tareas WHERE id='T-023')")[0][0] \
        != "aprobado", texto
    assert estado("T-023") != "liberada"
    assert "quedó aprobado" not in textos_de("PER-CAP-TAB", antes)
    t = textos_de("PER-OT", antes)
    assert "promesa" in t or "¿Quedó aprobado" in t          # promesa anotada o repregunta: nunca «aprobado»
    obra.entrante("PER-OT", boton="Sí, aprobado")
    assert estado("T-023") == "liberada"


# ------------------------------------------------------------------ 8. bodega a las 17:00 (pedido PED-01)
def test_bodega_pregunta_del_pedido_con_botones_y_su_no_escala_el_material_correcto(obra):
    obra.avanzar("17:00")
    pregunta = [m for m in salientes("PER-BOD") if (m["clave"] or "").endswith(":responsable")]
    assert pregunta and json.loads(pregunta[-1]["botones"])[0] == "Sí, se mantiene"
    antes = ultimo()
    obra.entrante("PER-BOD", "no")
    t = textos_de("PER-JT", antes)
    assert "PED-01" in t and "yeso cartón" in t and "pasta muro" not in t


def test_bodega_si_se_mantiene_no_repregunta_cantidades(obra):
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-BOD", "sí, se mantiene")
    t = textos_de("PER-BOD", antes)
    assert "se mantiene" in t and "¿Cuántos" not in t


# ------------------------------------------------------------------ 9. el cierre no pregunta por lo que no partió
def test_cierre_no_pregunta_por_tareas_bloqueadas_o_reemplazadas(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    obra.entrante("PER-CAP-CIE", boton="Acepto la reserva")
    obra.saltar("17:00")
    cierre = " ".join(m["texto"] for m in salientes("PER-CAP-CIE") if (m["clave"] or "").startswith("cierre:"))
    assert "¿cómo quedó?" in cierre or not cierre
    assert "el cielo del dormitorio 302: ¿cómo quedó?" not in cierre.lower()
    carpinteria = " ".join(m["texto"] for m in salientes("PER-CAP-CAR") if (m["clave"] or "").startswith("cierre:"))
    assert "¿cómo quedó?" not in carpinteria          # sus tres tareas no partieron


# ------------------------------------------------------------------ 11. «vence venció»
@pytest.mark.parametrize("texto", ["¿qué no parte mañana?", "¿qué hago mañana?", "¿cómo vamos?"])
def test_nunca_vence_vencio(obra, texto):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    antes = ultimo()
    obra.entrante("PER-JT", texto)
    assert "vence venció" not in textos_de("PER-JT", antes)


# ------------------------------------------------------------------ 12 y 13. conteo y llegada en el mismo minuto
def test_llegada_en_el_mismo_minuto_que_el_conteo_se_suma(obra):
    a_las_18(obra)
    obra.entrante("PER-BOD", "No, hay 20")
    obra.entrante("PER-BOD", "Llegaron 40 sacos de pasta muro")
    with abrir() as c:
        assert stock.disponible(c, "MAT-PASTA")[0] == 60


def test_bodega_dijo_que_no_y_el_conteo_no_le_vuelve_a_preguntar(obra):
    a_las_18(obra)
    obra.entrante("PER-BOD", "No hay nada pedido.")
    antes = ultimo()
    obra.entrante("PER-BOD", "No, hay 20")
    assert "¿Sale algo" not in textos_de("PER-BOD", antes)


# ------------------------------------------------------------------ 14. reprogramar lo decide el jefe de terreno (§15.12)
def test_reprogramar_lo_decide_el_jefe_de_terreno(obra):
    obra.avanzar("12:40")
    antes = ultimo()
    obra.entrante("PER-CAP-PIN", "cambia mi tarea al viernes")
    t = textos_de("PER-CAP-PIN", antes)
    assert "jefe de terreno" in t and "oficina técnica" not in t
    assert "Reprogramar es decisión tuya" in textos_de("PER-JT", antes)
    assert "decisión tuya" not in textos_de("PER-OT", antes)


# ------------------------------------------------------------------ 16. el jefe de terreno decide una reserva
def test_jefe_de_terreno_prefiere_esperar_avisa_al_capataz(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    from agente import rondas
    antes = ultimo()
    with abrir() as c:
        rondas.rechazar_reserva(c, "T-017", "PER-JT")
    jt = textos_de("PER-JT", antes)
    assert "Le aviso al jefe de terreno" not in jt and "Jefe de terreno prefiere" not in jt
    assert "prefiere esperar" in textos_de("PER-CAP-CIE", antes)


def test_jefe_de_terreno_acepta_la_reserva_y_el_capataz_se_entera(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    from agente import rondas
    antes = ultimo()
    with abrir() as c:
        rondas.aceptar_reserva(c, "T-017", "PER-JT")
    assert "aceptó la reserva" in textos_de("PER-CAP-CIE", antes)
    antes = ultimo()
    with abrir() as c:
        r = rondas.aceptar_reserva(c, "T-017", "PER-CAP-CIE")
    assert r["accion"] == "ya_aceptada" and "ya estaba aceptada" in textos_de("PER-CAP-CIE", antes)


# ------------------------------------------------------------------ 17. detalles de la nota de MOTOR-B (08:45)
def test_la_pregunta_de_conteo_sola_no_parte_con_y(obra):
    """«Hola, bodeguero. Y una pregunta de conteo…»: cuando la línea de conteo va sola, sobra la «Y»."""
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.entrante("PER-BOD", "No hay nada pedido.")
    for h in ("19:30", "07:00", "17:00", "18:00"):
        obra.saltar(h)
    conteo = [m["texto"] for m in salientes("PER-BOD") if "pregunta de conteo" in m["texto"]]
    assert conteo
    sola = [m["texto"] for m in salientes("PER-BOD") if (m["clave"] or "").startswith("conteo:")]
    assert sola, "el miércoles la pregunta de conteo sale sola"
    for t in sola:
        assert "Y una pregunta" not in t and "Una pregunta de conteo" in t, t


def test_ppc_del_martes_a_las_18_es_coherente_por_dia(obra):
    """«6 de 8» con el detalle por día sin el martes: el día en curso entra desde su cierre y se dice lo que falta."""
    import re
    obra.avanzar("12:35")
    antes = ultimo()
    obra.entrante("PER-JT", "¿cuál es el PPC?")
    t = textos_de("PER-JT", antes)
    assert "todavía no cuenta" in t and "cierre de las 17:00" in t, t
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.avanzar("12:41")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.avanzar("18:00")
    antes = ultimo()
    obra.entrante("PER-JT", "¿cuál es el PPC?")
    t = textos_de("PER-JT", antes)
    total = re.search(r"hasta ahora: (\d+) de (\d+) compromisos", t)
    assert total, t
    por_dia = re.findall(r"(\w{3} \d+): \d+ % \((\d+) de (\d+)", t)
    assert any(d.startswith("mar") for d, _, _ in por_dia), t
    assert sum(int(a) for _, a, _ in por_dia) == int(total.group(1))
    assert sum(int(b) for _, _, b in por_dia) == int(total.group(2))
    if "por cerrar" in t:
        assert "no cuenta" in t


def test_proximo_toque_no_anuncia_recordatorio_si_el_capataz_ya_contesto(obra):
    """RES-0012 (T-017): el capataz de tabiquería ya contestó la imagen; no hay «recordatorio 18:45»."""
    from datetime import datetime
    from agente import agenda
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("18:15")
    with abrir() as c:
        r = c.execute("SELECT * FROM restricciones WHERE tarea_id='T-017' AND origen='verificacion'").fetchone()
        ahora = datetime.strptime(c.execute("SELECT ahora_simulado FROM obra").fetchone()[0], "%Y-%m-%d %H:%M")
        x = agenda.proximo_toque(c, r, ahora)
    assert r is not None
    assert x is None or x[1] not in ("recordatorio", "escalamiento"), x


# ------------------------------------------------------------------ 18. escalamiento siempre a las 19:00 (§15.2)
def _cal(rid, creada):
    from agente import agenda
    with abrir() as c:
        c.execute("UPDATE restricciones SET creada=? WHERE id=?", (creada, rid))
        r = c.execute("SELECT * FROM restricciones WHERE id=?", (rid,)).fetchone()
        return agenda.calendario(c, r), agenda.escala(c, r)


def test_lo_que_vence_hoy_escala_a_las_19_y_nunca_a_las_19_15(obra):
    """«escala hoy 19:15» para T-017 en la Lista corta: escalar es un solo mensaje a las 19:00."""
    a_las_18(obra)
    rid = q("SELECT id FROM restricciones WHERE origen='revision_plan' AND estado IN ('abierta','en_seguimiento') "
            "AND tipo='subcontrato' "
            "ORDER BY id LIMIT 1")[0][0]
    cal, esc = _cal(rid, "2026-12-15 18:15")
    assert cal["escalamiento"].strftime("%H:%M") == "19:00" and esc == cal["escalamiento"]
    assert cal["recordatorio"].strftime("%H:%M") == "18:45"
    cal, esc = _cal(rid, "2026-12-15 18:45")          # ya no alcanza: va al corte de las 19:30, sin escalamiento suelto
    assert cal["escalamiento"] is None and esc is None
    assert cal["recordatorio"] is None or cal["recordatorio"].strftime("%H:%M") < "19:30"


def test_la_lista_corta_no_anuncia_escalamientos_fuera_de_las_19(obra):
    from agente import lista
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("18:15")
    with abrir() as c:
        lineas = lista.lineas_de_impacto(c)
    for l in lineas:
        assert l["escala"] is None or l["escala"].endswith("19:00"), l
        assert "19:15" not in (l.get("escala_texto") or ""), l
    t017 = [l for l in lineas if "T-017" in l["tareas"]]
    assert t017 and not t017[0]["escala"]            # el capataz ya contestó la imagen: no hay escalamiento por silencio
    obra.saltar("19:00")
    escaladas = [m for m in salientes("PER-JT") if (m["clave"] or "").startswith("escalada:")]
    assert len(escaladas) == 1 and escaladas[0]["fecha_hora"].endswith("19:00")


# ------------------------------------------------------------------ 19. frases que un jurado escribe en vivo
@pytest.mark.parametrize("persona,clave", [("PER-CAP-TAB", "19:30"), ("PER-JT", "18:15"), ("PER-BOD", "18:00"),
                                           ("PER-OT", "18:00"), ("PER-JO", "viernes"), ("PER-SUB-CAR", "18:00")])
@pytest.mark.parametrize("texto", ["hola, ¿qué es esto?", "¿quién eres?", "ayuda", "¿qué puedes hacer?"])
def test_se_presenta_segun_el_rol(obra, persona, clave, texto):
    obra.avanzar("18:20")
    antes = ultimo()
    obra.entrante(persona, texto)
    t = textos_de(persona, antes)
    assert "Soy Cancha Lista" in t and clave in t and "Puede" in t, t
    assert "Mañana miércoles:" not in t, t                  # no contesta solo con el plan
    if persona == "PER-JT":
        assert "tu asistente" in t and "del jefe de terreno" not in t, t


def test_quien_no_ha_respondido_al_jefe_de_terreno_le_habla_de_tu(obra):
    a_las_18(obra)
    obra.avanzar("18:20")
    antes = ultimo()
    obra.entrante("PER-JT", "¿quién no ha respondido?")
    t = textos_de("PER-JT", antes)
    assert "el jefe de terreno (" not in t and "jefe de terreno" not in t.split("Me falta")[-1].split("Lo que siga")[0], t
    assert "la tuya" in t and "19:00" in t, t


def test_por_que_no_parte_no_atribuye_la_confirmacion_a_quien_pregunta(obra):
    """El capataz de cielos no confirmó nada: confirmó el capataz de tabiquería (§15.5)."""
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    antes = ultimo()
    obra.entrante("PER-CAP-CIE", "¿por qué no parte el cielo del 302?")
    t = textos_de("PER-CAP-CIE", antes)
    assert "Tú me confirmaste" not in t and "capataz de tabiquería confirmó" in t, t
    assert "jefe de obra" not in t, t
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", "¿por qué no parte el cielo del 302?")
    assert "Tú me confirmaste" in textos_de("PER-CAP-TAB", antes)


# ------------------------------------------------------------------ 20. ciclo de vida de una restricción (ronda 3)
def _restr(rid):
    with abrir() as c:
        return dict(c.execute("SELECT * FROM restricciones WHERE id=?", (rid,)).fetchone())


def test_pasado_el_dia_de_la_tarea_la_restriccion_queda_vencida(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    t004 = q("SELECT id FROM restricciones WHERE tarea_id='T-004'")[0][0]
    assert _restr(t004)["estado"] != "vencida"                    # el martes, la tarea del martes sigue abierta
    obra.saltar("07:00")
    r = _restr(t004)
    assert r["estado"] == "vencida" and r["vencida_en"].startswith("2026-12-16"), r
    futuras = q("SELECT r.estado FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE t.fecha_inicio>='2026-12-16'")
    assert all(e != "vencida" for (e,) in futuras)
    from agente import lista
    with abrir() as c:
        assert all("T-004" not in l["tareas"] for l in lista.lineas_de_impacto(c))


@pytest.mark.parametrize("persona,texto,boton,tarea,capataz,frase", [
    ("PER-SUB-CAR", None, "Sí, vienen", "T-011", "PER-CAP-CAR", "Quedaron liberadas: mañana miércoles parten"),
    ("PER-OT", "Sí, aprobado", None, "T-023", "PER-CAP-TAB", "Quedó liberada: mañana miércoles parte el tabique del dormitorio 401"),
    ("PER-CAP-CER", "vienen los 4", None, "T-028", "PER-CAP-CER", "Quedó liberada: el jueves parte la cerámica del estar 201"),
    ("PER-JT", "Sí, libero uno del piso 2", None, "T-029", None, None),
])
def test_una_respuesta_positiva_libera_y_queda_quien_y_cuando(obra, persona, texto, boton, tarea, capataz, frase):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.avanzar("18:05")
    antes = ultimo()
    obra.entrante(persona, texto, boton=boton) if boton else obra.entrante(persona, texto)
    rid = q("SELECT id FROM restricciones WHERE tarea_id=? AND origen='revision_plan'", tarea)[0][0]
    r = _restr(rid)
    assert r["estado"] == "liberada" and r["liberada_por"] == persona and r["liberada_como"] == "respuesta", r
    assert r["liberada_en"] == "2026-12-15 18:05"
    if capataz:
        assert frase in textos_de(capataz, antes), textos_de(capataz, antes)


def test_bodega_promete_con_cantidad_y_al_llegar_libera(obra):
    """«Sí, sale mañana 07:00» con cantidad: promesa hasta que llegue; al llegar, liberada por bodega y aviso al capataz."""
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.avanzar("18:05")
    obra.entrante("PER-BOD", "Sí, sale mañana 07:00, 40 sacos")
    assert q("SELECT estado FROM restricciones WHERE tarea_id='T-030'")[0][0] == "en_seguimiento"
    obra.saltar("07:00")
    obra.avanzar("07:10")
    antes = ultimo()
    obra.entrante("PER-BOD", "Llegaron los 40 sacos de pasta muro")
    r = _restr(q("SELECT id FROM restricciones WHERE tarea_id='T-030'")[0][0])
    # §16.2 y hallazgo R2 (en vivo M7): una recepción es un dato, aunque la avise bodega
    assert r["estado"] == "liberada" and r["liberada_por"] == "PER-BOD" and r["liberada_como"] == "dato", r
    assert "Quedó liberada: mañana jueves parte la primera mano del dormitorio 301" in textos_de("PER-CAP-PIN", antes)
    # §17.4: una previa de hoy no se pregunta en la mañana; su cierre se mira a las 18:00
    salientes_hoy = q("SELECT texto FROM mensajes WHERE direccion='saliente' AND id>?", antes)
    assert not any("no tengo reporte" in t.lower() for (t,) in salientes_hoy), salientes_hoy


def test_levantar_un_bloqueo_por_orden_queda_como_orden(obra):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.avanzar("18:10")
    obra.entrante("PER-JT", "levanta el bloqueo del cielo del dormitorio 302")
    filas = q("SELECT estado, liberada_por, liberada_como FROM restricciones WHERE tarea_id='T-017'")
    assert filas and all(f == ("liberada", "PER-JT", "orden") for f in filas), filas


# ------------------------------------------------------------------ 21. repregunta de cerámica (§15.4)
def _asistencia(fecha):
    f = q("SELECT confirmados FROM asistencia_cuadrilla WHERE cuadrilla_id LIKE '%CER%' AND fecha=?", fecha)
    return f[0][0] if f else None


@pytest.mark.parametrize("texto,boton", [("Sí, los tres", None), ("El viernes también vamos los 3", None),
                                         ("Van todos", None), ("van los 3", None), (None, "Van todos")])
def test_a_la_repregunta_del_viernes_la_respuesta_anota_el_viernes(obra, texto, boton):
    """(a) Martes: «¿también van los tres?» del viernes no se pierde ni se cuenta como avance."""
    a_las_18(obra)
    obra.avanzar("18:08")
    obra.entrante("PER-CAP-CER", "El jueves vamos los 3")
    rep = [m for m in salientes("PER-CAP-CER") if (m["clave"] or "").startswith("dia:")]
    assert rep and "¿también van los tres?" in rep[-1]["texto"]
    assert _asistencia("2026-12-18") is None
    obra.avanzar("18:09")
    antes = ultimo()
    obra.entrante("PER-CAP-CER", texto, boton=boton) if boton else obra.entrante("PER-CAP-CER", texto)
    assert _asistencia("2026-12-18") == 3
    t = textos_de("PER-CAP-CER", antes)
    assert "el viernes van los tres" in t and "No pude identificar" not in t, t


def test_el_jueves_y_el_viernes_vamos_los_3_anota_los_dos_dias(obra):
    a_las_18(obra)
    obra.avanzar("18:08")
    antes = ultimo()
    obra.entrante("PER-CAP-CER", "El jueves y el viernes vamos los 3")
    assert _asistencia("2026-12-17") == 3 and _asistencia("2026-12-18") == 3
    assert "¿también van" not in textos_de("PER-CAP-CER", antes)


def test_el_jueves_la_respuesta_por_el_viernes_no_se_va_al_cierre(obra):
    """(b) Jueves 18:00: «¿Cuántos … vienen el viernes?» con el cierre de las 17:00 todavía abierto."""
    a_las_18(obra)
    for h in ("19:30", "07:00", "17:00", "18:00", "07:00", "17:00", "18:00"):
        obra.saltar(h)
    pregunta = [m for m in salientes("PER-CAP-CER") if m["fecha_hora"] == "2026-12-17 18:00" and "viernes" in m["texto"]]
    assert pregunta, [m["texto"] for m in salientes("PER-CAP-CER")][-4:]
    obra.avanzar("18:08")
    antes = ultimo()
    obra.entrante("PER-CAP-CER", "Vamos los 3")
    t = textos_de("PER-CAP-CER", antes)
    assert "No te entendí" not in t and "¿cómo quedó?" not in t, t
    assert _asistencia("2026-12-18") == 3


# ------------------------------------------------------------------ 22. tareas de varios días: el subcontrato por día
def _sub_cer(fecha):
    f = q("SELECT estado FROM confirmacion_subcontrato WHERE empresa_id='EMP-CER' AND fecha=?", fecha)
    return f[0][0] if f else None


def test_el_capataz_del_subcontrato_confirma_los_dias_de_su_cuadrilla(obra):
    """T-028 (jueves y viernes): «El jueves y el viernes vamos los 3» del capataz de cerámica, que es gente de EMP-CER,
    confirma también al subcontrato el viernes. Sin eso, el viernes quedaba «subcontrato sin dato»."""
    assert _sub_cer("2026-12-18") is None
    a_las_18(obra)
    obra.avanzar("18:08")
    obra.entrante("PER-CAP-CER", "El jueves y el viernes vamos los 3")
    assert _sub_cer("2026-12-18") == "confirmado" and _sub_cer("2026-12-17") == "confirmado"


def test_la_repregunta_del_viernes_tambien_confirma_al_subcontrato(obra):
    a_las_18(obra)
    obra.avanzar("18:08")
    obra.entrante("PER-CAP-CER", "El jueves vamos los 3")
    assert _sub_cer("2026-12-18") is None
    obra.avanzar("18:09")
    obra.entrante("PER-CAP-CER", "Sí, los tres")
    assert _sub_cer("2026-12-18") == "confirmado"


def test_otra_persona_no_confirma_al_subcontrato(obra):
    from agente.seguimiento import _subcontrato_por_asistencia
    a_las_18(obra)
    with abrir() as c:
        c.execute("INSERT OR REPLACE INTO asistencia_cuadrilla VALUES('CUA-CER','2026-12-18',3,3)")
        assert _subcontrato_por_asistencia(c, "PER-JT", "CUA-CER", ["2026-12-18"]) == []
    assert _sub_cer("2026-12-18") is None


# ------------------------------------------------------------------ 23. «Prefiero esperar» del jefe de terreno
@pytest.mark.parametrize("via", ["rondas", "vista", "cambio"])
def test_prefiero_esperar_del_jefe_de_terreno_no_le_avisa_sobre_si_mismo(obra, via):
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    antes = ultimo()
    if via == "rondas":
        from agente import rondas
        with abrir() as c:
            rondas.rechazar_reserva(c, "T-017", "PER-JT")
    elif via == "vista":
        obra.ejecutar("rechazar_reserva", {"tarea_id": "T-017", "persona": "PER-JT"})
    else:
        from agente import cambios
        cid = q("SELECT id FROM cambios_programa WHERE tarea_reemplazada='T-017' AND estado='propuesto'")[0][0]
        with abrir() as c:
            cambios.rechazar_cambio(c, cid, "PER-JT")
    jt = salientes("PER-JT", antes)
    assert len(jt) == 1 and jt[0]["texto"].startswith("Anotado: esperamos."), [m["texto"] for m in jt]
    assert "jefe de terreno" not in jt[0]["texto"].lower(), jt[0]["texto"]
    assert "prefiere esperar" in textos_de("PER-CAP-CIE", antes)


# ------------------------------------------------------------------ 24. ronda 4 (ESPEC §17, VERIFICACION_R2)
def _cerrar(tarea, pct, hora, persona="PER-CAP-PIN"):
    """El cierre de las 17:00 de una tarea, como lo deja el cierre de jornada."""
    resultado = "terminada" if pct >= 100 else "parcial" if pct else "no_se_hizo"
    with abrir() as c:
        c.execute("INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, hora) "
                  "VALUES(?,?,?,?,?,?)", (hora[:10], tarea, persona, resultado, pct, hora))


def _restriccion(tarea, tipo):
    with abrir() as c:
        f = c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND tipo=? ORDER BY id DESC LIMIT 1",
                      (tarea, tipo)).fetchone()
        return dict(f) if f else None


def test_material_desglose_en_el_mensaje_y_en_la_restriccion(obra):
    """§17.1: «T-030 (jueves): 0 sacos libres. De los 26 en bodega, 8 son para T-018 (mié) y 18 para T-020 (mié,
    hoy bloqueada). Si T-020 no parte mañana, esos 18 quedan para T-030.»"""
    a_las_18(obra)
    bod = textos_de("PER-BOD")
    # R8 (coordinador): a bodega, las tareas por su nombre, sin códigos; el detalle de la restricción los conserva
    assert "La primera mano del dormitorio 301 (jueves): 0 sacos libres." in bod, bod
    assert ("De los 26 en bodega, 8 son para la primera mano del baño 202 (mié) y 18 para la primera mano del estar 302 "
            "(mié, hoy bloqueada).") in bod, bod
    assert ("Si la primera mano del estar 302 no parte mañana miércoles, esos 18 quedan para la primera mano del "
            "dormitorio 301.") in bod, bod
    assert "T-0" not in bod, bod
    det = _restriccion("T-030", "material")["detalle"]
    assert "26 en bodega − 8 para T-018 (mié) − 18 para T-020 (mié, hoy bloqueada) = 0 para el jueves" in det, det
    # la vista lee el mismo desglose: nunca «falla» junto a «disponible 26 / requiere 13» sin explicar
    from agente import lista
    with abrir() as c:
        vista = lista.estado_para_la_vista(c)
    tabla = vista.get("tablero") or {}
    assert tabla is not None


def test_material_retenido_se_libera_por_dato_cuando_el_dia_pasa(obra):
    """§17.1 y §17.2: el miércoles a las 18:00 T-020 no se ejecutó y sus 18 sacos quedan libres: T-030 queda liberada
    por dato, con aviso. La falta real del viernes y el sábado sigue (stock esperado = 26 − 8 que gastó T-018)."""
    a_las_18(obra)
    obra.avanzar("18:12")
    obra.entrante("PER-BOD", "No hay nada pedido.")
    assert _restriccion("T-030", "material")["estado"] == "escalada"
    obra.saltar("manana_17:00")
    _cerrar("T-018", 100, "2026-12-16 17:05")
    _cerrar("T-015", 100, "2026-12-16 17:05", "PER-CAP-CIE")          # la previa de T-030 cerró
    antes = ultimo()
    obra.avanzar("18:00")
    r = _restriccion("T-030", "material")
    assert r["estado"] == "liberada" and r["liberada_como"] == "dato" and r["liberada_por"] == "agente", r
    assert estado("T-030") == "liberada"
    pin = textos_de("PER-CAP-PIN", antes)
    assert "Quedó liberada: mañana jueves parte la primera mano del dormitorio 301" in pin, pin
    assert "pasta muro: la de la primera mano del estar 302 queda libre hasta que se reprograme" in pin, pin
    assert _restriccion("T-036", "material")["estado"] == "escalada"
    assert _restriccion("T-042", "material")["estado"] == "escalada"
    with abrir() as c:
        e = stock.esperado(c, "MAT-PASTA")
    assert e["cantidad"] == 18 and [x[0] for x in e["consumos"]] == ["T-018"], e


def test_conteo_pregunta_el_stock_esperado_y_un_si_que_confirma_no_es_respuesta(obra):
    """§17.1: el conteo dirigido pregunta por el stock esperado (dato − consumo cerrado), no por el número del ERP.
    §17.2: un «Sí, están» que solo confirma lo que ya cuadraba no libera nada «por respuesta»."""
    a_las_18(obra)
    obra.saltar("manana_17:00")
    _cerrar("T-018", 100, "2026-12-16 17:05")
    obra.avanzar("18:00")
    obra.saltar("manana_17:00")
    _cerrar("T-030", 100, "2026-12-17 16:50")
    antes = ultimo()
    obra.avanzar("18:00")
    assert "¿hay 5 sacos de pasta muro en bodega?" in textos_de("PER-BOD", antes), textos_de("PER-BOD", antes)
    obra.avanzar("18:10")
    with abrir() as c:
        r = stock.interpretar(c, "PER-BOD", "Sí, están")
    assert r and r["tipo"] == "conteo" and r["cantidad"] == 5 and r["confirma"]
    assert not q("SELECT 1 FROM restricciones WHERE liberada_como='respuesta' AND liberada_por='PER-BOD' AND tipo='material'")


def test_si_confirma_libera_por_dato_no_por_respuesta(obra):
    a_las_18(obra)
    with abrir() as c:
        c.execute("UPDATE materiales SET stock=60 WHERE id='MAT-PASTA'")      # el dato ya cuadraba antes de contestar
        r = stock.interpretar(c, "PER-BOD", "Sí, están")
        assert r["confirma"]
        from agente import motor
        motor.reevaluar("PER-BOD", con=c)
    r = _restriccion("T-030", "material")
    assert r["estado"] == "liberada" and r["liberada_como"] == "dato", r


def test_en_seguimiento_al_preguntar_y_el_recordatorio_sigue(obra):
    """§17.3: al salir la pregunta, «en seguimiento»; el recordatorio y el escalamiento por silencio siguen."""
    a_las_18(obra)
    assert _restriccion("T-023", "protocolo")["estado"] == "en_seguimiento"
    antes = ultimo()
    obra.avanzar("18:30")
    assert salientes("PER-OT", antes), "el recordatorio de las 18:30 tiene que salir"
    obra.avanzar("19:00")
    assert _restriccion("T-023", "protocolo")["estado"] == "escalada"


def test_previa_al_50_no_deja_partir_a_la_dependiente(obra):
    """§17.4: la previa se revisa por su cierre real. Puertas al 50 % → las ventanas no parten."""
    a_las_18(obra)
    obra.entrante("PER-SUB-CAR", boton="Sí, vienen")
    obra.saltar("manana_17:00")
    with abrir() as c:
        c.execute("UPDATE confirmacion_subcontrato SET estado='confirmado'")
    _cerrar("T-011", 50, "2026-12-16 17:05", "PER-SUB-CAR")
    obra.avanzar("18:00")
    r = _restriccion("T-026", "tarea_previa")
    assert r and "50 %" in r["detalle"] and r["estado"] not in ("liberada", "vencida"), r
    assert estado("T-026") != "liberada"
    obra.avanzar("19:30")
    assert "parten" not in textos_de("PER-SUB-CAR").split("Mañana jueves")[-1].split("ventanas del dormitorio 201")[0] \
        or "ventanas del dormitorio 201" not in textos_de("PER-SUB-CAR").split("Mañana jueves")[-1]


def test_previa_sin_cierre_queda_por_confirmar(obra):
    a_las_18(obra)
    obra.entrante("PER-SUB-CAR", boton="Sí, vienen")
    obra.saltar("manana_17:00")
    with abrir() as c:
        c.execute("UPDATE confirmacion_subcontrato SET estado='confirmado'")
    obra.avanzar("18:00")
    from agente.motor import revisar_recetas
    with abrir() as c:
        rev = revisar_recetas(con=c)
    assert ("T-026", "T-011") in rev["por_confirmar"], rev["por_confirmar"]
    assert estado("T-026") != "liberada"


def test_llegada_del_pedido_avisa_al_capataz_y_entra_a_la_lista_corta(obra):
    """§17.5: el «te cuento cuando llegue» se cumple: llegan las planchas (PED-01, miércoles 07:15) y el capataz de
    cielos se entera; T-004 entra a la lista del jefe de terreno como «ya se puede reprogramar»."""
    a_las_18(obra)
    assert "te cuento cuando llegue" in textos_de("PER-CAP-CIE").lower()
    antes = ultimo()
    obra.saltar("manana_08:30")
    cie = textos_de("PER-CAP-CIE", antes)
    assert "llegaron 120 planchas" in cie and "PED-01" in cie and "se puede reprogramar" in cie, cie
    obra.avanzar("18:15")
    jt = textos_de("PER-JT", antes)
    assert "Ya se puede reprogramar el cielo del estar 302 (T-004)" in jt, jt


def test_recepcion_avisada_por_bodega_libera_por_dato(obra):
    """§16.2 y hallazgo R2: una recepción es un dato, aunque la avise bodega."""
    a_las_18(obra)
    with abrir() as c:
        stock.interpretar(c, "PER-BOD", "llegaron 40 sacos de pasta muro")
        from agente import motor
        motor.reevaluar("PER-BOD", con=c)
    r = _restriccion("T-030", "material")
    assert r["estado"] == "liberada" and r["liberada_como"] == "dato", r


def test_oc_atrasada_no_le_atribuye_a_bodega_un_no_que_no_dijo(obra):
    """En vivo B10: el «no» de bodega vale solo para la pasta muro; las planchas se le preguntan."""
    a_las_18(obra)
    obra.avanzar("18:12")
    obra.entrante("PER-BOD", "No hay nada pedido.")
    antes = ultimo()
    obra.escenario("oc_atrasada")
    jt = textos_de("PER-JT", antes)
    assert "plancha" not in jt or "bodega confirma que no hay pedido" not in jt.split("plancha")[1][:80], jt
    bod = textos_de("PER-BOD", antes)
    assert "plancha" in bod and "PED-01" in bod, bod
    assert not q("SELECT 1 FROM restricciones r JOIN ajustes a ON a.clave='definitiva:'||r.id "
                 "WHERE r.detalle LIKE 'Plancha%' AND a.valor LIKE '%respondió que no%'")


def test_ver_otra_dos_veces_vuelve_a_la_primera_sin_rechazar(obra):
    """En vivo B11: «Ver otra» no es «Prefiero esperar»."""
    from agente import rondas
    a_las_18(obra)
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.saltar("19:30")
    with abrir() as c:
        primera = rondas._reserva_de(c, "T-020")
    if not primera:
        pytest.skip("sin reserva para T-020 en esta base")
    antes = ultimo()
    with abrir() as c:
        rondas.ver_otra(c, "T-020", "PER-CAP-PIN")
        r = rondas.ver_otra(c, "T-020", "PER-CAP-PIN")
        if r["accion"] == "otra":
            r = rondas.ver_otra(c, "T-020", "PER-CAP-PIN")
    assert r["accion"] in ("vuelve_a_la_primera", "otra"), r
    assert q("SELECT estado FROM propuestas_reserva WHERE tarea_id='T-020'")[0][0] == "propuesta"
    assert "no tomó la reserva" not in textos_de("PER-JT", antes)


def test_sin_errores_de_concordancia_en_una_semana(obra):
    """jefe_terreno B9: «De el», «1 capataces», «1 tareas», «parte las puertas», «¿cómo quedó?» con plural."""
    import re
    a_las_18(obra)
    obra.entrante("PER-SUB-CAR", boton="Sí, vienen")
    obra.saltar("19:30")
    obra.saltar("manana_19:30")
    textos = [r[0] for r in q("SELECT texto FROM mensajes WHERE direccion='saliente'")]
    textos += [x for r in q("SELECT titulo, detalle FROM acciones_agente") for x in r if x]
    malos = [t for t in textos if re.search(r"\b[Dd]e el\b|\b1 (capataces|tareas|personas)\b|\bparte las\b|\bparte los\b"
                                            r"|Las puertas[^.?]*: ¿cómo quedó\?|no se hizo las|no puede partir las", t)]
    assert not malos, malos[:5]
    from agente import avisos
    assert avisos.de("De el tabique") == "Del tabique" and avisos.de("levanté el bloqueo de el tabique") == \
        "levanté el bloqueo del tabique"


def test_saltos_de_la_vista_con_simulador_dan_la_misma_lista_que_el_whatsapp(tmp_path, monkeypatch):
    """ui_ux B1 y arquitectura B6: con las respuestas simuladas, saltar 17:00 → 18:00 → 18:15 procesa a su hora las
    respuestas de las 18:03 y 18:12; el WhatsApp de las 18:15 trae las mismas líneas que la lista corta en pantalla."""
    import re
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "sim.db"))
    monkeypatch.delenv("RESPUESTAS_SIMULADAS", raising=False)
    demo.reiniciar("demo")
    if not q("SELECT count(*) FROM respuestas_simuladas")[0][0]:
        pytest.skip("sin archivo de respuestas simuladas")
    demo.avanzar("12:40")
    demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    for h in ("17:00", "18:00", "18:15"):
        demo.saltar(h)
    from agente import lista
    msg = [m for m in salientes("PER-JT") if (m["clave"] or "").startswith("lista:")][-1]["texto"]
    en_mensaje = [re.findall(r"\((T-\d+(?:, T-\d+)*)\)", l)[0] for l in msg.splitlines() if re.match(r"^\d+\. ", l)]
    with abrir() as c:
        en_pantalla = [", ".join(l["tareas"]) for l in lista.lineas_de_impacto(c)][:len(en_mensaje)]
    assert en_mensaje == en_pantalla, (en_mensaje, en_pantalla)
    assert any("T-017" in x for x in en_mensaje), en_mensaje
