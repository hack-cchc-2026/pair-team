"""VERIFICACION_R4, prioridad 0 (el camino de la demo en vivo): el cierre de jornada por WhatsApp.

- jefe_terreno #2: «Corregir» vuelve a preguntar con botones y la respuesta nueva queda registrada.
- jefe_terreno #3 y en vivo #6: una negación o un futuro nunca se leen como «terminado»; «quedó al 50» es 50 %;
  «faltó poquito» no es protocolo; «el baño no» va a la tarea del baño, no a la que se preguntó.
- en vivo #8: la réplica escrita «Quedó en estructura» recibe el acuse de lo que se hizo, no «No te entendí».
"""
import pytest

from agente import cierre, demo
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


def ultimo():
    return q("SELECT max(id) FROM mensajes")[0][0] or ""


def salientes(persona, desde):
    return q("SELECT texto, botones, clave FROM mensajes WHERE persona_id=? AND direccion='saliente' AND id>? ORDER BY id",
             persona, desde)


def cierre_de(persona):
    """Lo del cierre de hoy: lo registrado y lo que espera el «Sí, correcto» (cierre_borrador, §21.1)."""
    d = {t: (res, pct) for t, res, pct in q("SELECT tarea_id, resultado, avance_pct FROM cierre_tarea "
                                             "WHERE persona_id=? AND fecha='2026-12-15'", persona)}
    d.update({t: (res, pct) for t, res, pct in q("SELECT tarea_id, resultado, avance_pct FROM cierre_borrador "
                                                  "WHERE persona_id=? AND fecha='2026-12-15'", persona)})
    return d


# ------------------------------------------------------------------ jefe_terreno #2: «Corregir»
def test_terminada_corregir_vuelve_a_preguntar_y_la_respuesta_nueva_queda(obra):
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-ELE", boton="Terminada")
    assert cierre_de("PER-CAP-ELE")["T-005"] == ("terminada", 100)
    antes = ultimo()
    obra.entrante("PER-CAP-ELE", boton="Corregir")
    nuevos = salientes("PER-CAP-ELE", antes)
    textos_ = " ".join(t for t, _, _ in nuevos)
    assert "queda anotado" not in textos_.lower(), nuevos
    assert "T-005" not in cierre_de("PER-CAP-ELE")                    # se borró lo anotado
    assert any("canalización eléctrica del baño 402" in t and b and "Terminada" in b for t, b, _ in nuevos), nuevos
    # la respuesta nueva llega a su paso y queda registrada
    antes = ultimo()
    obra.entrante("PER-CAP-ELE", "no se hizo, faltó material")
    assert cierre_de("PER-CAP-ELE")["T-005"] == ("no_se_hizo", 0)
    assert any("Entendí" in t and "no se hizo" in t for t, _, _ in salientes("PER-CAP-ELE", antes))
    assert not any("No pude identificar" in t for t, _, _ in salientes("PER-CAP-ELE", antes))


def test_corregir_dos_veces_tambien_pregunta(obra):
    obra.avanzar("17:00")
    for _ in range(2):
        obra.entrante("PER-CAP-ELE", boton="Terminada")
        antes = ultimo()
        obra.entrante("PER-CAP-ELE", boton="Corregir")
        nuevos = salientes("PER-CAP-ELE", antes)
        assert any(b and "Terminada" in b for _, b, _ in nuevos), nuevos
    obra.entrante("PER-CAP-ELE", boton="Avance parcial")
    obra.entrante("PER-CAP-ELE", boton="50 %")
    assert cierre_de("PER-CAP-ELE")["T-005"] == ("parcial", 50)


# ------------------------------------------------------------------ jefe_terreno #3 y en vivo #6: lectura del texto
@pytest.mark.parametrize("texto", ["el baño no, mañana lo terminamos", "el baño quedó pendiente",
                                   "el baño mañana lo terminamos", "el baño no", "solo el dormi, el baño no"])
def test_negacion_o_futuro_del_bano_nunca_es_terminado(obra, texto):
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    hecho = cierre_de("PER-CAP-TAB")
    assert hecho.get("T-009", ("", 0))[0] != "terminada", (texto, hecho)       # T-009: tabique del baño 302
    assert hecho.get("T-008", ("", 0))[0] != "terminada", (texto, hecho)       # se preguntó por el dormitorio 301
    assert "terminada" not in {r for r, _ in hecho.values()}, (texto, hecho)
    nuevos = salientes("PER-CAP-TAB", antes)
    assert any("baño 302" in t and b for t, b, _ in nuevos), nuevos


