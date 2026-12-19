"""Asistente privado de WhatsApp. Ejecutar con bash whatsapp.sh desde una terminal."""
import argparse
import asyncio
from contextlib import nullcontext
from getpass import getpass
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sys
import tempfile

from dotenv import dotenv_values, load_dotenv
import httpx
import uvicorn

BASE = Path(__file__).resolve().parents[1]
ARCHIVO = BASE/".env.whatsapp"


def leer():
    if not ARCHIVO.is_file():
        raise ValueError("Primero ejecuta bash whatsapp.sh configurar.")
    return dict(dotenv_values(ARCHIVO,interpolate=False))


def guardar(valores):
    from obra.meta import Configuracion
    Configuracion.leer(valores)
    # Reemplazo atómico y permisos 0600. Nunca escribimos en .env.
    fd, ruta = tempfile.mkstemp(prefix=".env.whatsapp.", suffix=".tmp",dir=ARCHIVO.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as f:
            for nombre, valor in valores.items():
                if nombre.startswith("WHATSAPP_") and valor is not None:
                    seguro = valor.replace("\\","\\\\").replace("'","\\'")
                    f.write(f"{nombre}='{seguro}'\n")
        os.replace(ruta, ARCHIVO)
    finally:
        Path(ruta).unlink(missing_ok=True)


def configurar(renovar=False):
    from obra.meta import contacto
    if not sys.stdin.isatty():
        raise ValueError("Usa una terminal interactiva para ocultar tus credenciales.")
    if renovar or ARCHIVO.is_file():
        valores = leer()
    else:
        valores = {
            "WHATSAPP_VERSION": "v27.0",
            "WHATSAPP_MUESTRAS": "1",
            "WHATSAPP_PUERTO": "8766",
            "WHATSAPP_VISOR_PUERTO": "8767",
            "WHATSAPP_PLANTILLA_INFORME": "",
            "WHATSAPP_PLANTILLA_CHECKLIST": "",
            "WHATSAPP_AUTORIZADOS_PLANTILLA": "",
            "WHATSAPP_IDIOMA": "es",
        }
    if not renovar:
        print("Las claves y los teléfonos quedan ocultos. Enter conserva el valor guardado.")
        for clave, mensaje in (("WHATSAPP_PHONE_NUMBER_ID","ID del número de teléfono"),
                               ("WHATSAPP_WABA_ID","ID de la cuenta de WhatsApp Business"),
                               ("WHATSAPP_APP_SECRET","Clave secreta de la app")):
            valores[clave] = getpass(mensaje+" > ").strip() or valores.get(clave,"")
        valores["WHATSAPP_VERIFY_TOKEN"] = valores.get("WHATSAPP_VERIFY_TOKEN") or secrets.token_urlsafe(32)
        roles = json.loads(valores.get("WHATSAPP_ROLES") or "{}")
        if "jefe" in roles:
            roles["supervisor"] = roles.pop("jefe")
        print("Celulares que agregaste en Para, con código de país. En Chile usa +56 9 y ocho dígitos.")
        for rol, etiqueta in (("CAP-02", "Capataz del 302"),("supervisor", "Supervisor"),
                              ("bodega", "Bodega (opcional, usa - para quitar)")):
            while True:
                numero = getpass(etiqueta+" > ").strip()
                if not numero and (roles.get(rol) or rol=="bodega"):
                    break
                if numero == "-" and rol=="bodega":
                    roles.pop(rol,None)
                    break
                try:
                    roles[rol] = contacto(numero)
                except ValueError as exc:
                    print(exc)
                else:
                    break
        valores["WHATSAPP_ROLES"] = json.dumps(roles)
    token = getpass("Token de acceso de Meta > ").strip()
    if renovar and not token:
        raise ValueError("No se cambió el token.")
    valores["WHATSAPP_TOKEN"] = token or valores.get("WHATSAPP_TOKEN","")
    guardar(valores)
    print("Se guardó .env.whatsapp con permisos privados. Gemini conserva su configuración.")
    print("Ejecuta bash whatsapp.sh verificar y luego bash whatsapp.sh iniciar.")
    if renovar:
        print("Reinicia el agente para que use el nuevo token.")


def consultar(config, cliente, suscribir=False):
    ruta = f"{config.graph}/{config.cuenta}/subscribed_apps"
    if suscribir:
        r = cliente.post(ruta, headers=config.cabeceras)
        if not r.is_success or not r.json().get("success"):
            fallo(r)
        print("Meta confirmó la suscripción de la app a la cuenta.")
        return
    r = cliente.get(f"{config.graph}/{config.telefono}",headers=config.cabeceras,params={"fields":"id"})
    if not r.is_success or str(r.json().get("id"))!=config.telefono:
        fallo(r)
    print("Token aceptado y número de prueba accesible.")
    r = cliente.get(f"{config.graph}/{config.cuenta}/phone_numbers",headers=config.cabeceras,
                    params={"fields":"id","limit":100})
    if not r.is_success:
        fallo(r)
    if not any(str(x.get("id")) == config.telefono for x in r.json().get("data", [])):
        raise ValueError("El número no aparece en la cuenta. Revisa que ambos IDs correspondan al mismo entorno.")
    print("El número pertenece a la cuenta indicada.")
    r = cliente.get(ruta, headers=config.cabeceras)
    if not r.is_success:
        fallo(r)
    if r.json().get("data"):
        print("Hay apps suscritas. Confirma en Meta que tu app esté suscrita al campo messages.")
    else:
        print("No hay apps suscritas. Tras verificar el webhook ejecuta bash whatsapp.sh suscribir.")


def fallo(respuesta):
    from obra.meta import error_meta
    codigo = error_meta(respuesta)
    pista = {190:"Genera otro token y ejecuta bash whatsapp.sh renovar.",
             100:"Comprueba que los identificadores sean los de la misma cuenta.",
             10:"Revisa los permisos de administración de WhatsApp de tu token.",
             200:"Comprueba los permisos y la cuenta asignada a tu token."}
    raise ValueError(f"Meta respondió HTTP {respuesta.status_code}, código {codigo}. "+
                     pista.get(codigo,"Revisa la app y los permisos de WhatsApp."))


def puertos(valores):
    webhook = int(valores.get("WHATSAPP_PUERTO","8766"))
    visor = int(valores.get("WHATSAPP_VISOR_PUERTO","8767"))
    if webhook==visor or not all(1024<=v<=65535 for v in (webhook,visor)):
        raise ValueError("Usa dos puertos distintos entre 1024 y 65535.")
    return webhook, visor


def estado(valores):
    """Muestra solo información operativa en el equipo donde corre el agente."""
    _, visor = puertos(valores)
    try:
        with httpx.Client(timeout=5,trust_env=False) as cliente:
            r = cliente.get(f"http://127.0.0.1:{visor}/api/estado")
            r.raise_for_status()
            datos = r.json()
            if not datos.get("whatsapp"):
                raise ValueError("En el puerto del visor está activo otro proceso.")
    except httpx.HTTPError:
        raise ValueError("No se pudo consultar el agente. Inicia bash whatsapp.sh iniciar.") from None
    print(f"Día {datos['dia']}. Recorridos disponibles de los pisos",", ".join(datos["pisos"]) or "ninguno")
    print("Ventanas de WhatsApp abiertas",", ".join(datos["whatsapp_abiertos"]) or "ninguna")
    print("Avances declarados hoy",len(datos["historial"]))
    for r in datos["reportes"]:
        print(f"{r['lugar']} | {r['origen']} | {r['motor'] or 'pendiente de análisis'} | {r['estado']}")
    print("Informe del supervisor", datos["supervisor"]["estado"] if datos["supervisor"] else "sin reportes")
    if datos.get("error_vision"):
        print("El análisis visual necesita atención. Revisa la conexión y la cuota de Gemini.")


class Servidor(uvicorn.Server):
    # Ambos servidores comparten un solo manejador de Ctrl+C.
    def capture_signals(self):
        return nullcontext()


async def servir(config, valores):
    from obra.api import crear_app
    from obra.whatsapp import crear_webhook, RUTA

    publico, local = puertos(valores)
    muestras = valores.get("WHATSAPP_MUESTRAS","1") == "1"
    sockets = []
    tareas = []
    servidores = []
    try:
        for puerto in (publico,local):
            sock = socket.socket()
            sockets.append(sock)
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(("127.0.0.1",puerto))
            sock.listen(128)
        app = crear_app(whatsapp=config,muestras=muestras)
        webhook = crear_webhook(app.state.canal)
        print("Agente de WhatsApp con", "imágenes de muestra." if muestras else "recorridos del inspector.")
        print(f"Visor privado opcional en http://127.0.0.1:{local}")
        print("Carpeta del inspector",app.state.inspector.ruta)
        print(f"Solo WhatsApp en http://127.0.0.1:{publico}{RUTA}")
        print("En otra terminal ejecuta bash whatsapp.sh tunel. Para detener el agente pulsa Ctrl+C.",flush=True)
        for aplicacion,sock in zip((webhook,app),sockets):
            servidor = Servidor(uvicorn.Config(aplicacion, ws="none", access_log=False,
                                                 proxy_headers=False, server_header=False))
            servidores.append(servidor)
            tareas.append(asyncio.create_task(servidor.serve(sockets=[sock])))
        def salir():
            for servidor in servidores:
                servidor.should_exit = True
        for senal in (signal.SIGINT,signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(senal,salir)
        await asyncio.wait(tareas,return_when=asyncio.FIRST_COMPLETED)
    finally:
        for servidor in servidores:
            servidor.should_exit = True
        if tareas:
            await asyncio.gather(*tareas)
        for sock in sockets:
            sock.close()


def principal():
    parser = argparse.ArgumentParser(description="WhatsApp Cloud API para Testigo de Obra")
    parser.add_argument("accion",nargs="?",default="ayuda",choices=[
        "ayuda","configurar","verificar","iniciar","tunel","webhook","renovar","suscribir","prueba","estado","simular"])
    parser.add_argument("--audio",type=Path,help="Nota de voz para simular. Con Gemini activo se envía el audio a Google.")
    args = parser.parse_args()
    accion = args.accion
    if args.audio and accion!="simular":
        parser.error("--audio solo se usa con simular.")
    if accion == "ayuda":
        print("""bash whatsapp.sh configurar   Guarda las claves y contactos en .env.whatsapp
bash whatsapp.sh verificar    Consulta el número y la cuenta en Meta sin enviar mensajes
bash whatsapp.sh iniciar      Arranca el agente y el visor local
bash whatsapp.sh estado       Muestra las ventanas abiertas, el análisis y la entrega
bash whatsapp.sh tunel        Abre solo el webhook por HTTPS con Cloudflare
bash whatsapp.sh webhook      Muestra en esta terminal el token de verificación
bash whatsapp.sh suscribir    Vincula la app a la cuenta de WhatsApp mediante Meta
bash whatsapp.sh renovar      Reemplaza únicamente el token de acceso
bash whatsapp.sh simular      Ensaya el día 2 por terminal sin Meta ni llamadas de IA
bash whatsapp.sh simular --audio nota.ogg   Usa la transcripción configurada, puede consumir cuota de Gemini
bash whatsapp.sh prueba       Prueba local aislada, sin conexión ni credenciales""")
        return
    if accion == "prueba":
        import pytest
        sys.exit(pytest.main(["-q","pruebas/test_whatsapp.py"]))
    load_dotenv(BASE/".env")
    if accion == "simular":
        from herramientas.ensayo_whatsapp import ensayo
        asyncio.run(ensayo(args.audio))
        return
    if accion in ("configurar","renovar"):
        configurar(accion=="renovar")
        return
    from obra.meta import Configuracion
    valores = leer()
    config = Configuracion.leer(valores)
    if accion == "webhook":
        if not sys.stdout.isatty():
            raise ValueError("Muestra el token solo en tu terminal privada.")
        print("Copia este valor únicamente en Token de verificación de Meta.")
        print(config.verificar)
    elif accion in ("verificar","suscribir"):
        with httpx.Client(timeout=20,follow_redirects=False) as cliente:
            consultar(config,cliente,accion=="suscribir")
    elif accion == "estado":
        estado(valores)
    elif accion == "tunel":
        from herramientas.tunel_whatsapp import abrir
        abrir(puertos(valores)[0],config)
    elif accion == "iniciar":
        asyncio.run(servir(config,valores))


if __name__=="__main__":
    try:
        principal()
    except (ValueError,RuntimeError) as exc:
        sys.exit(str(exc))
    except (KeyboardInterrupt,EOFError):
        sys.exit("Operación detenida.")
    except httpx.HTTPError:
        sys.exit("No se pudo conectar con el servicio. Revisa Internet y vuelve a intentar.")
    except OSError as exc:
        sys.exit("Error local. Revisa si los puertos están ocupados y los permisos de la carpeta. "+str(exc.strerror))
