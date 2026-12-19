"""Ronda 5 (ESPEC §19 y verificación R4), parte de MOTOR-B: una reserva aceptada no se traslada al día nuevo, no se
sugiere fecha con la tarea previa abierta, la reserva que quedó sin efecto se dice, la orden de texto del jefe de
terreno, la carga que le queda a la cuadrilla, una sola cifra de reservas aceptadas y la homologación en su mensaje."""
import pytest

from agente import cambios, demo, fuentes, reserva, semana
from agente.db import abrir, avanzar_reloj


@pytest.fixture
def obra(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    with abrir() as c:
        yield c


def _texto(c, mid):
    return c.execute("SELECT texto FROM mensajes WHERE id=?", (mid,)).fetchone()[0]


# ------------------------------------------------------------------ erp_msproject B1
def test_la_reserva_ya_hecha_no_reaparece_cuando_se_reprograma_la_tarea(obra):
    """TR-05 se aceptó para el miércoles 16 y se hizo. El jefe de terreno mueve T-017 al viernes: el aviso dice que ya
    se hizo, la reserva queda en su día y el jueves a las 19:30 no se vuelve a ofrecer TR-05."""
    cambios.aceptar_reserva(obra, "T-017")
    avanzar_reloj("2026-12-16 18:00", obra)
    obra.execute("UPDATE tareas SET estado='cumplida' WHERE id='TR-05'")
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    r = cambios.aceptar_cambio(obra, cid, "PER-JT")
    assert "ya se hizo el miércoles 16: no se traslada" in _texto(obra, r["avisado"])
    cp = obra.execute("SELECT * FROM cambios_programa WHERE origen='reserva' AND tarea_reemplazada='T-017'").fetchone()
    assert reserva.de_su_dia(obra, cp) is False
    assert "T-017" not in reserva._aceptadas(obra)
    assert "T-017" not in reserva._previas_y_rechazos(obra)[0]
    avanzar_reloj("2026-12-17 19:30", obra)
    assert reserva.elegir_reservas(obra, ["T-017"])["T-017"] != "TR-05"
    assert all(k["id"] != "TR-05" for k in reserva.candidatas(obra, "T-017", "2026-12-18"))
    assert semana.hh_protegidas(obra)["reservas_aceptadas"] == 1           # se cuenta una vez, en su día


def test_una_reserva_de_la_bolsa_sin_tarea_reemplazada_siempre_es_de_su_dia(obra):
    assert reserva.de_su_dia(obra, {"tarea_reemplazada": None, "fecha_objetivo": "2026-12-18"}) is True


# ------------------------------------------------------------------ erp_msproject B2
def test_no_se_sugiere_fecha_mientras_la_tarea_previa_siga_abierta(obra):
    """El miércoles a las 18:15, T-010 (previa de T-017, planificada el martes) sigue sin cerrarse: no hay botón de
    fecha; se dice que se espera a que se cierre."""
    avanzar_reloj("2026-12-16 18:15", obra)
    fecha, descartes = cambios.sugerir_fecha(obra, "T-017")
    assert fecha is None and descartes[0].startswith(cambios.PREVIA_ABIERTA) and "(T-010)" in descartes[0]
    texto = cambios.texto_sin_fecha(descartes)
    assert texto.startswith("No sugiero fecha mientras siga abierta su tarea previa") and "T-010" in texto


def test_con_la_previa_sana_la_fecha_sugerida_es_posterior_a_su_termino(obra):
    """Martes 12:35: T-010 está en ejecución, en su día y sin restricción. El jueves no pasa (andamios en fachada);
    se sugiere el viernes 18."""
    fecha, descartes = cambios.sugerir_fecha(obra, "T-017")
    assert fecha == "2026-12-18" and descartes and descartes[0].startswith("jueves: andamio")


def test_previa_bloqueada_tambien_frena_la_sugerencia(obra):
    obra.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-010'")
    assert cambios.sugerir_fecha(obra, "T-017")[0] is None


# ------------------------------------------------------------------ erp_msproject B3
def test_la_reserva_propuesta_queda_sin_efecto_si_el_jefe_de_terreno_mueve_la_tarea(obra):
    cambios.proponer_reserva(obra, "T-017", "TR-05")
    assert cambios.reserva_sin_efecto(obra, "T-017") is None                 # sigue vigente
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar_cambio(obra, cid, "PER-JT")
    texto = cambios.reserva_sin_efecto(obra, "T-017")
    assert texto and "Esa reserva quedó sin efecto: el jefe de terreno movió" in texto
    assert "(T-017) al viernes 18" in texto and "el el" not in texto


def test_una_reserva_ya_aceptada_no_queda_sin_efecto(obra):
    cambios.aceptar_reserva(obra, "T-017")
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar_cambio(obra, cid, "PER-JT")
    assert cambios.reserva_sin_efecto(obra, "T-017") is None


# ------------------------------------------------------------------ erp_msproject #5: orden de texto del JT
def test_mover_por_mensaje_propone_y_el_jefe_de_terreno_aprueba(obra):
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JT")
    assert r["accion"] == "propuesta" and r["clave"] == f"aprobar_cambio:{r['cambio']}"
    assert r["botones"] == cambios.BOTONES_APROBAR and "es el primer día en que pasa la receta" in r["texto"]
    m = obra.execute("SELECT * FROM mensajes WHERE clave=?", (r["clave"],)).fetchone()
    assert m["persona_id"] == "PER-JT"
    a = cambios.responder_aprobacion(obra, "PER-JT", {"clave": r["clave"]}, boton="Aprobar el cambio")
    assert a["accion"] == "aprobado"
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-18"
    otra = cambios.responder_aprobacion(obra, "PER-JT", {"clave": r["clave"]}, texto="sí")
    assert otra["accion"] == "ya_decidido"                                   # no se aplica dos veces


@pytest.mark.parametrize("texto", ["No, déjalo", "no", "mejor no", "ya no, déjalo así"])
def test_mover_por_mensaje_el_jefe_de_terreno_rechaza(obra, texto):
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JT")
    a = cambios.responder_aprobacion(obra, "PER-JT", {"clave": r["clave"]}, texto=texto)
    assert a["accion"] == "rechazado", texto
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-16"


def test_mover_por_mensaje_repregunta_si_no_se_entiende(obra):
    r = cambios.reprogramar_por_mensaje(obra, "T-017", None, "PER-JT")
    assert r["fecha"] == "2026-12-18"                                        # la sugerida
    a = cambios.responder_aprobacion(obra, "PER-JT", {"clave": r["clave"]}, texto="uff, déjame ver")
    assert a["accion"] in ("repregunta", "rechazado")
    a = cambios.responder_aprobacion(obra, "PER-JT", {"clave": r["clave"]}, texto="hmm")
    assert a["accion"] == "repregunta"


def test_mover_por_mensaje_a_un_dia_que_no_pasa_avisa_cual_si(obra):
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-17", "PER-JT")
    assert r["accion"] == "propuesta" and "ese día no pasa la receta; el primero que pasa es el viernes 18" in r["texto"]


def test_mover_por_mensaje_sin_dia_que_pase_no_crea_nada(obra):
    avanzar_reloj("2026-12-16 18:15", obra)
    antes = obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0]
    r = cambios.reprogramar_por_mensaje(obra, "T-017", None, "PER-JT")
    assert r["accion"] == "sin_fecha" and r["cambio"] is None and "No sugiero fecha" in r["texto"]
    assert obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0] == antes