@pytest.mark.parametrize("texto,esperado", [
    ("quedó al 50", ("parcial", 50)),
    ("el baño quedó al 50", None),               # va al baño 302, no al dormitorio preguntado
])
def test_quedo_al_50_es_parcial(obra, texto, esperado):
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-TAB", texto)
    hecho = cierre_de("PER-CAP-TAB")
    if esperado:
        assert hecho["T-008"] == esperado, hecho
    else:
        assert hecho == {"T-009": ("parcial", 50)}, hecho


@pytest.mark.parametrize("texto", ["nos faltó poquito", "faltó un poquito", "terminamos el tabique pero falta un detalle"])
def test_falto_poquito_es_avance_parcial_y_no_protocolo(obra, texto):
    obra.avanzar("17:00")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    assert cierre.clasificar_causa(texto) != "protocolo"
    assert cierre_de("PER-CAP-TAB") == {}, cierre_de("PER-CAP-TAB")
    assert any("¿Cuánto quedó" in t for t, _, _ in salientes("PER-CAP-TAB", antes))


@pytest.mark.parametrize("texto,resultado", [
    ("el baño no, mañana lo terminamos", "no_terminada"), ("quedó pendiente", "no_terminada"),
    ("mañana lo terminamos", "no_terminada"), ("todavía", "no_terminada"),
    ("quedó al 50", "parcial"), ("al 75", "parcial"), ("nos faltó poquito", "parcial"),
    ("terminado", "terminada"), ("listo", "terminada"), ("no se hizo, faltó material", "no_se_hizo"),
])
def test_resultado_de_texto(texto, resultado):
    r = cierre.resultado_de_texto(texto)
    assert r and r[0] == resultado, (texto, r)


def test_ito_es_palabra_completa():
    assert cierre.clasificar_causa("nos faltó poquito") is None
    assert cierre.clasificar_causa("no vino el ITO a recibir") == "protocolo"


def test_las_respuestas_tras_no_terminada_siguen_el_flujo(obra):
    obra.avanzar("17:00")
    obra.entrante("PER-CAP-TAB", "el baño no, mañana lo terminamos")
    obra.entrante("PER-CAP-TAB", boton="Avance parcial")
    obra.entrante("PER-CAP-TAB", boton="75 %")
    assert cierre_de("PER-CAP-TAB")["T-009"] == ("parcial", 75)


# ------------------------------------------------------------------ en vivo #8: réplica escrita después del cierre
@pytest.mark.parametrize("texto", ["Quedó en estructura", "quedo en estructura", "quedó así no más"])
def test_replica_escrita_recibe_acuse_y_no_repregunta(obra, texto):
    obra.avanzar("17:00")
    for _ in range(3):
        obra.entrante("PER-CAP-TAB", boton="Terminada")
    obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    obra.avanzar("18:00")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    assert q("SELECT estado FROM tareas WHERE id='T-017'")[0][0] == "bloqueada"
    nuevos = salientes("PER-CAP-TAB", antes)
    assert not any("No te entendí" in t for t, _, _ in nuevos), nuevos
    assert any("Anotado" in t and "quedó en estructura" in t for t, _, _ in nuevos), nuevos


# ------------------------------------------------------------------ en vivo #6: la repregunta de las 12:40
@pytest.mark.parametrize("texto,esperado", [
    ("el baño no", None),                         # solo negó: se repregunta, nunca se registra el baño
    ("solo el dormi, el baño no", "T-010"),       # el dormitorio 302, no el baño
    ("baño", "T-009"),
    ("el dormitorio", "T-010"),
])
def test_repregunta_del_302_respeta_la_negacion(obra, texto, esperado):
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    antes = ultimo()
    obra.entrante("PER-CAP-TAB", texto)
    if esperado is not None:              # D1 (ESPEC §20): se registra con el «Sí, correcto»
        assert any(b and "Sí, correcto" in b for _, b, _ in salientes("PER-CAP-TAB", antes))
        obra.entrante("PER-CAP-TAB", boton="Sí, correcto")
    declaradas = {t for (t,) in q("SELECT tarea_id FROM reporte_tarea WHERE tarea_id IN ('T-009','T-010')")}
    if esperado is None:
        assert declaradas == set(), declaradas
        assert any(b and "Baño" in b for _, b, _ in salientes("PER-CAP-TAB", antes))
    else:
        assert declaradas == {esperado}, (texto, declaradas)


