"""Ronda 6 · CONSULTAS: los 19 bloqueantes de VERIFICACION_R5 con dueño CONSULTAS. Una prueba (o un grupo
parametrizado) por bloqueante, con los textos exactos de la evidencia.

Dos caminos:
- el guion del martes (sin respuesta del subcontrato, como en la evidencia): 18:15, 19:30, 19:32 (cielos acepta su
  reserva TR-05);
- la semana completa del ensayo (viernes 17:00), corrida en una carpeta temporal: las cifras del pitch.
Cada prueba trabaja sobre una copia de la foto.
"""
import os
import re
import shutil
import sqlite3

import pytest

from agente import demo, textos
from agente.db import abrir

RESPALDOS = ("Eso no lo sé", "No entendí bien esa pregunta", "No te entendí")
PROHIBIDAS = ("360", "entrena el modelo", "no existe nada parecido", "exportación diaria", "En una obra real",
              "persona sin registrar")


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


def _con_entorno(base, funcion):
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES")}
    os.environ.update(OBRA_DB=str(base), IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    try:
        return funcion()
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@pytest.fixture(scope="module")
def fotos(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("fotos_r6")
    base = str(carpeta / "camino.db")

    def camino():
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
    _con_entorno(base, camino)
    return carpeta


@pytest.fixture(scope="module")
def semana_completa(tmp_path_factory):
    """La semana del ensayo, corrida aparte (no toca demo/cifras.json): devuelve la carpeta y sus cifras."""
    carpeta = tmp_path_factory.mktemp("ensayo_r6")
    base = carpeta / "ensayo.db"

    def correr():
        from agente import ensayo
        return ensayo.correr(base, carpeta / "salida")
    cifras = _con_entorno(base, correr)
    _guardar(str(base), carpeta / "viernes.db")
    return carpeta, cifras


@pytest.fixture
def foto(fotos, tmp_path, monkeypatch):
    def cargar(nombre):
        destino = tmp_path / f"{nombre}.db"
        shutil.copy(fotos / f"{nombre}.db", destino)
        monkeypatch.setenv("OBRA_DB", str(destino))
        monkeypatch.setenv("IA_APAGADA", "1")
        return destino
    return cargar


@pytest.fixture
def viernes(semana_completa, tmp_path, monkeypatch):
    carpeta, cifras = semana_completa
    destino = tmp_path / "viernes.db"
    shutil.copy(carpeta / "viernes.db", destino)
    monkeypatch.setenv("OBRA_DB", str(destino))
    monkeypatch.setenv("IA_APAGADA", "1")
    return cifras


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


def _num(x):
    return textos.numero(x)


# ---------------------------------------------------------------- erp_msproject #1: «¿son un agente o solo proponen?»
AGENTE = ["¿son un agente o solo proponen?", "¿eres un agente o solo propones?", "¿eres un agente o un chatbot?",
          "¿solo propones?", "¿tú decides o propones?", "¿tomas decisiones?", "¿quién aprueba los cambios?",
          "si se acepta, ¿dónde se refleja?", "¿mueves las fechas tú?", "¿puedes reprogramar?",
          "¿actúas solo o te tienen que aprobar?", "¿dónde veo el paquete de cambios?",
          "¿la oficina técnica tiene que cargar algo?", "¿qué es el XML?"]


@pytest.mark.parametrize("texto", AGENTE)
def test_erp1_agente_o_solo_propone(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert re.search(r"aprueba una persona con un botón|oficina técnica|ERP|capataz|MS Project", todo), (texto, todo)


def test_erp1_agente_o_propone_trae_la_frase_de_8_y_los_cambios(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿son un agente o solo proponen?")
    assert "hago el trabajo, no solo lo anoto. Pregunto, persigo, escalo y propongo" in todo, todo          # §23.3: sin «Sí»
    assert "la reserva, el capataz; la reprogramación, el jefe de terreno" in todo, todo
    assert "cuatro lugares" in todo and "CP-0003" in todo, todo          # el cambio aceptado, leído de la tabla


@pytest.mark.parametrize("texto", ["¿quién puede aceptar la reserva?", "¿quién aprueba la reserva?",
                                   "¿qué pasa cuando acepto una reserva?"])
def test_erp1_preguntas_de_reserva_no_son_la_orden_de_aceptar(foto, texto):
    foto("t1930")
    with abrir() as c:
        antes = c.execute("SELECT tarea_id, estado FROM propuestas_reserva ORDER BY tarea_id").fetchall()
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "¿Cuál? Hay reserva por decidir" not in todo, todo
    assert "capataz" in todo, todo
    with abrir() as c:
        assert c.execute("SELECT tarea_id, estado FROM propuestas_reserva ORDER BY tarea_id").fetchall() == antes


# ---------------------------------------------------------------- erp #2 / jefe_terreno #2 / adversarial #5 / arquitectura #6
P20_VARIANTES = [
    # dueño
    ("¿de quién es el agente?", "mi dueño es el jefe de terreno"), ("¿quién manda?", "mi dueño es el jefe de terreno"),
    ("¿a quién le reportas?", "mi dueño es el jefe de terreno"),
    ("¿de quién recibes órdenes?", "mi dueño es el jefe de terreno"), ("¿quién te usa?", "mi dueño es el jefe de terreno"),
    # cuándo
    ("¿me vas a escribir de noche?", "Nunca de noche"), ("¿escribes de noche?", "Nunca de noche"),
    ("¿me escribes de noche?", "Nunca de noche"), ("¿trabajas de noche?", "Nunca de noche"),
    ("¿y de noche?", "Nunca de noche"), ("¿a qué hora dejas de escribir?", "Nunca de noche"),
    ("¿cuándo trabaja?", "Nunca de noche"), ("¿a qué hora actúa?", "Nunca de noche"),
    ("¿en qué momento actúas?", "Nunca de noche"), ("¿escribes a las 3 de la mañana?", "Nunca de noche"),
    # hasta dónde
    ("¿hasta dónde puede llegar sola?", "No cambio el programa"), ("¿qué hace solo el agente?", "No cambio el programa"),
    ("¿actúas solo?", "No cambio el programa"), ("¿qué tan autónomo eres?", "No cambio el programa"),
    ("¿qué decides tú?", "No cambio el programa"), ("hasta donde llegas sola", "No cambio el programa"),
    # cómo se corrige
    ("¿cómo aprendes?", "la obra aprende"), ("¿te entrenan?", "la obra aprende"),
    ("¿qué pasa si entiendes mal?", "Confirmo antes de anotar"), ("¿te equivocas?", "Confirmo antes de anotar"),
    ("¿por qué debería confiar en ti?", "Confirmo antes de anotar"),
    # qué necesita
    ("¿qué necesitamos para usarte?", "una carga semanal del programa y la bodega"),
    ("¿necesitan TI?", "los niveles 2 y 3"[0:0] + "Los niveles 2 y 3"),
    ("¿necesitas TI?", "Los niveles 2 y 3"), ("¿Necesitan TI para instalarlo?", "Los niveles 2 y 3"),
    ("¿qué se necesita para usarlo en una empresa?", "una carga semanal del programa y la bodega"),
    ("¿qué necesitan para implementarlo?", "una carga semanal del programa y la bodega"),
    ("¿qué requisitos tienes?", "una carga semanal del programa y la bodega"),
    ("¿qué necesitas?", "una carga semanal del programa y la bodega"),
    ("que necesitas", "una carga semanal del programa y la bodega"),
    ("¿cuánto cuesta?", "US$ 50"),
]


@pytest.mark.parametrize("persona", ["PER-JT", "PER-CAP-TAB"])
@pytest.mark.parametrize("texto,esperado", P20_VARIANTES)
def test_p20_variantes_naturales(foto, persona, texto, esperado):
    foto("t1932")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, (persona, texto, todo)


def test_p20_notas_de_codigos_ti_y_stock(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿y si los códigos no calzan?")
    assert "oficina técnica la confirma una sola vez".lower() in todo.lower() and "Un código nuevo se pregunta una vez" in todo
    todo = preguntar("PER-JT", "¿qué es la homologación?")
    assert "equivalencia por nombre y unidad" in todo, todo
    todo = preguntar("PER-JT", "¿qué pasa si el stock del ERP está malo?")
    assert "24 horas" in todo and "conteo dirigido" in todo and "15 %" in todo, todo


def test_p20_red_final_sobre_el_agente(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿qué opinas tú del fútbol?")
    assert "Sobre mí te puedo contar" in todo and "¿quién es mi dueño?" in todo, todo
    _sin_respaldo(todo, "fútbol")


# ---------------------------------------------------------------- en_vivo_adversarial #6: identidad y estado general
@pytest.mark.parametrize("persona", ["PER-SUB-CAR", "PER-OT", "PER-JT", "PER-BOD"])
@pytest.mark.parametrize("texto", ["¿quién es?", "¿quién es usted?", "¿usted quién es?"])
def test_adv6_quien_es(foto, persona, texto):
    foto("t1815")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    assert "Cancha Lista" in todo and "agente" in todo, todo


@pytest.mark.parametrize("texto", ["¿cómo va la obra?", "¿qué pasó hoy?", "¿cómo está la obra?", "¿cuál es el estado de la obra?",
                                   "¿estamos bien para mañana?", "¿novedades?", "¿algo que deba saber?", "¿cómo terminó el día?",
                                   "¿cómo vamos?", "resumen"])
def test_adv6_estado_general(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JO", texto)
    _sin_respaldo(todo, texto)
    assert "PPC de la semana" in todo and "Mañana" in todo and "Restricciones" in todo, todo


# ---------------------------------------------------------------- adversarial #7 / last_planner #3 / datos #5 / arquitectura #4
@pytest.mark.parametrize("texto", ["¿cuántas horas-hombre protegiste?", "¿cuántas HH protegidas?", "¿cuántas HH salvaste?",
                                   "¿cuántas HH protegiste con reservas?", "¿Cuántas horas protegieron las reservas?",
                                   "¿Cuántas horas de cuadrilla se protegieron?", "¿cuántas horas protegiste esta semana?"])
def test_metricas_hh_protegidas_martes_igual_que_semana(foto, texto):
    foto("t1932")
    from agente import semana
    with abrir() as c:
        h = semana.hh_protegidas(c)
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert f"{h['reservas_aceptadas']} reserva" in todo and f"protegió {_num(h['hh'])} HH" in todo, todo
    assert "en riesgo, " not in todo and "horas-hombre en riesgo, " not in todo, todo


def test_metricas_en_riesgo_es_otra_pregunta(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿cuántas HH en riesgo?")
    assert "en riesgo" in todo and "protegi" not in todo, todo


@pytest.mark.parametrize("persona", ["PER-JT", "PER-JO"])
def test_metricas_del_pitch_el_viernes_igual_que_cifras(viernes, persona):
    h, d = viernes["hh_protegidas"], viernes["hh_destrabadas"]
    k = h["cubrieron_bloqueada"]
    todo = preguntar(persona, "¿cuántas horas-hombre protegiste?")
    assert (f"{h['reservas_aceptadas']} reservas aceptadas; las {k} que cubrieron una tarea bloqueada protegieron "
            f"{_num(h['hh'])} HH") in todo, todo
    todo = preguntar(persona, "¿cuántas horas-hombre destrabaste?")
    assert f"HH destrabadas en la semana: {_num(d['hh'])} HH, de {d['tareas']} tareas" in todo, todo
    for texto in ("¿cuántas reservas se aceptaron?", "¿Cuántas reservas propusiste?", "¿qué reservas aceptaron los capataces?",
                  "¿qué reservas hay?"):
        todo = preguntar(persona, texto)
        _sin_respaldo(todo, texto)
        assert f"Propuse {viernes['reservas']['propuestas']} reservas" in todo, (texto, todo)
        assert f"{viernes['reservas']['aceptadas']} aceptadas" in todo, (texto, todo)


def test_metricas_trazabilidad_no_cumplidas_y_anteriores(viernes):
    todo = preguntar("PER-JT", "¿Qué tareas partieron gracias a una respuesta?")
    _sin_respaldo(todo, "trazabilidad")
    assert "partieron gracias a una respuesta" in todo and "por una reserva" in todo, todo
    todo = preguntar("PER-JT", "¿Qué compromisos no se cumplieron?")
    _sin_respaldo(todo, "no cumplidas")
    assert "No se cumplieron" in todo, todo
    todo = preguntar("PER-JT", "¿Cuál fue el PPC de las semanas anteriores?")
    from agente import semana
    with abrir() as c:
        prev = semana.anteriores(c)
    for x in prev:
        assert f"{x['ppc']} %" in todo, todo


def test_metricas_reserva_de_una_tarea(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿qué reserva tiene T-017?")
    _sin_respaldo(todo, "reserva de T-017")
    assert "TR-05" in todo, todo


# ---------------------------------------------------------------- jefe_terreno #4: después del corte
@pytest.mark.parametrize("texto", ["¿qué hago mañana?", "¿qué está bloqueado?", "¿qué falta?", "¿qué problemas hay?"])
def test_jt4_despues_del_corte_lo_de_manana(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    # R8c: lugar y partida primero, la reserva por su nombre y los códigos al final
    assert "T-020" in todo and "reserva aceptada: el cielo del pasillo del piso 4 (T-017, reserva TR-05)" in todo, todo
    with abrir() as c:
        vencidas = c.execute("SELECT count(*) FROM restricciones WHERE estado='vencida' OR vencida_en IS NOT NULL").fetchone()[0]
    if not vencidas:
        assert "plazo vencido" not in todo, todo
    assert "jueves, la primera mano del dormitorio 301" not in todo.split("Para después")[0], todo


def test_jt4_lista_no_dice_plazo_vencido_de_una_escalada(foto):
    foto("t1932")
    from agente import consultas
    from agente.lista import lineas_de_impacto
    with abrir() as c:
        for l in lineas_de_impacto(c):
            txt = consultas._plazo_linea(c, l, "2026-12-15")
            estados = {c.execute("SELECT estado FROM restricciones WHERE id=?", (i,)).fetchone()[0]
                       for i in l["restricciones"]}
            if "vencida" not in estados:
                assert txt != "plazo vencido", (l["tareas"], estados, txt)


def test_jt4_como_vamos_da_el_ppc(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿cómo vamos?")
    assert "PPC de la semana" in todo[:60] and "en orden de impacto: 1." not in todo, todo          # no el top 3


# ---------------------------------------------------------------- adversarial #8: diálogo de la reserva del capataz
@pytest.mark.parametrize("texto,esperado", [
    # R8 (coordinador): al capataz, sin códigos; la reserva se nombra por su lugar
    ("¿cuál otra hay?", "cielo del pasillo del piso 5"), ("¿qué otras opciones hay?", "cielo del pasillo del piso 5"),
    ("¿hay otra?", "cielo del pasillo del piso 5"),
    ("¿qué pasa si no la acepto?", "queda sin tarea"), ("y si no la tomo qué pasa?", "queda sin tarea"),
    ("¿cuánto demora?", "jornada"), ("cual es la reserva", "cielo del pasillo del piso 4"), ("donde queda el pasillo del piso 4", "piso 4"),
])
def test_adv8_dialogo_de_la_reserva(foto, texto, esperado):
    foto("t1930")
    todo = preguntar("PER-CAP-CIE", texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, (texto, todo)


def test_adv8_que_hago_manana_trae_la_reserva_propuesta(foto):
    foto("t1930")
    todo = preguntar("PER-CAP-CIE", "¿qué hago mañana?")
    assert "cielo del pasillo del piso 4" in todo and "¿la tomas?" in todo and "TR-05" not in todo, todo


# ---------------------------------------------------------------- last_planner #1: la reserva aceptada no «pasa 0 filtros»
@pytest.mark.parametrize("persona,texto", [("PER-CAP-CIE", "¿Por qué esa reserva?"),
                                           ("PER-CAP-CIE", "¿Por qué me propones TR-05?"), ("PER-JT", "¿Por qué TR-05?")])
def test_lp1_reserva_aceptada_con_su_motivo(foto, persona, texto):
    foto("t1932")
    todo = preguntar(persona, texto)
    assert "pasan los filtros 0" not in todo and "pasan 0" not in todo, todo
    assert "porque es de la bolsa de reservas" in todo and "a las 18:00" in todo, todo
    assert ("La aceptaste a las 19:30" if persona == "PER-CAP-CIE" else "La aceptó el capataz de cielos a las 19:30") in todo


# ---------------------------------------------------------------- last_planner #2: «¿por qué no se cumplió X?» y el Pareto
@pytest.mark.parametrize("texto,tarea", [("¿Por qué no se cumplió T-010?", "T-010"),
                                         ("¿Por qué no se cumplió el cielo del estar 302?", "T-004")])
def test_lp2_no_se_cumplio_responde_la_tarea(foto, texto, tarea):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    assert f"({tarea}" in todo and "no se cumplió" in todo and "Causas de no cumplimiento" not in todo, todo


def test_lp2_pareto_con_origen_real_y_empate(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿Cuáles son las causas de no cumplimiento?")
    assert "Cada causa viene del cierre del capataz" not in todo, todo
    assert "la escribió el capataz en su reporte" in todo and "imagen del recinto" in todo, todo
    assert "empatan material y otra" in todo and "La que más pesa es" not in todo, todo
    todo = preguntar("PER-JT", "¿cuál es el PPC?")
    assert "La causa que más se repite es material" not in todo and "empatan material y otra" in todo, todo


def test_lp2_pareto_del_viernes_sigue_la_tarea_previa(viernes):
    todo = preguntar("PER-JT", "¿Cuáles son las causas de no cumplimiento?")
    assert "Siguiendo cada tarea previa hasta su causa" in todo and "De dónde sale cada causa" in todo, todo
    assert "Cada causa viene del cierre del capataz" not in todo, todo


# ---------------------------------------------------------------- last_planner #4: conceptos
@pytest.mark.parametrize("texto,esperado", [
    ("¿Qué es el PPC?", "cumplidos sobre comprometidos"), ("¿Cómo calculas el PPC?", "cumplidos sobre comprometidos"),
    ("¿Las reservas cuentan en el PPC?", "Las reservas de la bolsa no entran al PPC"),
    ("¿Qué es Last Planner?", "Debería"), ("¿Cómo se relaciona con el Last Planner?", "Se hará"),
    ("¿Reemplazas la reunión semanal del Last Planner?", "No reemplazo la reunión semanal"),
    ("¿Es realista subir 20 puntos de PPC en una semana?", "No lo afirmamos"),
    ("¿Por qué el PPC del martes es 71?", "El martes"), ("¿Qué es el lookahead?", "de mañana a 5 días hábiles"),
    ("¿Haces el plan intermedio?", "de mañana a 5 días hábiles"), ("¿Qué es la receta?", "seis variables"),
    ("¿Revisas el clima?", "Koskela"), ("¿Qué significa que una tarea esté liberada?", "Liberada: los seis chequeos"),
    ("¿Qué es una tarea en riesgo?", "En riesgo:"), ("¿Qué revisas en cada tarea?", "seis variables"),
    ("¿Qué es el buffer de Ballard?", "buffer de trabajo ejecutable"),
])
def test_lp4_conceptos(foto, texto, esperado):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, (texto, todo)
    if "subir 20 puntos" not in texto and "71" not in texto and "calculas" not in texto.lower() and "Qué es el PPC" not in texto:
        assert "PPC de la semana hasta ahora" not in todo, (texto, todo)


# ---------------------------------------------------------------- last_planner #5: «¿qué pasó con X?»
@pytest.mark.parametrize("texto,tarea", [("¿Qué pasó con el tabique del dormitorio 302?", "T-010"),
                                         ("¿Qué pasó con T-010?", "T-010"), ("¿Qué pasó con T-004?", "T-004"),
                                         ("¿Qué pasa con el cielo del dormitorio 302?", "302")])
def test_lp5_que_paso_con_una_tarea(foto, texto, tarea):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "Pedidos pendientes" not in todo and "según la carga semanal" not in todo, todo
    assert tarea in todo, todo


# ---------------------------------------------------------------- datos #6 / arquitectura #7: liberadas y «esperando respuesta»
def test_liberada_por_dato_sin_persona_sin_registrar(viernes):
    todo = preguntar("PER-JT", "¿cuántas restricciones liberaste esta semana?")
    assert "persona sin registrar" not in todo and "por el persona" not in todo, todo
    with abrir() as c:
        dato = c.execute("SELECT count(*) FROM restricciones WHERE estado='liberada' AND liberada_como='dato'").fetchone()[0]
    if dato:
        assert "con el dato de bodega" in todo or "con un dato" in todo or "con el dato" in todo, todo


def test_esperando_respuesta_una_sola_definicion(foto):
    foto("t1932")
    abiertas = preguntar("PER-JT", "¿cuántas restricciones hay abiertas?")
    nadie = preguntar("PER-JT", "¿quién no ha respondido?")
    m = re.search(r"(\d+) esperando respuesta", abiertas)
    if "Nadie me debe respuesta" in nadie:
        assert not m, (abiertas, nadie)
    from agente.herramientas import ESPERANDO_SQL
    with abrir() as c:
        n = c.execute(f"""SELECT count(*) FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE r.origen='revision_plan'
                           AND {ESPERANDO_SQL} AND r.estado IN ('abierta','en_seguimiento') AND t.fecha_inicio>'2026-12-15'"""
                      ).fetchone()[0]
    assert (int(m.group(1)) if m else 0) == n, (abiertas, n)
    assert "T-017" in abiertas and "TR-05 aceptada" in abiertas, abiertas


# ---------------------------------------------------------------- arquitectura #5: «¿de dónde sacas los datos?» y el dato viejo
@pytest.mark.parametrize("texto", ["¿de dónde sacas los datos?", "¿de dónde sacas el stock?", "¿de dónde sale el stock?",
                                   "¿cómo sabes cuánto material hay?"])
def test_arq5_de_donde_generico(foto, texto):
    foto("t1815")
    preguntar("PER-JT", "¿qué problemas hay?")          # el mensaje anterior nombra puertas
    todo = preguntar("PER-JT", texto)
    assert not re.match(r"^([^:]{0,30}: )?De ", todo) and "De puerta" not in todo, todo
    assert "una vez por semana" in todo, todo


@pytest.mark.parametrize("texto", ["¿y si el dato semanal está viejo?", "¿qué pasa si el stock está desactualizado?",
                                   "¿el stock está al día?"])
def test_arq5_dato_viejo(foto, texto):
    foto("t1815")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "conteo dirigido" in todo and "18:00" in todo and "8 días" in todo, todo
