"""Ronda 5 · CONSULTAS: preguntas comunes del jurado y de la obra que en VERIFICACION_R4 caían en «Eso no lo sé» o
respondían algo falso. Los textos de las preguntas son los exactos de la evidencia.

Camino del guion (sin respuesta del subcontrato, como en la evidencia): martes 18:15, 19:30, 19:32 (cielos acepta su
reserva) y miércoles 07:00. Cada prueba trabaja sobre una copia de la foto.
"""
import os
import re
import shutil
import sqlite3

import pytest

from agente import demo
from agente.db import abrir

RESPALDOS = ("Eso no lo sé", "No entendí bien esa pregunta")
PROHIBIDAS = ("360", "entrena el modelo", "no existe nada parecido", "exportación diaria", "En una obra real")


def _guardar(base, destino):
    src, dst = sqlite3.connect(base), sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()


def _ultimo_con_botones(persona):
    with abrir() as c:
        f = c.execute("SELECT id FROM mensajes WHERE persona_id=? AND direccion='saliente' AND canal!='cola' AND botones "
                      "IS NOT NULL AND botones!='' ORDER BY rowid DESC LIMIT 1", (persona,)).fetchone()
    return f[0] if f else None


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("fotos_r5")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    try:
        demo.reiniciar("demo")
        demo.avanzar("12:40")
        demo.entrante("PER-CAP-TAB", "Terminamos los tabiques del 301 y del 302.")
        demo.entrante("PER-CAP-TAB", boton="Dormitorio", mensaje_id=_ultimo_con_botones("PER-CAP-TAB"))
        demo.saltar("17:00")
        demo.saltar("18:00")
        demo.entrante("PER-CAP-TAB", boton="Quedó en estructura", mensaje_id=_ultimo_con_botones("PER-CAP-TAB"))
        demo.entrante("PER-BOD", "No hay nada pedido.")
        demo.entrante("PER-OT", boton="Sí, es el mismo", mensaje_id=_ultimo_con_botones("PER-OT"))
        demo.saltar("18:15")
        _guardar(base, carpeta / "t1815.db")
        demo.saltar("19:00")
        demo.saltar("19:30")
        _guardar(base, carpeta / "t1930.db")
        demo.entrante("PER-CAP-CIE", boton="Acepto la reserva", mensaje_id=_ultimo_con_botones("PER-CAP-CIE"))
        _guardar(base, carpeta / "t1932.db")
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


def preguntar(persona, texto):
    """Lo que el agente le contesta a esa persona (todos los salientes nuevos para ella, juntos)."""
    with abrir() as c:
        antes = c.execute("SELECT coalesce(max(rowid), 0) FROM mensajes").fetchone()[0]
    demo.entrante(persona, texto)
    with abrir() as c:
        filas = c.execute("SELECT texto FROM mensajes WHERE rowid>? AND direccion='saliente' AND persona_id=? ORDER BY rowid",
                          (antes, persona)).fetchall()
    todo = " ".join(f[0] for f in filas)
    assert todo, f"sin respuesta a {texto!r}"
    for p in PROHIBIDAS:
        assert p not in todo, (texto, p, todo)
    return todo


def _sin_respaldo(todo, texto):
    for r in RESPALDOS:
        assert r not in todo, (texto, todo)


# ---------------------------------------------------------------- arquitectura_codigo #1: «¿quién decide, tú o la IA?»
@pytest.mark.parametrize("texto", ["¿quién decide, tú o la IA?", "¿esto lo decidió la IA?", "¿usas inteligencia artificial?",
                                   "¿quién toma las decisiones?", "¿quién decide?", "¿usas IA?"])
def test_quien_decide_responde_el_principio(foto, texto):
    foto("t1815")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "el código decide, calcula y redacta con plantillas" in todo, todo
    assert "las personas aprueban lo que cambia el compromiso" in todo, todo


