"""Contrasta lo que declaró el capataz con la imagen del recinto. El modelo describe; el código compara.

Tres estados: verificada, con_diferencia, no_verificable. La visión nunca cambia el avance ni libera tareas.
"""
import json
from collections import Counter
from pathlib import Path

import config
from agente.db import RAIZ, abrir, ahora, fecha_hoy, siguiente_id


def _cargar_guardados():
    """vision/guardados.json trae los resultados de prueba; demo/guardados.json (lo escribe medir.py) los reemplaza."""
    base = json.loads(Path(__file__).with_name("guardados.json").read_text(encoding="utf-8"))
    medidos = Path(RAIZ) / "demo" / "guardados.json"
    if medidos.exists():
        base.update({k: v for k, v in json.loads(medidos.read_text(encoding="utf-8")).items() if not k.startswith("_")})
    return base


GUARDADOS = _cargar_guardados()
def _captura(c, recinto_id):
    return c.execute("SELECT * FROM capturas_360 WHERE recinto_id=? AND fecha_hora<=? AND substr(fecha_hora,1,10)=? "
                     "ORDER BY fecha_hora DESC LIMIT 1", (recinto_id, ahora(c), fecha_hoy(c))).fetchone()


def _guardar(c, tarea_id, captura_id, estado, explicacion, fuente, corridas, recorte=None):
    vid = siguiente_id(c, "verificaciones", "VER-")
    c.execute("""INSERT INTO verificaciones(id, tarea_id, captura_id, estado, explicacion, creada, fuente, recorte_archivo)
                 VALUES(?,?,?,?,?,?,?,?)""", (vid, tarea_id, captura_id, estado, explicacion, ahora(c), fuente, recorte))
    return {"verificacion_id": vid, "tarea_id": tarea_id, "captura_id": captura_id, "estado": estado,
            "explicacion": explicacion, "fuente": fuente, "recorte_archivo": recorte, "corridas": corridas}


RECORTES = Path(__file__).with_name("recortes.csv")
INSTRUCCION = ("Mira solo la cara visible de la imagen. Responde si, no o no_se (si no se puede saber). "
               "Ignora lo que se ve por las puertas y ventanas hacia otros recintos. No estimes porcentajes ni calidad. Pregunta: ")
# Lo que dice el código cuando el modelo contesta sí o no. El modelo no redacta el motivo.
VERIFICADA = {"TAB-PLA": "veo el tabique cerrado con placa", "TAB-EST": "veo la estructura del tabique instalada",
              "CIE": "veo el cielo falso instalado", "CER": "veo el piso con cerámica", "ART": "veo instalados el WC y el lavamanos",
              "PUE": "veo la puerta instalada", "VEN": "veo las ventanas instaladas"}
DIFERENCIA = {"TAB-PLA": "veo solo estructura", "TAB-EST": "no veo la estructura del tabique instalada",
              "CIE": "no veo el cielo falso instalado", "CER": "no veo el piso cubierto con cerámica",
              "ART": "no veo instalados el WC y el lavamanos", "PUE": "no veo la puerta instalada",
              "VEN": "no veo las ventanas instaladas"}


OBSERVADO = {"TAB-PLA": "solo estructura", "TAB-EST": "el tabique sin estructura", "CIE": "el cielo sin instalar",
             "CER": "el piso sin cerámica", "ART": "los artefactos sin instalar", "PUE": "el vano sin puerta",
             "VEN": "el vano sin ventana"}


def _recortes_csv():
    import csv
    if not RECORTES.exists():
        return {}
    filas = {}
    for f in csv.DictReader(RECORTES.open(encoding="utf-8")):
        filas.setdefault((f["recinto_id"], f["partida_id"]), f)
    return filas


def preguntar_imagen(recorte, pregunta, limite_s=None):
    """Una pregunta de sí/no/no_se sobre un recorte (bytes JPEG). Devuelve {"respuesta", "confianza"} o None."""
    from ia import contrato, llamar
    r = llamar("mirar", imagenes=[recorte], instruccion=INSTRUCCION + pregunta, esquema=contrato.ESQUEMA_PREGUNTA,
               limite_s=limite_s or config.LIMITE_VISION_S)
    if not isinstance(r, dict) or r.get("respuesta") not in ("si", "no", "no_se"):
        return None
    conf = r.get("confianza")
    return {"respuesta": r["respuesta"], "confianza": float(conf) if isinstance(conf, (int, float)) else None}


def estado_de(respuesta, si_indica):
    """sí/no sobre una pregunta que busca un rasgo, convertido en estado para una tarea declarada terminada."""
    if respuesta == "no_se":
        return "no_verificable"
    if (respuesta == "si") == ((si_indica or "terminada") == "terminada"):
        return "verificada"
    return "con_diferencia"


def preguntar_varias(recorte, pregunta, corridas=3, limite_s=None):
    """Las corridas salen juntas, con un solo límite de tiempo. Devuelve la lista de respuestas (None si una falló)."""
    from concurrent.futures import ThreadPoolExecutor
    limite = limite_s or config.LIMITE_VISION_S
    with ThreadPoolExecutor(max_workers=max(1, corridas)) as pool:
        futuros = [pool.submit(preguntar_imagen, recorte, pregunta, limite) for _ in range(corridas)]
        return [f.result(timeout=limite + 2) for f in futuros]