# ------------------------------------------------------------------ erp #7: el corte no espera en la cola
def test_el_corte_sale_aunque_haya_otra_pregunta_abierta(obra):
    from agente.herramientas import notificar
    obra.avanzar("12:40")
    obra.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
    obra.avanzar("12:41")
    obra.entrante("PER-CAP-TAB", boton="Dormitorio")
    obra.avanzar("18:00")
    obra.entrante("PER-CAP-TAB", boton="Quedó en estructura")
    obra.avanzar("19:00")
    with abrir() as c:
        notificar("PER-CAP-CIE", "¿Pregunta de prueba?", botones=["Sí", "No"], clave="prueba:abierta", con=c)
    obra.avanzar("19:31")
    filas = q("SELECT canal, fecha_hora FROM mensajes WHERE persona_id='PER-CAP-CIE' AND clave LIKE 'decision_reserva:%'")
    assert filas and all(canal != "cola" for canal, _ in filas), filas
    assert all(f.startswith("2026-12-15 19:3") for _, f in filas), filas


def test_una_pregunta_en_cola_de_un_dia_pasado_no_sale_nunca(obra):
    from agente.herramientas import EN_COLA, liberar_cola
    obra.avanzar("12:40")
    with abrir() as c:
        c.execute("INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, texto, botones, clave, canal) "
                  "VALUES('MSG-9001', ?, 'saliente', 'PER-CAP-CIE', 'Mañana miércoles: te propongo…', '[\"Acepto\"]', "
                  "'decision_reserva:T-017:CP-0001:2026-12-14', 'cola')", (EN_COLA,))
        c.execute("INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, texto, botones, clave, canal) "
                  "VALUES('MSG-9002', ?, 'saliente', 'PER-CAP-CIE', 'Pregunta de hoy', '[\"Sí\"]', "
                  "'revision:2026-12-15:material:2026-12-16', 'cola')", (EN_COLA,))
        salio = liberar_cola("PER-CAP-CIE", con=c)
    assert not q("SELECT 1 FROM mensajes WHERE clave='decision_reserva:T-017:CP-0001:2026-12-14'")
    assert q("SELECT clave FROM mensajes WHERE id=?", salio)[0][0] == "revision:2026-12-15:material:2026-12-16"


# ------------------------------------------------------------------ jefe M9: «Cerrado» solo para el tabique
def test_botones_de_la_pregunta_previa_segun_la_partida(obra):
    from agente import motor
    import json as _json
    obra.avanzar("12:40")
    with abrir() as c:
        filas = c.execute("""SELECT d.tarea_id, d.depende_de, t.partida_id FROM dependencias d JOIN tareas t ON t.id=d.depende_de
                              JOIN partidas p ON p.id=t.partida_id WHERE p.verificable_imagen='si'""").fetchall()
        vistos = set()
        for suc, previa, partida in filas:
            if partida[:3] in vistos:
                continue
            vistos.add(partida[:3])
            motor._preguntar_previa(c, suc, previa, "2026-12-15")
            b = _json.loads(c.execute("SELECT botones FROM mensajes WHERE clave=?", (f"previa:{previa}:{suc}",)).fetchone()[0])
            assert ("Cerrado" in b) == partida.startswith("TAB"), (partida, b)
            assert b[-1] == "No todavía"


# ------------------------------------------------------------------ ui_ux #1: la previa bloqueada es del capataz que espera
def test_restriccion_por_previa_bloqueada_queda_a_cargo_del_capataz_de_la_tarea(obra):
    from agente import motor
    with abrir() as c:
        c.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-010'")
        rev = motor.revisar_recetas(con=c)
    previa = [h for h in rev["restricciones"] if h["tarea_id"] == "T-017" and h["tipo"] == "tarea_previa"]
    assert previa and previa[0]["previa_bloqueada"]
    assert previa[0]["responsable_id"] == "PER-CAP-CIE"          # el de cielos (a quien se avisa), no el de tabiques


