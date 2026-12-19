"""Parámetros del agente. Cada integrante edita solo su sección."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    _raiz = Path(__file__).resolve().parent
    load_dotenv(_raiz / ".env")
    load_dotenv(_raiz / ".env.whatsapp")      # la configuración de WhatsApp que ya existía; no pisa lo de .env
except ImportError:  # python-dotenv es opcional para correr las pruebas
    pass

# ---------------------------------------------------------------- motor (Francisco)
REINTENTO_MIN = 30          # minutos simulados antes de repetir una pregunta sin respuesta
ESCALAMIENTO_MIN = 60       # minutos simulados antes de escalar a la jefa de terreno
HORA_REVISION = "18:00"     # hora de la revisión de la tarde anterior
HORA_LISTA = "18:15"        # lista priorizada para la jefa (decisión abierta: ¿jefa de obra o de terreno?)
DESTINO_LISTA = os.environ.get("DESTINO_LISTA", "PER-JO")
REPLICA_MIN = 30            # derecho a réplica del capataz ante una diferencia con la imagen
CANAL = os.environ.get("CANAL", "bandeja")      # bandeja | whatsapp | telegram
VISION = os.environ.get("VISION", "prueba")     # prueba | real

# ---------------------------------------------------------------- canal, voz e imagen (Tomás)
MODELOS = {
    "transcribir": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_TRANSCRIBIR", "gemini-3.8-flash")},
    "estructurar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_ESTRUCTURAR", "gemini-3.8-flash")},
    "mirar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_MIRAR", "gemini-3.1-pro-preview")},
    "redactar": {"proveedor": "gemini", "modelo": os.environ.get("MODELO_REDACTAR", "gemini-3.8-flash")},
}
# Nivel de «pensamiento» por tarea (low | medium | high; vacío = el de fábrica del modelo). low en voz ahorra unos 2,5 s.
PENSAMIENTO = {t: os.environ.get("PENSAMIENTO_" + t.upper(), d) for t, d in
               (("transcribir", "low"), ("estructurar", "low"), ("redactar", "low"), ("mirar", ""))}
LIMITE_VISION_S = 8
LIMITE_VOZ_S = 6