def test_mover_por_mensaje_a_un_domingo_no_se_acepta(obra):
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-20", "PER-JT")
    assert r["accion"] == "fecha_invalida" and r["cambio"] is None


# ------------------------------------------------------------------ jefe_terreno B6
def test_la_cuadrilla_no_queda_sin_tarea_si_le_quedan_otras(obra):
    texto = reserva.texto_carga_que_queda(obra, "T-017")
    assert texto.startswith("La cuadrilla queda con 0,47 jornada mañana miércoles")
    assert "el cielo del dormitorio 301" in texto and "el resto del día lo decides tú" in texto
    assert "sin tarea" not in texto


def test_sin_tarea_solo_si_no_le_queda_nada(obra):
    obra.execute("UPDATE tareas SET estado='bloqueada' WHERE id IN ('T-015','T-016')")
    assert "queda sin tarea mañana" in reserva.texto_carga_que_queda(obra, "T-017")


# ------------------------------------------------------------------ last_planner B2
def test_una_sola_cifra_de_reservas_aceptadas(obra):
    """Las reservas aceptadas son todas (también la de una cuadrilla sin carga); las HH las suman solo las que cubrieron
    una tarea bloqueada."""
    obra.execute("UPDATE tareas SET fecha_inicio='2026-12-17', fecha_fin='2026-12-17' WHERE id='T-034'")
    cie = next(x for x in cambios.proponer_bolsa_sin_carga(obra, "2026-12-18") if x["cuadrilla_id"] == "CUA-CIE")
    m = obra.execute("SELECT clave FROM mensajes WHERE clave LIKE 'bolsa:%' AND persona_id='PER-CAP-CIE'").fetchone()
    cambios.responder_bolsa(obra, "PER-CAP-CIE", {"clave": m[0]}, boton="Sí, la tomo")
    assert "T-017" not in reserva._previas_y_rechazos(obra)[0]
    e = reserva.embudo(obra, "T-017", excluir={v: k for k, v in reserva._previas_y_rechazos(obra)[0].items()})
    assert e["propuesta_id"] != cie["propuesta"]                             # la bolsa ya tomada no se ofrece otra vez
    cambios.aceptar_reserva(obra, "T-030")                                   # pintura: cubre una tarea que no parte
    h = semana.hh_protegidas(obra)
    assert h["reservas_aceptadas"] == 2 and h["cubrieron_bloqueada"] == 1 and h["sin_carga"] == [cie["propuesta"]]
    assert len(h["detalle"]) == h["cubrieron_bloqueada"]


def test_hh_protegidas_vacia_trae_las_mismas_claves(obra):
    h = semana.hh_protegidas(obra)
    assert {"reservas_aceptadas", "cubrieron_bloqueada", "sin_carga", "hh", "detalle"} <= set(h)
    assert h["reservas_aceptadas"] == 0 and h["sin_carga"] == []


# ------------------------------------------------------------------ datos_simulados B4
def test_la_homologacion_pide_su_propio_mensaje():
    """Un «No» escrito por oficina técnica tiene un solo destino: la pregunta del código va en su propio mensaje."""
    import inspect
    assert '"mensaje_propio": True' in inspect.getsource(fuentes.pregunta_homologacion)


# ------------------------------------------------------------------ ESPEC §19
def test_las_bases_semanales_no_hablan_de_exportacion_diaria():
    for texto in list(fuentes.CUANDO.values()) + list(fuentes.SI_NO_LLEGA.values()):
        for prohibido in ("exportación diaria", "corte de datos", "de hoy"):
            assert prohibido not in texto, (prohibido, texto)
    assert set(fuentes.SEMANALES) == {"programa", "stock", "ordenes_compra", "protocolos"} and fuentes.DIAS_VIGENCIA == 8