# ------------------------------------------------------------------ pedidos de MOTOR-B en rondas.py
def test_reserva_propuesta_y_tarea_movida_por_el_jefe_de_terreno_queda_sin_efecto(obra):
    from agente import cambios, rondas
    with abrir() as c:
        cid = cambios.proponer_reserva(c, "T-017", "TR-05")
        cambio = cambios.reprogramar(c, "T-017", "2026-12-18", "PER-JT")["cambio"]
        cambios.aceptar_cambio(c, cambio, "PER-JT")
        antes = c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""
        r = rondas.responder_reserva(c, "PER-CAP-CIE", {"clave": f"decision_reserva:T-017:{cid if isinstance(cid, str) else '-'}:2026-12-15"},
                                     boton="Acepto la reserva")
        nuevos = c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CIE' AND id>?", (antes,)).fetchall()
        assert r["accion"] == "sin_efecto"
        assert any("Esa reserva quedó sin efecto" in m[0] for m in nuevos)
        assert c.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-18"


def test_prefiero_esperar_dice_cuanto_le_queda_a_la_cuadrilla(obra):
    from agente import rondas
    with abrir() as c:
        antes = c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""
        rondas.rechazar_reserva(c, "T-017", "PER-CAP-CIE")
        al_jt = [m[0] for m in c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-JT' AND id>?", (antes,))]
    assert al_jt and "La cuadrilla queda con 0,47 jornada" in al_jt[0] and "sin tarea" not in al_jt[0]


# ------------------------------------------------------------------ menores R4 en rondas.py
def test_boton_viejo_sobre_reserva_ya_aceptada_no_miente(obra):
    """ui_ux M4: el jefe de terreno aceptó la reserva; el capataz toca después «Prefiero esperar» o «Ver otra»."""
    from agente import cambios, rondas
    with abrir() as c:
        rondas._guardar_propuesta(c, "T-017", "TR-05")
        assert rondas.aceptar_reserva(c, "T-017", "PER-JT")["accion"] != "sin_permiso"
        for boton in ("Prefiero esperar", "Ver otra"):
            antes = c.execute("SELECT max(id) FROM mensajes").fetchone()[0] or ""
            r = rondas.responder_reserva(c, "PER-CAP-CIE", {"clave": "decision_reserva:T-017:-:2026-12-15"}, boton=boton)
            assert r["accion"] == "ya_aceptada", boton
            al_cap = [m[0] for m in c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CIE' AND id>?", (antes,))]
            al_jt = [m[0] for m in c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-JT' AND id>?", (antes,))]
            assert al_cap and "ya quedó aceptada" in al_cap[0] and "No cambié nada" in al_cap[0]
            assert not al_jt                                     # nada de «prefiere no tomar la reserva»
        assert c.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()[0] == "aceptada"


def test_pulgar_arriba_acepta_la_reserva(obra):
    """erp M1 (ESPEC §17.8): 👍 cuenta como sí."""
    from agente import cambios, rondas
    with abrir() as c:
        rondas._guardar_propuesta(c, "T-017", "TR-05")
        r = rondas.responder_reserva(c, "PER-CAP-CIE", {"clave": "decision_reserva:T-017:-:2026-12-15"}, texto="👍")
        assert r["accion"] != "repregunta"
        assert c.execute("SELECT estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()[0] == "aceptada"


def test_sin_permiso_al_bodeguero_no_le_habla_de_su_cuadrilla(obra):
    """erp M3: el bodeguero no tiene cuadrilla."""
    from agente import cambios, rondas
    with abrir() as c:
        cambios.proponer_reserva(c, "T-017", "TR-05")
        r = rondas.aceptar_reserva(c, "T-017", "PER-BOD")
    assert r["accion"] == "sin_permiso" and "tu cuadrilla" not in r["mensaje"] and "No la anoté." in r["mensaje"]
    with abrir() as c:
        r = rondas.aceptar_reserva(c, "T-017", "PER-CAP-PIN")
    assert "Si tu cuadrilla necesita una reserva" in r["mensaje"]


# ------------------------------------------------------------------ pedidos de CONVERSACION (en vivo R4) en seguimiento.py
def _res(c, tarea, tipo):
    return dict(c.execute("SELECT * FROM restricciones WHERE tarea_id=? AND tipo=? ORDER BY id DESC LIMIT 1",
                          (tarea, tipo)).fetchone())


def test_no_se_de_bodega_hoy_manda_sobre_el_no_de_otro_dia(obra):
    """en_vivo M6: bodega dijo «no hay» antes; hoy contesta «No sé». Al jefe de terreno no se le dice que bodega
    «confirma que no hay pedido»."""
    from agente import seguimiento
    obra.saltar("18:00")
    obra.entrante("PER-BOD", "No hay nada pedido.")
    with abrir() as c:
        texto = seguimiento.texto_de_escalamiento(c, _res(c, "T-036", "material"), "no_sabe")
    assert "bodega no sabe si viene algo en camino" in texto and "confirma que no hay pedido" not in texto


@pytest.mark.parametrize("texto, hora", [("llega mañana a las 10", "10:00"), ("sí pero llegan a las 10", "10:00"),
                                         ("sí, se mantiene", "07:15")])
def test_la_hora_que_da_bodega_queda_en_el_pedido(obra, texto, hora):
    """en_vivo B5: «llega mañana a las 10» confirma el pedido y deja la hora; sin hora queda la que tenía."""
    obra.entrante("PER-CAP-CIE", "No partimos el cielo falso del 302: faltó yeso cartón.")
    obra.entrante("PER-CAP-CIE", boton="Sí, correcto")       # D1: el aviso a bodega sale con la confirmación
    antes = ultimo()
    obra.entrante("PER-BOD", texto)
    assert q("SELECT estado, hora_llegada, fecha_llegada FROM pedidos WHERE id='PED-01'") == [("confirmado", hora, "2026-12-16")]
    acuse = [t for t, _, _ in salientes("PER-BOD", antes)]
    assert acuse and "se mantiene el pedido PED-01" in acuse[0]
    assert ("a las 10:00" in acuse[0]) == (hora == "10:00")


@pytest.mark.parametrize("motivo", ["niega", "no_sabe", "sin_respuesta"])
def test_al_jefe_de_terreno_el_subcontrato_va_por_su_rol(obra, motivo):
    """en_vivo M7 / jefe M12: nunca la razón social («… Ltda.»)."""
    from agente import seguimiento
    obra.saltar("18:00")
    with abrir() as c:
        texto = seguimiento.texto_de_escalamiento(c, _res(c, "T-011", "subcontrato"), motivo)
        razon = c.execute("SELECT nombre FROM empresas WHERE tipo='subcontrato'").fetchall()
    assert "subcontrato de carpintería" in texto
    assert not any(n[0] in texto for n in razon) and "Ltda" not in texto


# ------------------------------------------------------------------ PRESENTACION R5: «No vamos»
@pytest.mark.parametrize("persona, tipo, opcion", [
    ("PER-SUB-CAR", "subcontrato", "Tú decides si reprogramas las tareas."),
    ("PER-CAP-CER", "mano_obra", "Tú decides si reasignas a los que van o si reprogramas la tarea.")])
def test_no_vamos_no_ofrece_avisarle_que_no_venga(obra, persona, tipo, opcion):
    """Quien acaba de decir que no viene no se «avisa que no venga»: al jefe de terreno le quedan reprogramar o
    reasignar. Con otros motivos (no respondió, no sabe) la opción sigue."""
    from agente import seguimiento
    obra.saltar("18:00")
    antes = ultimo()
    obra.entrante(persona, "No vamos")
    al_jt = " ".join(t for t, _, _ in salientes("PER-JT", antes))
    assert "no viene" in al_jt or "respondió que no" in al_jt
    assert "avisas que no venga" not in al_jt and opcion in al_jt
    with abrir() as c:
        r = dict(c.execute("SELECT * FROM restricciones WHERE responsable_id=? AND tipo=? ORDER BY id LIMIT 1",
                           (persona, tipo)).fetchone())
        assert "avisas que no venga" in seguimiento.texto_de_escalamiento(c, r, "sin_respuesta")


# ------------------------------------------------------------------ residuales de MOTOR-B
@pytest.mark.parametrize("clave", ["cierre:2026-12-15:T-008:resultado",
                                   "cierre:2026-12-15:T-008:resultado:2026-12-15 17:05:12",
                                   "cierre:2026-12-15:T-008:resultado:2026-12-15 17:05:12:extra:mas"])
def test_boton_de_cierre_con_clave_de_partes_extra(obra, clave):
    """El mismo criterio de rondas.py:306 (bug P0): la clave del botón se lee por posición, traiga las partes que traiga."""
    obra.avanzar("17:00")
    with abrir() as c:
        r = cierre.responder(c, "PER-CAP-TAB", {"clave": clave, "tarea_id": "T-008"}, boton="Terminada")
    assert r and r.get("accion") != "error"
    assert cierre_de("PER-CAP-TAB")["T-008"][0] == "terminada"


def test_lectura_con_clave_de_partes_extra(obra):
    obra.avanzar("17:00")
    for _ in range(3):
        obra.entrante("PER-CAP-TAB", boton="Terminada")
    with abrir() as c:
        r = cierre.responder(c, "PER-CAP-TAB", {"clave": "cierre:2026-12-15:PER-CAP-TAB:lectura:2026-12-15 17:20:01:7"},
                             boton="Sí, correcto")
    assert r["accion"] == "confirmado"
    assert q("SELECT count(*) FROM cierre_tarea WHERE persona_id='PER-CAP-TAB' AND confirmado=1")[0][0] == 3


def test_previa_bloqueada_dice_depende_del(obra):
    from agente import motor
    with abrir() as c:
        c.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-010'")
        det = [h["detalle"] for h in motor.revisar_recetas(con=c)["restricciones"] if h["tipo"] == "tarea_previa"]
    assert det and det[0].startswith("Depende del ") and "de el " not in det[0]


def test_la_reserva_aceptada_se_nombra_una_sola_vez(obra):
    """Si la reserva quedó aceptada en dos cambios (la original y su reprogramación), el plan la nombra una vez."""
    from agente import cambios, rondas
    with abrir() as c:
        rondas._guardar_propuesta(c, "T-017", "TR-05")
        rondas.aceptar_reserva(c, "T-017", "PER-CAP-CIE")
        cid = cambios.reprogramar(c, "T-017", "2026-12-18", "PER-JT")["cambio"]
        cambios.aceptar_cambio(c, cid, "PER-JT")
        fila = dict(c.execute("SELECT * FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'").fetchone())
        fila["id"] = fila["id"] + "B"
        c.execute(f"INSERT INTO cambios_programa({','.join(fila)}) VALUES({','.join('?' * len(fila))})", tuple(fila.values()))
        movidas = rondas._reservas_movidas(c, "PER-CAP-CIE", "2026-12-16", set())
        tareas = [dict(t) for t in c.execute("SELECT t.* FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id "
                                             "WHERE cu.capataz_id='PER-CAP-CIE' AND t.fecha_inicio='2026-12-16'")]
        frases = rondas._frases_del_dia(c, tareas, "Mañana:", "19:30", "2026-12-16", "PER-CAP-CIE")[0]
    assert len(movidas) == 1
    assert sum(f.lower().count("va tu reserva aceptada") for f in frases) == 1, frases


# ================================================================== R6 (VERIFICACION_R5 y decisiones D1–D5)
def test_d4_la_orden_del_jefe_de_terreno_no_se_deshace(obra):
    """ui_ux R5 #2: «libera el tabique del dormitorio 401» a las 18:15; después «Sí, vienen» del subcontrato y «mañana
    no vamos» de cielos. T-023 sigue liberada a las 19:00, a las 19:30 y a las 07:00, y no se vuelve a preguntar."""
    obra.saltar("18:15")
    obra.entrante("PER-JT", "libera el tabique del dormitorio 401")
    assert q("SELECT estado FROM tareas WHERE id='T-023'")[0][0] == "liberada"
    antes = ultimo()
    obra.avanzar("18:30")
    obra.entrante("PER-SUB-CAR", "Sí, vienen")
    obra.entrante("PER-CAP-CIE", "mañana no vamos")
    for hora in ("19:00", "19:30"):
        obra.avanzar(hora)
        assert q("SELECT estado FROM tareas WHERE id='T-023'")[0][0] == "liberada", hora
    assert not q("SELECT id FROM restricciones WHERE tarea_id='T-023' AND estado NOT IN ('liberada','vencida')")
    assert not [t for t, _, _ in salientes("PER-OT", antes) if "dormitorio 401" in t]
    obra.saltar("manana_07:00")
    assert q("SELECT estado FROM tareas WHERE id='T-023'")[0][0] in ("liberada", "en_ejecucion")
