"""Plan B si WhatsApp falla en el control de las 14:00: mismo agente, mismos mensajes, por Telegram.

Cada persona abre el bot y escribe /start; su chat_id va en TELEFONOS_REALES (PER-CAP-TAB:123456789).
Los botones son inline: el callback lleva «MSG-0001|Dormitorio» igual que en WhatsApp. Sin webhook ni túnel:
se consulta con getUpdates (sondear). El token va en TELEGRAM_BOT_TOKEN y nunca se imprime.
"""
import json
import os
import time

import httpx

from agente.db import abrir

API = "https://api.telegram.org/bot"


class TelegramError(RuntimeError):
    pass


def _token(env=None):
    token = ((env if env is not None else os.environ).get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        raise TelegramError("Falta TELEGRAM_BOT_TOKEN en el entorno.")
    return token


def carga_de(mensaje):
    cuerpo = {"chat_id": str(mensaje["chat_id"]), "text": mensaje["texto"][:4096]}
    botones = json.loads(mensaje["botones"]) if mensaje.get("botones") else []
    if botones:
        cuerpo["reply_markup"] = {"inline_keyboard": [[{"text": b, "callback_data": f"{mensaje['id']}|{b}"[:64]}
                                                       for b in botones]]}
    return cuerpo


def enviar(mensaje, cliente=None, env=None):
    token = _token(env)
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=20)
    try:
        r = cliente.post(f"{API}{token}/sendMessage", json=carga_de(mensaje))
        if not r.is_success:
            raise TelegramError(f"Telegram rechazó el mensaje (HTTP {r.status_code}).")
        return "telegram"
    except httpx.HTTPError as exc:
        raise TelegramError(f"No se pudo llamar a Telegram ({type(exc).__name__}).") from exc
    finally:
        if propio:
            cliente.close()


def persona_de(c, chat):
    f = c.execute("SELECT id FROM personas WHERE chat_id=?", (str(chat),)).fetchone()
    return f[0] if f else None


def procesar(actualizacion, cliente=None, env=None):
    """Una actualización de getUpdates → registrar_entrante. Devuelve (tipo, persona) o None."""
    from canal.entrantes import registrar_entrante
    if "callback_query" in actualizacion:
        q = actualizacion["callback_query"]
        chat = q["message"]["chat"]["id"]
        ident, _, boton = (q.get("data") or "").partition("|")
        with abrir() as c:
            persona = persona_de(c, chat)
        if persona:
            registrar_entrante(persona, None, boton, ident if ident.startswith("MSG-") else None)
            return ("boton", persona)
        return None
    m = actualizacion.get("message") or {}
    chat = (m.get("chat") or {}).get("id")
    if chat is None or "text" not in m or m["text"].startswith("/"):
        return None
    with abrir() as c:
        persona = persona_de(c, chat)
    if not persona:
        return ("desconocido", chat)
    registrar_entrante(persona, m["text"])
    return ("texto", persona)


def sondear(cliente=None, env=None, desde=0):
    """Una vuelta de getUpdates. Devuelve el siguiente offset."""
    token = _token(env)
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=35)
    try:
        r = cliente.get(f"{API}{token}/getUpdates", params={"offset": desde, "timeout": 20})
        r.raise_for_status()
        for u in r.json().get("result", []):
            procesar(u)
            desde = u["update_id"] + 1
        return desde
    finally:
        if propio:
            cliente.close()


def main():
    desde = 0
    while True:
        try:
            desde = sondear(desde=desde)
        except (httpx.HTTPError, TelegramError):
            time.sleep(3)


if __name__ == "__main__":
    main()
