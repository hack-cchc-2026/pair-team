"""Vincula un bot nuevo de pruebas con CAP-02 y guarda las claves en .env."""
import getpass
import json
import os
import re
import secrets
import sys

import httpx

from herramientas.muestras import ruta_muestras
from obra.agente import Agente
from obra.base import guardar
from obra.plan import BASE


def modelo_disponible(cliente, clave):
    nombres = set()
    params = {"pageSize": 100}
    while True:
        r = cliente.get("https://generativelanguage.googleapis.com/v1beta/models",
                        params=params, headers={"x-goog-api-key": clave})
        if r.status_code != 200:
            raise ValueError(f"Google respondió HTTP {r.status_code}. Revisa la clave y el proyecto de AI Studio.")
        data = r.json()
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                nombres.add(m["name"].removeprefix("models/"))
        if not data.get("nextPageToken"):
            break
        params["pageToken"] = data["nextPageToken"]
    for nombre in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite",
                   "gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash",
                   "gemini-2.5-flash-lite"):
        if nombre in nombres:
            return nombre
    raise ValueError("Google aceptó la clave, pero no aparece un modelo Flash compatible en el catálogo.")


def vincular(cliente, token):
    def consulta(metodo, **argumentos):
        r = cliente.post(f"https://api.telegram.org/bot{token}/{metodo}", json=argumentos)
        if r.status_code == 409:
            raise ValueError("Otro proceso está consultando el bot. Detenlo y vuelve a intentar.")
        if r.status_code != 200 or not r.json().get("ok"):
            raise ValueError(f"Telegram respondió HTTP {r.status_code}. Revisa el token de BotFather.")
        return r.json()["result"]

    nombre = consulta("getMe")["username"]
    if consulta("getWebhookInfo").get("url"):
        raise ValueError("Este bot usa un webhook. Usa un bot nuevo para la prueba.")
    codigo = secrets.token_hex(8)
    print(f"Abre https://t.me/{nombre}?start={codigo} en tu cuenta y pulsa Iniciar.")
    print(f"También puedes enviar /start {codigo} en el chat privado con @{nombre}.")
    input("Después de hacerlo, vuelve aquí y pulsa Enter. ")
    for update in consulta("getUpdates", timeout=3):
        msg = update.get("message", {})
        chat = msg.get("chat", {})
        if chat.get("type") == "private" and msg.get("text") == f"/start {codigo}":
            return chat["id"], update["update_id"] + 1
    raise ValueError("Falta el mensaje de vinculación. Repite el proceso con el nuevo código.")


def preparar(base, clave, token, modelo, chat_id, offset):
    # Una prueba independiente evita reenviar los mensajes de la demo anterior.
    carpeta = base / ".local" / "conexion"
    agente = Agente(carpeta / "obra")
    agente.preparar(False)
    for dia in (1, 2):
        agente.cargar(ruta_muestras() / f"dia{dia}.json", muestra=True)
    with agente.conexion(True) as con:
        guardar(con, "offset", offset)
    valores = {
        "TESTIGO_DIR": ".local/conexion",
        "TESTIGO_DEMO": 0, "TESTIGO_DIA": 2, "TESTIGO_PUERTO": 8765,
        "GEMINI_API_KEY": clave, "MODELO_VOZ": modelo, "MODELO_VISION": modelo,
        "ANALIZAR_MUESTRAS": 1, "TELEGRAM_ACTIVO": 1, "TELEGRAM_BOT_TOKEN": token,
        "TELEGRAM_CHATS": json.dumps({"CAP-02": chat_id}),
    }
    destino = base / ".env"
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        for k, v in valores.items():
            f.write(f"{k}={v}\n")


def main():
    if (BASE / ".env").exists():
        raise ValueError("Ya existe un .env. Para cambiar tus claves edita ese archivo directamente.")
    if not sys.stdin.isatty():
        raise ValueError("Abre una terminal interactiva para introducir las claves de forma privada.")
    print("Usa un bot nuevo y detén iniciar.sh mientras vinculas tu cuenta.")
    clave = getpass.getpass("Pega la clave de Gemini y pulsa Enter (entrada oculta): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", clave):
        raise ValueError("Revisa la clave de Gemini.")
    with httpx.Client(timeout=15) as cliente:
        modelo = modelo_disponible(cliente, clave)
        print("Modelo disponible para voz y visión:", modelo)
        token = getpass.getpass("Pega el token de BotFather y pulsa Enter (entrada oculta): ").strip()
        if not re.fullmatch(r"\d+:[\w-]+", token):
            raise ValueError("Revisa el token de BotFather.")
        chat_id, offset = vincular(cliente, token)
    preparar(BASE, clave, token, modelo, chat_id, offset)
    print("Configuración guardada en .env. Tu chat corresponde al capataz del 302.")
    print("Ejecuta bash iniciar.sh. Al arrancar, Gemini analizará las muestras de dos días.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError:
        raise SystemExit("Fallo de conexión. Comprueba el acceso a Google y Telegram e inténtalo otra vez.")
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Configuración cancelada.")
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
