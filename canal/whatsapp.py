"""WhatsApp Cloud API: salida (texto y botones), entrada (webhook firmado) y descarga de audio.

Lo que hay que respetar (ver README, «Controles de WhatsApp»):
- ventana de 24 h: fuera de ella solo entran plantillas (error 131047); el viernes/sábado se abre escribiendo «hola»;
- un mensaje cada 6 s por usuario (131056); hasta 5 destinatarios de prueba (131030);
- botones: hasta 3 y 20 caracteres cada uno; el id del botón lleva el id del mensaje: «MSG-0001|Dormitorio»;
- el enlace del audio vence en 5 min: se descarga apenas llega, y a Gemini va como audio/ogg sin «; codecs=opus»;
- el webhook responde 200 de inmediato, valida X-Hub-Signature-256 y descarta ids repetidos;
- token de usuario del sistema permanente (el temporal vence y da el error 190).
Las claves se leen del entorno y nunca se imprimen.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import time
from urllib.parse import urlsplit

import httpx

from agente.db import abrir

LOG = logging.getLogger("uvicorn.error")
RUTA = "/webhook/whatsapp"
MAX_AUDIO = 12 * 1024 * 1024
ESPERA_S = 6
_ultimo = {}


class WhatsAppError(RuntimeError):
    def __init__(self, mensaje, codigo=None):
        super().__init__(mensaje)
        self.codigo = codigo


def configuracion(env=None):
    env = env if env is not None else os.environ
    faltan = [n for n in ("TOKEN", "PHONE_NUMBER_ID") if not (env.get("WHATSAPP_" + n) or "").strip()]
    if faltan:
        raise WhatsAppError("Falta WHATSAPP_" + " y WHATSAPP_".join(faltan) + " en el entorno.")
    version = env.get("WHATSAPP_VERSION") or "v27.0"
    if not re.fullmatch(r"v[0-9]{1,2}\.[0-9]", version):
        raise WhatsAppError("Versión de Graph API inválida.")
    return {"token": env["WHATSAPP_TOKEN"].strip(), "telefono": env["WHATSAPP_PHONE_NUMBER_ID"].strip(),
            "secreto": (env.get("WHATSAPP_APP_SECRET") or "").strip(), "verificar": (env.get("WHATSAPP_VERIFY_TOKEN") or "").strip(),
            "graph": "https://graph.facebook.com/" + version,
            "plantilla": env.get("WHATSAPP_PLANTILLA_APERTURA") or "hello_world",
            "idioma": env.get("WHATSAPP_IDIOMA_APERTURA") or "en_US"}


def numero(valor):
    """Solo dígitos, con código de país («+56 9 1234 5678» → «56912345678»)."""
    digitos = re.sub(r"\D", "", str(valor or ""))
    if not re.fullmatch(r"[1-9][0-9]{7,14}", digitos):
        raise WhatsAppError("Teléfono inválido: usa el número completo con código de país.")
    return digitos


def carga_de(mensaje, destino):
    """El cuerpo de la petición para un mensaje saliente."""
    base = {"messaging_product": "whatsapp", "to": destino}
    botones = json.loads(mensaje["botones"]) if mensaje.get("botones") else []
    texto = mensaje["texto"]
    if botones:
        if len(botones) > 3 or any(len(b) > 20 for b in botones):
            raise WhatsAppError("WhatsApp admite hasta 3 botones de 20 caracteres.")
        return {**base, "type": "interactive", "interactive": {
            "type": "button", "body": {"text": texto[:1024]},
            "action": {"buttons": [{"type": "reply", "reply": {"id": f"{mensaje['id']}|{b}"[:256], "title": b}}
                                   for b in botones]}}}
    if len(texto) > 4096:
        texto = texto[:3990].rsplit(" ", 1)[0] + "…"
    return {**base, "type": "text", "text": {"body": texto, "preview_url": False}}


def _codigo(respuesta):
    try:
        return int(respuesta.json()["error"]["code"])
    except (KeyError, ValueError, TypeError):
        return respuesta.status_code


def _espaciar(destino):
    """WhatsApp limita a un mensaje cada 6 s por usuario (131056)."""
    falta = ESPERA_S - (time.monotonic() - _ultimo.get(destino, -ESPERA_S))
    if falta > 0:
        time.sleep(min(falta, ESPERA_S))
    _ultimo[destino] = time.monotonic()


def enviar(mensaje, cliente=None, env=None):
    """Entrega un mensaje por WhatsApp. Devuelve «whatsapp»; si no se pudo, lanza WhatsAppError
    y quien despacha lo deja en la bandeja (nunca se pierde)."""
    cfg = configuracion(env)
    destino = numero(mensaje["chat_id"])
    cuerpo = carga_de(mensaje, destino)
    _espaciar(destino)
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=20, follow_redirects=False)
    try:
        r = cliente.post(f"{cfg['graph']}/{cfg['telefono']}/messages", json=cuerpo,
                         headers={"Authorization": "Bearer " + cfg["token"]})
        if r.is_success:
            return "whatsapp"
        codigo = _codigo(r)
        if codigo == 131047:       # ventana de 24 h cerrada: se abre con una plantilla y el mensaje queda en la bandeja
            cliente.post(f"{cfg['graph']}/{cfg['telefono']}/messages", headers={"Authorization": "Bearer " + cfg["token"]},
                         json={"messaging_product": "whatsapp", "to": destino, "type": "template",
                               "template": {"name": cfg["plantilla"], "language": {"code": cfg["idioma"]}}})
            raise WhatsAppError("Ventana de 24 h cerrada: la persona tiene que escribir «hola».", codigo)
        if codigo == 190:
            raise WhatsAppError("El token de WhatsApp venció. Usa el token permanente del usuario del sistema.", codigo)
        raise WhatsAppError(f"WhatsApp rechazó el mensaje (código {codigo}).", codigo)
    except httpx.HTTPError as exc:
        raise WhatsAppError(f"No se pudo llamar a WhatsApp ({type(exc).__name__}).") from exc
    finally:
        if propio:
            cliente.close()


def descargar_audio(medio, cliente=None, env=None):
    """Baja el audio apenas llega (el enlace vence a los 5 min). Devuelve (bytes, mime sin «; codecs»)."""
    cfg = configuracion(env)
    ident = str(medio.get("id", ""))
    if not re.fullmatch(r"[0-9]{1,40}", ident):
        raise WhatsAppError("Audio sin identificador válido.")
    cab = {"Authorization": "Bearer " + cfg["token"]}
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=35, follow_redirects=False)
    try:
        r = cliente.get(f"{cfg['graph']}/{ident}", params={"phone_number_id": cfg["telefono"]}, headers=cab)
        r.raise_for_status()
        datos = r.json()
        sitio = urlsplit(datos["url"])
        dominio = (sitio.hostname or "").lower()
        if (sitio.scheme != "https" or sitio.port not in (None, 443) or sitio.username is not None or not (
                dominio == "lookaside.fbsbx.com" or dominio.endswith(".whatsapp.net") or dominio.endswith(".fbcdn.net"))):
            raise WhatsAppError("Origen de audio no reconocido.")
        if int(datos.get("file_size") or 0) > MAX_AUDIO:
            raise WhatsAppError("La nota excede los 12 MB.")
        mime = (datos.get("mime_type") or medio.get("mime_type") or "audio/ogg").split(";")[0].strip()
        d = cliente.get(datos["url"], headers=cab)
        d.raise_for_status()
        if len(d.content) > MAX_AUDIO:
            raise WhatsAppError("La nota excede los 12 MB.")
        huella = medio.get("sha256") or datos.get("sha256") or ""
        if re.fullmatch("[a-fA-F0-9]{64}", huella) and not hmac.compare_digest(
                hashlib.sha256(d.content).hexdigest(), huella.lower()):
            raise WhatsAppError("La nota de voz llegó dañada.")
        return d.content, mime
    except httpx.HTTPError as exc:
        raise WhatsAppError(f"No se pudo descargar el audio ({type(exc).__name__}).") from exc
    finally:
        if propio:
            cliente.close()


# ---------------------------------------------------------------- entrada
ESQUEMA = "CREATE TABLE IF NOT EXISTS wa_vistos(id TEXT PRIMARY KEY, hora TEXT)"


def firma_valida(secreto, cuerpo, cabecera):
    if not secreto or not re.fullmatch("sha256=[a-f0-9]{64}", cabecera or ""):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, cabecera[7:])


def persona_de(c, telefono):
    digitos = re.sub(r"\D", "", telefono or "")
    for f in c.execute("SELECT id, chat_id FROM personas WHERE chat_id IS NOT NULL"):
        if re.sub(r"\D", "", f["chat_id"]) == digitos:
            return f["id"]
    return None


def visto(c, ident):
    """Devuelve True si el id ya se procesó (WhatsApp reintenta y a veces duplica)."""
    c.execute(ESQUEMA)
    try:
        c.execute("INSERT INTO wa_vistos(id, hora) VALUES(?, datetime('now'))", (ident,))
        return False
    except Exception:
        return True


def eventos(carga):
    """Mensajes y estados del cuerpo del webhook, ya aplanados."""
    if not isinstance(carga, dict) or carga.get("object") != "whatsapp_business_account":
        return
    for entrada in carga.get("entry") or []:
        for cambio in (entrada.get("changes") or []) if isinstance(entrada, dict) else []:
            valor = cambio.get("value") or {}
            for m in valor.get("messages") or []:
                yield ("mensaje", m)
            for s in valor.get("statuses") or []:
                yield ("estado", s)


def _responder_desconocido(telefono, env=None):
    """Un número que no está en la obra recibe una frase fija, una vez por día. No entra a ninguna conversación."""
    try:
        with abrir() as c:
            if visto(c, f"desconocido:{telefono}:{time.strftime('%Y-%m-%d')}"):
                return
        enviar({"id": "-", "texto": "Este número no está registrado en la obra. Pide que te agreguen para poder ayudarte.",
                "botones": None, "chat_id": telefono}, env=env)
    except WhatsAppError:
        pass


def procesar(carga, env=None):
    """Reparte lo que llegó. Los audios se descargan y transcriben aquí, fuera de la respuesta del webhook."""
    from canal.entrantes import registrar_entrante
    from voz.transcribir import transcribir
    salida = []
    for tipo, e in eventos(carga):
        if tipo == "estado":
            if e.get("status") == "failed":
                LOG.warning("WhatsApp no entregó un mensaje (estado failed).")
            continue
        with abrir() as c:
            if visto(c, e.get("id", "")):
                continue
            persona = persona_de(c, e.get("from"))
        if not persona:
            salida.append(("desconocido", e.get("from")))
            _responder_desconocido(e.get("from"), env)
            continue
        kind = e.get("type")
        if kind == "text":
            registrar_entrante(persona, e["text"]["body"])
        elif kind == "interactive":
            r = (e["interactive"].get("button_reply") or e["interactive"].get("list_reply") or {})
            ident, _, boton = (r.get("id") or "").partition("|")
            registrar_entrante(persona, None, boton or r.get("title"), ident if ident.startswith("MSG-") else None)
        elif kind == "button":
            registrar_entrante(persona, None, e["button"].get("text"))
        elif kind == "audio":
            try:
                audio, mime = descargar_audio(e["audio"], env=env)
                texto = transcribir(audio, mime)
            except WhatsAppError:
                texto = None
            registrar_entrante(persona, texto or "")
        salida.append((kind, persona))
    return salida


def crear_webhook(env=None):
    """Aplicación pública mínima: nada más que el webhook."""
    from fastapi import BackgroundTasks, FastAPI, Request
    from fastapi.responses import PlainTextResponse, Response
    cfg = configuracion(env) if env is not None else None
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    def datos():
        return cfg or configuracion()

    @app.get(RUTA)
    async def verificar(request: Request):
        q = request.query_params
        esperado = datos()["verificar"]
        if (q.get("hub.mode") != "subscribe" or not q.get("hub.challenge") or not esperado
                or not hmac.compare_digest(q.get("hub.verify_token", "").encode(), esperado.encode())):
            return Response(status_code=403)
        return PlainTextResponse(q["hub.challenge"], headers={"Cache-Control": "no-store"})

    @app.post(RUTA)
    async def evento(request: Request, fondo: BackgroundTasks):
        cuerpo = await request.body()
        if len(cuerpo) > 3 * 1024 * 1024:
            return Response(status_code=413)
        if not firma_valida(datos()["secreto"], cuerpo, request.headers.get("x-hub-signature-256", "")):
            return Response(status_code=403)
        try:
            carga = json.loads(cuerpo)
        except (ValueError, RecursionError):
            return Response(status_code=400)
        fondo.add_task(procesar, carga)       # se responde 200 ya; el trabajo sigue después
        return Response(status_code=200)

    return app


def verificar(env=None, cliente=None):
    """Control 1, primera mitad: ¿el token y el número sirven? Devuelve (ok, texto). No imprime ningún secreto."""
    try:
        cfg = configuracion(env)
    except WhatsAppError as exc:
        return False, str(exc)
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=15, follow_redirects=False)
    try:
        r = cliente.get(f"{cfg['graph']}/{cfg['telefono']}", params={"fields": "verified_name,quality_rating"},
                        headers={"Authorization": "Bearer " + cfg["token"]})
        if r.is_success:
            return True, "El token y el número de WhatsApp responden."
        codigo = _codigo(r)
        if codigo == 190:
            return False, "El token venció (error 190). Genera el token permanente del usuario del sistema."
        return False, f"Meta rechazó la consulta (código {codigo}). Revisa que el token y el número sean de la misma cuenta."
    except httpx.HTTPError as exc:
        return False, f"No se pudo llamar a Meta ({type(exc).__name__})."
    finally:
        if propio:
            cliente.close()


def apertura(env=None, cliente=None):
    """Control 1, segunda mitad: manda la plantilla de apertura (hello_world) a cada teléfono registrado.

    Devuelve [(persona_id, "ok" | motivo)]. Nunca muestra números."""
    from agente.db import aplicar_telefonos
    aplicar_telefonos()
    cfg = configuracion(env)
    resultado = []
    with abrir() as c:
        filas = [dict(f) for f in c.execute("SELECT id, nombre, chat_id FROM personas WHERE chat_id IS NOT NULL ORDER BY id")]
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=20, follow_redirects=False)
    try:
        for f in filas:
            try:
                destino = numero(f["chat_id"])
            except WhatsAppError:
                resultado.append((f["id"], "teléfono inválido en TELEFONOS_REALES"))
                continue
            _espaciar(destino)
            r = cliente.post(f"{cfg['graph']}/{cfg['telefono']}/messages", headers={"Authorization": "Bearer " + cfg["token"]},
                             json={"messaging_product": "whatsapp", "to": destino, "type": "template",
                                   "template": {"name": cfg["plantilla"], "language": {"code": cfg["idioma"]}}})
            resultado.append((f["id"], "ok" if r.is_success else f"rechazado (código {_codigo(r)})"))
    finally:
        if propio:
            cliente.close()
    return resultado


def main(argv=None):
    import sys
    orden = (argv if argv is not None else sys.argv[1:] or ["servir"])[0]
    if orden == "verificar":
        ok, texto = verificar()
        print(texto)
        return 0 if ok else 1
    if orden == "apertura":
        try:
            resultado = apertura()
        except WhatsAppError as exc:
            print(exc)
            return 1
        if not resultado:
            print("Ninguna persona tiene teléfono registrado. Define TELEFONOS_REALES en .env (ver .env.example).")
            return 1
        for persona, estado in resultado:
            print(f"{persona}: {estado}")
        return 0 if all(e == "ok" for _, e in resultado) else 1
    if orden != "servir":
        print("Uso: python -m canal.whatsapp [servir | verificar | apertura]")
        return 2
    import uvicorn
    from agente.db import aplicar_telefonos
    aplicar_telefonos()
    puerto = int(os.environ.get("WHATSAPP_PUERTO") or os.environ.get("PUERTO") or "8766")
    uvicorn.run(crear_webhook(), host="127.0.0.1", port=puerto, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
