"""Un solo punto de salida: bandeja, WhatsApp o Telegram, según config.CANAL.

Solo se escribe por WhatsApp a personas con teléfono registrado (personas.chat_id).
Los mensajes a las personas simuladas van a la bandeja y se ven en la vista.
"""
import config
from agente.db import abrir


def canal_de(mensaje):
    if config.CANAL == "bandeja" or not mensaje.get("chat_id"):
        return "bandeja"
    return config.CANAL


def enviar(mensaje):
    """Entrega un mensaje y devuelve el canal por el que salió."""
    destino = canal_de(mensaje)
    if destino == "whatsapp":
        from . import whatsapp
        return whatsapp.enviar(mensaje)
    if destino == "telegram":
        from . import telegram
        return telegram.enviar(mensaje)
    from . import bandeja
    return bandeja.enviar(mensaje)


def despachar(con=None):
    """Entrega los mensajes en 'pendiente' (después de confirmar la transacción que los creó)."""
    with abrir(con) as c:
        filas = [dict(f) for f in c.execute(
            """SELECT m.*, p.chat_id FROM mensajes m JOIN personas p ON p.id=m.persona_id
                WHERE m.canal='pendiente' AND m.direccion='saliente' ORDER BY m.id""")]
    salida = []
    for fila in filas:
        try:
            usado = enviar(fila)
        except Exception as exc:   # un canal caído no puede perder el mensaje: queda en la bandeja
            usado = "bandeja"
            fila["error"] = str(exc)
        with abrir() as c:
            c.execute("UPDATE mensajes SET canal=? WHERE id=?", (usado, fila["id"]))
        salida.append((fila["id"], usado))
    return salida