# ------------------------------------------------------------------ menores de erp_msproject y last_planner
def test_t029_no_recibe_fecha_con_su_previa_t023_pendiente_de_protocolo(obra):
    """last_planner menor 3: T-029 no recibe «Proponer mover al viernes 18» mientras T-023 siga con el protocolo."""
    from agente.db import siguiente_id
    assert obra.execute("SELECT 1 FROM dependencias WHERE tarea_id='T-029' AND depende_de='T-023'").fetchone()
    rid = siguiente_id(obra, "restricciones", "RES-")
    obra.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, responsable_id, estado, creada, actualizada,
                    origen) VALUES(?, 'T-023', 'protocolo', 'Protocolo pendiente', 'PER-OT', 'escalada',
                    '2026-12-15 18:00', '2026-12-15 18:00', 'revision_plan')""", (rid,))
    fecha, descartes = cambios.sugerir_fecha(obra, "T-029")
    assert fecha is None and "(T-023)" in descartes[0]


def test_el_descarte_de_material_nombra_solo_lo_que_no_alcanza():
    """erp menor 5: «látex: pide 1 tineta y quedan 13» no es motivo de descarte."""
    ch = {"filtro": "material", "valor": "látex: pide 1 tineta y quedan 13 después de asignar el plan; pasta muro: pide 18 "
                                         "sacos y quedan 0 después de asignar el plan (no alcanza)"}
    assert cambios._solo_lo_que_falla(ch) == "pasta muro: pide 18 sacos y quedan 0 después de asignar el plan (no alcanza)"


@pytest.mark.parametrize("descarte, dato", [
    ("viernes: pasta muro: pide 18 sacos y quedan 0 después de asignar el plan (no alcanza)", "la llegada del material"),
    ("jueves: protocolo de tabique del 401 sin aprobar", "la aprobación del protocolo"),
    ("jueves: andamio de interior: 0 disponibles el jueves", "que se libere el equipo"),
])
def test_el_ejemplo_del_texto_sin_fecha_es_el_dato_que_falta(descarte, dato):
    texto = cambios.texto_sin_fecha([descarte])
    assert f"Conviene esperar el dato que falta ({dato}" in texto and "por ejemplo, la llegada del pedido" not in texto


def test_el_csv_dice_inicio_y_no_el_nombre_interno(obra):
    """erp menor 6: la columna Campo, para oficina técnica, dice «Inicio» (no «fecha_inicio»)."""
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar_cambio(obra, cid, "PER-JT")
    texto = cambios.exportar_csv(obra).decode("utf-8-sig")
    fila = next(l for l in texto.splitlines() if l.startswith(cid))
    assert ";Inicio;" in fila and "fecha_inicio" not in texto


def test_al_reprogramar_la_persecucion_vuelve_a_partir(obra):
    """erp M1: T-023 tenía su restricción escalada para el miércoles; movida al jueves, vuelve a «en seguimiento»."""
    from agente.db import siguiente_id
    rid = siguiente_id(obra, "restricciones", "RES-")
    obra.execute("""INSERT INTO restricciones(id, tarea_id, tipo, detalle, responsable_id, estado, creada, actualizada,
                    origen) VALUES(?, 'T-023', 'protocolo', 'Protocolo pendiente', 'PER-OT', 'escalada',
                    '2026-12-15 18:00', '2026-12-15 18:00', 'revision_plan')""", (rid,))
    cid = cambios.reprogramar(obra, "T-023", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar_cambio(obra, cid, "PER-JT")
    assert obra.execute("SELECT estado FROM restricciones WHERE id=?", (rid,)).fetchone()[0] == "en_seguimiento"


# ------------------------------------------------------------------ en_vivo_adversarial B1 (P0)
@pytest.fixture
def en_vivo(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo.reiniciar("demo")
    demo.saltar("19:31")
    return demo


def _aceptada_para(tarea):
    with abrir() as c:
        return c.execute("""SELECT tarea_id FROM cambios_programa WHERE origen='reserva' AND estado='aceptado'
                             AND tarea_reemplazada=?""", (tarea,)).fetchone()


@pytest.mark.parametrize("antes", [[{"boton": "Ver otra"}, {"boton": "Ver otra"}], [{"texto": "mmm"}],
                                   [{"boton": "Ver otra"}, {"texto": "a ver"}]])
def test_acepto_la_reserva_despues_de_ver_otra_o_de_una_repregunta(en_vivo, antes):
    """La clave de la repregunta y la de «vuelve a la primera» traen más de 4 partes: «Acepto» no se puede caer."""
    for i, e in enumerate(antes):
        en_vivo.avanzar(f"19:{32 + i}")
        en_vivo.entrante("PER-CAP-PIN", e.get("texto"), e.get("boton"))
    en_vivo.avanzar("19:40")
    en_vivo.entrante("PER-CAP-PIN", boton="Acepto la reserva")
    assert _aceptada_para("T-020")


# ------------------------------------------------------------------ homologación: el «no» se lee primero
@pytest.mark.parametrize("texto, accion", [
    ("No, no es el mismo", "homologacion_rechazada"), ("no es el mismo", "homologacion_rechazada"),
    ("No", "homologacion_rechazada"), ("no.", "homologacion_rechazada"), ("es otro material", "homologacion_rechazada"),
    ("Sí, es el mismo", "homologacion_confirmada"), ("sí", "homologacion_confirmada"),
    ("es el mismo", "homologacion_confirmada"), ("no sé", "repregunta"), ("déjame revisar", "repregunta"),
    ("no sabría decirte", "repregunta"),
])
def test_la_respuesta_a_la_homologacion_lee_el_no_antes_que_el_si(obra, texto, accion):
    """«No, no es el mismo» contiene «es el mismo»: antes se anotaba como sí. La clave de la repregunta trae la hora."""
    for clave in ("homologacion:HOM-028", "homologacion:HOM-028:2026-12-15 18:05"):
        obra.execute("UPDATE homologacion SET estado='propuesta' WHERE id='HOM-028'")
        r = fuentes.responder_homologacion(obra, "PER-OT", {"clave": clave}, texto=texto)
        assert r["accion"] == accion, (texto, clave)


# ------------------------------------------------------------------ Ronda 6 (verificación R5): erp_msproject
def test_el_jefe_de_obra_no_acepta_ni_cambia_reservas(obra):
    """erp R5 #3 (§8, §15.1, §20): la reserva la acepta el capataz (o el jefe de terreno); el jefe de obra no."""
    cid = cambios.proponer_reserva(obra, "T-017", "TR-05")
    with pytest.raises(PermissionError, match="capataz de la cuadrilla o el jefe de terreno"):
        cambios.aceptar(obra, cid, "PER-JO")
    with pytest.raises(PermissionError):
        cambios.aceptar_reserva(obra, "T-017", "PER-JO")
    with pytest.raises(PermissionError):
        cambios.cambiar_reserva(obra, "T-017", "TR-06", "PER-JO")
    assert obra.execute("SELECT estado FROM cambios_programa WHERE id=?", (cid,)).fetchone()[0] == "propuesto"
    assert "jefe_obra" not in cambios.DECIDEN["reserva"]
    cambios.aceptar_cambio(obra, cid, "PER-CAP-CIE")                                     # el capataz sí
    assert obra.execute("SELECT estado FROM cambios_programa WHERE id=?", (cid,)).fetchone()[0] == "aceptado"


