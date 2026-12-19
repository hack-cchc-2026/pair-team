"""Credenciales, mensajes y medios de la API oficial de WhatsApp de Meta."""
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
from urllib.parse import urlsplit

import httpx

from .canal import MAX_AUDIO
from .plan import CAPATACES


def contacto(valor):
    valor = str(valor).strip()
    if re.fullmatch(r"[A-Z]{2}\.[A-Za-z0-9_-]{5,100}", valor):
        return valor
    numero = re.sub(r"[\s()\-]", "", valor).removeprefix("+")
    if not re.fullmatch("[1-9][0-9]{7,14}", numero):
        raise ValueError("Usa el número completo con código de país, por ejemplo +56 9 1234 5678.")
    return numero


@dataclass(frozen=True, repr=False)
class Configuracion:
    token: str
    secreto: str
    verificar: str
    telefono: str
    cuenta: str
    chats: dict = field(default_factory=dict)
    version: str = "v27.0"
    plantillas: dict = field(default_factory=dict)
    autorizados: frozenset = frozenset()
    idioma: str = "es"

    @classmethod
    def leer(cls, env):
        def dato(nombre):
            valor = (env.get("WHATSAPP_"+nombre) or "").strip()
            if not valor or any(c.isspace() for c in valor):
                raise ValueError("Falta o es inválido WHATSAPP_"+nombre+".")
            return valor

        telefono, cuenta = dato("PHONE_NUMBER_ID"), dato("WABA_ID")
        if not all(re.fullmatch("[0-9]{3,30}", n) for n in (telefono, cuenta)) or telefono == cuenta:
            raise ValueError("Revisa ambos identificadores numéricos de Configuración de la API.")
        version = env.get("WHATSAPP_VERSION") or "v27.0"
        if not re.fullmatch(r"v[0-9]{1,2}\.[0-9]", version):
            raise ValueError("Versión de Graph API inválida.")
        try:
            roles = json.loads(env.get("WHATSAPP_ROLES") or "{}")
        except ValueError:
            raise ValueError("Revisa el JSON de WHATSAPP_ROLES.") from None
        if not isinstance(roles, dict) or not roles:
            raise ValueError("Configura los contactos autorizados en WHATSAPP_ROLES.")
        chats = {}
        for rol, numero in roles.items():
            rol = "jefe" if rol == "supervisor" else rol
            if rol not in (*CAPATACES, "jefe", "inspector", "bodega", "oficina") or rol in chats:
                raise ValueError("Rol inválido o repetido en WHATSAPP_ROLES.")
            chats[rol] = contacto(numero)
        if len(set(chats.values())) != len(chats):
            raise ValueError("Cada teléfono debe tener un solo rol.")
        plantillas = {}
        for caso in ("informe","checklist"):
            nombre = env.get("WHATSAPP_PLANTILLA_"+caso.upper())
            if nombre:
                if not re.fullmatch("[a-z0-9_]{1,512}",nombre):
                    raise ValueError("Revisa el nombre de la plantilla de "+caso+".")
                plantillas[caso] = nombre
        autorizados = frozenset(contacto(c) for c in
                                (env.get("WHATSAPP_AUTORIZADOS_PLANTILLA") or "").split(",") if c.strip())
        idioma = env.get("WHATSAPP_IDIOMA") or "es"
        if not re.fullmatch("[a-z]{2,3}(_[A-Z]{2})?",idioma):
            raise ValueError("Indica el idioma de la plantilla aprobada.")
        return cls(dato("TOKEN"), dato("APP_SECRET"), dato("VERIFY_TOKEN"),
                   telefono, cuenta, chats, version, plantillas, autorizados, idioma)

    @property
    def graph(self):
        return "https://graph.facebook.com/"+self.version

    @property
    def cabeceras(self):
        return {"Authorization":"Bearer "+self.token}

    def plantilla(self, mensaje):
        """Solo plantillas declaradas para un teléfono que haya dado su consentimiento."""
        if self.chats.get(mensaje["para"]) not in self.autorizados:
            return
        partes = mensaje["clave"].split(":")
        if len(partes)!=3 or partes[0] not in self.plantillas:
            return
        caso, dia, _ = partes
        detalle = " ".join(mensaje["texto"].splitlines()[1:])
        detalle = " ".join(detalle.split())
        if len(detalle)>700:
            comando = "informe" if caso=="informe" else "tareas"
            detalle = detalle[:650].rsplit(" ",1)[0]+f"… Escribe {comando} para ver más."
        parametros = [{"type":"text","parameter_name":nombre,"text":valor}
                      for nombre,valor in (("dia",dia),("detalle",detalle))]
        return {"name":self.plantillas[caso],"language":{"code":self.idioma},
                "components":[{"type":"body","parameters":parametros}]}

    async def texto(self, cliente, rol, contenido, plantilla=None):
        destino = self.chats[rol]
        datos = {"messaging_product":"whatsapp"}
        if plantilla:
            datos.update(type="template", template=plantilla)
        else:
            if len(contenido)>4096:
                contenido = contenido[:3970].rsplit(" ",1)[0]+"…\nInforme abreviado. Consulta el registro de la jornada."
            datos.update(type="text", text={"body":contenido, "preview_url":False})
        datos["to" if destino.isdigit() else "recipient"] = destino
        return await cliente.post(f"{self.graph}/{self.telefono}/messages",
                                  json=datos, headers=self.cabeceras)

    async def audio(self, cliente, medio):
        ident = str(medio.get("id", ""))
        if not re.fullmatch("[0-9]{1,40}", ident):
            raise ValueError("Audio sin identificador válido.")
        respuesta = await cliente.get(f"{self.graph}/{ident}",
                                      params={"phone_number_id":self.telefono},
                                      headers=self.cabeceras)
        respuesta.raise_for_status()
        datos = respuesta.json()
        ubicacion = urlsplit(datos["url"])
        dominio = (ubicacion.hostname or "").lower()
        if (ubicacion.scheme != "https" or ubicacion.port not in (None, 443)
                or ubicacion.username is not None or not (
                dominio == "lookaside.fbsbx.com" or dominio.endswith(".whatsapp.net")
                or dominio.endswith(".fbcdn.net"))):
            raise ValueError("Origen de audio no reconocido.")
        if int(datos.get("file_size") or 0) > MAX_AUDIO:
            raise ValueError("La nota excede los 12 MB.")
        tipo = (datos.get("mime_type") or medio.get("mime_type") or "").split(";")[0].strip()
        contenido = bytearray()
        async with cliente.stream("GET", datos["url"], headers=self.cabeceras,
                                  follow_redirects=False) as descarga:
            descarga.raise_for_status()
            async for bloque in descarga.aiter_bytes(65536):
                if len(contenido)+len(bloque) > MAX_AUDIO:
                    raise ValueError("La nota excede los 12 MB.")
                contenido.extend(bloque)
        huella = medio.get("sha256") or datos.get("sha256") or ""
        if re.fullmatch("[a-fA-F0-9]{64}", huella):
            if not hmac.compare_digest(hashlib.sha256(contenido).hexdigest(), huella.lower()):
                raise ValueError("La nota de voz llegó dañada.")
        return bytes(contenido), tipo


def error_meta(respuesta: httpx.Response):
    try:
        return int(respuesta.json()["error"]["code"])
    except (KeyError, ValueError, TypeError):
        return respuesta.status_code
