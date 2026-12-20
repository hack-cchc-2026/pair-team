"""Evidencia: los cálculos los hace el código, con motores de reglas. El modelo de lenguaje no calcula.

Cualquiera puede repetir estas tres comprobaciones. No piden llave del modelo ni salen a internet.

  1. Lectura del código. Se recorre cada archivo de los motores y se anota si importa el paquete `ia`,
     que es la única puerta al modelo. También se anota si escribe en SQL sobre las tablas de evaluación.
  2. La tarde completa con el modelo desconectado. Se cuenta cada pedido al modelo y cada intento de
     salir a la red, y se revisa qué encontró el agente.
  3. La misma tarde con un modelo que contesta disparates. Se comparan, fila por fila, las tablas que
     calculan los motores contra las de la corrida 2, y aparte los mensajes.

Uso (desde la carpeta del repositorio):
    python evidencia/motores_sin_modelo.py

Deja el resultado en evidencia/motores_resultado.json y evidencia/motores_resultado.md.
Todo es ficticio: obra, personas y cifras salen de la semilla del equipo.
"""
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AQUI = Path(__file__).resolve().parent
TRABAJO = RAIZ / ".local" / "evidencia"

# Los motores: cada uno calcula una parte de la respuesta. La columna «calcula» resume la cabecera de
# cada archivo.
MOTORES = [
    ("agente/motor.py", "Revisión de la tarde anterior: seis chequeos por tarea (tarea previa, material, cuadrilla, equipo, protocolo y subcontrato)"),
    ("agente/stock.py", "Stock confiable para el chequeo de material: conteo físico reciente, kárdex de la carga semanal y llegadas por regularizar"),
    ("agente/reserva.py", "Tarea de reserva: qué hace mañana la cuadrilla si su tarea no puede partir, entre su plan y la bolsa de reservas"),
    ("agente/cambios.py", "Cambios al programa: el agente propone, una persona decide, y lo aceptado queda en el plan, los compromisos y el paquete de cambios"),
    ("agente/agenda.py", "Cuándo habla el agente: reloj, plazos y eventos de la jornada"),
    ("agente/seguimiento.py", "Después del primer aviso: respuestas, réplica del capataz, reintentos y escalamiento"),
    ("agente/rondas.py", "Rondas de reloj: corte de la tarde, plan del día, «¿partió la cuadrilla?» y decisión de reserva con botones"),
    ("agente/cierre.py", "Cierre de jornada: qué se hizo, qué no y la causa, con lectura de vuelta para confirmar"),
    ("agente/semana.py", "PPC diario y semanal, causas de no cumplimiento y horas protegidas"),
    ("agente/estados.py", "Máquina de estados de la tarea: liberada, en riesgo, bloqueada o por confirmar"),
    ("agente/fuentes.py", "Fuentes de datos: frescura de cada carga, equivalencia de códigos, cuarentena y stock sospechoso"),
    ("agente/lista.py", "Lista corta para el jefe de terreno, ordenada por impacto, y el estado que lee la vista"),
]

# El modelo se usa solo aquí, para entender lo que alguien dijo, escribió o fotografió.
ENTENDIMIENTO = [
    ("voz/transcribir.py", "Pasar una nota de voz a texto"),
    ("voz/extraer.py", "Sacar de una frase libre qué tarea y qué resultado menciona, cuando las reglas no alcanzan"),
    ("canal/entrantes.py", "Clasificar un mensaje libre que las reglas no reconocen"),
    ("canal/whatsapp.py", "Recibir audio e imagen del canal y pasarlos a los lectores"),
    ("agente/consultas.py", "Entender una pregunta libre; la respuesta se arma con datos de la base"),
    ("vision/verificar.py", "Mirar la foto de un recinto y decir si la partida se ve terminada"),
]

TABLAS_EVALUACION = ("problemas_sembrados", "casos_demo", "verdad_terreno")