def test_el_jefe_de_obra_no_reprograma_por_mensaje(obra):
    antes = obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0]
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JO")
    assert r["accion"] == "sin_permiso" and "lo decide el jefe de terreno" in r["texto"]
    assert obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0] == antes
    p = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JT")
    a = cambios.responder_aprobacion(obra, "PER-JO", {"clave": p["clave"]}, texto="sí")
    assert a["accion"] == "sin_permiso"
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-017'").fetchone()[0] == "2026-12-16"


def test_la_reserva_en_el_dia_nuevo_no_agrega_otro_compromiso_de_la_semana(obra):
    """erp R5 menor 2: T-017 reprogramada dentro de la semana y con reserva en su día nuevo es UN compromiso."""
    semana.sincronizar(obra)
    cid = cambios.reprogramar(obra, "T-017", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar_cambio(obra, cid, "PER-JT")
    cambios.aceptar_reserva(obra, "T-017")
    filas = obra.execute("""SELECT fecha, estado FROM compromisos WHERE tarea_id='T-017' AND origen='plan_semanal'""").fetchall()
    assert len(filas) == 1 and filas[0][0] == "2026-12-16"


def test_el_texto_sin_fecha_cuenta_los_dias_que_reviso_y_no_deja_punto_doble(obra):
    """erp R5 menor 5: «próximos 4 días hábiles» si lista 4 días, y sin «.).»."""
    texto = cambios.texto_sin_fecha(["jueves: a", "viernes: b", "sábado: c", "lunes: d"])
    assert texto.startswith("No hay un día en los próximos 4 días hábiles")
    obra.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-010'")
    r = cambios.reprogramar_por_mensaje(obra, "T-023", "2026-12-18", "PER-JT")
    assert ".)." not in r["texto"]


def test_el_jefe_de_obra_no_acepta_por_la_vista(obra):
    """El botón de la vista (aceptar_cambio → rondas.aceptar_reserva) y el texto «acepto la reserva» del jefe de obra no
    aceptan nada; se le contesta quién decide y no se avisa al jefe de terreno."""
    cid = cambios.proponer_reserva(obra, "T-017", "TR-05")
    r = cambios.aceptar_cambio(obra, cid, "PER-JO")
    assert r.get("accion") == "sin_permiso"
    assert obra.execute("SELECT estado FROM cambios_programa WHERE id=?", (cid,)).fetchone()[0] == "propuesto"
    assert obra.execute("SELECT 1 FROM mensajes WHERE persona_id='PER-JT' AND texto LIKE '%jefe de obra aceptó%'").fetchone() is None


def test_el_jefe_de_obra_no_acepta_por_whatsapp(en_vivo):
    """erp R5 #3 por texto: «acepto la reserva de pintura del estar 302» del jefe de obra no acepta nada y no se le
    avisa al jefe de terreno que el jefe de obra aceptó."""
    en_vivo.avanzar("19:32")
    en_vivo.entrante("PER-JO", "acepto la reserva de pintura del estar 302")
    assert _aceptada_para("T-020") is None
    with abrir() as c:
        assert c.execute("SELECT 1 FROM mensajes WHERE persona_id IN ('PER-JT','PER-CAP-PIN') "
                         "AND texto LIKE '%jefe de obra aceptó%'").fetchone() is None
    en_vivo.entrante("PER-CAP-PIN", boton="Acepto la reserva")                 # el capataz sí
    assert _aceptada_para("T-020")


def test_el_xml_dice_en_la_nota_cual_pasillo_es(obra):
    """erp R5 menor 8: dos tareas con el mismo Name del programa («Pasillo común») se distinguen en la nota."""
    cambios.aceptar_reserva(obra, "T-017")
    xml = cambios.exportar_mspdi(obra).decode("utf-8") if isinstance(cambios.exportar_mspdi(obra), bytes) \
        else cambios.exportar_mspdi(obra)
    assert "Tarea: el cielo del pasillo del piso 4 (TR-05)." in xml


def test_se_puede_mover_contesta_sin_crear_nada(obra):
    """erp R5 menor 1: «¿se puede mover T-017 al jueves?» responde con la receta y no deja propuestas."""
    antes = obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0]
    r = cambios.se_puede_mover(obra, "T-017", "2026-12-17")
    assert r["pasa"] is False and r["texto"].startswith("El jueves 17 no pasa la receta (andamio")
    assert "El primer día en que pasa es el viernes 18" in r["texto"]
    assert cambios.se_puede_mover(obra, "T-017")["texto"].startswith("Sí: el viernes 18")
    assert obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0] == antes


# ------------------------------------------------------------------ Ronda 7 (verificación R7, ESPEC §23.5)
def _xml(c):
    x = cambios.exportar_mspdi(c)
    return x.decode("utf-8") if isinstance(x, bytes) else x


