"""Audio a texto. Falla sin ruido: devuelve None y quien llama pide el audio de nuevo o que lo escriban."""
from ia import llamar


def transcribir(audio, mime="audio/ogg"):
    """WhatsApp manda «audio/ogg; codecs=opus»; el modelo solo acepta «audio/ogg» (se corta en llamar)."""
    if not audio or len(audio) < 800:      # un audio en silencio pesa casi nada
        return None
    texto = llamar("transcribir", audio=audio, mime=mime)
    texto = (texto or "").strip()
    return texto if len(texto) >= 3 else None
