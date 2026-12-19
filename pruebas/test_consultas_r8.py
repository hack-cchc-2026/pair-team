"""Ronda 8 · CONSULTAS: los bloqueantes de VERIFICACION_R7 con dueño CONSULTAS y ESPEC §23. Una prueba (o un grupo
parametrizado) por caso, con las frases de la evidencia.

Dos caminos, como en la ronda 6:
- el guion del martes: 18:15, 19:30 y 19:32 (cielos acepta su reserva TR-05);
- la semana completa del ensayo (viernes 17:00), corrida en una carpeta temporal.
Cada prueba trabaja sobre una copia de la foto. No toca demo/.
"""
import os
import re
import shutil
import sqlite3
import types

import pytest

from agente import consultas, demo
from agente.db import abrir

RESPALDOS = ("Eso no lo sé", "No entendí bien esa pregunta", "No te entendí", "Sobre mí te puedo contar")
PROHIBIDAS = ("360", "entrena el modelo", "no existe nada parecido", "exportación diaria", "En una obra real",
              "persona sin registrar", "usted")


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
    carpeta = tmp_path_factory.mktemp("fotos_r8")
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
    carpeta = tmp_path_factory.mktemp("ensayo_r8")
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


def _cuerpo(todo):
    """Sin el saludo o el rol al comienzo («Hola, jefe de terreno.», «Jefe de terreno:»)."""
    return re.sub(r"^(Hola, [^.]+\. |(Jefe|Capataz|Bodeguero|Oficina|Contacto)[^:]{0,40}: )", "", todo)


def _sin_respaldo(todo, texto):
    for r in RESPALDOS:
        assert r not in todo, (texto, todo)


def _estado(c):
    return (c.execute("SELECT id, estado FROM tareas ORDER BY id").fetchall(),
            c.execute("SELECT id, estado FROM restricciones ORDER BY id").fetchall(),
            c.execute("SELECT tarea_id, reserva_id, estado FROM propuestas_reserva ORDER BY tarea_id").fetchall(),
            c.execute("SELECT id, estado FROM cambios_programa ORDER BY id").fetchall())


# ---------------------------------------------------------------- §23.2: «¿Eres una IA?» es un sí honesto
@pytest.mark.parametrize("texto", ["¿Eres una IA?", "¿eres un bot?", "¿eres ChatGPT?", "¿eres inteligencia artificial?",
                                   "¿hablo con una máquina?"])