def test_el_jefe_de_terreno_cambia_una_reserva_ya_aceptada_de_la_bolsa(obra):
    """§23.5: TR-05 aceptada por el capataz; el jefe de terreno la cambia por TR-06. TR-05 queda sin efecto y sale del
    plan; una sola reserva por cuadrilla y día; el CSV y el XML traen una sola tarea movida; un solo aviso al capataz."""
    cambios.aceptar_reserva(obra, "T-017")
    o = cambios.opciones_para_cambiar(obra, "T-017")
    assert o["actual"] == "TR-05" and [x["id"] for x in o["opciones"]] == ["TR-06"]
    assert obra.execute("SELECT 1 FROM tareas WHERE id='TR-05'").fetchone()                 # opciones no cambia nada
    r = cambios.cambiar_reserva(obra, "T-017", "TR-06", "PER-JT")
    assert r["accion"] == "cambiada" and r["anterior"] == "TR-05" and "queda sin efecto" in r["texto_jt"]
    filas = obra.execute("""SELECT tarea_id, estado, propuesto_por, nota_decision FROM cambios_programa
                            WHERE origen='reserva' AND tarea_reemplazada='T-017' ORDER BY id""").fetchall()
    assert [(f[0], f[1]) for f in filas] == [("TR-05", "rechazado"), ("TR-06", "aceptado")]
    assert filas[0][3].startswith(cambios.CAMBIADA) and filas[1][2] == "PER-JT"
    assert obra.execute("SELECT 1 FROM tareas WHERE id='TR-05'").fetchone() is None          # volvió a la bolsa
    reservas_del_dia = obra.execute("""SELECT k.tarea_id FROM compromisos k JOIN tareas t ON t.id=k.tarea_id
                                       WHERE k.fecha='2026-12-16' AND t.cuadrilla_id='CUA-CIE'
                                         AND k.origen IN ('reserva','adelantada')""").fetchall()
    assert [x[0] for x in reservas_del_dia] == ["TR-06"]
    csv_ = cambios.exportar_csv(obra).decode("utf-8-sig")
    assert ";TR-06;" in csv_ and ";TR-05;" not in csv_
    xml = _xml(obra)
    assert xml.count("<Task>") == 1 and "TR-06" in xml and "(TR-05)." not in xml.split("Tarea:")[1].split(".")[0]
    avisos_ = obra.execute("SELECT texto FROM mensajes WHERE persona_id='PER-CAP-CIE' AND clave LIKE 'reserva_cambiada:%'").fetchall()
    assert len(avisos_) == 1 and "en lugar del cielo del pasillo del piso 4" in avisos_[0][0]   # sin códigos (MOTOR-A R8)
    assert reserva._aceptadas(obra)["T-017"] == "TR-06"


def test_cambiar_una_adelantada_la_devuelve_a_su_dia(obra):
    """§23.5 con una tarea del plan adelantada (T-035 para T-020): vuelve a su día y a su compromiso."""
    cambios.aceptar_reserva(obra, "T-020")
    antes = obra.execute("SELECT valor_anterior FROM cambios_programa WHERE tarea_id='T-035'").fetchone()[0][:10]
    otra = cambios.opciones_para_cambiar(obra, "T-020")["opciones"][0]["id"]
    cambios.cambiar_reserva(obra, "T-020", otra, "PER-JT")
    assert obra.execute("SELECT fecha_inicio FROM tareas WHERE id='T-035'").fetchone()[0] == antes
    k = obra.execute("SELECT fecha, origen, estado FROM compromisos WHERE tarea_id='T-035' ORDER BY fecha").fetchall()
    assert [tuple(x) for x in k] == [(antes, "plan_semanal", "comprometida")]


def test_cambiar_por_una_que_no_pasa_no_cambia_nada(obra):
    cambios.aceptar_reserva(obra, "T-017")
    with pytest.raises(ValueError, match="no pasa la receta"):
        cambios.cambiar_reserva(obra, "T-017", "TR-01", "PER-JT")                         # TR-01 es de pintura
    assert reserva._aceptadas(obra)["T-017"] == "TR-05"
    assert obra.execute("SELECT 1 FROM tareas WHERE id='TR-05'").fetchone()


def test_cambiar_por_la_misma_no_hace_nada_y_el_capataz_no_puede(obra):
    cambios.aceptar_reserva(obra, "T-017")
    assert cambios.cambiar_reserva(obra, "T-017", "TR-05", "PER-JT")["accion"] == "ya_era_esa"
    with pytest.raises(PermissionError):
        cambios.cambiar_reserva(obra, "T-017", "TR-06", "PER-CAP-CIE")


# ------------------------------------------------------------------ R8: pedidos de STOCK
def test_la_fecha_sugerida_nunca_es_hoy_ni_un_dia_pasado(obra):
    """T-004 era del martes 15 y no partió. El miércoles 16 a las 18:15 no se sugiere el 16 ni antes: el primer
    candidato es el jueves 17, como exige validar_fecha."""
    avanzar_reloj("2026-12-16 18:15", obra)
    obra.execute("DELETE FROM restricciones WHERE tarea_id='T-004'")
    obra.execute("UPDATE tareas SET estado='liberada' WHERE id='T-004'")
    fecha, descartes = cambios.sugerir_fecha(obra, "T-004")
    dias = [d.split(":")[0] for d in descartes if ":" in d and not d.startswith(cambios.PREVIA_ABIERTA)]
    assert (fecha is None or fecha >= "2026-12-17") and "miércoles" not in dias and "martes" not in dias


def test_la_alerta_de_stock_suelta_no_le_pide_contar_a_oficina_tecnica(obra, monkeypatch):
    monkeypatch.setattr(fuentes, "alertas_stock", lambda c: {"alertas": [{"texto": "Pasta muro: el conteo no cuadra."}],
                                                             "destinatarios": ["PER-BOD", "PER-OT"]})
    ids = fuentes.avisar_stock_sospechoso(obra)
    textos_ = {r[0]: r[1] for r in obra.execute(
        f"SELECT persona_id, texto FROM mensajes WHERE id IN ({','.join('?' * len(ids))})", ids)}
    assert "¿Lo puedes contar y me dices cuántos hay?" in textos_["PER-BOD"]
    assert "Le pedí a bodega que lo cuente" in textos_["PER-OT"] and "contar en bodega" not in textos_["PER-OT"]


