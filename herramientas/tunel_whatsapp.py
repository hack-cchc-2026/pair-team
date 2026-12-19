"""Túnel temporal de demostración. Solo se ejecuta al pedir 'bash whatsapp.sh tunel'."""
import hashlib
import os
import platform
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile

import httpx

from obra.plan import BASE
from obra.whatsapp import RUTA


def ejecutable():
    instalado = shutil.which("cloudflared")
    if instalado:
        return instalado
    destino = BASE/".local"/"bin"/"cloudflared"
    if destino.is_file() and os.access(destino,os.X_OK):
        return str(destino)
    plataforma = {"x86_64":"amd64","aarch64":"arm64"}.get(platform.machine())
    if not plataforma or platform.system()!="Linux":
        raise ValueError("Instala cloudflared en el equipo y repite el comando.")
    nombre = "cloudflared-linux-"+plataforma
    print("Se descargará cloudflared de la distribución oficial de Cloudflare en GitHub.")
    with httpx.Client(timeout=90,follow_redirects=True) as cliente:
        r = cliente.get("https://api.github.com/repos/cloudflare/cloudflared/releases/latest")
        r.raise_for_status()
        binario = next((a for a in r.json()["assets"] if a["name"]==nombre),None)
        if (not binario or not re.fullmatch(r"sha256:[0-9a-f]{64}",binario.get("digest") or "")
                or not binario["browser_download_url"].startswith(
                    "https://github.com/cloudflare/cloudflared/releases/download/")):
            raise ValueError("No hay una descarga verificable. Instala cloudflared desde Cloudflare.")
        destino.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destino.parent) as carpeta:
            archivo = Path(carpeta)/nombre
            sha = hashlib.sha256()
            with cliente.stream("GET",binario["browser_download_url"]) as respuesta, archivo.open("wb") as f:
                respuesta.raise_for_status()
                for bloque in respuesta.iter_bytes():
                    f.write(bloque)
                    sha.update(bloque)
            if "sha256:"+sha.hexdigest()!=binario["digest"]:
                raise ValueError("No se pudo comprobar el archivo descargado. Se descartó.")
            archivo.chmod(0o700)
            archivo.replace(destino)
    return str(destino)


def comprobar(base,config):
    reto = secrets.token_hex(16)
    with httpx.Client(timeout=5,trust_env=False,follow_redirects=False) as local:
        if (local.get(base+"/api/estado").status_code!=404 or
                local.get(base+RUTA).status_code!=403):
            raise ValueError("El puerto no corresponde al webhook aislado. No se abrirá el túnel.")
        params = {"hub.mode":"subscribe","hub.challenge":reto,"hub.verify_token":config.verificar}
        r = local.get(base+RUTA,params=params)
        if r.status_code!=200 or r.text!=reto:
            raise ValueError("El webhook no coincide con tu configuración. Reinicia el agente.")


def abrir(puerto,config):
    base = f"http://127.0.0.1:{puerto}"
    try:
        comprobar(base,config)
    except httpx.HTTPError:
        raise ValueError("Primero inicia el agente en otra terminal con bash whatsapp.sh iniciar.") from None
    programa = ejecutable()
    print("Abriendo un túnel temporal para el webhook. Deja esta terminal abierta.",flush=True)
    comando = [programa,"tunnel","--no-autoupdate","--url",base]
    with subprocess.Popen(comando,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          text=True,errors="replace") as proceso:
        try:
            impreso = False
            for linea in proceso.stdout:
                url = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b",linea)
                if url and not impreso:
                    print("Copia esta URL completa en URL de devolución de llamada.")
                    print(url.group()+RUTA)
                    print("En una tercera terminal ejecuta bash whatsapp.sh webhook para obtener el token.")
                    print("En Meta pulsa Verificar y guardar y suscribe el campo messages.", flush=True)
                    impreso = True
            if proceso.wait()!=0 or not impreso:
                raise ValueError("El túnel se cerró. Revisa la red y la instalación de cloudflared.")
        finally:
            if proceso.poll() is None:
                proceso.terminate()