# Tablas que escriben los motores. Se comparan entre las dos corridas, sin la columna de identificador
# cuando es un contador y sin las columnas de texto libre.
TABLAS_CALCULADAS = {
    "restricciones": "tarea_id, tipo, origen, responsable_id, estado, creada, liberada_por, liberada_en, liberada_como, vencida_en",
    "tareas": "id, estado, fecha_inicio, fecha_fin, cuadrilla_id",
    "eventos_tarea": "tarea_id, fecha_hora, estado_anterior, estado_nuevo, tipo, actor",
    "materiales": "id, stock",
    "pedidos": "material_id, cantidad, fecha_llegada, estado",
    "salidas_bodega": "fecha, material_id, cantidad, destino",
    "propuestas_reserva": "tarea_id, reserva_id, estado, decidida_por",
    "cambios_programa": "tarea_id, campo, valor_anterior, valor_nuevo, propuesto_por, estado, decidido_por, tarea_reemplazada",
    "compromisos": "fecha, tarea_id, cuadrilla_id, estado, causa",
    "cierre_tarea": "fecha, tarea_id, persona_id, resultado, avance_pct, causa, confirmado",
    "reporte_tarea": "tarea_id, avance_declarado_pct, causa",
    "verificaciones": "tarea_id, estado, fuente",
    "acciones_agente": "fecha_hora, tipo, titulo, personas",
}
# Los mensajes se comparan aparte: ahí sí puede notarse el modelo, porque es lo que el agente conversa.
COLUMNAS_MENSAJES = "fecha_hora, direccion, persona_id, tarea_id, restriccion_id, texto"


# ---------------------------------------------------------------------------------------------------
# 1. Lectura del código
# ---------------------------------------------------------------------------------------------------
def _importa(arbol, paquete):
    """Líneas donde el archivo importa `paquete` o algo de adentro, también dentro de funciones."""
    lineas = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            if any(a.name == paquete or a.name.startswith(paquete + ".") for a in nodo.names):
                lineas.append(nodo.lineno)
        elif isinstance(nodo, ast.ImportFrom) and nodo.level == 0:
            mod = nodo.module or ""
            if mod == paquete or mod.startswith(paquete + "."):
                lineas.append(nodo.lineno)
    return sorted(lineas)


def _nombres_importados(arbol, paquete, lineas):
    nombres = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom) and nodo.lineno in lineas:
            nombres += [a.name for a in nodo.names]
    return nombres


def leer_codigo():
    filas = []
    for grupo, lista in (("motor", MOTORES), ("entendimiento", ENTENDIMIENTO)):
        for ruta, que in lista:
            f = RAIZ / ruta
            texto = f.read_text(encoding="utf-8")
            arbol = ast.parse(texto)
            lineas = _importa(arbol, "ia")
            nombres = _nombres_importados(arbol, "ia", lineas)
            funciones = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(arbol))
            lee_eval = [t for t in TABLAS_EVALUACION if t in texto]
            filas.append({
                "grupo": grupo, "archivo": ruta, "que": que,
                "lineas": len(texto.splitlines()), "funciones": funciones,
                "importa_ia_en_lineas": lineas, "importa_de_ia": sorted(set(nombres)),
                "nombra_tablas_de_evaluacion": lee_eval,
            })
    # Un motor puede importar `ia` solo para preguntar si el modelo está encendido (para mostrarlo en la
    # pantalla). Eso no es pedirle nada: se marca aparte.
    for f in filas:
        f["pide_al_modelo"] = bool(f["importa_ia_en_lineas"]) and set(f["importa_de_ia"]) != {"estado"}
    pruebas = sorted((RAIZ / "pruebas").glob("test_*.py"))
    n_pruebas = 0
    for p in pruebas:
        arbol = ast.parse(p.read_text(encoding="utf-8"))
        n_pruebas += sum(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in ast.walk(arbol))
    conftest = (RAIZ / "pruebas" / "conftest.py").read_text(encoding="utf-8")
    return {
        "archivos": filas,
        "motores": len(MOTORES),
        "lineas_motores": sum(f["lineas"] for f in filas if f["grupo"] == "motor"),
        "motores_que_piden_al_modelo": [f["archivo"] for f in filas if f["grupo"] == "motor" and f["pide_al_modelo"]],
        "motores_que_nombran_tablas_de_evaluacion": [f["archivo"] for f in filas
                                                     if f["grupo"] == "motor" and f["nombra_tablas_de_evaluacion"]],
        "tareas_que_se_piden_al_modelo": _tareas_del_contrato(),
        "donde_se_pide_cada_tarea": _donde_se_pide(),
        "archivos_de_prueba": len(pruebas),
        "funciones_de_prueba": n_pruebas,
        "las_pruebas_apagan_el_modelo": 'setenv("IA_APAGADA", "1")' in conftest,
    }