def decidir(respuestas, si_indica):
    """Por mayoría de las corridas. Devuelve (estado, respuesta_mayoritaria|None). Sin acuerdo: no_verificable."""
    if not respuestas or any(r is None for r in respuestas):
        return None
    cuenta = Counter(r["respuesta"] for r in respuestas)
    resp, n = cuenta.most_common(1)[0]
    if len(respuestas) > 1 and n < 2:
        return "no_verificable", None
    return estado_de(resp, si_indica), resp


def _recorte_de(captura, partida, recinto_id):
    """El recorte que se le muestra al modelo: el de recortes.csv si existe, y si no, una vista general. (bytes, ruta relativa)."""
    from . import recortes
    pano = Path(RAIZ) / captura["archivo"]
    if not pano.exists():
        return None
    fila = _recortes_csv().get((recinto_id, partida))
    destino = Path("demo") / "recortes" / (f"{captura['id']}_{partida}_{fila['cara']}.jpg" if fila else f"{captura['id']}_{partida}_vista.jpg")
    if fila:
        datos = recortes.recortar(pano, float(fila["yaw_grados"]), float(fila["pitch_grados"]), float(fila["fov_grados"]),
                                  Path(RAIZ) / destino)
    else:
        datos = recortes.vistas(pano, piso=partida == "CER")[0]
        (Path(RAIZ) / destino).parent.mkdir(parents=True, exist_ok=True)
        (Path(RAIZ) / destino).write_bytes(datos)
    return datos, str(destino)


def _en_vivo(c, t, captura, corridas):
    """Devuelve (estado, explicacion, recorte, corridas, observado), o None si no hay imagen, no responde o tarda."""
    p = c.execute("SELECT pregunta_visual, si_indica FROM partidas WHERE id=?", (t["partida_id"],)).fetchone()
    if not p or not p["pregunta_visual"]:
        return None
    hecho = _recorte_de(captura, t["partida_id"], t["recinto_id"])
    if not hecho:
        return None
    datos, ruta = hecho
    try:
        decision = decidir(preguntar_varias(datos, p["pregunta_visual"], corridas), p["si_indica"])
    except Exception:           # tiempo agotado o falla del modelo: se usa el resultado guardado
        return None
    if decision is None:
        return None
    estado, resp = decision
    from agente import avisos
    hora = captura["fecha_hora"][11:16]
    lugar = avisos.lugar(c, t["recinto_id"])
    if estado == "verificada":
        texto = f"En la imagen de las {hora} {VERIFICADA.get(t['partida_id'], 'veo lo declarado')} en el {lugar}."
        observado = "terminada"
    elif estado == "con_diferencia":
        texto = f"En la imagen de las {hora} {DIFERENCIA.get(t['partida_id'], 'no veo lo declarado')} en el {lugar}."
        observado = OBSERVADO.get(t["partida_id"], "algo distinto de lo declarado")
    else:
        texto = ("Con la imagen no pude confirmarlo: las corridas no coinciden o no se ve bien. Hay que mirarlo en terreno.")
        observado = "indeterminado"
    return estado, texto, ruta, corridas, observado


def verificar_con_imagen(tarea_id, en_vivo=False, corridas=3, con=None):
    with abrir(con) as c:
        t = c.execute("SELECT t.*, p.verificable_imagen FROM tareas t JOIN partidas p ON p.id=t.partida_id WHERE t.id=?",
                      (tarea_id,)).fetchone()
        if t["verificable_imagen"] == "no":
            motivo = ("Con una imagen no se puede distinguir la primera de la segunda mano: hay que mirarla en terreno."
                      if t["partida_id"] == "PIN-2" else
                      "Una imagen no permite acreditar esta partida: hay que mirarla en terreno.")
            return _guardar(c, tarea_id, None, "no_verificable", motivo, "regla", 0)
        captura = _captura(c, t["recinto_id"])
        if not captura:
            return _guardar(c, tarea_id, None, "no_verificable", "No hay imagen de hoy de este recinto.", "regla", 0)
        if t["verificable_imagen"] == "parcial":
            return _guardar(c, tarea_id, captura["id"], "no_verificable",
                            "Esta partida solo se ve en parte desde la panorámica: queda como declarado.", "regla", 0)
        if en_vivo and config.VISION in ("real", "en_vivo"):
            vivo = _en_vivo(c, t, captura, corridas)
            if vivo:
                estado, texto, recorte, n, observado = vivo
                previo = GUARDADOS.get(captura["id"])
                if previo and previo["estado"] != estado:       # la medición de la noche anterior dice otra cosa: se pregunta igual
                    estado, observado = "no_verificable", "indeterminado"
                    texto = ("La imagen de ahora no coincide con la que medí antes: no me alcanza para confirmarlo. "
                             "Hay que mirarlo en terreno.")
                return _guardar(c, tarea_id, captura["id"], estado, texto, "en_vivo", n, recorte) | {"observado": observado}
        guardado = GUARDADOS.get(captura["id"])
        if not guardado:
            return _guardar(c, tarea_id, captura["id"], "no_verificable", "Sin resultado guardado para esta imagen.",
                            "prueba", 0)
        explicacion = guardado["explicacion"] + (" (Resultado de la corrida de la noche anterior.)" if en_vivo else "")
        return _guardar(c, tarea_id, captura["id"], guardado["estado"], explicacion,
                        "guardado" if en_vivo else "prueba", 0) | {"observado": guardado["observado"]}