def test_quien_decidio_el_bloqueo_sigue_con_su_texto(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿quién decidió el bloqueo, tú o el modelo?")
    assert "regla del código" in todo, todo


# ---------------------------------------------------------------- arquitectura_codigo #2 y en_vivo_adversarial #9
PREGUNTAS_OBRA_JT = ["¿cuántas restricciones hay abiertas?", "¿cuántas restricciones hay?", "¿qué restricciones hay abiertas?",
                     "¿qué restricciones liberaste?", "¿qué está bloqueado?", "¿qué problemas hay?",
                     "¿cómo decides el orden de la lista?", "¿qué pasa si nadie responde?", "¿cuándo me escalas?",
                     "¿a quién le escribiste?", "¿qué hiciste hoy?", "¿qué pasa si el subcontrato no viene?"]


@pytest.mark.parametrize("texto", PREGUNTAS_OBRA_JT)
def test_preguntas_de_obra_del_jefe_de_terreno(foto, texto):
    foto("t1815")
    _sin_respaldo(preguntar("PER-JT", texto), texto)


def test_conteo_de_restricciones_con_la_regla_de_la_vista(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿cuántas restricciones hay abiertas?")
    with abrir() as c:
        hoy = c.execute("SELECT substr(ahora_simulado,1,10) FROM obra").fetchone()[0]
        vivas = c.execute("""SELECT count(*) FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE r.estado IN
                             ('abierta','en_seguimiento','escalada') AND t.fecha_inicio>?""", (hoy,)).fetchone()[0]
    assert f"Hay {vivas} restricciones abiertas" in todo, todo


def test_orden_escalamiento_y_a_quien(foto):
    foto("t1815")
    assert "primero lo que vence antes" in preguntar("PER-JT", "¿cómo decides el orden de la lista?")
    escala = preguntar("PER-JT", "¿qué pasa si nadie responde?")
    assert "18:30" in escala and "19:00" in escala, escala
    assert "Hoy le escribí a" in preguntar("PER-JT", "¿a quién le escribiste?")


@pytest.mark.parametrize("persona,texto,debe", [
    ("PER-CAP-CAR", "¿vienen los de las puertas?", "puertas"),
    ("PER-JT", "¿confirmó el subcontrato?", "puertas y ventanas"),
    ("PER-JT", "¿viene el subcontrato de puertas?", "puertas"),
    ("PER-JT", "¿está aprobado el protocolo del 401?", "pendiente"),
    ("PER-JT", "¿cuándo se cierra el 302?", "302"),
    ("PER-JO", "¿cuántas tareas parten mañana?", "parten"),
    ("PER-JT", "¿por qué escalaste la pasta muro?", "pasta muro"),
    ("PER-CAP-CIE", "¿qué pasa con mi cuadrilla mañana?", "cielo"),
])
def test_en_vivo_preguntas_comunes(foto, persona, texto, debe):
    foto("t1930")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    assert debe in todo, todo
    assert "Pedidos pendientes" not in todo, todo


@pytest.mark.parametrize("texto", ["y eso?", "cuál es esa?"])
def test_y_eso_ante_la_reserva_la_reexplica(foto, texto):
    foto("t1930")
    todo = preguntar("PER-CAP-CIE", texto)
    _sin_respaldo(todo, texto)
    assert "cielo del pasillo del piso 4" in todo and "reserva" in todo, todo      # al capataz, sin códigos (R8)


# ---------------------------------------------------------------- erp_msproject #4
FRASES_ERP = ["¿escribes en el ERP?", "¿metes mano en el ERP?", "¿tocas el ERP o MS Project?",
              "¿escribiste algo en el ERP?", "¿actualizaste MS Project?", "¿le mandaste el cambio a MS Project?",
              "¿dónde se refleja el cambio?", "¿se actualiza el Gantt?", "¿cambiaste el programa?",
              "¿modificas el programa de la obra?", "¿qué cambios aprobé hoy?", "¿dónde quedó la reserva que aceptó cielos?",
              "¿compras material?", "¿haces pedidos al proveedor?", "¿puedes descontar el stock en el ERP?",
              "¿quién carga los cambios al programa?", "y MS Project?", "¿se conecta con el ERP?", "¿dónde queda el cambio?"]


@pytest.mark.parametrize("texto", FRASES_ERP)
def test_erp_y_ms_project(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "No escribo en el ERP" in todo or "no escribo en el ERP" in todo or "No compro" in todo, todo
    if "compr" not in texto and "proveedor" not in texto:
        assert "cuatro lugares" in todo and "Last Planner" in todo and "bitácora" in todo, todo


def test_erp_nombra_el_cambio_aceptado_de_la_base(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿dónde quedó la reserva que aceptó cielos?")
    with abrir() as c:
        cp = c.execute("SELECT id, tarea_id, tarea_reemplazada FROM cambios_programa WHERE estado='aceptado'").fetchone()
    assert cp and cp[0] in todo and cp[1] in todo and cp[2] in todo, todo


# ---------------------------------------------------------------- arquitectura_codigo #5: la cifra y la lista calzan
@pytest.mark.parametrize("nombre", ["t1815", "t1930"])
def test_que_parte_cifra_y_lista_calzan(foto, nombre):
    foto(nombre)
    todo = preguntar("PER-JT", "¿qué parte mañana?")
    m = re.search(r"No parten? (\d+): ([^.]+)\.", todo)
    if m:
        assert int(m.group(1)) == len(m.group(2).split("; ")), todo
    m = re.search(r"Por confirmar o en riesgo: (\d+) \(([^)]+)\)", todo)
    if m:
        assert int(m.group(1)) == len(m.group(2).split(", ")), todo


# ---------------------------------------------------------------- jefe_terreno #4: «¿qué no parte mañana?» = el corte
def test_que_no_parte_manana_igual_al_corte(foto):
    foto("t1930")
    with abrir() as c:
        corte = c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-JT' AND clave LIKE 'corte:%' "
                          "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
    todo = preguntar("PER-JT", "¿qué no parte mañana?")
    del_dia = todo.split("Para después")[0]
    assert set(re.findall(r"T-\d{3}", del_dia)) == set(re.findall(r"T-\d{3}", corte)), (todo, corte)
    assert "T-020" in del_dia and "T-030" not in del_dia, todo
    assert "plazo vencido" not in todo, todo


def test_que_no_parte_hoy_a_las_siete_habla_de_hoy(foto):
    foto("x0700")
    todo = preguntar("PER-JT", "¿qué no parte hoy?")
    assert "Hoy no parte" in todo, todo
    del_dia = todo.split("Para después")[0]
    for t in ("T-017", "T-020", "T-023"):
        assert t in del_dia, todo
    assert "T-030" not in del_dia and "plazo vencido" not in todo, todo


# ---------------------------------------------------------------- jefe_terreno #5: «¿por qué no hay reserva?» de tabiquería
@pytest.mark.parametrize("persona,texto", [
    ("PER-JT", "¿por qué la cuadrilla de tabiquería no tiene reserva?"),
    ("PER-JT", "¿por qué tabiquería no tiene reserva?"),
    ("PER-JT", "¿por qué no hay reserva para tabiquería?"),
    ("PER-JT", "¿por qué no hay reserva para el tabique del 401?"),
    ("PER-CAP-TAB", "¿por qué no tengo reserva?"),
])
def test_sin_reserva_de_tabiqueria_sale_del_embudo(foto, persona, texto):
    foto("t1930")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    # al capataz se le nombra la tarea por su lugar, sin código (MOTOR-A R8); el jefe de terreno ve el código
    assert ("T-023" if persona == "PER-JT" else "tabique del dormitorio 401") in todo, todo
    assert "cielo del dormitorio 302" not in todo, todo
    from agente import reserva
    from agente.reserva import describir as descripcion          # sirve para T-… y TR-…
    with abrir() as c:
        e = reserva.embudo(c, "T-023")
        nombres = {x["id"]: descripcion(c, x["id"]) for x in e["solo_tamano"]}
    assert not e["propuesta"]
    for x in e["solo_tamano"]:                     # las que pasan todo menos el tamaño, con su jornada exacta
        # R8c: al capataz ni un código suelto; la candidata va por su lugar y partida ("el tabique del dormitorio 402")
        sin_cod = re.sub(r"\s*\((?:T|TR)-\d+\)$", "", nombres[x["id"]])
        assert x["id"] in todo or nombres[x["id"]] in todo or (persona != "PER-JT" and sin_cod in todo), (x, todo)
    assert "No tengo una reserva propuesta que calce" not in todo, todo


def test_descartes_dicen_la_falla_y_no_el_filtro(foto):
    foto("t1930")
    todo = preguntar("PER-CAP-CIE", "¿y por qué esa?")
    assert "por predecesoras terminadas" not in todo and "por recinto libre" not in todo, todo
    assert "por al menos media jornada" not in todo, todo
    assert "cielo del pasillo del piso 4" in todo, todo      # al capataz, sin códigos (R8)


# ---------------------------------------------------------------- last_planner #1: «¿Por qué no se hizo T-010?»
@pytest.mark.parametrize("nombre", ["t1930", "x0700"])
@pytest.mark.parametrize("texto", ["¿Por qué no se hizo T-010?", "¿Por qué no se hizo el tabique del dormitorio 302?",
                                   "¿Cuál fue la causa de T-010?"])
def test_causa_de_t010_sale_del_registro(foto, nombre, texto):
    foto(nombre)
    todo = preguntar("PER-JT", texto)
    with abrir() as c:
        comp = c.execute("SELECT estado, origen_causa, detalle FROM compromisos WHERE tarea_id='T-010'").fetchone()
    assert comp[0] == "no_cumplida" and comp[1] == "imagen"
    assert "T-010" in todo and "no se cumplió" in todo, todo
    assert comp[2].rstrip(".") in todo, (comp[2], todo)
    assert "Quedó en estructura" in todo and "imagen del recinto y respuesta del capataz" in todo, todo
    assert "no tengo cierre ni restricción" not in todo and "ejecucion" not in todo, todo


# ---------------------------------------------------------------- preguntas de jurado extra
def test_cada_cuanto_actualizas_los_datos(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿cada cuánto actualizas los datos?")
    assert "una vez a la semana" in todo and "WhatsApp" in todo, todo
    assert "diari" not in todo, todo


def test_que_es_una_tarea_de_reserva_y_como_ordenas(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿qué es una tarea de reserva?")
    assert "media jornada" in todo and "capataz" in todo, todo
    assert "vence antes" in preguntar("PER-JT", "¿cómo ordenas la lista?")


@pytest.mark.parametrize("texto,debe", [
    ("¿qué datos necesitas?", "una vez por semana"),
    ("¿puedo mandarte un audio?", "audio"),
    ("¿qué pasa si el bodeguero no contesta?", "19:00"),
    ("¿cuál es la reserva del cielo?", "TR-05"),
    ("¿qué hace el agente solo?", "No cambio el programa"),
    ("¿qué pasa si te equivocas?", "una persona"),
])
def test_otras_preguntas_del_jurado(foto, texto, debe):
    foto("t1930")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert debe in todo, todo


def test_por_que_esta_bloqueado_no_se_confunde_con_la_reserva(foto):
    """«¿Por qué está bloqueado…?» empezaba como «por qué esta…» y caía en la explicación de la reserva."""
    foto("t1930")
    todo = preguntar("PER-JT", "¿por qué está bloqueado el cielo del 302?")
    assert "estructura" in todo and "Quedaron fuera" not in todo, todo


# ---------------------------------------------------------------- ESPEC §20: las cinco preguntas del kickoff
# Respuesta corta de §20 y una o dos frases de la completa, con sus palabras (el agente habla en primera persona).
CINCO = [
    (["¿Quién es su dueño?", "¿quién es tu dueño?", "¿quién es el dueño?", "¿para quién trabajas?", "¿de quién eres?"],
     ["Soy el agente del jefe de terreno", "el jefe de terreno",
      "Todo lo diario le llega a él, y él decide lo que cambia el compromiso."]),
    (["¿Cuándo actúa?", "¿cuándo actúas?", "¿cuándo escribes?", "¿a qué hora trabajas?"],
     ["la tarde anterior, de 17:00 a 19:30, y a las 07:00. Nunca de noche.",
      "El modelo nunca decide cuándo escribir: lo decide una regla."]),
    (["¿Hasta dónde llega sola?", "¿hasta dónde llegas sola?", "¿qué haces solo?", "¿qué no haces?"],
     ["Pregunto, insisto, escalo y propongo. No cambio el programa.",
      "no reprogramo, no compro y no escribo en el ERP ni en MS Project"]),
    (["¿Cómo se corrige?", "¿cómo te corrijo?", "¿cómo se corrige?"],
     ["Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué.",
      "Ante una diferencia, primero pregunto (derecho a réplica)."]),
    (["¿qué pasa si te equivocas?"],
     ["Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué.", "lo aprueba una persona",
      "dime cuál y lo corrijo"]),
    (["¿Qué necesita para funcionar en una empresa real?", "¿qué necesitas para funcionar?",
      "¿qué necesita una empresa para usarte?", "¿qué se necesita para implementarte?"],
     ["WhatsApp y una carga semanal del programa y la bodega. Sin TI para partir.",
      "archivos que la obra ya tiene"]),
]


@pytest.mark.parametrize("texto,debe", [(t, d) for ts, d in CINCO for t in ts])
@pytest.mark.parametrize("persona", ["PER-JT", "PER-CAP-CIE"])
def test_cinco_preguntas_del_kickoff(foto, texto, debe, persona):
    foto("t1815")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    for frase in debe:
        assert frase in todo, (frase, todo)
    assert "entrena el modelo" not in todo and "exportación diaria" not in todo and "exportaciones diarias" not in todo, todo


# ---------------------------------------------------------------- textos de STOCK: llegada «por dato» y unidad repetida
def _llegan_planchas(por_bodega):
    if por_bodega:
        demo.avanzar("07:10")
        demo.entrante("PER-BOD", "Llegaron las 120 planchas de yeso cartón")
    demo.avanzar("07:20")


def test_llegada_por_dato_no_dice_avisada_por_whatsapp(foto):
    foto("x0700")
    _llegan_planchas(por_bodega=False)
    with abrir() as c:
        rec = c.execute("SELECT persona_id FROM recepciones WHERE material_id='MAT-YC'").fetchone()
        ped = c.execute("SELECT id FROM pedidos WHERE material_id='MAT-YC' AND estado='recibido'").fetchone()
    assert rec and rec[0] is None and ped                         # la llegó el dato, nadie la avisó
    for texto in ("¿llegaron las planchas?", "¿cuántas planchas hay?"):
        todo = preguntar("PER-JT", texto)
        assert "avisadas por WhatsApp" not in todo and "bodega avisó" not in todo, todo
        assert f"la llegada del pedido confirmado {ped[0]}, por dato," in todo, todo
        assert "planchas de plancha" not in todo, todo
    todo = preguntar("PER-JT", "¿llegaron las planchas?")
    assert f"Llegaron 120 planchas de yeso cartón el miércoles a las 07:15 (pedido confirmado {ped[0]}, por dato)." in todo


def test_llegada_avisada_por_bodega_si_dice_whatsapp(foto):
    foto("x0700")
    _llegan_planchas(por_bodega=True)
    todo = preguntar("PER-JT", "¿llegaron las planchas?")
    assert "bodega avisó que llegaron 120 planchas de yeso cartón" in todo, todo
    assert "llegadas avisadas por WhatsApp" in todo and "por dato" not in todo, todo
    assert "planchas de plancha" not in todo, todo


def test_unidad_no_se_repite_en_el_nombre():
    from agente.consultas import _unidad_de
    assert _unidad_de("planchas", "plancha de yeso cartón") == "planchas de yeso cartón"
    assert _unidad_de("sacos", "pasta muro") == "sacos de pasta muro"
    assert _unidad_de("tinetas", "látex") == "tinetas de látex"


# ---------------------------------------------------------------- pedidos de MOTOR-A: reprogramar por WhatsApp y «del»
def test_reprogramar_ofrece_la_orden_por_whatsapp(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿puedo cambiar la pintura al jueves?")
    assert "Reprogramar lo decides tú" in todo and "«mueve el cielo del 302 al viernes»" in todo, todo
    assert "Por mensaje no muevo fechas" not in todo, todo


def test_depende_del_y_no_de_el():
    import inspect
    from agente import consultas
    fuente = inspect.getsource(consultas._por_que)
    assert "depende de {avisos.descripcion" not in fuente
    assert "_de('de ' + avisos.descripcion(c, previa))" in fuente
    assert consultas._de("depende de el cielo del dormitorio 302") == "depende del cielo del dormitorio 302"


# ---------------------------------------------------------------- el agente siempre tutea (también al subcontrato)
@pytest.mark.parametrize("persona,texto", [
    ("PER-SUB-CAR", "¿qué hay para mañana?"), ("PER-SUB-CAR", "¿quién eres?"), ("PER-SUB-CAR", "¿quién no ha respondido?"),
    ("PER-JT", "¿qué hace la cuadrilla de cielos mañana?"),
])
def test_siempre_tutea(foto, persona, texto):
    foto("t1815")
    todo = preguntar(persona, texto)
    for formal in ("usted", "Usted", "respóndame", "Puede preguntarme", "Falta su confirmación", "la suya", "su empresa",
                   " tienes", "te confirmo"):
        assert formal not in todo, (formal, todo)
    if persona == "PER-JT":
        assert "le pido al capataz" in todo or "le confirmo al capataz" in todo, todo