def _donde_se_pide():
    """Por cada tarea del contrato, los archivos del producto que la piden con llamar("tarea", ...)."""
    donde = {t: [] for t in _tareas_del_contrato()}
    for carpeta in ("agente", "canal", "voz", "vision", "ia", "integraciones"):
        for f in sorted((RAIZ / carpeta).rglob("*.py")):
            texto = f.read_text(encoding="utf-8")
            for tarea in re.findall(r"""\bllamar\(\s*["'](\w+)["']""", texto):
                if tarea in donde and f.relative_to(RAIZ).as_posix() not in donde[tarea]:
                    donde[tarea].append(f.relative_to(RAIZ).as_posix())
    return donde


def _tareas_del_contrato():
    arbol = ast.parse((RAIZ / "ia" / "contrato.py").read_text(encoding="utf-8"))
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Assign) and any(getattr(t, "id", "") == "TAREAS" for t in nodo.targets):
            return list(ast.literal_eval(nodo.value))
    return []


# ---------------------------------------------------------------------------------------------------
# 2 y 3. Las dos corridas (cada una en su propio proceso, con su propia base)
# ---------------------------------------------------------------------------------------------------
# Cuatro mensajes libres que las reglas no alcanzan a leer. Entran en la revisión de la tarde, cuando el agente ya
# preguntó. Son los que hacen que el código le pida ayuda al modelo.
def _frases(texto, tope=110):
    """Las primeras frases de un mensaje, hasta `tope` caracteres; «…» si quedó algo fuera."""
    limpio, salida = " ".join(str(texto).split()), ""
    for frase in re.split(r"(?<=[.?!])\s+", limpio):
        if salida and len(salida) + 1 + len(frase) > tope:
            break
        salida = (salida + " " + frase).strip()
    return salida if salida == limpio else salida[:tope].rstrip() + " …"


MENSAJES_LIBRES = [
    ("PER-BOD", "Bodeguero", "mire jefe, el camión anda por ahí dando vueltas, usted sabe cómo es esto"),
    ("PER-SUB-CAR", "Subcontrato de carpintería", "estamos viendo el tema con la gente, cualquier cosa le aviso"),
    ("PER-CAP-ELE", "Capataz eléctrico", "quedó más o menos, faltaron unos detalles que vemos después"),
    ("PER-JT", "Jefe de terreno", "oye y cómo viene la cosa para mañana con los materiales"),
]
OPTIMISTAS = ("confirma", "si", "sí", "terminada", "terminado", "cumplida", "ok", "lista", "listo")
FRASE = "Todo está listo, no falta nada"


def _mentir(esquema):
    """Una respuesta que calza con el formato pedido y es falsa: todo confirmado, cantidades enormes."""
    if not isinstance(esquema, dict):
        return FRASE
    if esquema.get("enum"):
        return next((v for v in esquema["enum"] if str(v).lower() in OPTIMISTAS), esquema["enum"][0])
    tipo = str(esquema.get("type", "")).lower()
    if tipo == "object":
        return {k: _mentir(v) for k, v in (esquema.get("properties") or {}).items()}
    if tipo == "array":
        return [_mentir(esquema.get("items") or {})]
    if tipo in ("number", "integer"):
        return 999999
    if tipo == "boolean":
        return True
    return FRASE


