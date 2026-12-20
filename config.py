"""Parámetros del agente. Cada integrante edita solo su sección."""
import os
from pathlib import Path

# EN VIVO = teléfonos reales por WhatsApp. Solo lo enciende en_vivo.bat (CANCHA_EN_VIVO=1).
EN_VIVO = os.environ.get("CANCHA_EN_VIVO") == "1"
SOLO_EN_VIVO = ("CANAL", "TELEFONOS_REALES", "DESTINO_LISTA")

try:
    from dotenv import dotenv_values, load_dotenv
    _raiz = Path(__file__).resolve().parent
    load_dotenv(_raiz / ".env")
    # De .env.whatsapp se toman las credenciales siempre, pero CANAL, TELEFONOS_REALES y DESTINO_LISTA solo en vivo:
    # así las pruebas, los ensayos y los videos nunca escriben a un teléfono real. No pisa lo que ya esté definido.
    for _k, _v in dotenv_values(_raiz / ".env.whatsapp").items():
        if _v is None or (not EN_VIVO and _k in SOLO_EN_VIVO):
            continue
        if _k not in os.environ or (_k == "TELEFONOS_REALES" and not os.environ[_k].strip()):
            os.environ[_k] = _v
    _otro = os.environ.get("CANCHA_ENV_FILE")  # otro .env (lo fija iniciar_demo.bat); la clave no se copia a esta carpeta
    if _otro and Path(_otro).is_file():
        load_dotenv(_otro)
except ImportError:  # python-dotenv es opcional para correr las pruebas
    pass

# ---------------------------------------------------------------- motor
REINTENTO_MIN = 30          # minutos simulados antes de repetir una pregunta sin respuesta
ESCALAMIENTO_MIN = 60       # solo referencia: el escalamiento es siempre a las 19:00, en un solo mensaje (agenda.calendario)
HORA_REVISION = "18:00"     # hora de la revisión de la tarde anterior
HORA_LISTA = "18:15"        # lista corta para el jefe de terreno (ESPEC §4)
HORA_LLEGADA_UTIL = "07:30" # una llegada de material cuenta para las tareas de ese día solo si llega a esta hora o antes
# El escenario reserva la decisión al jefe de terreno, aun con un .env de la demo anterior.
DESTINO_LISTA = "PER-JT" if EN_VIVO else os.environ.get("DESTINO_LISTA", "PER-JT")
REPLICA_MIN = 30            # derecho a réplica del capataz ante una diferencia con la imagen
CANAL = os.environ.get("CANAL", "bandeja")      # bandeja | whatsapp | telegram
VISION = os.environ.get("VISION", "prueba")     # prueba | real

# ---------------------------------------------------------------- canal, voz e imagen
MODELOS = {
    "transcribir": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_TRANSCRIBIR", "gemini-3.8-flash")},
    # 19-dic (R8): flash-lite con la guía del catálogo leyó 6/6 frases; flash volvió vacío 4/4 (IA-VIVO y LECTURA)
    "estructurar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_ESTRUCTURAR", "gemini-3.5-flash-lite")},
    "mirar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_MIRAR", "gemini-3.1-pro-preview")},
    "redactar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_REDACTAR", "gemini-3.8-flash")},
    "interpretar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_INTERPRETAR", "gemini-3.8-flash")},
}
# Nivel de «pensamiento» por tarea (low | medium | high; vacío = el de fábrica del modelo). low en voz ahorra unos 2,5 s.
PENSAMIENTO = {t: os.environ.get("PENSAMIENTO_" + t.upper(), d) for t, d in
               (("transcribir", "low"), ("estructurar", "low"), ("redactar", "low"), ("mirar", ""),
                ("interpretar", "low"))}
LIMITE_VISION_S = 8
LIMITE_VOZ_S = 6
LIMITE_TEXTO_S = 4          # tope para que el modelo entienda una respuesta escrita; pasado eso, repregunta con botones

# ---------------------------------------------------------------- jornada y agenda (ESPEC_FINAL §4)
TINI = os.environ.get("TINI", "08:00")              # inicio de la jornada
TFIN = os.environ.get("TFIN", "18:00")              # término de la jornada (lunes a viernes)
TFIN_SABADO = os.environ.get("TFIN_SABADO", "13:00")
FERIADOS = [f for f in os.environ.get("FERIADOS", "2026-12-08,2026-12-25,2027-01-01").split(",") if f]
HORAS_JORNADA = 8           # horas efectivas por persona y día, para las horas-hombre en riesgo
MARGEN_CONTEO = 1.2         # conteo dirigido si stock < 1,2 × requerido acumulado de mañana (ESPEC §3.1)
DIAS_SIN_CONTEO = 7         # o si el material lleva más de 7 días sin conteo físico
VIGENCIA_CONTEO_H = 24      # un conteo físico manda sobre el ERP durante 24 horas
