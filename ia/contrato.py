"""Lo que el modelo puede devolver, en el formato que el código acepta. Cualquier otra cosa se descarta.

Cada validador normaliza: tipos raros («50», «50%», «Confirma», «15-12-2026», «8:00») se llevan al formato del código
y lo que falta queda con su valor por defecto (None o lista vacía). Nunca lanza: si no queda nada que sirva, None."""
import re

from .gemini import objeto

TAREAS = ("transcribir", "estructurar", "mirar", "redactar", "interpretar", "clasificar")

ESQUEMA_ESTRUCTURA = objeto({
    "texto_original": {"type": "STRING"},
    "tareas": {"type": "ARRAY", "items": objeto({
        "tarea_id": {"type": "STRING"}, "avance_declarado_pct": {"type": "NUMBER"},
        "cantidad": {"type": "NUMBER"}, "causa": {"type": "STRING"},
        "recinto_mencionado": {"type": "STRING"}}, ["tarea_id"])}}, ["texto_original", "tareas"])

ESQUEMA_VISION = objeto({
    "observado": {"type": "STRING", "enum": ["no_iniciada", "solo_estructura", "placa_instalada", "terminada", "indeterminado"]},
    "suficiente": {"type": "BOOLEAN"}, "motivo": {"type": "STRING"}})

ESQUEMA_PREGUNTA = objeto({
    "respuesta": {"type": "STRING", "enum": ["si", "no", "no_se"]},
    "confianza": {"type": "NUMBER"}})

ESQUEMA_RESPUESTA = objeto({
    "intencion": {"type": "STRING", "enum": ["confirma", "niega", "no_sabe", "parcial", "no_entiendo"]},
    "cantidad": {"type": "NUMBER"}, "fecha": {"type": "STRING"}, "hora": {"type": "STRING"}}, ["intencion"])

CAUSAS = {"material", "equipo", "mano_obra", "subcontrato", "protocolo", "tarea_previa"}
_CAUSA_SINONIMOS = {"cuadrilla": "mano_obra", "mano de obra": "mano_obra", "gente": "mano_obra", "personal": "mano_obra",
                    "materiales": "material", "equipos": "equipo", "andamio": "equipo", "subcontratista": "subcontrato",
                    "previa": "tarea_previa", "tarea previa": "tarea_previa", "ito": "protocolo"}

# Conjunto cerrado de intenciones de una pregunta (ESPEC §23.6). El modelo solo elige una; el código responde.
INTENCIONES = ("dueno", "cuando_actua", "hasta_donde", "como_se_corrige", "que_necesita",
               "estado", "que_parte_manana", "ppc", "reservas", "stock", "sin_respuesta",
               "last_planner", "datos_fuentes", "identidad_ia", "privacidad",
               "competencia", "usuarios_ganan", "negocio", "fuera_de_tema")

ESQUEMA_INTENCION = objeto({
    "intencion": {"type": "STRING", "enum": list(INTENCIONES)},
    "recinto": {"type": "STRING"}}, ["intencion"])