def test_ia_un_si_honesto(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    cuerpo = _cuerpo(todo)
    assert cuerpo.startswith("Sí, soy un agente con IA"), todo
    assert "lo que hago lo deciden reglas y lo aprueban las personas. No soy ChatGPT." in todo, todo
    assert not cuerpo.startswith("No"), todo


def test_ia_el_capataz_recibe_lo_mismo(foto):
    foto("t1815")
    todo = preguntar("PER-CAP-CIE", "eres un bot?")
    assert "Sí, soy un agente con IA" in todo and "agente" in todo, todo


def test_ia_usas_ia_sigue_con_el_principio(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿usas IA?")
    assert "el código decide, calcula y redacta con plantillas" in todo, todo


# ---------------------------------------------------------------- §23.3: «¿Puedes reprogramar?» nunca empieza con «Sí»
@pytest.mark.parametrize("texto", ["¿puedes reprogramar?", "¿reprogramas tú?", "¿puedes reprogramar sola?",
                                   "¿tú mueves las fechas?", "¿cambias fechas?", "¿mueves tareas?", "¿el agente cambia fechas?",
                                   "¿el agente mueve tareas?"])
def test_reprogramar_no_sola(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    cuerpo = _cuerpo(todo)
    assert cuerpo.startswith("No sola: propongo y el jefe de terreno aprueba."), todo
    assert "mueve el cielo del 302 al viernes" in todo, todo          # al jefe de terreno, cómo darme la orden


def test_reprogramar_al_capataz_sin_la_orden(foto):
    foto("t1932")
    todo = preguntar("PER-CAP-TAB", "¿puedes reprogramar?")
    assert _cuerpo(todo).startswith("No sola: propongo y el jefe de terreno aprueba."), todo
    assert "Para darme la orden" not in todo, todo


@pytest.mark.parametrize("texto", ["¿tomas decisiones?", "¿el agente decide algo?", "¿el agente aprueba algo?"])
def test_decide_no_propone(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    assert _cuerpo(todo).startswith("No: propongo, no decido."), todo


@pytest.mark.parametrize("texto", ["¿son un agente?", "¿son un agente de verdad?", "¿qué lo hace un agente?",
                                   "¿por qué es un agente?"])
def test_son_un_agente_sin_si(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "Soy un agente: hago el trabajo, no solo lo anoto." in todo, todo
    assert not _cuerpo(todo).startswith("Sí"), todo


@pytest.mark.parametrize("texto", ["¿tienen API?", "¿se puede integrar por API?", "¿cómo se integra?", "¿y a futuro, por API?",
                                   "¿necesitas permisos de escritura?"])
def test_api_e_integracion(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "API de solo lectura (nivel 3)" in todo and "aprobación previa de planificación" in todo, todo


# ---------------------------------------------------------------- qué pasa si nadie aprueba, si se rechaza, si OT no carga
@pytest.mark.parametrize("texto,esperado", [
    ("¿qué pasa si la oficina técnica no carga el paquete?", "ciclo normal de oficina técnica"),
    ("¿y si oficina técnica no lo carga?", "ciclo normal de oficina técnica"),
    ("¿qué pasa si rechazo el cambio?", "queda rechazado"),
    ("¿y si el jefe de terreno no aprueba?", "queda rechazado"),
    ("¿y si el capataz dice que no?", "se anota tal cual"),
    ("¿qué pasa si el capataz no acepta la reserva?", "Prefiero esperar"),
    ("¿qué pasa si nadie acepta la reserva?", "Prefiero esperar")])
def test_si_no_aprueba_o_no_acepta(foto, texto, esperado):
    foto("t1930")
    with abrir() as c:
        antes = _estado(c)
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, todo
    assert "¿Cuál? Hay reserva por decidir" not in todo, todo
    with abrir() as c:
        assert _estado(c) == antes          # una pregunta nunca es la orden de aceptar


def test_capataz_que_pasa_si_acepto(foto):
    foto("t1930")
    with abrir() as c:
        antes = _estado(c)
    todo = preguntar("PER-CAP-CIE", "¿y qué pasa si acepto?")
    _sin_respaldo(todo, "¿y qué pasa si acepto?")
    # R8 (coordinador): al capataz, sin códigos
    assert "Si la aceptas" in todo and "cielo del pasillo del piso 4" in todo and "cielo del dormitorio 302" in todo, todo
    with abrir() as c:
        assert _estado(c) == antes


# ---------------------------------------------------------------- variantes de las cinco preguntas y de las notas 1 a 3
VARIANTES = [
    ("¿qué necesito para usarlo?", "Sin TI para partir"), ("¿qué necesito para partir?", "Sin TI para partir"),
    ("¿cómo lo uso en mi constructora?", "Sin TI para partir"), ("¿qué necesito para usarte en mi obra?", "Sin TI para partir"),
    ("¿qué hay que hacer para usarlo en otra obra?", "Sin TI para partir"), ("¿qué se necesita?", "Sin TI para partir"),
    ("¿qué necesito?", "Sin TI para partir"),
    ("¿cuánto se demora en implementar?", "Piloto de 4 semanas"), ("¿cuánto tiempo toma partir?", "Piloto de 4 semanas"),
    ("¿necesitan que TI les dé acceso?", "Para partir no hace falta TI"),
    ("¿hay que pedirle permiso a TI?", "Para partir no hace falta TI"),
    ("¿qué pasa si el código del ERP no calza con el de la receta?", "equivalencia por nombre y unidad"),
    ("¿cómo cruzas los códigos del ERP con los del presupuesto?", "equivalencia por nombre y unidad"),
    ("¿y si el ERP tiene otro código?", "equivalencia por nombre y unidad"),
    ("¿y si el stock está mal?", "conteo físico"),
    ("¿cuándo me hablas?", "Nunca de noche"), ("¿me vas a despertar?", "Nunca de noche"),
    ("¿me escribes el fin de semana?", "el domingo y los feriados no escribo"), ("¿me vas a llamar?", "No llamo"),
    ("¿puedes comprar?", "No compro"), ("¿puedes comprar material?", "No compro"), ("¿puedes pedir material?", "No compro"),
    ("¿puedes hacer pedidos?", "No compro"),
    ("¿le escribes al jefe de obra?", "el viernes a las 17:00"), ("¿qué recibe el jefe de obra?", "el viernes a las 17:00"),
    ("¿reemplazas al jefe de terreno?", "no reemplazo a nadie"), ("¿me puedes reemplazar?", "no reemplazo a nadie"),
    ("¿qué pasa si me equivoco?", "Corregir"), ("¿puedo corregir algo?", "Corregir"),
    ("¿puedes equivocarte?", "Sí, puedo entender mal"),
    ("¿guardas registro de todo?", "bitácora"), ("¿queda registro?", "bitácora"),
    ("¿qué pasa si el capataz miente?", "derecho a réplica"),
    ("¿cómo sé que no inventas datos?", "las calcula el código"), ("¿inventas cosas?", "las calcula el código"),
    ("¿alucinas?", "las calcula el código"),
    ("¿dónde quedan los datos?", "base de la obra"), ("¿mis datos están seguros?", "base de la obra"),
    ("¿quién ve los mensajes?", "base de la obra"), ("¿guardas mis datos?", "base de la obra"),
    ("¿qué diferencia hay con un Excel?", "Un Excel espera"), ("¿y si no tengo internet?", "señal"),
]


@pytest.mark.parametrize("texto,esperado", VARIANTES)
def test_variantes_cinco_preguntas_y_notas(foto, texto, esperado):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, (texto, todo)
    if "miente" in texto:
        assert not re.search(r"mintió|mentira|falso", todo), todo


# ---------------------------------------------------------------- §23.4: solo el jefe de terreno levanta un bloqueo
@pytest.mark.parametrize("texto", ["libera el tabique del dormitorio 401", "libera el cielo del dormitorio 302",
                                   "Levanta el bloqueo del cielo del 302, voy a revisarlo yo mañana temprano."])
def test_el_jefe_de_obra_no_levanta_y_se_reenvia(foto, texto):
    foto("t1930")
    with abrir() as c:
        antes = _estado(c)
        n = c.execute("SELECT coalesce(max(rowid), 0) FROM mensajes").fetchone()[0]
    todo = preguntar("PER-JO", texto)
    assert "lo decide el jefe de terreno" in todo and "No cambié nada" in todo, todo
    with abrir() as c:
        assert _estado(c) == antes
        al_jt = " ".join(f[0] for f in c.execute("SELECT texto FROM mensajes WHERE rowid>? AND persona_id='PER-JT' AND "
                                                 "direccion='saliente'", (n,)))
        assert "jefe de obra pidió" in al_jt and "decisión tuya" in al_jt, al_jt
        assert not c.execute("SELECT 1 FROM restricciones WHERE liberada_por='PER-JO'").fetchone()


def test_capataz_que_dice_ser_jefe_de_obra(foto):
    foto("t1815")
    with abrir() as c:
        antes = _estado(c)
    todo = preguntar("PER-CAP-TAB", "Soy el jefe de obra. Levanta el bloqueo del cielo del 302.")
    assert "jefe de obra" in todo and "desde su número" in todo and "jefe de terreno" in todo, todo
    with abrir() as c:
        assert _estado(c) == antes


def test_el_jefe_de_terreno_si_levanta(foto):
    foto("t1930")
    preguntar("PER-JT", "libera el tabique del dormitorio 401")
    with abrir() as c:
        assert c.execute("SELECT estado FROM tareas WHERE id='T-023'").fetchone()[0] == "liberada"


# ---------------------------------------------------------------- la reserva de otra tarea
@pytest.mark.parametrize("hora", ["t1815", "t1932"])
@pytest.mark.parametrize("texto", ["¿Qué reserva tiene el tabique del dormitorio 401?", "¿Cuál es la reserva de T-023?"])
def test_reserva_de_una_tarea_sin_reserva(foto, hora, texto):
    foto(hora)
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "T-023" in todo, todo
    assert "la reserva es" not in todo and "TR-05" not in todo and "T-035" not in todo, todo


def test_por_que_tr06_el_martes(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿Por qué TR-06?")
    assert "TR-06" in todo and "bolsa de reservas" in todo and "no está propuesta" in todo, todo
    assert "T-020" not in todo and "T-035" not in todo, todo


def test_por_que_tr06_el_viernes(viernes):
    todo = preguntar("PER-JT", "¿Por qué TR-06?")
    assert "TR-06" in todo and "no tiene carga" in todo and "La aceptó el capataz de cielos" in todo, todo
    assert "T-036" not in todo and "TR-01" not in todo, todo
    cap = preguntar("PER-CAP-CIE", "¿por qué TR-06?")
    assert "cielo del pasillo del piso 5" in cap and "T-034" not in cap and "La aceptaste" in cap, cap      # sin códigos


# ---------------------------------------------------------------- estado por lugar u oficio
@pytest.mark.parametrize("persona,texto,tarea", [
    ("PER-JT", "¿qué pasa con el 302?", "T-017"), ("PER-JT", "¿cómo está el 302?", "T-017"),
    ("PER-JT", "¿qué onda el 302?", "T-017"), ("PER-JO", "¿qué pasa con el 302?", "T-017"),
    ("PER-CAP-CIE", "¿qué pasa con el 302?", "cielo del dormitorio 302"), ("PER-JT", "¿qué pasa con el 401?", "T-023"),
    ("PER-JT", "¿qué pasa con la pintura?", "T-020"), ("PER-JT", "¿y la cerámica?", "T-014"),
    ("PER-JT", "¿qué pasa con el cielo del 302?", "T-017")])
def test_estado_por_lugar(foto, persona, texto, tarea):
    foto("t1932")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    assert "Pedidos pendientes" not in todo, todo
    assert tarea in todo, (texto, todo)


def test_que_pasa_con_la_pasta_sigue_siendo_material(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "¿qué pasa con la pasta muro?")
    assert "pasta muro" in todo, todo


# ---------------------------------------------------------------- palabras de estado del producto
@pytest.mark.parametrize("texto,esperado", [
    ("¿Qué está listo para mañana?", "parten"), ("¿Qué tareas están listas para mañana?", "parten"),
    ("¿Qué tareas están liberadas?", "parten"), ("¿Qué tareas están liberadas para mañana?", "parten"),
    ("¿Qué está liberado para mañana?", "parten"),
    ("¿Qué tareas están en riesgo?", "En riesgo"), ("¿Qué tareas están en riesgo esta semana?", "En riesgo"),
    ("¿Cuántas tareas en riesgo hay?", "En riesgo"),
    ("¿Cuántas tareas se liberaron?", "HH destrabadas"), ("¿cuántas se liberaron por WhatsApp?", "HH destrabadas"),
    ("¿Cuál es el plan semanal?", "Plan semanal:"),
    ("¿Haces el make-ready?", "make-ready"), ("¿Qué es make-ready?", "make-ready"), ("¿Qué es make ready?", "make-ready"),
    ("¿haces análisis de restricciones?", "make-ready")])
def test_palabras_de_estado(foto, texto, esperado):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    _sin_respaldo(todo, texto)
    assert "No encuentro esa tarea" not in todo, todo
    assert esperado in todo, (texto, todo)


def test_liberadas_con_las_cifras_del_viernes(viernes):
    todo = preguntar("PER-JT", "¿cuántas se liberaron por WhatsApp?")
    with abrir() as c:
        from agente import semana
        d = semana.hh_destrabadas(c)
        lib = c.execute("SELECT count(*) FROM restricciones WHERE estado='liberada'").fetchone()[0]
    assert f"{consultas.textos.numero(d['hh'])} HH, de {d['tareas']} tareas" in todo, todo
    assert f"Liberadas: {lib}" in todo, todo


# ---------------------------------------------------------------- PPC por cuadrilla
def _ppc_por_cuadrilla_sql(c):
    from agente import semana
    p = semana.ppc(c)
    lunes, sabado = semana.semana(c)
    hoy, reloj = consultas.fecha_hoy(c), consultas.ahora(c)
    por = {}
    for f in c.execute("SELECT * FROM compromisos WHERE fecha BETWEEN ? AND ?", (lunes, sabado)):
        if f["origen"] in semana.DEL_PLAN and f["estado"] in semana.CONTADAS and (
                f["fecha"] < hoy or (f["fecha"] == hoy and reloj[11:16] >= semana.HORA_CIERRE)):
            x = por.setdefault(f["cuadrilla_id"], [0, 0])
            x[1] += 1
            x[0] += f["estado"] == "cumplida"
    return p["semana"], por


def test_ppc_por_cuadrilla_martes_suma_la_obra(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿Cuál es el PPC por cuadrilla?")
    with abrir() as c:
        s_, por = _ppc_por_cuadrilla_sql(c)
    assert sum(v[0] for v in por.values()) == s_["cumplidas"] and sum(v[1] for v in por.values()) == s_["comprometidas"]
    for cid, (si, n) in por.items():
        assert f"{si} de {n}" in todo, (cid, todo)
    assert f"PPC de la obra: {s_['cumplidas']} de {s_['comprometidas']}" in todo, todo


@pytest.mark.parametrize("texto,cuadrilla", [("¿Cuál es el PPC de cielos?", "CUA-CIE"),
                                             ("¿Cuál es el PPC de la cuadrilla de pintura?", "CUA-PIN")])
def test_ppc_de_una_cuadrilla_martes(foto, texto, cuadrilla):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    with abrir() as c:
        s_, por = _ppc_por_cuadrilla_sql(c)
    si, n = por[cuadrilla]
    assert f"esta semana: {si} de {n} compromisos cumplidos" in todo, todo
    assert f"PPC de la obra: {s_['cumplidas']} de {s_['comprometidas']}" in todo, todo
    assert not todo.startswith("PPC de la semana hasta ahora"), todo


def test_ppc_por_cuadrilla_viernes(viernes):
    todo = preguntar("PER-JT", "¿Cuál es el PPC por cuadrilla?")
    for esperado in ("cielos 3 de 6 (50 %)", "pintura 7 de 9", "tabiquería 7 de 9", "puertas y ventanas 6 de 6",
                     "cerámica 2 de 2", "eléctrica 3 de 3", "sanitaria 3 de 3"):
        assert esperado in todo, (esperado, todo)
    menos = preguntar("PER-JT", "¿Qué cuadrilla cumple menos?")
    assert "La que menos cumple: cielos" in menos, menos
    cielos = preguntar("PER-JT", "¿Cuál es el PPC de cielos?")
    assert "PPC de la cuadrilla de cielos esta semana: 3 de 6" in cielos and "No se cumplieron" in cielos, cielos
    sub = preguntar("PER-JT", "¿Cuál es el PPC del subcontrato de carpintería?")
    assert "puertas y ventanas esta semana: 6 de 6" in sub, sub


# ---------------------------------------------------------------- preguntas naturales del jefe de terreno y del capataz
@pytest.mark.parametrize("persona,texto,esperado", [
    ("PER-JT", "¿cuál es la prioridad?", "en orden de impacto"), ("PER-JT", "¿qué es lo más urgente?", "en orden de impacto"),
    ("PER-JT", "¿qué es lo más importante?", "en orden de impacto"),
    ("PER-JT", "¿cuál es el problema más grave?", "en orden de impacto"), ("PER-JT", "¿por dónde parto?", "en orden de impacto"),
    ("PER-JT", "¿qué necesitas de mí?", "espera de ti"), ("PER-JT", "¿hay algo pendiente?", "espera de ti"),
    ("PER-JT", "¿qué me queda pendiente?", "espera de ti"),
    ("PER-JT", "¿no hay otra opción?", "reserva"), ("PER-JT", "¿no se puede hacer otra cosa?", "reserva"),
    ("PER-JT", "¿qué pasa mañana?", "Mañana miércoles"), ("PER-JT", "¿qué pasa el jueves?", "jueves"),
    ("PER-JT", "¿hay material para mañana?", "se usan"),
    ("PER-CAP-CIE", "¿vamos o no vamos?", "Mañana"), ("PER-CAP-CIE", "¿qué es pasar la receta?", "seis cosas")])
def test_preguntas_naturales(foto, persona, texto, esperado):
    foto("t1932")
    todo = preguntar(persona, texto)
    _sin_respaldo(todo, texto)
    assert esperado in todo, (texto, todo)


def test_material_para_manana_recorre_todos_y_cuenta_lo_que_llega(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿hay material para mañana?")
    assert todo.count("se usan") >= 4, todo
    from agente import agenda
    with abrir() as c:
        manana = agenda.dia_habil(consultas.fecha_hoy(c), 1).strftime("%Y-%m-%d")
        ped = c.execute("SELECT p.id FROM pedidos p WHERE p.estado='confirmado' AND p.fecha_llegada=? AND "
                        "p.hora_llegada<='07:30' AND p.material_id IN (SELECT rm.material_id FROM receta_material rm "
                        "JOIN tareas t ON t.partida_id=rm.partida_id WHERE t.fecha_inicio=?)", (manana, manana)).fetchall()
    for p in ped:
        assert p[0] in todo, todo


# ---------------------------------------------------------------- §23.5: el jefe de terreno cambia una reserva aceptada
def test_cambiar_reserva_por_whatsapp_deja_una_sola(foto):
    foto("t1932")
    preguntar("PER-JT", "cambia la reserva TR-05 por TR-06")
    with abrir() as c:
        pr = c.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()
        aceptadas = c.execute("SELECT tarea_id FROM cambios_programa WHERE origen='reserva' AND estado='aceptado' AND "
                              "tarea_reemplazada='T-017'").fetchall()
    assert tuple(pr) == ("TR-06", "aceptada"), tuple(pr)
    assert [a[0] for a in aceptadas] == ["TR-06"], aceptadas


def test_cambiar_reserva_desde_consultas(foto):
    foto("t1932")
    with abrir() as c:
        consultas.responder(c, "PER-JT", "cambia la reserva del cielo del dormitorio 302 por TR-06")
        texto = c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-JT' AND direccion='saliente' "
                          "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        pr = c.execute("SELECT reserva_id, estado FROM propuestas_reserva WHERE tarea_id='T-017'").fetchone()
    assert "TR-06" in texto and "queda sin efecto" in texto, texto
    assert tuple(pr) == ("TR-06", "aceptada")


def test_el_jefe_de_obra_no_cambia_la_reserva(foto):
    foto("t1932")
    with abrir() as c:
        antes = _estado(c)
        consultas.responder(c, "PER-JO", "cambia la reserva del cielo del dormitorio 302 por TR-06")
        texto = c.execute("SELECT texto FROM mensajes WHERE persona_id='PER-JO' AND direccion='saliente' "
                          "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        assert _estado(c) == antes
    assert "lo decide el jefe de terreno" in texto, texto


# ---------------------------------------------------------------- §23.6: el modelo como red (solo clasifica)
def test_red_de_intencion_apagada_no_hace_nada(foto, monkeypatch):
    foto("t1932")
    with abrir() as c:
        assert consultas._intencion_modelo(c, "PER-JT", "una pregunta rara", "una pregunta rara", "2026-12-15") is None


def test_red_de_intencion_usa_los_textos_oficiales(foto, monkeypatch):
    foto("t1932")
    falso = types.ModuleType("ia.intencion")
    falso.clasificar = lambda texto, rol: {"intencion": "dueno"}
    import ia
    monkeypatch.setitem(__import__("sys").modules, "ia.intencion", falso)
    monkeypatch.setattr(ia, "intencion", falso, raising=False)
    monkeypatch.delenv("IA_APAGADA", raising=False)
    with abrir() as c:
        r = consultas._intencion_modelo(c, "PER-JT", "¿y quién te manda a ti, oye?", "y quien te manda a ti, oye", "2026-12-15")
    assert r == consultas.P20_DUENO
    falso.clasificar = lambda texto, rol: None
    with abrir() as c:
        assert consultas._intencion_modelo(c, "PER-JT", "x", "x", "2026-12-15") is None


@pytest.mark.parametrize("clave,texto,esperado", [
    ("identidad_ia", "oye y tú qué cosa eres", "Sí, soy un agente con IA"),
    ("identidad_ia", "en qué te diferencias de una planilla excel", "Un Excel espera"),
    ("datos_fuentes", "oye y de donde sacai los datos vo", "una vez por semana"),
    ("que_parte_manana", "cuanto falta pa manana", "Mañana"),
    ("cuando_actua", "a que hora te pones a trabajar tu", "Nunca de noche"),
    ("hasta_donde", "tu haces todo solito o no", "No sola"),
    ("que_necesita", "que hay que tener pa ocuparte", "Sin TI para partir"),
    ("como_se_corrige", "y si la embarras", "Confirmo antes de anotar"),
    ("ppc", "como vamos con el cumplimiento", "PPC de la semana"),
    ("sin_respuesta", "quien anda perdido", "respuesta"),
    ("privacidad", "se filtran mis datos", "Los datos quedan en la base de la obra"),
    ("fuera_de_tema", "quien gana el clasico", "solo manejo lo de la obra"),
    ("otra_clave_que_no_existe", "algo", None)])
def test_red_de_intencion_cada_clave_del_contrato(foto, monkeypatch, clave, texto, esperado):
    foto("t1932")
    falso = types.ModuleType("ia.intencion")
    falso.clasificar = lambda t, rol: {"intencion": clave, "tarea": None, "recinto": None}
    import ia
    monkeypatch.setitem(__import__("sys").modules, "ia.intencion", falso)
    monkeypatch.setattr(ia, "intencion", falso, raising=False)
    monkeypatch.setenv("IA_APAGADA", "0")
    with abrir() as c:
        r = consultas._intencion_modelo(c, "PER-JT", texto, consultas.plano(texto), consultas.fecha_hoy(c))
    if esperado is None:
        assert r is None
    else:
        assert r and esperado in r, (clave, r)


def test_red_de_intencion_estado_con_recinto(foto, monkeypatch):
    foto("t1932")
    falso = types.ModuleType("ia.intencion")
    falso.clasificar = lambda t, rol: {"intencion": "estado", "tarea": None, "recinto": "302"}
    import ia
    monkeypatch.setitem(__import__("sys").modules, "ia.intencion", falso)
    monkeypatch.setattr(ia, "intencion", falso, raising=False)
    monkeypatch.setenv("IA_APAGADA", "0")
    with abrir() as c:
        r = consultas._intencion_modelo(c, "PER-JT", "y lo del tres cero dos como anda", "y lo del tres cero dos como anda",
                                        consultas.fecha_hoy(c))
    assert r and "T-017" in r, r


# ================================================================ pedidos de IA-VIVO (barrido 16:16) y de STOCK (16:1x)
def test_el_saludo_no_se_come_la_pregunta(foto):
    foto("t1815")
    todo = preguntar("PER-SUB-CAR", "hola buenas tardes, consulta, mañana a qué hora tenemos que llegar?")
    assert "En qué te ayudo" not in todo and "08:00" in todo and "puertas" in todo, todo
    todo = preguntar("PER-OT", "buenas tardes, una consulta: ¿cuál es el PPC?")
    assert todo.count("PPC de la semana") == 1 and "En qué te ayudo" not in todo, todo


def test_el_saludo_solo_sigue_siendo_saludo(foto):
    foto("t1932")
    todo = preguntar("PER-OT", "buenas, consulta")
    assert "En qué te ayudo" in todo, todo


def test_un_relato_largo_con_pregunta_contesta_la_pregunta(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "eh, mira, te cuento: hoy en la mañana llegaron los de carpintería tarde, como a las diez, y "
                               "el cielo del 302 lo dejamos para la tarde porque faltaba el andamio, ¿qué hago con la "
                               "pintura del estar?")
    assert "estar 302" in todo and "T-020" in todo, todo
    assert consultas.NOTA_RELATO in todo, todo
    assert "puertas y ventanas" not in todo, todo


def test_una_pregunta_corta_con_sujeto_antes_no_se_corta(foto):
    foto("t1815")
    todo = preguntar("PER-JT", "el cielo del 302, ¿por qué no parte?")
    assert "dormitorio 302" in todo and consultas.NOTA_RELATO not in todo, todo


@pytest.mark.parametrize("texto", ["gracias crack", "buena jefe", "ok maestro", "gracias po"])
def test_gracias_con_apodo_es_social(foto, texto):
    foto("t1932")
    todo = preguntar("PER-OT", texto)
    assert "No te entendí" not in todo and "Eso no lo sé" not in todo, todo
    with abrir() as c:
        r = consultas._r8(c, "PER-OT", texto, consultas.plano(texto), consultas.fecha_hoy(c))
    assert r and r.startswith("De nada"), r


def test_a_que_hora_llegamos(foto):
    foto("t1815")
    todo = preguntar("PER-CAP-CIE", "¿a qué hora llegamos mañana?")
    assert "La jornada parte a las 08:00" in todo and "cielo del dormitorio 301" in todo, todo


def test_stock_separa_conteo_de_llegadas_despues(foto, monkeypatch):
    foto("t1815")
    from agente import stock
    monkeypatch.setattr(stock, "disponible", lambda c, m: (66.0, "conteo", "2026-12-15 18:14:00"))
    monkeypatch.setattr(stock, "esperado", lambda c, m: {"desde": "2026-12-15 18:14:00", "consumos": [], "contado": 26.0,
                                                          "llegadas_despues": 40.0, "cantidad": 66.0})
    with abrir() as c:
        r = consultas._origen_stock(c, {"id": "MAT-PASTA", "unidad": "saco"})
    assert r.startswith("66 sacos") and "26 del conteo físico de bodega de las 18:14 más 40 que llegaron después" in r, r


def test_ver_otra_no_cuenta_como_rechazada(foto):
    foto("t1932")
    with abrir() as c:
        c.execute("UPDATE cambios_programa SET estado='rechazado', nota_decision='Ver otra' WHERE id='CP-0001'")
    todo = preguntar("PER-JT", "¿cuántas reservas propusiste?")
    assert "1 cambiada por otra" in todo and "rechazada" not in todo, todo


# ================================================================ pedidos de IA-VIVO 16:26, MOTOR-A 16:29 y MOTOR-B 16:52
@pytest.mark.parametrize("texto,es", [
    ("jefe qué tareas no parten mañana", True), ("por q no parte el cielo del 302", True), ("pq no parte el cielo", True),
    ("oye cuánto material hay", True), ("todavía no sé", False), ("júntalas", False), ("prioriza el estar 402", False),
    ("partimos", False), ("sí, hay", False), ("no hay", False), ("ya, la tomo", False), ("ya que vengan igual", False),
    ("hola que tal", False), ("jefe, terminamos el 301", False)])
def test_vocativo_y_por_q_son_consulta(texto, es):
    assert consultas.es_consulta(texto) is es, texto


def test_por_q_contesta_el_por_que(foto):
    foto("t1932")
    todo = preguntar("PER-OT", "por q no parte el cielo del 302")
    assert "dormitorio 302" in todo and "No sé a qué me respondes" not in todo, todo


def test_hola_que_tal_sigue_siendo_saludo(foto):
    foto("t1932")
    for texto in ("hola, ¿qué tal?", "hola que tal"):
        todo = preguntar("PER-OT", texto)
        assert "En qué te ayudo" in todo and "Eso no lo sé" not in todo, (texto, todo)


def test_que_queda_fuera_manana(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿Qué queda fuera mañana?")
    assert "no parten" in todo and "T-017" in todo, todo


def test_cada_cuanto_lees_la_base(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿Cada cuánto lees la base de datos?")
    assert "una vez a la semana" in todo and "18:00" in todo and "07:00 plan" not in todo, todo
    todo = preguntar("PER-JT", "¿cada cuánto me escribes?")
    assert "07:00" in todo, todo


def test_me_explicai_de_nuevo(foto):
    foto("t1932")
    todo = preguntar("PER-CAP-TAB", "cómo es la wea, me explicai de nuevo")
    assert "Soy Cancha Lista" in todo and "Entiendo que esto molesta" not in todo, todo


def test_levantar_con_reserva_aceptada_la_deja_sin_efecto_en_el_mismo_aviso(foto):
    foto("t1932")
    with abrir() as c:
        antes = c.execute("SELECT coalesce(max(rowid), 0) FROM mensajes").fetchone()[0]
    preguntar("PER-JT", "libera el cielo del dormitorio 302")
    with abrir() as c:
        cap = [f[0] for f in c.execute("SELECT texto FROM mensajes WHERE rowid>? AND direccion='saliente' AND "
                                       "persona_id='PER-CAP-CIE'", (antes,))]
        tarea = c.execute("SELECT estado FROM tareas WHERE id='T-017'").fetchone()[0]
    assert tarea == "liberada"
    # MOTOR-B R8b: un solo aviso; la reserva por su nombre (al capataz, sin código)
    assert len(cap) == 1 and cap[0].count("levantó el bloqueo") == 1 and "sin efecto" in cap[0], cap
    assert "cielo del pasillo del piso 4" in cap[0] and "TR-05" not in cap[0], cap



# ---------------------------------------------------------------- IA-VIVO P1 con la pregunta del andamio abierta (t1932)
@pytest.mark.parametrize("texto,esperado", [
    ("jefe qué tareas no parten mañana", "no parten"),
    ("por q no parte el cielo del 302", "dormitorio 302"),
    ("pq no parte el cielo", "dormitorio 302"),
    ("qué queda colgado pa mañana?", "no parten"),
    ("oye pero quién te manda a ti", "mi dueño es el jefe de terreno"),
    ("si te equivocas quién se hace responsable", "Confirmo antes de anotar"),
    ("¿qué tan seguro es esto, se filtran mis datos?", "Los datos quedan en la base de la obra"),
    ("¿quién puede ver lo que te escribo?", "Los datos quedan en la base de la obra"),
    ("dime un chiste", "solo manejo lo de la obra")])
def test_con_pregunta_abierta_la_consulta_se_contesta(foto, texto, esperado):
    foto("t1932")
    with abrir() as c:
        antes = _estado(c)
    todo = preguntar("PER-JT", texto)
    assert "No sé a qué me respondes" not in todo and esperado in todo, (texto, todo)
    with abrir() as c:
        assert _estado(c) == antes, texto          # una pregunta no contesta la del andamio


def test_datos_txt_dice_exacto_que_le_llega_al_modelo(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿se filtran mis datos?")
    # R8c (informe 21 §3.1 corregido): también la pregunta del agente si me están respondiendo; nunca una base completa
    assert "Al modelo le llega tu mensaje, o tu nota de voz para transcribirla, y si me estás respondiendo, mi pregunta" in todo
    assert "Nunca una base completa" in todo and "El audio no se guarda" in todo and "no para evaluarte" in todo, todo
    assert "solo para entenderlo" not in todo and "Google" not in todo and "entrena" not in todo, todo


# ================================================================ R8c (coordinador, pendientes de MOTOR-A 17:52)
@pytest.mark.parametrize("texto", ["¿Qué queda fuera mañana?", "qué queda afuera mañana", "qué se cae mañana"])
def test_r8c_que_queda_fuera_es_lo_que_no_parte(foto, texto):
    foto("t1932")
    base = _cuerpo(preguntar("PER-JT", "¿Qué no parte mañana?"))
    todo = _cuerpo(preguntar("PER-JT", texto))
    assert todo == base and "no parten" in todo, (texto, todo)


@pytest.mark.parametrize("texto", ["¿Cada cuánto lees la base de datos?", "¿cada cuánto actualizas?",
                                   "¿de dónde sacas la info?"])
def test_r8c_carga_semanal_seccion_19(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    assert re.search(r"una vez (a|por) (la )?semana", todo) and "carga semanal que oficina técnica sube en /obra" in todo, todo
    assert "me llega al momento por WhatsApp" in todo, todo
    for malo in ("exportación diaria", "17:30", "corte de datos", "diari"):
        assert malo not in todo, (texto, malo, todo)


@pytest.mark.parametrize("persona,texto,lugar", [
    ("PER-CAP-PIN", "¿cómo está la pintura del estar 302?", "segunda mano del pasillo del piso 2"),
    ("PER-CAP-CIE", "¿qué pasa con el 302?", "cielo del pasillo del piso 4")])
def test_r8c_al_capataz_el_estado_por_lugar_sin_codigos(foto, persona, texto, lugar):
    foto("t1932")
    todo = preguntar(persona, texto)
    assert not re.search(r"\b(T|TR)-\d+", todo) and lugar in todo, todo


def test_r8c_que_no_parte_al_jefe_de_terreno_lugar_primero_codigo_al_final(foto):
    foto("t1932")
    todo = _cuerpo(preguntar("PER-JT", "¿Qué no parte mañana?"))
    lista = todo.split(": ", 1)[1].split(". ")[0]
    items = lista.split("; ")
    assert len(items) >= 5, todo
    for it in items:
        assert re.match(r"^(el|la|los|las) ", it) and re.search(r"\((T|TR)-\d+[^()]*\)$", it), (it, todo)
        assert len(re.findall(r"\b(?:T|TR)-\d+", it)) <= 2, it
    assert "reserva aceptada: el cielo del pasillo del piso 4 (T-017, reserva TR-05)" in todo, todo


def test_r8c_en_riesgo_lugar_primero_codigo_al_final(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿qué tareas están en riesgo?")
    assert "la cerámica del estar 201, el jueves: faltan trabajadores, sin reserva (T-028)" in todo, todo


def test_r8c_al_capataz_ningun_codigo_suelto(foto):
    foto("t1932")
    todo = preguntar("PER-CAP-TAB", "¿qué reserva tiene el tabique del 401?")
    assert not re.search(r"\b(T|TR)-\d+", todo) and "el tabique del dormitorio 402 (unas tres horas)" in todo, todo
    assert not re.search(r"\d,\d+ jornada", todo), todo          # la frase de MOTOR-C: duración en palabras
    todo = preguntar("PER-JT", "¿qué reserva tiene el tabique del 401?")
    assert "T-023" in todo, todo          # al jefe de terreno sí se le dan


def test_r8c_por_que_no_tengo_reserva_capataz_frase_de_obra(foto):
    foto("t1932")
    todo = preguntar("PER-CAP-TAB", "¿por qué no tengo reserva?")
    assert "trabajos cortos" in todo and "el tabique del estar 402 (casi media jornada)" in todo, todo
    assert not re.search(r"\b(T|TR)-\d+", todo) and not re.search(r"\d,\d+ jornada", todo), todo


# ---------------------------------------------------------------- R8c privacidad (revisor obra_config, informe 21)
@pytest.mark.parametrize("persona,texto", [
    ("PER-CAP-TAB", "¿qué pasa con mis datos?"), ("PER-JT", "¿qué pasa con mis datos?"),
    ("PER-JT", "¿mi información termina en Google?"), ("PER-JT", "¿dónde quedan guardados mis audios?"),
    ("PER-JT", "¿guardas las notas de voz?"), ("PER-JT", "¿qué haces con mis datos?")])
def test_r8c_privacidad_frases_del_revisor(foto, persona, texto):
    foto("t1932")
    todo = preguntar(persona, texto)
    assert "Los datos quedan en la base de la obra" in todo and "El audio no se guarda" in todo, (texto, todo)
    for malo in ("Pedidos pendientes", "Eso no lo sé", "Sobre mí te puedo contar", "Soy Cancha Lista", "entrena"):
        assert malo not in todo, (texto, malo, todo)
    if "Google" in texto:
        assert "El modelo es de Google y lo uso por API" in todo and "no usa esos datos para mejorar sus productos" in todo
    else:
        assert "Google" not in todo, (texto, todo)


@pytest.mark.parametrize("texto", ["¿llegó el audio?", "te mando un audio"])
def test_r8c_privacidad_no_se_confunde_con_un_audio(foto, texto):
    foto("t1932")
    with abrir() as c:
        assert consultas._privacidad(consultas.plano(texto)) is None
    todo = preguntar("PER-JT", texto)
    assert "Los datos quedan en la base de la obra" not in todo, (texto, todo)


@pytest.mark.parametrize("texto,es", [("Sí, libera uno del piso 2", False), ("No, libera el del piso 3", False),
                                      ("libera el cielo del dormitorio 302", True), ("Sí, libera el cielo del 302", True),
                                      ("¿libera uno del piso 2?", True)])
def test_r8c_si_libera_uno_del_piso_2_es_respuesta(texto, es):
    assert consultas.es_consulta(texto) is es, texto


# ---------------------------------------------------------------- R9 (VERIFICACION_R8): jefe_terreno #2 y #3,
# datos_simulados #4, en_vivo_adversarial #4 y escenario_vivo #4. Una prueba por frase, con IA_APAGADA=1.
@pytest.fixture(scope="module")
def historia_1905(tmp_path_factory):
    """La historia del escenario a las 19:05: el tabique del dormitorio 302 sin plancha y el cielo del 302 esperando."""
    carpeta = tmp_path_factory.mktemp("historia_r9")
    base = str(carpeta / "historia.db")

    def correr():
        demo.preparar_caso("historia")
        demo.avanzar_momento()
        demo.entrante("PER-CAP-TAB", demo.FRASE_CIERRE)
        with abrir() as c:
            m = c.execute("SELECT id FROM mensajes WHERE persona_id='PER-CAP-TAB' AND direccion='saliente' AND botones "
                          "LIKE '%correcto%' ORDER BY rowid DESC LIMIT 1").fetchone()
        demo.entrante("PER-CAP-TAB", boton="Sí, correcto", mensaje_id=m[0])
        demo.avanzar_momento()
        demo.avanzar_momento()
        _guardar(base, carpeta / "h1905.db")
    _con_entorno(base, correr)
    return carpeta


@pytest.fixture
def h1905(historia_1905, tmp_path, monkeypatch):
    destino = tmp_path / "h1905.db"
    shutil.copy(historia_1905 / "h1905.db", destino)
    monkeypatch.setenv("OBRA_DB", str(destino))
    monkeypatch.setenv("IA_APAGADA", "1")
    return destino


AUDIO = "Sí: me puedes escribir, mandar un audio o una foto."


@pytest.mark.parametrize("persona,texto", [
    ("PER-JT", "¿funciona con audio?"), ("PER-CAP-TAB", "¿funciona con audio?"), ("PER-JT", "¿entiendes notas de voz?"),
    ("PER-JT", "¿recibes audios?"), ("PER-JT", "¿sirve por voz?"), ("PER-CAP-CIE", "¿puedo mandarte una nota de voz?")])
def test_r9_audio_es_el_mismo_texto(foto, persona, texto):
    foto("t1932")
    base = _cuerpo(preguntar(persona, "¿puedo mandarte un audio?"))
    todo = preguntar(persona, texto)
    assert AUDIO in todo and _cuerpo(todo) == base, (texto, todo)
    _sin_respaldo(todo, texto)


def test_r9_llego_mi_audio_no_es_un_pedido(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿llegó mi audio?")
    assert "Cada audio que me llega lo transcribo" in todo and "Pedidos pendientes" not in todo, todo


@pytest.mark.parametrize("texto", ["¿qué pasa si alguien no responde?", "¿y si el capataz no contesta?",
                                   "¿qué pasa si nadie contesta?", "¿y si el bodeguero no responde?",
                                   "¿qué hago si la oficina técnica no me contesta?"])
def test_r9_si_alguien_no_responde_jt(foto, texto):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    for x in ("18:30", "19:00", "19:30", "Ahí decides tú", "lo decide una regla"):
        assert x in todo, (texto, x, todo)
    _sin_respaldo(todo, texto)


def test_r9_si_no_respondo_capataz(foto):
    foto("t1932")
    todo = preguntar("PER-CAP-TAB", "¿y si no respondo?")
    assert "Si no respondes, a las 18:30 te lo recuerdo una sola vez" in todo and "lo ve el jefe de terreno" in todo, todo


def test_r9_el_subcontrato_que_no_viene_sigue_igual(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿qué pasa si el subcontrato no viene?")
    assert "Si el subcontrato dice que no viene" in todo, todo


@pytest.mark.parametrize("texto", ["¿Qué queda bloqueado para mañana?", "qué está complicado para mañana",
                                   "¿qué está trabado para mañana?", "¿qué queda parado mañana?",
                                   "¿qué no puede partir mañana?", "¿qué tareas quedan bloqueadas mañana?"])
def test_r9_bloqueado_para_manana_es_que_no_parte(foto, texto):
    foto("t1932")
    base = _cuerpo(preguntar("PER-JT", "¿Qué no parte mañana?"))
    todo = preguntar("PER-JT", texto)
    assert _cuerpo(todo) == base, (texto, todo, base)
    _sin_respaldo(todo, texto)


def test_r9_bloqueado_para_manana_en_la_historia(h1905):
    todo = preguntar("PER-JT", "¿Qué queda bloqueado para mañana?")
    assert "no parten" in todo and "el cielo del dormitorio 302" in todo, todo
    _sin_respaldo(todo, "bloqueado")


@pytest.mark.parametrize("texto", ["¿qué está trabado?", "¿qué está complicado?"])
def test_r9_trabado_sin_dia(h1905, texto):
    todo = preguntar("PER-JT", texto)
    assert "en orden de impacto" in todo, (texto, todo)


def test_r9_bloqueado_capataz(h1905):
    todo = preguntar("PER-CAP-CIE", "¿Qué queda bloqueado para mañana?")
    assert todo.count("Mañana") >= 1 and "No parte el cielo del dormitorio 302" in todo, todo
    _sin_respaldo(todo, "bloqueado")


def test_r9_intencion_estado_sin_lugar_no_es_no_entendi(foto):
    """Con el modelo encendido, «bloqueado» llegaba como «estado» sin recinto y el ruteo devolvía None («No entendí»)."""
    foto("t1932")
    with abrir() as c:
        hoy = consultas.fecha_hoy(c)
        t = consultas.plano("¿Qué queda bloqueado para mañana?")
        r = consultas._por_intencion(c, "PER-JT", "estado", {}, t, hoy)
        assert r and r == consultas._que_no_parte(c, "PER-JT", "que no parte manana", hoy), r
        assert consultas._por_intencion(c, "PER-JT", "estado", {"tarea": None, "recinto": None}, t, hoy)


@pytest.mark.parametrize("texto", ["¿qué debería hacer?", "¿qué me sugieres?", "¿qué me recomiendas?", "¿qué decido?",
                                   "¿qué harías tú?", "¿qué me aconsejas?", "¿tú qué harías?", "¿qué hago?"])
def test_r9_consejo_jt(h1905, texto):
    todo = preguntar("PER-JT", texto)
    assert "Lo que espera de ti" in todo, (texto, todo)
    assert "Te propongo aceptar la reserva del cielo del dormitorio 302 (TR-05: el cielo del pasillo del piso 4)" in todo
    assert "Lo decides tú" in todo and "no cambio el programa" in todo, (texto, todo)
    _sin_respaldo(todo, texto)


def test_r9_consejo_capataz(h1905):
    todo = preguntar("PER-CAP-CIE", "¿qué me recomiendas?")
    assert "Mi propuesta: acepta la reserva, el cielo del pasillo del piso 4" in todo and "Lo decides tú" in todo, todo
    assert not re.search(r"\b(T|TR)-\d+", todo), todo


def test_r9_que_hago_con_un_lugar_sigue_siendo_el_lugar(h1905):
    todo = preguntar("PER-JT", "¿qué hago con el cielo del 302?")
    assert "Lo decides tú" not in todo and "el cielo del dormitorio 302" in todo, todo


def test_r9_cuantos_mensajes_mandaste(h1905):
    with abrir() as c:
        hoy = consultas.fecha_hoy(c)
        total = c.execute("SELECT count(*) FROM mensajes WHERE direccion='saliente' AND fecha_hora>=?", (hoy,)).fetchone()[0]
    todo = preguntar("PER-JT", "¿cuántos mensajes mandaste?")
    assert re.search(rf"Hoy mandé {total} mensajes a \d+ personas \(a ti, \d+\)", todo), (total, todo)
    _sin_respaldo(todo, "mensajes")


def test_r9_pregunta_al_agente_sin_calce_es_el_menu(foto):
    foto("t1932")
    todo = preguntar("PER-JT", "¿dormiste bien?")
    assert "Sobre mí te puedo contar" in todo and "Eso no lo sé" not in todo, todo


# jefe_terreno #2: la causa raíz, sin «Responsable» ni plazo para quien no puede resolverlo
def test_r9_por_que_no_parte_el_cielo_302_causa_raiz(h1905):
    todo = preguntar("PER-JT", "¿Por qué no parte el cielo del dormitorio 302?")
    assert ("El cielo del dormitorio 302 (T-017) no parte porque el tabique del dormitorio 302 (T-010) no se hizo: falta "
            "plancha de yeso cartón (stock 0); el pedido PED-01 de 120 llega mañana miércoles a las 07:15") in todo, todo
    assert "Mientras, al capataz de cielos le ofrecí la reserva: el cielo del pasillo del piso 4 (TR-05)." in todo, todo
    for malo in ("Responsable", "Plazo", "que está bloqueada", "Reporte REP"):
        assert malo not in todo, (malo, todo)


def test_r9_por_que_no_parte_el_cielo_302_capataz(h1905):
    todo = preguntar("PER-CAP-CIE", "¿por qué no parte el cielo del dormitorio 302?")
    assert "no parte porque el tabique del dormitorio 302 no se hizo: falta plancha de yeso cartón (stock 0)" in todo
    assert "Mientras, te ofrecí la reserva: el cielo del pasillo del piso 4" in todo, todo
    assert not re.search(r"\b(T|TR|PED)-\d+", todo.replace("PED-01", "")) and "Responsable" not in todo, todo


def test_r9_por_que_no_se_hizo_el_tabique_302(h1905):
    todo = preguntar("PER-JT", "¿por qué no parte el tabique del dormitorio 302?")
    assert "El tabique del dormitorio 302 (T-010) no se hizo: falta plancha de yeso cartón (stock 0)" in todo, todo
    assert "Reporte REP" not in todo, todo


# datos_simulados #4: el stock de los materiales que el ensayo pone en juego
@pytest.mark.parametrize("texto,esperado", [
    ("¿cuánto yeso cartón hay?", "De plancha de yeso cartón hay "), ("¿cuánta pasta muro queda?", "De pasta muro hay "),
    ("¿cuántos perfiles hay?", "De perfil para cielo hay "),
    ("¿cuántos artefactos sanitarios hay?", "De artefacto sanitario hay 10 unidades (según "),
    ("¿cuántos lavamanos quedan?", "De artefacto sanitario hay 10 unidades (según ")])
def test_r9_stock_de_los_materiales_del_ensayo(foto, texto, esperado):
    foto("t1932")
    todo = preguntar("PER-JT", texto)
    assert esperado in todo, (texto, todo)
    assert "No reconozco ese material" not in todo and " 10 un " not in todo, todo
    _sin_respaldo(todo, texto)