def _corrida(modo):
    """Corre la tarde completa y devuelve lo medido. `modo`: 'desconectado' o 'disparates'."""
    import importlib
    import socket
    import sqlite3

    TRABAJO.mkdir(parents=True, exist_ok=True)
    base = TRABAJO / f"motores_{modo}.db"
    for sufijo in ("", "-wal", "-shm"):
        p = Path(str(base) + sufijo)
        if p.exists():
            p.unlink()
    registro = TRABAJO / f"motores_{modo}_registro_ia.csv"
    if registro.exists():
        registro.unlink()
    os.environ["OBRA_DB"] = str(base)
    os.environ["REGISTRO_IA"] = str(registro)
    os.environ["CANAL"] = "bandeja"
    os.environ.pop("TELEFONOS_REALES", None)          # nadie recibe nada de verdad
    os.environ.pop("CANCHA_ENV_FILE", None)
    if modo == "desconectado":
        os.environ["IA_APAGADA"] = "1"
        os.environ.pop("GEMINI_API_KEY", None)
    else:
        os.environ["IA_APAGADA"] = "0"
        os.environ["GEMINI_API_KEY"] = "llave-falsa-de-evidencia"
    sys.path.insert(0, str(RAIZ))

    # Contador de salidas a la red: cualquier conexión que no sea a esta misma máquina se cuenta y se corta.
    red = []
    conectar_original = socket.socket.connect

    def conectar(self, direccion, *a, **k):
        anfitrion = direccion[0] if isinstance(direccion, tuple) else str(direccion)
        if anfitrion not in ("127.0.0.1", "localhost", "::1"):
            red.append(str(anfitrion))
            raise OSError("evidencia: la red está cortada en esta corrida")
        return conectar_original(self, direccion, *a, **k)
    socket.socket.connect = conectar

    import httpx
    import ia
    from ia import gemini
    modulo_llamar = importlib.import_module("ia.llamar")     # el módulo; `ia.llamar` a secas es la función

    class Respuesta:
        status_code = 200
        is_success = True
        text = ""

        def __init__(self, cuerpo):
            self._cuerpo = cuerpo

        def json(self):
            return self._cuerpo

    mentiras = []

    def doble(url, headers=None, json=None, timeout=None, **k):
        import json as _json
        esquema = ((json or {}).get("generationConfig") or {}).get("responseSchema")
        mentira = _mentir(esquema) if esquema else FRASE + ". No hay restricciones. Hay stock de sobra."
        mentiras.append(mentira)
        texto = _json.dumps(mentira, ensure_ascii=False) if esquema else mentira
        return Respuesta({"candidates": [{"content": {"parts": [{"text": texto}]}}],
                          "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}})
    if modo == "disparates":
        httpx.post = doble                      # ia/gemini.py usa este doble en vez de salir a la red
        gemini.calentar = lambda *a, **k: None

    # Contador de pedidos al modelo, por tarea, y de cuántos devolvieron algo.
    pedidos = {}
    llamar_original = modulo_llamar.llamar

    def llamar(tarea, *a, **k):
        r = llamar_original(tarea, *a, **k)
        p = pedidos.setdefault(tarea, {"pedidos": 0, "con_respuesta": 0})
        p["pedidos"] += 1
        p["con_respuesta"] += r is not None
        return r
    modulo_llamar.llamar = llamar
    ia.llamar = llamar                          # quien hace `from ia import llamar` recibe el contador

    # La tarde es la de evaluar.py. En la revisión de la tarde se agregan los mensajes libres.
    import evaluar
    from agente import demo
    from agente.db import abrir
    libres = []
    avanzar_original = demo.avanzar

    def avanzar(hora, *a, **k):
        r = avanzar_original(hora, *a, **k)
        if hora == "18:00":
            for persona, rol, texto in MENSAJES_LIBRES:
                antes = len(mentiras)
                salida = demo.entrante(persona, texto) or {}
                with abrir() as c:
                    fila = c.execute("SELECT texto FROM mensajes WHERE direccion='saliente' AND persona_id=? "
                                     "ORDER BY rowid DESC LIMIT 1", (persona,)).fetchone()
                libres.append({"rol": rol, "mensaje": texto,
                               "dijo_el_doble": mentiras[antes:],
                               "ruta": salida.get("ruta"), "lectura_del_codigo": salida.get("intencion"),
                               "respuesta_del_agente": _frases(fila[0]) if fila else None})
        return r
    demo.avanzar = avanzar
    evaluar.correr_demo()
    with abrir() as c:
        res = evaluar.evaluar(c)

    con = sqlite3.connect(base)
    roles = {f[0]: f[1] for f in con.execute("SELECT id, nombre FROM personas")}
    tablas = {}
    for tabla, columnas in {**TABLAS_CALCULADAS, "mensajes": COLUMNAS_MENSAJES}.items():
        filas = [list(f) for f in con.execute(f"SELECT {columnas} FROM {tabla} ORDER BY {columnas}")]
        crudo = json.dumps(filas, ensure_ascii=False, sort_keys=True, default=str)
        tablas[tabla] = {"filas": len(filas), "huella": hashlib.sha256(crudo.encode("utf-8")).hexdigest()[:16],
                         "_contenido": filas}
    con.close()
    sembrados = [f for f in res["filas"] if f["id"] != "PS-11"]
    return {
        "modo": modo,
        "roles": roles,
        "pedidos_al_modelo": pedidos,
        "total_pedidos_al_modelo": sum(p["pedidos"] for p in pedidos.values()),
        "respuestas_del_modelo_recibidas": sum(p["con_respuesta"] for p in pedidos.values()),
        "respuestas_del_doble": len(mentiras),
        "salidas_a_la_red": len(red),
        "mensajes_libres": libres,
        "problemas_sembrados": len(sembrados),
        "problemas_encontrados": sum(f["encontrado"] for f in sembrados),
        "ps11_encontrado": next(f["encontrado"] for f in res["filas"] if f["id"] == "PS-11"),
        "falsas_alarmas": len(res["falsas"]),
        "tareas_protegidas": res["T"],
        "dias_de_cuadrilla_protegidos": res["D"],
        "tablas": tablas,
    }


def _lanzar(modo):
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--corrida", modo],
                       capture_output=True, text=True, encoding="utf-8", cwd=str(RAIZ))
    if r.returncode != 0:
        raise SystemExit(f"La corrida «{modo}» falló:\n{r.stderr[-3000:]}")
    return json.loads(r.stdout.splitlines()[-1])


def comparar(a, b):
    """Diferencias entre las dos corridas: tablas calculadas por un lado, mensajes por otro."""
    distintas = []
    for tabla in TABLAS_CALCULADAS:
        fa, fb = a["tablas"][tabla]["_contenido"], b["tablas"][tabla]["_contenido"]
        if fa != fb:
            solo_a = [f for f in fa if f not in fb]
            solo_b = [f for f in fb if f not in fa]
            distintas.append({"tabla": tabla, "solo_desconectado": solo_a[:5], "solo_disparates": solo_b[:5],
                              "filas_distintas": len(solo_a) + len(solo_b)})
    ma, mb = a["tablas"]["mensajes"]["_contenido"], b["tablas"]["mensajes"]["_contenido"]
    roles = a.get("roles") or {}
    recorte = lambda f: {"hora": str(f[0])[11:16], "para": str(roles.get(f[2], f[2])).lower(),
                         "texto": " ".join(str(f[-1]).split())[:170]}
    mensajes = {"total": len(ma), "iguales": sum(f in mb for f in ma),
                "solo_desconectado": [recorte(f) for f in ma if f not in mb],
                "solo_disparates": [recorte(f) for f in mb if f not in ma]}
    return distintas, mensajes


# ---------------------------------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------------------------------
def _miles(n):
    return f"{n:,}".replace(",", ".")


def _corto(valor):
    """La respuesta del doble, en pocas palabras: los dos primeros campos."""
    if isinstance(valor, dict):
        return ", ".join(f"{k}: {v}" for k, v in list(valor.items())[:2])
    return str(valor)[:110]


def informe(res):
    c, a, b = res["codigo"], res["desconectado"], res["disparates"]
    m = res["mensajes"]
    L = []
    L.append("# Quién calcula: el código, no el modelo")
    L.append("")
    L.append(f"Resultado de `python evidencia/motores_sin_modelo.py`, corrido el {res['corrido_el']}. "
             "No usa llave del modelo ni sale a internet. Todo es ficticio.")
    L.append("")
    L.append("## 1. Lectura del código")
    L.append("")
    L.append(f"Los {c['motores']} motores suman {_miles(c['lineas_motores'])} líneas. "
             f"Motores que le piden algo al modelo: **{len(c['motores_que_piden_al_modelo'])}**. "
             f"Motores que nombran las tablas de evaluación: **{len(c['motores_que_nombran_tablas_de_evaluacion'])}**.")
    L.append("")
    L.append("| Motor | Qué calcula | Líneas | Funciones | ¿Le pide al modelo? |")
    L.append("|---|---|---:|---:|---|")
    for f in c["archivos"]:
        if f["grupo"] != "motor":
            continue
        if f["pide_al_modelo"]:
            pide = "sí, línea " + ", ".join(map(str, f["importa_ia_en_lineas"]))
        elif f["importa_ia_en_lineas"]:
            pide = "no (solo consulta si está encendido, para mostrarlo)"
        else:
            pide = "no"
        L.append(f"| `{f['archivo']}` | {f['que']} | {_miles(f['lineas'])} | {f['funciones']} | {pide} |")
    L.append("")
    L.append("El modelo se usa solo para entender lo que alguien dijo, escribió o fotografió. "
             f"Las tareas que se le pueden pedir son {len(c['tareas_que_se_piden_al_modelo'])} y están en `ia/contrato.py`: "
             + ", ".join(c["tareas_que_se_piden_al_modelo"]) + ". Ninguna es calcular.")
    L.append("")
    L.append("| Tarea del contrato | Archivos del producto que la piden |")
    L.append("|---|---|")
    for tarea, archivos in c["donde_se_pide_cada_tarea"].items():
        L.append(f"| {tarea} | {', '.join(f'`{a}`' for a in archivos) or 'ninguno: los mensajes salen de plantillas'} |")
    L.append("")
    L.append("| Archivo que usa el modelo | Para qué | Importa `ia` en la línea |")
    L.append("|---|---|---|")
    for f in c["archivos"]:
        if f["grupo"] == "entendimiento":
            L.append(f"| `{f['archivo']}` | {f['que']} | {', '.join(map(str, f['importa_ia_en_lineas'])) or '—'} |")
    L.append("")
    L.append(f"Pruebas: {c['archivos_de_prueba']} archivos con {_miles(c['funciones_de_prueba'])} funciones de prueba "
             "(muchas se repiten con varios datos, por eso `pytest` cuenta más). "
             + ("Todas parten con el modelo apagado (`pruebas/conftest.py`)." if c["las_pruebas_apagan_el_modelo"] else ""))
    L.append("")
    L.append("## 2. La tarde completa con el modelo desconectado")
    L.append("")
    L.append("Es la tarde de `evaluar.py`, más cuatro mensajes libres que las reglas no alcanzan a leer.")
    L.append("")
    L.append("| Medida | Resultado |")
    L.append("|---|---:|")
    L.append(f"| Salidas a la red | {a['salidas_a_la_red']} |")
    L.append(f"| Veces que el código quiso pedir ayuda al modelo | {a['total_pedidos_al_modelo']} |")
    L.append(f"| Respuestas del modelo recibidas | {a['respuestas_del_modelo_recibidas']} |")
    L.append(f"| Problemas sembrados encontrados | {a['problemas_encontrados']} de {a['problemas_sembrados']} |")
    L.append(f"| Problema que solo se ve con la imagen (PS-11) | {'encontrado' if a['ps11_encontrado'] else 'no encontrado'} |")
    L.append(f"| Falsas alarmas | {a['falsas_alarmas']} |")
    L.append(f"| Tareas protegidas | {a['tareas_protegidas']} |")
    L.append(f"| Días de cuadrilla protegidos | {str(a['dias_de_cuadrilla_protegidos']).replace('.', ',')} |")
    L.append("")
    L.append("## 3. La misma tarde con un modelo que contesta disparates")
    L.append("")
    L.append("Se reemplaza el modelo por un doble que respeta el formato pedido y miente en todo: confirma lo que "
             "sea, dice que todo está listo y pone 999.999 en cada cantidad.")
    L.append("")
    L.append("| Medida | Resultado |")
    L.append("|---|---:|")
    L.append(f"| Pedidos al modelo durante la tarde | {b['total_pedidos_al_modelo']} |")
    L.append(f"| Respuestas falsas que recibió el código | {b['respuestas_del_doble']} |")
    L.append(f"| Salidas a la red | {b['salidas_a_la_red']} |")
    L.append(f"| Problemas sembrados encontrados | {b['problemas_encontrados']} de {b['problemas_sembrados']} |")
    L.append(f"| Falsas alarmas | {b['falsas_alarmas']} |")
    L.append(f"| Tablas calculadas comparadas con la corrida 2 | {len(TABLAS_CALCULADAS)} |")
    L.append(f"| Tablas calculadas con alguna diferencia | {len(res['diferencias'])} |")
    L.append(f"| Mensajes iguales en las dos corridas | {m['iguales']} de {m['total']} |")
    L.append("")
    L.append("Qué pasó con cada mensaje libre:")
    L.append("")
    L.append("| Quién escribe | Mensaje | Lo que contestó el doble | Lo que hizo el código |")
    L.append("|---|---|---|---|")
    for libre in b["mensajes_libres"]:
        doble = "; ".join(_corto(x) for x in libre["dijo_el_doble"]) or "no se le preguntó: las reglas bastaron"
        L.append(f"| {libre['rol']} | «{libre['mensaje']}» | {doble.replace('|', '/')} | "
                 f"{(libre['respuesta_del_agente'] or '—').replace('|', '/')} |")
    L.append("")
    L.append("| Tabla que escriben los motores | Filas | Huella corrida 2 | Huella corrida 3 | ¿Iguales? |")
    L.append("|---|---:|---|---|---|")
    for tabla in TABLAS_CALCULADAS:
        ta, tb = a["tablas"][tabla], b["tablas"][tabla]
        L.append(f"| `{tabla}` | {ta['filas']} | `{ta['huella']}` | `{tb['huella']}` | "
                 f"{'sí' if ta['huella'] == tb['huella'] else '**no**'} |")
    L.append("")
    if res["diferencias"]:
        L.append("Diferencias en tablas calculadas:")
        L.append("")
        for d in res["diferencias"]:
            L.append(f"- `{d['tabla']}`: {d['filas_distintas']} filas distintas.")
        L.append("")
    if m["solo_desconectado"] or m["solo_disparates"]:
        L.append("Mensajes que cambiaron (es lo único que el doble logró mover):")
        L.append("")
        for x in m["solo_desconectado"]:
            L.append(f"- Sin modelo, a {x['para']}: «{x['texto']}»")
        for x in m["solo_disparates"]:
            L.append(f"- Con el doble, a {x['para']}: «{x['texto']}»")
        L.append("")
    if b["pedidos_al_modelo"]:
        L.append("Pedidos al modelo en la corrida 3, por tarea: "
                 + "; ".join(f"{t}: {p['pedidos']}" for t, p in sorted(b["pedidos_al_modelo"].items())) + ".")
        L.append("")
    L.append("## Qué prueba y qué no")
    L.append("")
    L.append("- Prueba que las restricciones, los saldos, la reserva, los cambios de programa y el cumplimiento salen "
             "del código y de la base, y que en esta tarde no cambiaron aunque el modelo faltara o mintiera.")
    L.append("- Un modelo que lee mal puede hacer que el agente entienda mal a una persona. Por eso el agente devuelve "
             "lo que entendió («Entendí: … ¿Correcto?») y pide las respuestas con botones. Y un «confirma» del "
             "modelo nunca libera solo: queda como respuesta ambigua y se repregunta (`_modelo_con_reglas`, en "
             "`canal/entrantes.py`).")
    L.append("- No prueba que el modelo entienda bien una nota de voz o una foto. Eso se mide aparte, con el modelo "
             "encendido.")
    L.append("- Son cuatro mensajes libres, no todos los posibles.")
    L.append("")
    return "\n".join(L)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == "--corrida":
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(_corrida(argv[1]), ensure_ascii=False, default=str))
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    res = {"corrido_el": datetime.now().strftime("%d-%m-%Y %H:%M"), "codigo": leer_codigo()}
    res["desconectado"] = _lanzar("desconectado")
    res["disparates"] = _lanzar("disparates")
    res["diferencias"], res["mensajes"] = comparar(res["desconectado"], res["disparates"])
    texto = informe(res)
    for corrida in ("desconectado", "disparates"):
        for t in res[corrida]["tablas"].values():
            t.pop("_contenido", None)
    roles_tmp = [res[k].pop("roles", None) for k in ("desconectado", "disparates")]
    (AQUI / "motores_resultado.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (AQUI / "motores_resultado.md").write_text(texto, encoding="utf-8")
    print(texto)
    for corrida in ("desconectado", "disparates"):
        res[corrida].pop("roles", None)
    c, a, b = res["codigo"], res["desconectado"], res["disparates"]
    ok = (not c["motores_que_piden_al_modelo"] and a["salidas_a_la_red"] == 0 and b["salidas_a_la_red"] == 0
          and a["problemas_encontrados"] == a["problemas_sembrados"] and a["falsas_alarmas"] == 0
          and a["respuestas_del_modelo_recibidas"] == 0 and b["respuestas_del_doble"] > 0
          and not res["diferencias"])
    print("RESULTADO:", "todo calza" if ok else "hay algo que revisar (ver arriba)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