# ------------------------------------------------------------------ R8: menores de MOTOR-B en VERIFICACION_R7
def test_el_motivo_de_la_reprogramacion_es_para_oficina_tecnica(obra):
    """erp R7 menor 5: sin «Pidió el viernes 18: jefe de terreno», sin «(se pregunta)» ni «Conviene esperar…»."""
    avanzar_reloj("19:33", obra)
    cid = cambios.reprogramar(obra, "T-036", "2026-12-19", "PER-JT")["cambio"]
    motivo = obra.execute("SELECT motivo FROM cambios_programa WHERE id=?", (cid,)).fetchone()[0]
    assert motivo.startswith("El jefe de terreno pidió moverla al sábado 19. Ningún día de los próximos 4 días hábiles "
                             "pasa la receta: sábado: pasta muro")
    assert "Dato que falta: la llegada del material que no alcanza." in motivo
    assert not any(x in motivo for x in ("Pidió el", "se pregunta", "Conviene", "te ", "Te "))
    csv = cambios.exportar_csv(obra, estados=("propuesto",)).decode("utf-8-sig")
    assert "El jefe de terreno pidió moverla al sábado 19" in csv


def test_adelantar_dentro_de_la_semana_no_es_incumplir(obra):
    """last_planner R7 menor 6: martes 19:33, «mueve T-037 al jueves». El jueves se revisa (antes solo se miraba del
    sábado en adelante) y pasa; al aprobarlo, el compromiso del viernes queda «reprogramada» y el del jueves cuenta."""
    avanzar_reloj("19:33", obra)
    assert cambios.se_puede_mover(obra, "T-037", "2026-12-17")["pasa"] is True
    r = cambios.reprogramar_por_mensaje(obra, "T-037", "2026-12-17", "PER-JT", enviar=False)
    assert "ese día pasa la receta; se adelanta" in r["texto"] and "sábado" not in r["texto"]
    cambios.aceptar(obra, r["cambio"], "PER-JT")
    comp = {f["fecha"]: (f["origen"], f["estado"]) for f in obra.execute(
        "SELECT fecha, origen, estado FROM compromisos WHERE tarea_id='T-037'")}
    assert comp == {"2026-12-18": ("plan_semanal", "reprogramada"), "2026-12-17": ("adelantada", "comprometida")}
    avanzar_reloj("2026-12-17 17:30", obra)
    obra.execute("UPDATE tareas SET estado='cumplida' WHERE id='T-037'")
    semana.cerrar_dias(obra)
    p = semana.ppc(obra)
    assert not any(x["tarea_id"] == "T-037" for x in p["no_cumplidas"])


def test_postergar_sigue_siendo_no_cumplido(obra):
    """Mover a un día POSTERIOR sigue dejando el compromiso del día viejo no cumplido (no cambia)."""
    avanzar_reloj("19:33", obra)
    cid = cambios.reprogramar(obra, "T-029", "2026-12-18", "PER-JT")["cambio"]
    cambios.aceptar(obra, cid, "PER-JT")
    f = obra.execute("SELECT estado FROM compromisos WHERE tarea_id='T-029' AND fecha='2026-12-17'").fetchone()
    assert f[0] == "no_cumplida"


def test_una_tarea_sin_compromiso_esta_semana_entra_como_trabajo_de_reserva(obra):
    """last_planner R7 menor 14 (§15.7): si la tarea adelantada no estaba comprometida esta semana, no suma al PPC."""
    obra.execute("DELETE FROM compromisos WHERE tarea_id='T-035'")          # como si fuera de la semana siguiente
    avanzar_reloj("19:31", obra)
    cid = cambios.proponer_reserva(obra, "T-020", "T-035")
    cambios.aceptar(obra, cid, "PER-JT")
    f = obra.execute("SELECT origen FROM compromisos WHERE tarea_id='T-035' AND fecha='2026-12-16'").fetchone()
    assert f[0] == "reserva"


def test_el_mensaje_del_viernes_dice_lo_que_falta_cerrar(obra):
    """last_planner R7 menor 12: el sábado 19 tiene compromisos del plan que todavía no se cierran."""
    avanzar_reloj("2026-12-18 17:05", obra)
    texto = semana.mensaje_viernes(obra)
    sab = [x for x in semana.ppc(obra)["por_dia"] if x["fecha"] == "2026-12-19"][0]["comprometidas"]
    assert sab and f"Faltan {sab} compromisos del sábado 19: se cierran ese día a las 17:00 y no entran en esta cifra." in texto


def test_la_propuesta_de_reprogramar_no_anida_parentesis(obra):
    """arquitectura R7 menor 6: «mueve T-017 al viernes» con su previa abierta salía «(ojo: … (T-010). …)»."""
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JT", enviar=False)
    t = r["texto"]
    profundidad, maxima = 0, 0
    for ch in t:
        profundidad += {"(": 1, ")": -1}.get(ch, 0)
        maxima = max(maxima, profundidad)
    assert maxima <= 1 and ".)." not in t and "Propuse mover el cielo del dormitorio 302 (T-017) al viernes 18" in t


def test_levantar_el_bloqueo_deja_sin_efecto_la_reserva_aceptada(obra):
    """arquitectura R7 menor 4: martes 19:33 el jefe de terreno levanta el bloqueo de T-017, que ya tenía TR-05
    aceptada para el miércoles. La reserva queda sin efecto (no la cuentan las HH ni el paquete), TR-05 vuelve a la
    bolsa y el compromiso de T-017 vuelve a «comprometida»."""
    avanzar_reloj("19:31", obra)
    cambios.aceptar_reserva(obra, "T-017")
    cp = cambios.aceptada_de(obra, "T-017")
    assert cp and cp["tarea_id"] == "TR-05"
    assert semana.hh_protegidas(obra)["reservas_aceptadas"] >= 1
    hh_antes = semana.hh_protegidas(obra)["hh"]
    avanzar_reloj("19:40", obra)
    obra.execute("UPDATE restricciones SET estado='liberada' WHERE tarea_id='T-017'")
    obra.execute("UPDATE tareas SET estado='liberada' WHERE id='T-017'")
    texto = cambios.sin_efecto_por_liberacion(obra, "T-017", "PER-JT")
    assert texto and "queda sin efecto" in texto and "TR-05" in texto and "levantó el bloqueo" not in texto
    f = obra.execute("SELECT estado, nota_decision FROM cambios_programa WHERE id=?", (cp["id"],)).fetchone()
    assert f[0] == "rechazado" and f[1].startswith(cambios.VENCIDA + "ya no hace falta")
    assert obra.execute("SELECT 1 FROM tareas WHERE id='TR-05'").fetchone() is None
    comp = obra.execute("SELECT estado FROM compromisos WHERE tarea_id='T-017' AND fecha='2026-12-16'").fetchone()
    assert comp[0] == "comprometida"
    h = semana.hh_protegidas(obra)
    assert all(d["tarea_bloqueada"] != "T-017" for d in h["detalle"]) and h["hh"] < hh_antes
    assert "TR-05" not in cambios.exportar_csv(obra).decode("utf-8-sig")
    assert cambios.sin_efecto_por_liberacion(obra, "T-017", "PER-JT") is None        # una sola vez