def _numero(x):
    """50, 50.0, «50», «50 %», «50,5» → float; lo demás → None. bool no es número."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        m = re.fullmatch(r"\s*(\d{1,6}(?:[.,]\d+)?)\s*%?\s*", x)
        if m:
            return float(m.group(1).replace(",", "."))
    return None


def _causa(x):
    if not isinstance(x, str):
        return None
    t = x.strip().lower().replace("-", "_")
    if t in CAUSAS:
        return t
    return _CAUSA_SINONIMOS.get(t.replace("_", " "))


def validar_estructura(data, catalogo):
    """Descarta ids inventados y causas fuera de la lista. Devuelve None si no queda nada que sirva.
    Cada tarea sale con todas sus claves: tarea_id, avance_declarado_pct (0-100 o None), cantidad (>0 o None), causa."""
    if not isinstance(data, dict) or not isinstance(data.get("tareas"), list):
        return None
    catalogo = set(catalogo or ())
    limpias, vistas = [], set()
    for t in data["tareas"]:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("tarea_id") or "").strip().upper()
        if re.fullmatch(r"T\d{3}", tid):
            tid = f"T-{tid[1:]}"
        if tid not in catalogo or tid in vistas:
            continue
        vistas.add(tid)
        pct = _numero(t.get("avance_declarado_pct"))
        if pct == 0:
            continue          # 0 % no es un avance: no se manda (quien lee haría «0 or 100» = terminada); el cierre pregunta
        cantidad = _numero(t.get("cantidad"))
        limpias.append({"tarea_id": tid,
                        "avance_declarado_pct": pct if pct is not None and 0 <= pct <= 100 else None,
                        "cantidad": cantidad if cantidad is not None and 0 < cantidad < 100000 else None,
                        "causa": _causa(t.get("causa"))})
    return {"texto_original": str(data.get("texto_original") or ""), "tareas": limpias} if limpias else None


_INTENCION_RESPUESTA = {"confirma": "confirma", "si": "confirma", "sí": "confirma", "confirmado": "confirma",
                        "niega": "niega", "no": "niega", "negativo": "niega",
                        "no_sabe": "no_sabe", "no sabe": "no_sabe", "nosabe": "no_sabe", "no_se": "no_sabe",
                        "parcial": "parcial"}


def _fecha(x):
    s = str(x or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
    if m:
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    return None


def _hora(x):
    s = str(x or "").strip().lower().replace(".", ":").replace(" hrs", "").replace("hrs", "").replace("h", ":00")
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::00)?", s)
    return f"{int(m[1]):02d}:{m[2]}" if m else None


def validar_respuesta(data):
    """Lo que el modelo entendió de una respuesta corta. Solo pasan intención, cantidad, fecha y hora con formato válido.
    Siempre trae las cuatro claves; «no_entiendo» o algo fuera de la lista → None (el código repregunta con botones)."""
    if not isinstance(data, dict):
        return None
    intencion = _INTENCION_RESPUESTA.get(str(data.get("intencion") or "").strip().lower())
    if not intencion:
        return None
    cantidad = _numero(data.get("cantidad"))
    return {"intencion": intencion,
            "cantidad": cantidad if cantidad is not None and 0 < cantidad < 100000 else None,
            "fecha": _fecha(data.get("fecha")),
            "hora": _hora(data.get("hora"))}


_SI_NO = {"si": "si", "sí": "si", "yes": "si", "no": "no", "no_se": "no_se", "no se": "no_se", "no sé": "no_se",
          "nose": "no_se", "indeterminado": "no_se"}
OBSERVADO = ("no_iniciada", "solo_estructura", "placa_instalada", "terminada", "indeterminado")


def validar_mirar(data, esquema=None):
    """Lo que el modelo vio en una imagen, con todas sus claves. Pregunta de sí/no: {"respuesta", "confianza"}.
    Observación: {"observado", "suficiente", "motivo"}. Fuera de formato → None."""
    if not isinstance(data, dict):
        return None
    if esquema is ESQUEMA_PREGUNTA or "respuesta" in data:
        respuesta = _SI_NO.get(str(data.get("respuesta") or "").strip().lower())
        if not respuesta:
            return None
        conf = _numero(data.get("confianza"))
        return {"respuesta": respuesta, "confianza": conf if conf is not None and 0 <= conf <= 1 else None}
    if esquema is None or esquema is ESQUEMA_VISION:
        observado = str(data.get("observado") or "").strip().lower()
        if observado not in OBSERVADO:
            return None
        return {"observado": observado, "suficiente": data.get("suficiente") is True,
                "motivo": str(data.get("motivo") or "")[:300]}
    return data          # otro esquema que pidió quien llama: lo valida él


def validar_intencion(data):
    """{"intencion": una de INTENCIONES, "recinto": str|None} o None. El recinto se revisa contra el texto en
    ia.intencion (el modelo no puede nombrar un recinto que la persona no dijo)."""
    if not isinstance(data, dict):
        return None
    intencion = str(data.get("intencion") or "").strip().lower()
    if intencion not in INTENCIONES:
        return None
    recinto = data.get("recinto")
    recinto = recinto.strip()[:40] if isinstance(recinto, str) and recinto.strip() else None
    return {"intencion": intencion, "recinto": recinto}


# ---------------------------------------------------------------- transcripción (R9)
# Con silencio o ruido el modelo inventaba texto («Oye, Pedro, mira… En el 402…», «T-020, 64 % de avance»). Antes de
# llamar, ia/audio.py mide si hay voz; esto es la defensa de después.
_VACIO = re.compile(r"^\W*(vac[ií]o|texto vac[ií]o|sin voz|silencio|nada|inaudible|ininteligible|ruido|m[uú]sica|"
                    r"no se (entiende|oye|escucha)( nada)?)\W*$", re.I)
_ANOTACION = re.compile(r"[\[\(][^\]\)]{0,40}\b(ruido|inaudible|ininteligible|silencio|m[uú]sica|risas?|tos|pausa|"
                        r"incomprensible|vac[ií]o|sonido|golpes?|martill\w*)\b[^\]\)]{0,40}[\]\)]", re.I)
# Nombres de pila comunes en Chile (sin los que también son palabras: Rosa, Pilar, Luz, Paz, Blanca, Clara, Cruz,
# Julio, Domingo, Santiago…). Un nombre propio no entra a la conversación (roles, no nombres).
NOMBRES = frozenset("""
Pedro Juan José Jose Luis Carlos Jorge Manuel Francisco Diego Miguel Andrés Andres Javier Patricio Rodrigo Cristián
Cristian Felipe Sebastián Sebastian Tomás Tomas Matías Matias Nicolás Nicolas Gonzalo Claudio Marcelo Sergio Héctor
Hector Raúl Raul Mario Víctor Victor Ricardo Fernando Alejandro Pablo Daniel Roberto Eduardo Óscar Oscar Hugo Alberto
Arturo Mauricio Ignacio Joaquín Joaquin Benjamín Benjamin Vicente Agustín Agustin Esteban Hernán Hernan Iván Ivan
Jaime Ramón Ramon René Rene Rubén Ruben Samuel Simón Simon Fabián Fabian Leonardo Martín Martin Alexis Bastián
Bastian Cristóbal Cristobal Enrique Ernesto Gabriel Guillermo Gustavo Humberto Lucas Moisés Moises Nelson Orlando
Osvaldo Rafael Ramiro Rolando Waldo Germán German Emilio Marco Marcos Alonso Maximiliano
María Maria Ana Carla Camila Javiera Daniela Andrea Paula Valentina Francisca Constanza Catalina Fernanda Carolina
Claudia Paola Marcela Lorena Verónica Veronica Alejandra Gabriela Natalia Pamela Patricia Carmen Isabel Josefa
Antonia Florencia Ignacia Macarena Bárbara Barbara Cecilia Elena Gloria Jessica Karina Katherine Laura Lucía Lucia
Margarita Mónica Monica Silvia Sofía Sofia Susana Teresa Ximena Yolanda Viviana Inés Ines Marta Sandra Romina
""".split())
_NOMBRE = re.compile(r"\b(?:(?:don|doña|Don|Doña)\s+)?(" + "|".join(sorted(NOMBRES, key=len, reverse=True)) + r")\b")
_CODIGO = re.compile(r"\bT\s?-?\s?\d{3}\b")


def nombres_en(texto):
    return [m.group(1) for m in _NOMBRE.finditer(texto or "")]


def _sin_nombres(texto):
    t = _NOMBRE.sub("", texto)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;:])\s*(?=[,.;:!?])", "", t)
    t = re.sub(r"(^|[.!?¿¡]\s*)[,;:]\s*", r"\1", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,;:")


def validar_transcripcion(texto, seg=None, evidencia=None):
    """Texto de la nota de voz, o None si no hay nada que creerle.
    - «VACIO» (lo que pide la instrucción cuando no hay voz clara), «silencio», «[ruido]»… → None.
    - Más palabras de las que caben en la duración (5 por segundo + 4) → None: es inventado.
    - Un nombre de pila o un código «T-0xx» cuando el audio no mostró voz medible (evidencia ≠ «voz») → None.
      Con voz medida, el nombre se quita (roles, no nombres) y el código queda: todo avance pasa por «¿Correcto?»."""
    if not isinstance(texto, str):
        return None
    t = texto.strip().strip("`\"'«»“”").strip()
    if not t or _VACIO.match(t) or re.match(r"^\W*vac[ií]o\b", t, re.I):
        return None
    t = re.sub(r"\s{2,}", " ", _ANOTACION.sub(" ", t)).strip()
    if len(re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñü]", t)) < 3:
        return None
    if seg and seg > 0 and len(t.split()) > 5 * float(seg) + 4:
        return None
    medida = evidencia == "voz"
    if not medida and (nombres_en(t) or _CODIGO.search(t)):
        return None
    if nombres_en(t):
        t = _sin_nombres(t)
        t = t[:1].upper() + t[1:]
    return t if len(re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñü]", t)) >= 3 else None
