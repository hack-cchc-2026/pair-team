"""Túnel de Cloudflare hacia el webhook de WhatsApp: expone solo esa ruta, no la vista de la demo.

    python -m canal.tunel        # o: bash cancha.sh tunel

Primero hay que tener el webhook corriendo (bash cancha.sh whatsapp). Por defecto abre un túnel temporal
(*.trycloudflare.com), cuya URL cambia cada vez: sirve para ensayar. Para la final conviene un dominio fijo: crea un túnel
con nombre en Cloudflare y deja su token en CLOUDFLARE_TUNEL_TOKEN (en .env); así la URL del webhook en Meta no cambia.
Necesita `cloudflared` en el PATH o en .local/bin/. Este programa no descarga nada.
"""
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

import config  # noqa: F401  (carga .env y .env.whatsapp)
from canal.whatsapp import RUTA

RAIZ = Path(__file__).resolve().parent.parent


def ejecutable():
    instalado = shutil.which("cloudflared")
    if instalado:
        return instalado
    for nombre in ("cloudflared", "cloudflared.exe"):     # .exe en Windows
        local = RAIZ / ".local" / "bin" / nombre
        if local.is_file() and os.access(local, os.X_OK):
            return str(local)
    raise SystemExit("No encuentro cloudflared. Instálalo desde Cloudflare (o déjalo en .local/bin/) y repite el comando.")


def comprobar(base):
    """El webhook local tiene que responder el saludo de Meta con el token de verificación configurado."""
    verificar = (os.environ.get("WHATSAPP_VERIFY_TOKEN") or "").strip()
    if not verificar:
        raise SystemExit("Falta WHATSAPP_VERIFY_TOKEN en .env: sin él Meta no puede verificar el webhook.")
    reto = secrets.token_hex(16)
    try:
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as local:
            r = local.get(base + RUTA, params={"hub.mode": "subscribe", "hub.challenge": reto, "hub.verify_token": verificar})
    except httpx.HTTPError:
        raise SystemExit("El webhook no está corriendo. Inícialo en otra terminal con: bash cancha.sh whatsapp") from None
    if r.status_code != 200 or r.text != reto:
        raise SystemExit("El webhook responde, pero no con tu configuración. Reinícialo con: bash cancha.sh whatsapp")


def main():
    puerto = int(os.environ.get("WHATSAPP_PUERTO") or os.environ.get("PUERTO") or "8766")
    base = f"http://127.0.0.1:{puerto}"
    comprobar(base)
    programa = ejecutable()
    entorno = dict(os.environ)
    token = (entorno.pop("CLOUDFLARE_TUNEL_TOKEN", "") or "").strip()
    if token:
        entorno["TUNNEL_TOKEN"] = token          # por entorno, no por la línea de comandos
        comando = [programa, "tunnel", "--no-autoupdate", "run"]
        print("Abriendo el túnel con nombre (dominio fijo). Deja esta terminal abierta.", flush=True)
        print("La URL del webhook es https://<tu-dominio>" + RUTA + " (la misma de siempre).", flush=True)
    else:
        comando = [programa, "tunnel", "--no-autoupdate", "--url", base]
        print("Abriendo un túnel temporal: la URL cambia cada vez. Deja esta terminal abierta.", flush=True)
    with subprocess.Popen(comando, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=entorno) as p:
        try:
            impreso = False
            for linea in p.stdout:
                url = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", linea)
                if url and not impreso and not token:
                    print("Copia esta URL completa en «URL de devolución de llamada» de Meta (y el WHATSAPP_VERIFY_TOKEN de .env):")
                    print(url.group() + RUTA)
                    print("En Meta pulsa «Verificar y guardar» y suscribe el campo messages.", flush=True)
                    impreso = True
            if p.wait() != 0:
                raise SystemExit("El túnel se cerró. Revisa la red y la instalación de cloudflared.")
        finally:
            if p.poll() is None:
                p.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