def test_la_reserva_que_ya_partio_no_queda_sin_efecto(obra):
    avanzar_reloj("19:31", obra)
    cambios.aceptar_reserva(obra, "T-017")
    avanzar_reloj("2026-12-16 09:00", obra)
    obra.execute("UPDATE restricciones SET estado='liberada' WHERE tarea_id='T-017'")
    obra.execute("UPDATE tareas SET estado='liberada' WHERE id='T-017'")
    assert cambios.sin_efecto_por_liberacion(obra, "T-017", "PER-JT") is None
    assert cambios.aceptada_de(obra, "T-017") is not None


def test_el_capataz_recibe_un_solo_aviso_con_levanto_el_bloqueo_una_vez(en_vivo):
    """R8b (coordinador): por WhatsApp, «libera el cielo del dormitorio 302» con TR-05 ya aceptada. El capataz de
    cielos recibe UN aviso: «levantó el bloqueo» una sola vez, el día una sola vez y la reserva que quedó sin efecto."""
    with abrir() as c:
        if not cambios.aceptada_de(c, "T-017"):
            cambios.aceptar_reserva(c, "T-017", "PER-CAP-CIE")
        c.execute("UPDATE tareas SET estado='bloqueada' WHERE id='T-017'")      # como la deja la revisión
        n = c.execute("SELECT max(rowid) FROM mensajes").fetchone()[0]
    demo.entrante("PER-JT", "libera el cielo del dormitorio 302")
    with abrir() as c:
        al_capataz = [r[0] for r in c.execute("""SELECT texto FROM mensajes WHERE rowid>? AND persona_id='PER-CAP-CIE'
                                                  AND direccion='saliente'""", (n,))]
        assert len(al_capataz) == 1, al_capataz
        t = al_capataz[0]
        assert t.count("levantó el bloqueo") == 1 and t.count("mañana miércoles") == 1, t
        assert t.count("el cielo del dormitorio 302") == 1, t
        assert "el cielo del pasillo del piso 4" in t and "queda sin efecto" in t, t
        assert cambios.aceptada_de(c, "T-017") is None


# ------------------------------------------------------------------ R9: bloqueantes last_planner de VERIFICACION_R8
def test_dos_reservas_para_la_misma_tarea_y_dia_protegen_una_sola_vez(obra):
    """last_planner R8 #2: «Júntalas» + «Prioriza» deja TR-09 y TR-12 aceptadas para T-023 el mismo día. T-023 solo
    puede perder trabajadores × 8 × sus jornadas (≤ 1): las HH protegidas no pasan de eso."""
    avanzar_reloj("19:31", obra)
    fecha = "2026-12-16"
    for i, rid in enumerate(("TR-09", "TR-12"), start=90):
        r = obra.execute("SELECT * FROM tareas_reserva WHERE id=?", (rid,)).fetchone()
        obra.execute("""INSERT INTO tareas(id, recinto_id, partida_id, cuadrilla_id, cantidad, fecha_inicio, fecha_fin,
                         estado, holgura_dias, sucesoras) VALUES(?,?,?,?,?,?,?,'liberada',14,0)""",
                     (rid, r["recinto_id"], r["partida_id"], r["cuadrilla_id"], r["cantidad"], fecha, fecha))
        obra.execute("""INSERT INTO cambios_programa(id, tarea_id, campo, valor_nuevo, motivo, propuesto_por, propuesto_en,
                         estado, decidido_por, decidido_en, origen, tarea_reemplazada, fecha_objetivo, decide_rol)
                         VALUES(?,?,'alta',?,?,'agente','2026-12-15 19:00','aceptado','PER-JT','2026-12-15 19:05',
                                'reserva','T-023',?,'jefe_terreno')""",
                     (f"CP-00{i}", rid, fecha, f"Júntalas: {rid} por T-023", fecha))
    b = obra.execute("""SELECT t.cantidad, p.rendimiento_dia, cu.trabajadores FROM tareas t JOIN partidas p
                         ON p.id=t.partida_id JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE t.id='T-023'""").fetchone()
    tope = b["trabajadores"] * 8 * min(1.0, b["cantidad"] / b["rendimiento_dia"])
    h = semana.hh_protegidas(obra)
    de_t023 = [d for d in h["detalle"] if d["tarea_bloqueada"] == "T-023" and d["fecha"] == fecha]
    assert len(de_t023) == 2
    assert sum(d["hh"] for d in de_t023) <= round(tope, 1) + 0.05, (de_t023, tope)
    assert "una vez" in h["regla"]


def test_un_avance_parcial_confirmado_no_queda_como_sin_cierre(obra):
    """last_planner R8 #1: el capataz cerró «avance parcial al 50 %» y confirmó, sin causa y sin reporte, restricción
    ni imagen que la expliquen. La causa no puede decir «Sin cierre de jornada»: queda «por confirmar» con su origen."""
    avanzar_reloj("17:30", obra)
    obra.execute("DELETE FROM restricciones WHERE tarea_id='T-008'")
    obra.execute("""INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, hora, confirmado)
                     VALUES('2026-12-15', 'T-008', 'PER-CAP-TAB', 'parcial', 50, '2026-12-15 17:05', 1)""")
    semana.cerrar_dias(obra)
    k = obra.execute("SELECT * FROM compromisos WHERE fecha='2026-12-15' AND tarea_id='T-008'").fetchone()
    assert k["estado"] == "no_cumplida"
    assert k["origen_causa"] == "cierre_sin_causa" and "Sin cierre" not in (k["detalle"] or "")
    assert "avance parcial al 50 %" in k["detalle"]
    p = semana.ppc(obra)
    assert p["causas_sin_confirmar"] == 0 or all(x["tarea_id"] != "T-008" or x["origen_causa"] != "sin_cierre"
                                                 for x in p["no_cumplidas"])
    assert "sin cierre del capataz" not in semana._origenes_txt(p) or p["causas_sin_confirmar"]


def test_un_parcial_con_restriccion_toma_esa_causa_y_dice_el_cierre(obra):
    avanzar_reloj("17:30", obra)
    obra.execute("""INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, hora, confirmado)
                     VALUES('2026-12-15', 'T-010', 'PER-CAP-TAB', 'parcial', 40, '2026-12-15 17:05', 1)""")
    res = semana._resultado(obra, "2026-12-15", "T-010", False)
    assert res[0] == "no_cumplida" and res[4] != "sin_cierre" and "Sin cierre" not in res[2]


def test_el_pedido_del_jefe_de_obra_para_mover_le_llega_al_jefe_de_terreno(obra):
    """arquitectura R8 menor 1: «mueve T-017 al viernes» del jefe de obra no crea propuesta, pero el pedido sí le
    llega al jefe de terreno, con la orden que puede escribir. Lo que se le dice al jefe de obra es lo que pasa."""
    antes = obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0]
    r = cambios.reprogramar_por_mensaje(obra, "T-017", "2026-12-18", "PER-JO")
    assert r["accion"] == "sin_permiso" and "le dejé tu pedido" in r["texto"]
    assert obra.execute("SELECT count(*) FROM cambios_programa").fetchone()[0] == antes
    al_jt = obra.execute("""SELECT texto FROM mensajes WHERE persona_id='PER-JT' AND clave LIKE 'pedido_reprogramar:%'""").fetchall()
    assert len(al_jt) == 1 and "pidió mover" in al_jt[0][0] and "«mueve T-017 al viernes»" in al_jt[0][0]


def test_deshacer_lo_juntado_queda_sin_efecto_y_suelta_el_compromiso(obra):
    """last_planner R8 menor 12 y erp_msproject R8 menor 1: «Júntalas» y después otra decisión. Lo que se había
    juntado sale «sin efecto» (reacomodo, no «cambiada por otra»), y el compromiso de T-023 deja de apuntar al cambio
    retirado (sigue no cumplido: la tarea sigue bloqueada)."""
    avanzar_reloj("19:31", obra)
    fecha = "2026-12-16"
    r = obra.execute("SELECT * FROM tareas_reserva WHERE id='TR-09'").fetchone()
    obra.execute("""INSERT INTO tareas(id, recinto_id, partida_id, cuadrilla_id, cantidad, fecha_inicio, fecha_fin,
                     estado, holgura_dias, sucesoras) VALUES('TR-09',?,?,?,?,?,?,'liberada',14,0)""",
                 (r["recinto_id"], r["partida_id"], r["cuadrilla_id"], r["cantidad"], fecha, fecha))
    obra.execute("""INSERT INTO cambios_programa(id, tarea_id, campo, valor_nuevo, motivo, propuesto_por, propuesto_en,
                     estado, decidido_por, decidido_en, nota_decision, origen, tarea_reemplazada, fecha_objetivo,
                     decide_rol)
                     VALUES('CP-0091','TR-09','alta',?,'Júntalas','agente','2026-12-15 19:00','aceptado','PER-JT',
                            '2026-12-15 19:05','Juntar tareas cortas: decisión del jefe de terreno','reserva','T-023',?,
                            'jefe_terreno')""", (fecha, fecha))
    cambios._compromiso(obra, fecha, "T-023", "plan_semanal", "no_cumplida", "protocolo",
                        "No parte: falta el protocolo. La cuadrilla toma TR-09.", "CP-0091", "PER-JT", "restriccion")
    f = obra.execute("SELECT * FROM cambios_programa WHERE id='CP-0091'").fetchone()
    cambios._retirar_aceptada(obra, f, "PER-JT", "ninguna")
    nota = obra.execute("SELECT estado, nota_decision FROM cambios_programa WHERE id='CP-0091'").fetchone()
    assert nota["estado"] == "rechazado" and nota["nota_decision"].startswith(cambios.VENCIDA)
    assert "reacomodo" in nota["nota_decision"] and not nota["nota_decision"].startswith("Cambiada por")
    k = obra.execute("SELECT * FROM compromisos WHERE fecha=? AND tarea_id='T-023'", (fecha,)).fetchone()
    assert k["estado"] == "no_cumplida" and k["cambio_id"] is None and "TR-09" not in (k["detalle"] or "")
    assert obra.execute("SELECT 1 FROM tareas WHERE id='TR-09'").fetchone() is None


def test_un_parcial_con_causa_por_boton_dice_el_cierre_del_capataz(obra):
    """MOTOR-A R9: el capataz tocó «Material» después de «quedó a la mitad» (sin causa_texto). El detalle del
    registro dice lo que cerró, no «Cierre de jornada: parcial»; el origen es el cierre."""
    avanzar_reloj("17:30", obra)
    obra.execute("""INSERT OR REPLACE INTO cierre_tarea(fecha, tarea_id, persona_id, resultado, avance_pct, causa, hora,
                     confirmado) VALUES('2026-12-15', 'T-009', 'PER-CAP-TAB', 'parcial', 50, 'material',
                     '2026-12-15 17:05', 1)""")
    res = semana._resultado(obra, "2026-12-15", "T-009", False)
    assert res[0] == "no_cumplida" and res[1] == "material" and res[4] == "cierre"
    assert res[2] == "Cierre del capataz: avance parcial al 50 % (causa: material)"
