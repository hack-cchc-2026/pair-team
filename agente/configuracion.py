"""Configuración de la obra (/obra, ESPEC §24): el equipo, las cuadrillas, la carga semanal, la receta, las
confirmaciones de oficina técnica y el reloj, sin editar archivos.

No es simulación: lee y escribe la misma base que usa el agente. Cada función recibe una conexión abierta (dentro de
`db.abrir()`), no hace commit y no despacha mensajes: eso lo hace el servidor.

- Errores para el usuario: ValueError (400), PermissionError (403), LookupError (404). El texto va tal cual a la página.
- Quién hace el cambio (`por`): un id de persona (PER-JT, PER-OT) o el rol. Jefe de terreno: equipo, cuadrillas y
  reloj. Oficina técnica: carga semanal, receta y confirmaciones (ESPEC §24.2). Los dos leen todo.
- Bitácora (§24.5): cada cambio queda en `acciones_agente` (tipo «configuracion») con quién, sección, antes y después.
- Personas por cargo, nunca por nombre: «Capataz de tabiquería», «Subcontrato sanitario».
- El cargo conserva su id al reemplazar a la persona: el motor, las rondas y `config.DESTINO_LISTA` buscan por ese id
  o por el rol. Lo que cambia es quién lo ocupa (teléfono y autorización); su cuadrilla, sus tareas y sus restricciones
  pasan a la persona nueva sin moverlas. La anterior queda como registro inactivo, para el historial.
- El reloj y los umbrales se guardan en `ajustes` («config:<clave>») y se muestran; el motor sigue con sus constantes
  (agenda.HITOS, config.TINI/TFIN, reserva.MEDIA_JORNADA, fuentes.UMBRAL_STOCK, config.MARGEN_CONTEO). Guardar no
  mueve las cifras del ensayo.
"""
import csv
import io
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta

from . import textos
from .db import COLUMNAS, FORMATO, ahora, ajuste, fecha_hoy, guardar_ajuste, siguiente_id

# ================================================================ roles, cargos y permisos
ROLES = {"jefe_obra": "Jefe de obra", "oficina_tecnica": "Oficina técnica", "jefe_terreno": "Jefe de terreno",
         "bodega": "Bodeguero", "capataz": "Capataz", "contacto_subcontrato": "Subcontrato"}
DE_LA_CONSTRUCTORA = ("jefe_obra", "oficina_tecnica", "jefe_terreno", "bodega")
# Cómo se dice el cargo por especialidad (igual que la semilla: «Capataz sanitario», «Capataz de cielos»)
FORMA_ESPECIALIDAD = {"TAB": "de tabiquería", "CIE": "de cielos", "PIN": "de pintura", "SAN": "sanitario",
                      "ELE": "eléctrico", "CER": "de cerámica", "CAR": "de carpintería"}
SECCIONES = {"equipo": "jefe_terreno", "cuadrillas": "jefe_terreno", "reloj": "jefe_terreno",
             "carga": "oficina_tecnica", "receta": "oficina_tecnica", "confirmaciones": "oficina_tecnica"}
PERMISOS = {"jefe_terreno": ["equipo", "cuadrillas", "reloj"],
            "oficina_tecnica": ["carga", "receta", "confirmaciones"]}
NO_LO_CAMBIA = {"jefe_terreno": "Esto lo cambia el jefe de terreno.",
                "oficina_tecnica": "Esto lo cambia la oficina técnica."}
ABIERTAS = ("abierta", "en_seguimiento", "escalada")
VENTANA_WHATSAPP_H = 24     # WhatsApp deja escribir libremente hasta 24 h después del último mensaje de la persona
NOTA_RELOJ = "Se guardan para la próxima versión; la demo sigue con los valores por defecto."


def _plano(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _asegurar_columnas(con):
    """Una base anterior a §24 recibe las columnas aditivas (sin executescript: no corta la transacción en curso)."""
    for tabla in ("personas", "acciones_agente"):
        existentes = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in COLUMNAS.get(tabla, []):
            if nombre not in existentes:
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")


def _actor(con, por, seccion):
    """El id de quien hace el cambio, si su rol puede cambiar esa sección (ESPEC §24.2)."""
    _asegurar_columnas(con)
    rol_pedido = SECCIONES[seccion]
    if not por:
        raise PermissionError("Falta quién hace el cambio: elige «Jefe de terreno» u «Oficina técnica».")
    f = con.execute("SELECT id, rol, activo FROM personas WHERE id=?", (por,)).fetchone()
    if not f and por in ROLES:
        f = con.execute("SELECT id, rol, activo FROM personas WHERE rol=? AND activo=1 ORDER BY id", (por,)).fetchone()
    if not f:
        raise PermissionError("No reconozco a quien hace el cambio.")
    if not f["activo"]:
        raise PermissionError("Esa persona está inactiva en la obra.")
    if f["rol"] != rol_pedido:
        raise PermissionError(NO_LO_CAMBIA[rol_pedido])
    return f["id"]


def _empresa(con, empresa_id):
    f = con.execute("SELECT nombre FROM empresas WHERE id=?", (empresa_id,)).fetchone()
    return f[0] if f else empresa_id


def _cargo(con, persona_id):
    f = con.execute("SELECT nombre FROM personas WHERE id=?", (persona_id,)).fetchone()
    return f[0] if f else "persona sin registrar"


def _txt(valor):
    if valor is None or valor == "":
        return "—"
    if isinstance(valor, dict):
        return "; ".join(f"{k}: {_txt(v)}" for k, v in valor.items()) or "—"
    if isinstance(valor, (list, tuple)):
        return "; ".join(_txt(v) for v in valor) or "—"
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, float):
        return textos.numero(round(valor, 4))
    return str(valor)


def _anotar(con, actor, seccion, que, antes, despues):
    """Bitácora de la obra (ESPEC §24.5): quién, cuándo (reloj de la obra), qué había antes y qué quedó."""
    from . import bitacora as _bit
    antes_t, despues_t = _txt(antes), _txt(despues)
    aid = _bit.anotar(con, "configuracion", f"{_cargo(con, actor)}: {que}", f"Antes: {antes_t}. Después: {despues_t}.",
                      "Cambio hecho en Configuración de la obra (/obra).", personas=[])
    con.execute("UPDATE acciones_agente SET actor=?, seccion=?, antes=?, despues=? WHERE id=?",
                (actor, seccion, antes_t, despues_t, aid))
    return aid


def bitacora(con, limite=100):
    """Los cambios hechos en /obra, del más nuevo al más viejo: [{id, fecha_hora, quien, seccion, que, antes, despues}]."""
    _asegurar_columnas(con)
    salida = []
    for a in con.execute("SELECT * FROM acciones_agente WHERE tipo='configuracion' ORDER BY fecha_hora DESC, id DESC "
                         "LIMIT ?", (int(limite),)):
        quien = _cargo(con, a["actor"]) if a["actor"] else ""
        que = a["titulo"][len(quien) + 2:] if quien and a["titulo"].startswith(quien + ": ") else a["titulo"]
        salida.append({"id": a["id"], "fecha_hora": a["fecha_hora"], "quien": quien, "seccion": a["seccion"],
                       "que": que, "antes": a["antes"], "despues": a["despues"]})
    return salida


# ================================================================ teléfonos
def normalizar_telefono(texto):
    """«+56 9 1234 5678», «+56912345678», «0056912345678» o «56912345678» → «+56 9 1234 5678». Sin código de país:
    ValueError. Vacío: None."""
    t = re.sub(r"[\s\-\.\(\)]", "", str(texto or ""))
    if not t:
        return None
    if t.startswith("00"):
        t = "+" + t[2:]
    if re.search(r"[^\d+]", t) or t.count("+") > 1 or ("+" in t and not t.startswith("+")):
        raise ValueError("Teléfono inválido: escribe solo números, con el código de país (+56 9 1234 5678).")
    digitos = t.lstrip("+")
    if not t.startswith("+") and not (len(digitos) == 11 and digitos.startswith("56")):
        raise ValueError("Falta el código de país: escribe el número completo, por ejemplo +56 9 1234 5678.")
    if not re.fullmatch(r"[1-9]\d{7,14}", digitos):
        raise ValueError("Teléfono inválido: usa el número completo con código de país (+56 9 1234 5678).")
    if digitos.startswith("56"):
        if len(digitos) != 11:
            raise ValueError("Un número de Chile lleva 9 dígitos después del +56: +56 9 1234 5678.")
        return f"+56 {digitos[2]} {digitos[3:7]} {digitos[7:]}"
    return "+" + digitos


def _digitos(telefono):
    return re.sub(r"\D", "", telefono or "")


def enmascarar(telefono):
    d = _digitos(telefono)
    return f"···{d[-4:]}" if d else None


def _en_vivo():
    return os.environ.get("CANCHA_EN_VIVO") == "1"


def _numero_real(persona_id):
    """El número de TELEFONOS_REALES (en vivo) de esa persona, si lo tiene: sigue funcionando como antes (§24.4)."""
    # aplicar_telefonos recorre los pares en orden y conserva el último por cargo.
    for par in reversed((os.environ.get("TELEFONOS_REALES") or "").split(",")):
        if ":" in par and par.split(":", 1)[0].strip() == persona_id:
            return par.split(":", 1)[1].strip()
    return None


def _chat_id(persona_id, telefono, autorizado):
    """chat_id con el que el canal le escribe: solo en vivo, y solo autorizado (o por TELEFONOS_REALES)."""
    if not _en_vivo():
        return _numero_real(persona_id)
    if autorizado and telefono:
        return telefono
    return _numero_real(persona_id)


def _telefono_libre(con, telefono, *excepto):
    if not telefono:
        return
    d = _digitos(telefono)
    for f in con.execute("SELECT id, nombre, telefono FROM personas WHERE activo=1"):
        if f["id"] not in excepto and _digitos(f["telefono"]) == d:
            raise ValueError(f"Ese teléfono ya es de otra persona activa: {f['nombre']}.")


def texto_autorizacion(con, persona_id):
    f = con.execute("SELECT telefono FROM personas WHERE id=?", (persona_id,)).fetchone()
    return f"El agente podrá escribirle por WhatsApp a {enmascarar(f[0]) if f else '—'}. ¿Autorizar?"


# ================================================================ equipo
def _estado_whatsapp(con, p, reloj, destino, pendiente):
    if pendiente:
        return "pendiente_sync", "revisar vínculo de WhatsApp", None
    if not destino and not (p["telefono"] or "").strip():
        return "sin_telefono", "sin teléfono", None
    desde = ajuste(con, f"ocupante_desde:{p['id']}") or ""
    ultimo = con.execute("SELECT max(fecha_hora) FROM mensajes WHERE persona_id=? AND direccion='entrante' "
                         "AND fecha_hora<=? AND fecha_hora>=?", (p["id"], reloj, desde)).fetchone()[0]
    autorizado = bool(p["whatsapp_autorizado"]) or bool(destino)
    if not autorizado or not p["activo"]:
        return "sin_autorizar", "sin autorizar", ultimo
    if ultimo and datetime.strptime(reloj[:16], FORMATO) - datetime.strptime(ultimo[:16], FORMATO) \
            <= timedelta(hours=VENTANA_WHATSAPP_H):
        return "abierta", f"conversación abierta (último mensaje {ultimo[11:16]})", ultimo
    return "falta_hola", "autorizado, falta que escriba «hola»", ultimo


def _cuadrillas_de(con, p):
    if p["rol"] == "capataz":
        filas = con.execute("SELECT id, nombre FROM cuadrillas WHERE capataz_id=? ORDER BY id", (p["id"],))
    elif p["rol"] == "contacto_subcontrato":
        filas = con.execute("SELECT id, nombre FROM cuadrillas WHERE empresa_id=? ORDER BY id", (p["empresa_id"],))
    else:
        return []
    return [{"id": f[0], "nombre": f[1]} for f in filas]


def _vista_persona(con, p, reloj=None, completo=False):
    reloj = reloj or ahora(con)
    # El canal escribe a chat_id. No sustituir el contacto editable ni copiar el .env a la ficha.
    en_vivo = _en_vivo() and p["activo"]
    entorno = _numero_real(p["id"]) if en_vivo else None
    obra = p["telefono"] if p["whatsapp_autorizado"] else None
    destino = (obra or entorno) if en_vivo else None
    pendiente = bool(en_vivo and _digitos(destino) != _digitos(p["chat_id"]))
    clave, estado, ultimo = _estado_whatsapp(con, p, reloj, destino, pendiente)
    emp = con.execute("SELECT nombre FROM empresas WHERE id=?", (p["empresa_id"],)).fetchone()
    salida = {"id": p["id"], "cargo": p["nombre"], "rol": p["rol"], "rol_nombre": ROLES.get(p["rol"], p["rol"]),
              "empresa_id": p["empresa_id"], "empresa": emp[0] if emp else None, "cuadrillas": _cuadrillas_de(con, p),
              "activo": bool(p["activo"]), "whatsapp_autorizado": bool(p["whatsapp_autorizado"]),
              "telefono": enmascarar(destino or p["telefono"]),
              "tiene_telefono": bool(_digitos(p["telefono"])),
              "telefono_obra_sufijo": enmascarar(p["telefono"]),
              "telefono_entorno_sufijo": enmascarar(entorno),
              "whatsapp_origen": "obra" if obra else "entorno" if entorno else None,
              "estado_whatsapp": estado, "estado_whatsapp_clave": clave,
              "ultimo_entrante": ultimo}
    if completo:
        salida["telefono_completo"] = p["telefono"]
    return salida


def _fila_persona(con, persona_id):
    _asegurar_columnas(con)
    p = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
    if not p:
        raise LookupError(f"No existe la persona {persona_id}.")
    return p


def equipo(con):
    """Las personas de la obra por cargo (nunca por nombre), con el teléfono enmascarado (···0005)."""
    _asegurar_columnas(con)
    reloj = ahora(con)
    orden = list(ROLES)
    filas = sorted(con.execute("SELECT * FROM personas").fetchall(),
                   key=lambda p: (not p["activo"], orden.index(p["rol"]) if p["rol"] in orden else 99, p["nombre"], p["id"]))
    return [_vista_persona(con, p, reloj) for p in filas]


def persona(con, persona_id):
    """Una persona con su teléfono completo: solo para el formulario de edición."""
    return _vista_persona(con, _fila_persona(con, persona_id), completo=True)


def _constructora(con):
    f = con.execute("SELECT id FROM empresas WHERE tipo='constructora' ORDER BY id").fetchone()
    return f[0] if f else None


def _resolver_cargo(con, rol, valor, empresa_id=None):
    """(cargo, empresa_id) a partir del rol y la especialidad o la empresa."""
    if rol not in ROLES:
        raise ValueError("Rol desconocido. Usa: " + ", ".join(ROLES.values()) + ".")
    if empresa_id and not con.execute("SELECT 1 FROM empresas WHERE id=?", (empresa_id,)).fetchone():
        raise ValueError(f"No existe la empresa {empresa_id}.")
    if rol in DE_LA_CONSTRUCTORA:
        emp = empresa_id or _constructora(con)
        if not emp:
            raise ValueError("Falta la empresa constructora en la base.")
        return ROLES[rol], emp
    v = (valor or "").strip()
    if not v:
        raise ValueError("Indica la especialidad (por ejemplo, tabiquería) o la empresa.")
    clave = _plano(v)
    cuadrillas_ = con.execute("SELECT * FROM cuadrillas ORDER BY id").fetchall()
    q = next((q for q in cuadrillas_ if clave in (_plano(q["id"]), _plano(q["especialidad"]), _plano(q["nombre"]))), None)
    if q:
        forma = FORMA_ESPECIALIDAD.get(q["especialidad"]) or f"de {q['nombre'].lower()}"
        return f"{ROLES[rol]} {forma}", empresa_id or q["empresa_id"]
    e = next((e for e in con.execute("SELECT * FROM empresas ORDER BY id") if clave in (_plano(e["id"]), _plano(e["nombre"]))),
             None)
    if e:
        suyas = [q for q in cuadrillas_ if q["empresa_id"] == e["id"]]
        if len(suyas) == 1:
            forma = FORMA_ESPECIALIDAD.get(suyas[0]["especialidad"]) or f"de {suyas[0]['nombre'].lower()}"
        elif suyas:
            forma = "de " + textos.unir([q["nombre"].lower() for q in suyas])
        else:
            forma = f"de {e['nombre']}"
        return f"{ROLES[rol]} {forma}", e["id"]
    if not empresa_id:
        raise ValueError(f"No reconozco «{v}» como especialidad ni como empresa. Elige la empresa en la lista.")
    forma = v.lower() if _plano(v).startswith("de ") else f"de {v.lower()}"
    return f"{ROLES[rol]} {forma}", empresa_id


def _cargo_libre(con, cargo, excepto=None):
    nombres = {f[0] for f in con.execute("SELECT nombre FROM personas WHERE id IS NOT ?", (excepto,))}
    if cargo not in nombres:
        return cargo
    n = 2
    while f"{cargo} ({n})" in nombres:
        n += 1
    return f"{cargo} ({n})"


def agregar_persona(con, rol, especialidad_o_empresa, telefono, por, empresa_id=None):
    """Agrega una persona con su cargo y su teléfono (con código de país). Parte sin autorización de WhatsApp."""
    actor = _actor(con, por, "equipo")
    cargo, emp = _resolver_cargo(con, rol, especialidad_o_empresa, empresa_id)
    tel = normalizar_telefono(telefono)
    _telefono_libre(con, tel)
    cargo = _cargo_libre(con, cargo)
    pid = siguiente_id(con, "personas", "PER-")
    con.execute("INSERT INTO personas(id, nombre, rol, empresa_id, telefono, chat_id, activo, whatsapp_autorizado) "
                "VALUES(?,?,?,?,?,?,1,0)", (pid, cargo, rol, emp, tel, None))
    _anotar(con, actor, "equipo", f"agregó a {cargo}", None,
            {"cargo": cargo, "empresa": _empresa(con, emp), "teléfono": enmascarar(tel) or "sin teléfono"})
    return persona(con, pid)


def editar_persona(con, persona_id, por, telefono=None, empresa_id=None, especialidad_o_empresa=None):
    """Cambia el teléfono, la empresa o el cargo. Si cambia el teléfono de alguien autorizado, se le quita la
    autorización (nadie recibe mensajes en un número que no se confirmó)."""
    actor = _actor(con, por, "equipo")
    p = _fila_persona(con, persona_id)
    antes, despues, retirada = {}, {}, False
    cambios = {}
    if telefono is not None:
        tel = normalizar_telefono(telefono)
        if _digitos(tel) != _digitos(p["telefono"]):
            _telefono_libre(con, tel, persona_id)
            cambios["telefono"] = tel
            antes["teléfono"], despues["teléfono"] = enmascarar(p["telefono"]) or "sin teléfono", enmascarar(tel) or "sin teléfono"
            if p["whatsapp_autorizado"]:
                retirada = True
                cambios["whatsapp_autorizado"] = 0
                antes["WhatsApp"], despues["WhatsApp"] = "autorizado", "sin autorizar (cambió el número)"
            cambios["chat_id"] = _chat_id(persona_id, tel, False)
    if especialidad_o_empresa is not None or (empresa_id and empresa_id != p["empresa_id"]):
        if especialidad_o_empresa is not None and p["rol"] not in DE_LA_CONSTRUCTORA:
            cargo, emp = _resolver_cargo(con, p["rol"], especialidad_o_empresa, empresa_id)
        else:
            cargo, emp = p["nombre"], empresa_id or p["empresa_id"]
            if not con.execute("SELECT 1 FROM empresas WHERE id=?", (emp,)).fetchone():
                raise ValueError(f"No existe la empresa {emp}.")
        if cargo != p["nombre"] and not re.fullmatch(re.escape(cargo) + r"( \(\d+\))?", p["nombre"]):
            cargo = _cargo_libre(con, cargo, persona_id)
            cambios["nombre"] = cargo
            antes["cargo"], despues["cargo"] = p["nombre"], cargo
        if emp != p["empresa_id"]:
            cambios["empresa_id"] = emp
            antes["empresa"], despues["empresa"] = _empresa(con, p["empresa_id"]), _empresa(con, emp)
    if not antes:
        return {**persona(con, persona_id), "sin_cambios": True, "autorizacion_retirada": False}
    con.execute(f"UPDATE personas SET {', '.join(k + '=?' for k in cambios)} WHERE id=?", (*cambios.values(), persona_id))
    _anotar(con, actor, "equipo", f"editó a {_cargo(con, persona_id)}", antes, despues)
    return {**persona(con, persona_id), "sin_cambios": False, "autorizacion_retirada": retirada}


def _abiertas_de(con, persona_id):
    return con.execute(f"SELECT count(*) FROM restricciones WHERE responsable_id=? AND estado IN {ABIERTAS}",
                       (persona_id,)).fetchone()[0]


def desactivar_persona(con, persona_id, por, activo=False):
    """Desactiva (nunca borra: el historial queda) o reactiva. Al desactivar se quita la autorización de WhatsApp."""
    actor = _actor(con, por, "equipo")
    p = _fila_persona(con, persona_id)
    activo = bool(activo)
    if bool(p["activo"]) == activo:
        return {**persona(con, persona_id), "sin_cambios": True}
    if not activo:
        lidera = con.execute("SELECT nombre FROM cuadrillas WHERE capataz_id=? ORDER BY id", (persona_id,)).fetchall()
        if lidera:
            raise ValueError(f"Es capataz de la cuadrilla {textos.unir([q[0] for q in lidera])}: primero cambia el capataz "
                             "de la cuadrilla o usa «Reemplazar».")
        if p["rol"] in DE_LA_CONSTRUCTORA and not con.execute(
                "SELECT 1 FROM personas WHERE rol=? AND activo=1 AND id!=?", (p["rol"], persona_id)).fetchone():
            raise ValueError(f"Es la única persona activa como {p['nombre'].lower() if p['rol'] != 'oficina_tecnica' else 'oficina técnica'}"
                             ": el agente necesita a alguien en ese cargo. Usa «Reemplazar».")
        n = _abiertas_de(con, persona_id)
        if n:
            raise ValueError(f"Tiene {n} restricci{'ones' if n != 1 else 'ón'} pendiente{'s' if n != 1 else ''}: usa "
                             "«Reemplazar» para que pasen a otra persona.")
        con.execute("UPDATE personas SET activo=0, whatsapp_autorizado=0, chat_id=NULL WHERE id=?", (persona_id,))
    else:
        con.execute("UPDATE personas SET activo=1 WHERE id=?", (persona_id,))
    _anotar(con, actor, "equipo", f"{'reactivó' if activo else 'desactivó'} a {p['nombre']}",
            {"estado": "inactivo" if activo else "activo"}, {"estado": "activo" if activo else "inactivo"})
    return {**persona(con, persona_id), "sin_cambios": False}


def reemplazar_persona(con, persona_id, nueva_id=None, por=None, telefono=None):
    """Otra persona ocupa el cargo. El cargo conserva su id (lo buscan el motor, las rondas y DESTINO_LISTA), así que
    su cuadrilla, sus tareas abiertas y sus restricciones pendientes pasan a la persona nueva sin moverlas.

    `nueva_id`: una persona recién agregada del mismo rol (sus mensajes, como el «hola», pasan al cargo); o `telefono`.
    La persona anterior queda como registro inactivo («… (anterior)») con su teléfono, para el historial.
    Devuelve {cargo_id, anterior_id, persona, texto}.
    """
    actor = _actor(con, por, "equipo")
    p = _fila_persona(con, persona_id)
    if not p["activo"]:
        raise ValueError("Ese cargo está inactivo: reactívalo antes de reemplazar a la persona.")
    reloj = ahora(con)
    n = None
    if nueva_id:
        if nueva_id == persona_id:
            raise ValueError("La persona nueva debe ser otra.")
        n = _fila_persona(con, nueva_id)
        if n["rol"] != p["rol"]:
            raise ValueError(f"La persona nueva debe tener el mismo rol ({ROLES[p['rol']]}).")
        if not n["activo"]:
            raise ValueError("La persona nueva está inactiva.")
        if con.execute("SELECT 1 FROM cuadrillas WHERE capataz_id=?", (nueva_id,)).fetchone() or _abiertas_de(con, nueva_id):
            raise ValueError("La persona nueva ya tiene cuadrilla o pendientes propios: no se puede fusionar.")
        tel, autorizado, emp = n["telefono"], bool(n["whatsapp_autorizado"]), n["empresa_id"]
    elif telefono:
        tel, autorizado, emp = normalizar_telefono(telefono), False, p["empresa_id"]
    else:
        raise ValueError("Indica la persona nueva o su teléfono.")
    if _digitos(tel) and _digitos(tel) == _digitos(p["telefono"]):
        raise ValueError("Ese es el mismo teléfono de quien ocupa el cargo.")
    _telefono_libre(con, tel, persona_id, nueva_id)
    archivo = _cargo_libre(con, f"{p['nombre']} (anterior)", nueva_id)
    desde = reloj
    if n is not None:
        primero = con.execute("SELECT min(fecha_hora) FROM mensajes WHERE persona_id=?", (nueva_id,)).fetchone()[0]
        desde = min(reloj, primero) if primero else reloj
        con.execute("UPDATE mensajes SET persona_id=? WHERE persona_id=?", (persona_id, nueva_id))
        anterior_id = nueva_id
        con.execute("UPDATE personas SET nombre=?, empresa_id=?, telefono=?, chat_id=NULL, activo=0, "
                    "whatsapp_autorizado=0 WHERE id=?", (archivo, p["empresa_id"], p["telefono"], anterior_id))
    else:
        anterior_id = siguiente_id(con, "personas", "PER-")
        con.execute("INSERT INTO personas(id, nombre, rol, empresa_id, telefono, chat_id, activo, whatsapp_autorizado) "
                    "VALUES(?,?,?,?,?,NULL,0,0)", (anterior_id, archivo, p["rol"], p["empresa_id"], p["telefono"]))
    # El número anterior (también el de TELEFONOS_REALES) deja de recibir: solo la persona nueva, si está autorizada y
    # en vivo. Ojo: al reiniciar, aplicar_telefonos vuelve a poner el de TELEFONOS_REALES si la nueva no está autorizada.
    con.execute("UPDATE personas SET telefono=?, whatsapp_autorizado=?, chat_id=?, empresa_id=? WHERE id=?",
                (tel, int(autorizado), tel if autorizado and _en_vivo() else None, emp, persona_id))
    guardar_ajuste(con, f"ocupante_desde:{persona_id}", desde)
    q = con.execute("SELECT nombre FROM cuadrillas WHERE capataz_id=? ORDER BY id", (persona_id,)).fetchall()
    tareas = con.execute("SELECT count(*) FROM tareas t JOIN cuadrillas cu ON cu.id=t.cuadrilla_id WHERE cu.capataz_id=? "
                         "AND t.estado NOT IN ('cumplida','desviada')", (persona_id,)).fetchone()[0]
    pendientes = _abiertas_de(con, persona_id)
    partes = ([f"su cuadrilla ({textos.unir([x[0] for x in q])})"] if q else []) + \
             ([textos.contar(tareas, "tarea abierta", "tareas abiertas")] if tareas else []) + \
             ([textos.contar(pendientes, "restricción pendiente", "restricciones pendientes")] if pendientes else [])
    texto = (f"Listo: el cargo {p['nombre']} ahora lo ocupa {enmascarar(tel) or 'una persona sin teléfono'}."
             + (f" {textos.unir(partes).capitalize()} pasan a la persona nueva." if partes else "")
             + " La anterior queda inactiva en el historial."
             + ("" if autorizado else " Falta autorizar su WhatsApp."))
    _anotar(con, actor, "equipo", f"reemplazó a la persona del cargo {p['nombre']}",
            {"teléfono": enmascarar(p["telefono"]) or "sin teléfono"},
            {"teléfono": enmascarar(tel) or "sin teléfono", "anterior": f"{archivo}, inactivo"})
    return {"cargo_id": persona_id, "anterior_id": anterior_id, "persona": persona(con, persona_id), "texto": texto}


def autorizar_whatsapp(con, persona_id, si, por):
    """«Autorizar WhatsApp» (ESPEC §24.4). Solo vale en vivo (CANCHA_EN_VIVO=1): ahí llena chat_id al tiro. Fuera de
    en vivo guarda el permiso y todo sigue yendo a la bandeja."""
    actor = _actor(con, por, "equipo")
    p = _fila_persona(con, persona_id)
    si = bool(si)
    if si and not p["activo"]:
        raise ValueError("La persona está inactiva: reactívala antes de autorizar su WhatsApp.")
    if si and not _digitos(p["telefono"]):
        raise ValueError("No tiene teléfono: agrégalo antes de autorizar su WhatsApp.")
    sin_cambio = bool(p["whatsapp_autorizado"]) == si
    con.execute("UPDATE personas SET whatsapp_autorizado=?, chat_id=? WHERE id=?",
                (int(si), _chat_id(persona_id, p["telefono"], si), persona_id))
    if not sin_cambio:
        _anotar(con, actor, "equipo", f"{'autorizó' if si else 'quitó'} el WhatsApp de {p['nombre']}",
                {"WhatsApp": "autorizado" if not si else "sin autorizar", "teléfono": enmascarar(p["telefono"])},
                {"WhatsApp": "autorizado" if si else "sin autorizar", "teléfono": enmascarar(p["telefono"])})
    if si:
        texto = ("Autorizado: el agente ya puede escribirle por WhatsApp; falta que escriba «hola»." if _en_vivo() else
                 "Autorizado. Vale en modo en vivo; en la demo los mensajes siguen en la bandeja.")
    elif _en_vivo() and _numero_real(persona_id):
        texto = "Permiso de la ficha retirado. Sigue vigente el número de TELEFONOS_REALES."
    else:
        texto = "Listo: el agente ya no le escribe por WhatsApp."
    return {**persona(con, persona_id), "en_vivo": _en_vivo(), "sin_cambios": sin_cambio,
            "texto_confirmacion": texto_autorizacion(con, persona_id), "texto": texto}


# ================================================================ cuadrillas
def cuadrillas(con):
    """Cada cuadrilla con su capataz (por cargo), empresa, trabajadores y las partidas que ejecuta."""
    salida = []
    for q in con.execute("SELECT cu.*, e.nombre AS empresa FROM cuadrillas cu JOIN empresas e ON e.id=cu.empresa_id "
                         "ORDER BY cu.id"):
        partidas = [{"id": f[0], "nombre": f[1], "unidad": f[2]} for f in con.execute(
            "SELECT id, nombre, unidad FROM partidas WHERE especialidad=? ORDER BY orden", (q["especialidad"],))]
        abiertas = con.execute("SELECT count(*) FROM tareas WHERE cuadrilla_id=? AND estado NOT IN ('cumplida','desviada')",
                               (q["id"],)).fetchone()[0]
        salida.append({"id": q["id"], "nombre": q["nombre"], "especialidad": q["especialidad"],
                       "capataz_id": q["capataz_id"], "capataz": _cargo(con, q["capataz_id"]),
                       "empresa_id": q["empresa_id"], "empresa": q["empresa"], "trabajadores": q["trabajadores"],
                       "partidas": partidas, "tareas_abiertas": abiertas})
    return salida


def _entero(valor, nombre, minimo, maximo):
    try:
        n = float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(f"{nombre} debe ser un número entero.") from None
    if not n.is_integer() or not minimo <= n <= maximo:
        raise ValueError(f"{nombre} debe ser un número entero entre {minimo} y {maximo}.")
    return int(n)


def editar_cuadrilla(con, cuadrilla_id, capataz_id=None, trabajadores=None, por=None):
    """Cambia el capataz o el número de trabajadores. Las restricciones pendientes del capataz anterior en las tareas
    de esa cuadrilla pasan al nuevo."""
    actor = _actor(con, por, "cuadrillas")
    q = con.execute("SELECT * FROM cuadrillas WHERE id=?", (cuadrilla_id,)).fetchone()
    if not q:
        raise LookupError(f"No existe la cuadrilla {cuadrilla_id}.")
    antes, despues = {}, {}
    if capataz_id and capataz_id != q["capataz_id"]:
        c_ = con.execute("SELECT * FROM personas WHERE id=?", (capataz_id,)).fetchone()
        if not c_ or c_["rol"] != "capataz":
            raise ValueError("El capataz debe ser una persona con rol de capataz.")
        if not c_["activo"]:
            raise ValueError("Ese capataz está inactivo.")
        antes["capataz"], despues["capataz"] = _cargo(con, q["capataz_id"]), c_["nombre"]
        con.execute("UPDATE cuadrillas SET capataz_id=? WHERE id=?", (capataz_id, cuadrilla_id))
        con.execute(f"""UPDATE restricciones SET responsable_id=? WHERE responsable_id=? AND estado IN {ABIERTAS}
                         AND tarea_id IN (SELECT id FROM tareas WHERE cuadrilla_id=?)""",
                    (capataz_id, q["capataz_id"], cuadrilla_id))
    if trabajadores is not None and str(trabajadores).strip() != "":
        n = _entero(trabajadores, "El número de trabajadores", 1, 50)
        if n != q["trabajadores"]:
            antes["trabajadores"], despues["trabajadores"] = q["trabajadores"], n
            con.execute("UPDATE cuadrillas SET trabajadores=? WHERE id=?", (n, cuadrilla_id))
    vista = next(x for x in cuadrillas(con) if x["id"] == cuadrilla_id)
    if not antes:
        return {**vista, "sin_cambios": True}
    _anotar(con, actor, "cuadrillas", f"editó la cuadrilla {q['nombre']}", antes, despues)
    return {**vista, "sin_cambios": False}


# ================================================================ carga semanal (ESPEC §19)
CARGAS = {
    "programa": {"base": "programa", "nombre": "Programa (MS Project, Primavera o Excel)",
                 "columnas": ["tarea", "recinto", "partida", "cuadrilla", "cantidad", "inicio", "fin", "holgura_dias",
                              "sucesoras"]},
    "existencias": {"base": "stock", "nombre": "Existencias de bodega (kárdex)",
                    "columnas": ["codigo", "material", "unidad", "stock"]},
    "ordenes": {"base": "ordenes_compra", "nombre": "Órdenes de compra",
                "columnas": ["orden", "material", "cantidad", "llegada", "hora", "estado"]},
    "protocolos": {"base": "protocolos", "nombre": "Protocolos de calidad",
                   "columnas": ["protocolo", "recinto", "tipo", "estado", "fecha"]},
}
ALIAS_FUENTE = {"stock": "existencias", "kardex": "existencias", "ordenes_compra": "ordenes", "pedidos": "ordenes"}
ALIAS_COLUMNA = {"codigo": ("codigo", "cod", "codigo erp", "id", "material id"),
                 "material": ("material", "nombre", "descripcion", "material id"),
                 "unidad": ("unidad", "un", "ud"),
                 "stock": ("stock", "existencia", "existencias", "saldo", "cantidad"),
                 "orden": ("orden", "oc", "pedido", "id"),
                 "cantidad": ("cantidad", "cant"),
                 "llegada": ("llegada", "fecha llegada", "fecha de llegada", "fecha"),
                 "hora": ("hora", "hora llegada", "hora de llegada"),
                 "estado": ("estado",),
                 "protocolo": ("protocolo", "id"),
                 "recinto": ("recinto",),
                 "tipo": ("tipo",),
                 "fecha": ("fecha", "fecha aprobacion"),
                 "tarea": ("tarea", "id", "codigo"),
                 "partida": ("partida",),
                 "cuadrilla": ("cuadrilla",),
                 "inicio": ("inicio", "comienzo", "fecha inicio"),
                 "fin": ("fin", "termino", "fecha fin"),
                 "holgura_dias": ("holgura dias", "holgura"),
                 "sucesoras": ("sucesoras",)}
ESTADOS_PEDIDO = ("solicitado", "confirmado", "atrasado", "recibido")
ESTADOS_PROTOCOLO = ("aprobado", "pendiente", "rechazado")
CERRADAS = ("cumplida", "desviada")


def _fuente(fuente):
    f = ALIAS_FUENTE.get(fuente, fuente)
    if f not in CARGAS:
        raise ValueError("Fuente desconocida: usa programa, existencias, órdenes o protocolos.")
    return f


def _archivo(fuente):
    return f"plantilla_{fuente}.csv"


def fuentes_carga(con):
    """Las cuatro bases semanales con su última carga, su frescura (fuentes.frescura) y las columnas de la plantilla."""
    from . import fuentes
    estados = {f["fuente"]: f for f in fuentes.frescura(con)}
    salida = []
    for clave, d in CARGAS.items():
        f = estados.get(d["base"], {})
        salida.append({"fuente": clave, "fuente_base": d["base"], "nombre": d["nombre"], "estado": f.get("estado", "falta"),
                       "ultima": f.get("ultima"), "edad": f.get("edad"), "origen": f.get("origen"), "filas": f.get("filas"),
                       "en_cuarentena": f.get("en_cuarentena", 0), "vence": f.get("vence"), "regla": f.get("regla"),
                       "columnas": list(d["columnas"]), "archivo": _archivo(clave)})
    return salida


def _num(valor):
    if valor is None or valor == "":
        return ""
    v = float(valor)
    return str(int(v)) if v.is_integer() else repr(round(v, 6)).replace(".", ",")


def datos_plantilla(con, fuente):
    """Mismos datos vigentes para la consulta en pantalla y para el CSV."""
    fuente = _fuente(fuente)
    filas = []
    if fuente == "existencias":
        filas = [[m["id"], m["nombre"], m["unidad"], _num(m["stock"])]
                 for m in con.execute("SELECT * FROM materiales ORDER BY id")]
    elif fuente == "ordenes":
        filas = [[p["id"], p["material_id"], _num(p["cantidad"]), p["fecha_llegada"], p["hora_llegada"] or "", p["estado"]]
                 for p in con.execute("SELECT * FROM pedidos ORDER BY id")]
    elif fuente == "protocolos":
        filas = [[p["id"], p["recinto_id"], p["tipo"], p["estado"], p["fecha"] or ""]
                 for p in con.execute("SELECT * FROM protocolos ORDER BY id")]
    else:
        filas = [[t["id"], t["recinto_id"], t["partida_id"], t["cuadrilla_id"], _num(t["cantidad"]), t["fecha_inicio"],
                  t["fecha_fin"], t["holgura_dias"], t["sucesoras"]] for t in con.execute("SELECT * FROM tareas ORDER BY id")]
    return {"columnas": CARGAS[fuente]["columnas"], "filas": filas}


def plantilla_csv(con, fuente):
    """La plantilla de la fuente con los datos vigentes: bytes UTF-8 con BOM, separador «;» y decimales con coma.
    Bajarla y volver a subirla da «sin cambios»."""
    datos = datos_plantilla(con, fuente)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(datos["columnas"])
    w.writerows(datos["filas"])
    return buf.getvalue().encode("utf-8-sig")


def _decodificar(contenido):
    if isinstance(contenido, (bytes, bytearray)):
        for cod in ("utf-8-sig", "cp1252"):
            try:
                return bytes(contenido).decode(cod)
            except UnicodeDecodeError:
                continue
    return str(contenido or "").lstrip("\ufeff")


def _leer_csv(contenido, columnas):
    """(filas [(n, {columna: texto})], errores). Acepta «;», «,» o tabulador, BOM y comillas."""
    texto = _decodificar(contenido).lstrip("\ufeff")
    lineas = [l for l in texto.splitlines() if l.strip()]
    if not lineas:
        return [], [{"fila": 1, "texto": "El archivo está vacío."}]
    cabecera = lineas[0]
    sep = max((";", ",", "\t"), key=lambda s: cabecera.count(s))
    lector = list(csv.reader(io.StringIO(texto), delimiter=sep))
    while lector and not any(x.strip() for x in lector[0]):
        lector.pop(0)
    titulos = [_plano(x).replace("_", " ") for x in lector[0]]
    indice, faltan = {}, []
    for col in columnas:
        alias = ALIAS_COLUMNA.get(col, (col,))
        pos = next((titulos.index(a) for a in (_plano(col.replace("_", " ")),) + alias if a in titulos), None)
        if pos is None:
            faltan.append(col)
        else:
            indice[col] = pos
    if faltan:
        return [], [{"fila": 1, "texto": "Faltan columnas: " + ", ".join(f"«{c}»" for c in faltan)
                     + ". Usa la plantilla de esta fuente."}]
    filas, errores = [], []
    for n, fila in enumerate(lector[1:], start=2):
        if not any((x or "").strip() for x in fila):
            continue
        if len([x for x in fila if x is not None]) > len(titulos) and any(x.strip() for x in fila[len(titulos):]):
            errores.append({"fila": n, "texto": f"La fila trae más columnas que la cabecera ({len(fila)} y no "
                                                f"{len(titulos)}): ¿un decimal con coma sin comillas? Guarda el archivo "
                                                "con «;» como separador."})
            continue
        filas.append((n, {col: (fila[pos].strip() if pos < len(fila) else "") for col, pos in indice.items()}))
    return filas, errores


def numero_csv(texto):
    """«40,5» → 40.5; «1.200» → 1200; «1.234,5» → 1234.5; «26.0» → 26.0. None si no es número."""
    t = re.sub(r"\s", "", str(texto or ""))
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def fecha_csv(texto):
    """«2026-12-16», «16-12-2026», «16/12/2026» o «16-12-26» → «2026-12-16». None si no es fecha."""
    t = (texto or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def hora_csv(texto):
    m = re.fullmatch(r"(\d{1,2})[:.h](\d{2})", (texto or "").strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return f"{int(m[1]):02d}:{m[2]}"


def _cambio(fila, clave, accion, antes, despues, texto):
    return {"fila": fila, "id": clave, "accion": accion, "antes": antes, "despues": despues, "texto": texto}


def _diferencias(actual, nuevo):
    a, d = {}, {}
    for k, v in nuevo.items():
        viejo = actual.get(k)
        igual = (abs(float(viejo) - float(v)) < 1e-9) if isinstance(v, float) and viejo is not None else viejo == v
        if not igual:
            a[k], d[k] = viejo, v
    return a, d


def _material_de(con, valor):
    """material_id a partir del id, del código ERP homologado o del nombre exacto."""
    v = (valor or "").strip()
    if con.execute("SELECT 1 FROM materiales WHERE id=?", (v,)).fetchone():
        return v
    h = con.execute("SELECT codigo_apu FROM homologacion WHERE tipo='material' AND codigo_erp=? AND estado='confirmada'",
                    (v,)).fetchone()
    if h:
        return h[0]
    for m in con.execute("SELECT id, nombre FROM materiales"):
        if _plano(m["nombre"]) == _plano(v):
            return m["id"]
    return None


def _analizar_existencias(con, filas):
    from . import fuentes
    cambios, errores, cuarentena, suma, origen, vistos = [], [], [], {}, {}, set()
    for n, f in filas:
        codigo, cant = f["codigo"], numero_csv(f["stock"])
        if not codigo:
            errores.append({"fila": n, "texto": "Falta el código del material."})
            continue
        if codigo in vistos:
            errores.append({"fila": n, "texto": f"El código {codigo} viene repetido."})
            continue
        vistos.add(codigo)
        if cant is None or cant < 0:
            errores.append({"fila": n, "texto": f"{codigo}: el stock «{f['stock']}» no es un número mayor o igual a 0."})
            continue
        m = con.execute("SELECT * FROM materiales WHERE id=?", (codigo,)).fetchone()
        if m:
            if f.get("unidad") and fuentes._UNIDADES.get(_plano(f["unidad"]), _plano(f["unidad"])) != \
                    fuentes._UNIDADES.get(_plano(m["unidad"]), _plano(m["unidad"])):
                errores.append({"fila": n, "texto": f"{codigo}: la unidad es {m['unidad']}, no {f['unidad']} (usa la del "
                                                    "presupuesto o el código del ERP)."})
                continue
            mat, cantidad = codigo, cant
        else:
            t = fuentes.traducir(con, "material", codigo, cant)
            if not t:
                h = con.execute("SELECT estado FROM homologacion WHERE tipo='material' AND codigo_erp=?", (codigo,)).fetchone()
                if h and h[0] == "rechazada":
                    texto = f"Código {codigo}: oficina técnica dijo que no corresponde a ningún material; no se suma."
                elif h:
                    texto = f"Código {codigo}: espera la confirmación de oficina técnica; no se usa hasta entonces."
                else:
                    texto = (f"Código nuevo {codigo} «{f.get('material') or ''}»: va a homologación y no se usa hasta que "
                             "oficina técnica lo confirme.")
                cuarentena.append({"fila": n, "codigo": codigo, "nombre": f.get("material") or codigo,
                                   "unidad": f.get("unidad") or None, "nuevo": not h, "texto": texto})
                continue
            mat, cantidad = t
        suma[mat] = suma.get(mat, 0.0) + float(cantidad)
        origen.setdefault(mat, []).append(n)
    for mat, total in suma.items():
        m = con.execute("SELECT * FROM materiales WHERE id=?", (mat,)).fetchone()
        a, d = _diferencias({"stock": float(m["stock"])}, {"stock": round(total, 6)})
        if d:
            juntas = f" (suma de {len(origen[mat])} filas)" if len(origen[mat]) > 1 else ""
            cambios.append(_cambio(origen[mat][0], mat, "modificar", a, d,
                                   f"{m['nombre']}: stock {textos.numero(round(a['stock'], 4))} → "
                                   f"{textos.numero(round(d['stock'], 4))} {m['unidad']}{juntas}"))
    return cambios, errores, cuarentena


def _analizar_ordenes(con, filas):
    cambios, errores, vistos = [], [], set()
    for n, f in filas:
        oid = f["orden"]
        if oid and oid in vistos:
            errores.append({"fila": n, "texto": f"La orden {oid} viene repetida."})
            continue
        vistos.add(oid)
        actual = con.execute("SELECT * FROM pedidos WHERE id=?", (oid,)).fetchone() if oid else None
        mat = _material_de(con, f["material"])
        cant, fecha = numero_csv(f["cantidad"]), fecha_csv(f["llegada"])
        hora = hora_csv(f["hora"]) if f.get("hora") else None
        estado = _plano(f.get("estado")) or (actual["estado"] if actual else "solicitado")
        malos = []
        if not mat:
            malos.append(f"no reconozco el material «{f['material']}»")
        if cant is None or cant <= 0:
            malos.append(f"la cantidad «{f['cantidad']}» debe ser mayor que 0")
        if not fecha:
            malos.append(f"la fecha de llegada «{f['llegada']}» no es una fecha (usa 2026-12-16 o 16-12-2026)")
        if f.get("hora") and not hora:
            malos.append(f"la hora «{f['hora']}» no es HH:MM")
        if estado not in ESTADOS_PEDIDO:
            malos.append(f"el estado «{f.get('estado')}» no es solicitado, confirmado, atrasado ni recibido")
        if malos:
            errores.append({"fila": n, "texto": f"{oid or 'Orden nueva'}: " + "; ".join(malos) + "."})
            continue
        nuevo = {"material_id": mat, "cantidad": float(cant), "fecha_llegada": fecha, "hora_llegada": hora,
                 "estado": estado}
        if actual:
            a, d = _diferencias(dict(actual), nuevo)
            if d:
                cambios.append(_cambio(n, oid, "modificar", a, d, f"{oid}: " + "; ".join(
                    f"{k} {_txt(a[k])} → {_txt(d[k])}" for k in d)))
        else:
            cambios.append(_cambio(n, oid or None, "agregar", {}, nuevo,
                                   f"{oid or 'Orden nueva'}: {textos.numero(cant)} de {mat} para el {fecha}"))
    return cambios, errores, []


def _analizar_protocolos(con, filas):
    cambios, errores, vistos = [], [], set()
    tipos = {r[0] for r in con.execute("SELECT DISTINCT tipo FROM protocolos")}
    for n, f in filas:
        pid, rec, tipo = f["protocolo"], f["recinto"], f["tipo"]
        estado = _plano(f["estado"]).replace(" ", "_")
        fecha = fecha_csv(f["fecha"]) if f.get("fecha") else None
        actual = con.execute("SELECT * FROM protocolos WHERE id=?", (pid,)).fetchone() if pid else None
        if not actual and rec and tipo:
            actual = con.execute("SELECT * FROM protocolos WHERE recinto_id=? AND tipo=?", (rec, tipo)).fetchone()
        clave = actual["id"] if actual else pid
        if clave and clave in vistos:
            errores.append({"fila": n, "texto": f"El protocolo {clave} viene repetido."})
            continue
        vistos.add(clave)
        malos = []
        if not con.execute("SELECT 1 FROM recintos WHERE id=?", (rec,)).fetchone():
            malos.append(f"no existe el recinto «{rec}»")
        if not tipo:
            malos.append("falta el tipo de protocolo")
        if estado not in ESTADOS_PROTOCOLO:
            malos.append(f"el estado «{f['estado']}» no es aprobado, pendiente ni rechazado")
        if f.get("fecha") and not fecha:
            malos.append(f"la fecha «{f['fecha']}» no es una fecha")
        if malos:
            errores.append({"fila": n, "texto": f"{pid or 'Protocolo nuevo'}: " + "; ".join(malos) + "."})
            continue
        nuevo = {"recinto_id": rec, "tipo": tipo, "estado": estado, "fecha": fecha}
        if actual:
            a, d = _diferencias(dict(actual), nuevo)
            if d:
                cambios.append(_cambio(n, clave, "modificar", a, d, f"{clave}: " + "; ".join(
                    f"{k} {_txt(a[k])} → {_txt(d[k])}" for k in d)))
        else:
            aviso = "" if tipo in tipos else " (tipo nuevo)"
            cambios.append(_cambio(n, pid or None, "agregar", {}, nuevo,
                                   f"{pid or 'Protocolo nuevo'}: {tipo} en {rec}, {estado}{aviso}"))
    return cambios, errores, []


def _analizar_programa(con, filas):
    cambios, errores, vistos = [], [], set()
    for n, f in filas:
        tid = f["tarea"]
        if not tid:
            errores.append({"fila": n, "texto": "Falta el código de la tarea."})
            continue
        if tid in vistos:
            errores.append({"fila": n, "texto": f"La tarea {tid} viene repetida."})
            continue
        vistos.add(tid)
        actual = con.execute("SELECT * FROM tareas WHERE id=?", (tid,)).fetchone()
        malos = []
        p = con.execute("SELECT * FROM partidas WHERE id=?", (f["partida"],)).fetchone()
        q = con.execute("SELECT * FROM cuadrillas WHERE id=?", (f["cuadrilla"],)).fetchone()
        if not con.execute("SELECT 1 FROM recintos WHERE id=?", (f["recinto"],)).fetchone():
            malos.append(f"no existe el recinto «{f['recinto']}»")
        if not p:
            malos.append(f"no existe la partida «{f['partida']}»")
        if not q:
            malos.append(f"no existe la cuadrilla «{f['cuadrilla']}»")
        if p and q and p["especialidad"] != q["especialidad"]:
            malos.append(f"la cuadrilla {q['nombre']} no ejecuta «{p['nombre']}»")
        cant, ini, fin = numero_csv(f["cantidad"]), fecha_csv(f["inicio"]), fecha_csv(f["fin"])
        if cant is None or cant <= 0:
            malos.append(f"la cantidad «{f['cantidad']}» debe ser mayor que 0")
        if not ini or not fin:
            malos.append("las fechas de inicio y fin deben ser fechas (2026-12-16 o 16-12-2026)")
        elif fin < ini:
            malos.append("el fin es antes del inicio")
        hol = numero_csv(f["holgura_dias"]) if f.get("holgura_dias") else (actual["holgura_dias"] if actual else 0)
        suc = numero_csv(f["sucesoras"]) if f.get("sucesoras") else (actual["sucesoras"] if actual else 0)
        if hol is None or hol < 0 or not float(hol).is_integer():
            malos.append("la holgura debe ser un número entero de días (0 o más)")
        if suc is None or suc < 0 or not float(suc).is_integer():
            malos.append("las sucesoras deben ser un número entero (0 o más)")
        if malos:
            errores.append({"fila": n, "texto": f"{tid}: " + "; ".join(malos) + "."})
            continue
        nuevo = {"recinto_id": f["recinto"], "partida_id": f["partida"], "cuadrilla_id": f["cuadrilla"],
                 "cantidad": float(cant), "fecha_inicio": ini, "fecha_fin": fin, "holgura_dias": int(hol),
                 "sucesoras": int(suc)}
        if actual:
            a, d = _diferencias(dict(actual), nuevo)
            if d and actual["estado"] in CERRADAS:
                errores.append({"fila": n, "texto": f"{tid} ya cerró ({actual['estado']}): no se cambia por carga."})
                continue
            if d:
                cambios.append(_cambio(n, tid, "modificar", a, d, f"{tid}: " + "; ".join(
                    f"{k} {_txt(a[k])} → {_txt(d[k])}" for k in d)))
        else:
            cambios.append(_cambio(n, tid, "agregar", {}, nuevo,
                                   f"{tid}: tarea nueva, {p['nombre']} en {f['recinto']} del {ini} al {fin}"))
    return cambios, errores, []


ANALIZAR = {"existencias": _analizar_existencias, "ordenes": _analizar_ordenes, "protocolos": _analizar_protocolos,
            "programa": _analizar_programa}


def _analisis(con, fuente, contenido):
    fuente = _fuente(fuente)
    filas, de_lectura = _leer_csv(contenido, CARGAS[fuente]["columnas"])
    if de_lectura and not filas:
        return fuente, filas, [], de_lectura, []
    if not filas:
        return fuente, filas, [], [{"fila": 2, "texto": "El archivo no trae filas."}], []
    cambios, errores, cuarentena = ANALIZAR[fuente](con, filas)
    errores = sorted(de_lectura + errores, key=lambda e: e["fila"])
    return fuente, filas, cambios, errores, cuarentena


def _resumen(cambios, errores, cuarentena, nuevas):
    if errores:
        return (f"{textos.contar(len(errores), 'error', 'errores')}: corrígelos y vuelve a subir el archivo. "
                "No se aplica nada mientras haya errores.")
    if not cambios and not nuevas:
        return "Sin cambios: el archivo trae lo mismo que la base vigente."
    partes = []
    if cambios:
        ag = sum(c["accion"] == "agregar" for c in cambios)
        mo = len(cambios) - ag
        partes += ([textos.contar(mo, "fila cambia", "filas cambian")] if mo else []) + \
                  ([textos.contar(ag, "fila nueva", "filas nuevas")] if ag else [])
    if cuarentena:
        partes.append(textos.contar(len(cuarentena), "código queda en cuarentena", "códigos quedan en cuarentena"))
    return textos.unir(partes).capitalize() + ". Nada que el archivo no traiga se borra."


def previsualizar(con, fuente, contenido):
    """Vista previa de una carga: filas leídas, cambios contra lo vigente (agregar o modificar; nunca borrar lo que no
    viene), errores por fila y códigos en cuarentena. No escribe nada."""
    fuente, filas, cambios, errores, cuarentena = _analisis(con, fuente, contenido)
    nuevas = [q for q in cuarentena if q.get("nuevo")]
    return {"fuente": fuente, "filas": len(filas), "sin_cambios": not errores and not cambios and not nuevas,
            "cambios": cambios, "errores": errores, "cuarentena": cuarentena,
            "resumen": _resumen(cambios, errores, cuarentena, nuevas)}


def _aplicar(con, fuente, cambios):
    hoy_hora = ahora(con)
    for c in cambios:
        d = c["despues"]
        if fuente == "existencias":
            con.execute("UPDATE materiales SET stock=? WHERE id=?", (d["stock"], c["id"]))
            guardar_ajuste(con, f"erp_base:{c['id']}", hoy_hora)     # el ERP cargado ya trae los consumos
        elif fuente == "ordenes":
            if c["accion"] == "agregar":
                oid = c["id"] or siguiente_id(con, "pedidos", "PED-", 2)
                con.execute("INSERT INTO pedidos(id, material_id, cantidad, fecha_llegada, estado, hora_llegada) "
                            "VALUES(?,?,?,?,?,?)", (oid, d["material_id"], d["cantidad"], d["fecha_llegada"], d["estado"],
                                                    d["hora_llegada"]))
                c["id"] = oid
            else:
                con.execute(f"UPDATE pedidos SET {', '.join(k + '=?' for k in d)} WHERE id=?", (*d.values(), c["id"]))
        elif fuente == "protocolos":
            if c["accion"] == "agregar":
                pid = c["id"] or siguiente_id(con, "protocolos", "PRO-", 2)
                con.execute("INSERT INTO protocolos(id, recinto_id, tipo, estado, fecha) VALUES(?,?,?,?,?)",
                            (pid, d["recinto_id"], d["tipo"], d["estado"], d["fecha"]))
                c["id"] = pid
            else:
                con.execute(f"UPDATE protocolos SET {', '.join(k + '=?' for k in d)} WHERE id=?", (*d.values(), c["id"]))
        else:
            if c["accion"] == "agregar":
                con.execute("INSERT INTO tareas(id, recinto_id, partida_id, cuadrilla_id, cantidad, fecha_inicio, fecha_fin, "
                            "estado, holgura_dias, sucesoras) VALUES(?,?,?,?,?,?,?,'pendiente',?,?)",
                            (c["id"], d["recinto_id"], d["partida_id"], d["cuadrilla_id"], d["cantidad"], d["fecha_inicio"],
                             d["fecha_fin"], d["holgura_dias"], d["sucesoras"]))
            else:
                con.execute(f"UPDATE tareas SET {', '.join(k + '=?' for k in d)} WHERE id=?", (*d.values(), c["id"]))


def _nombre_de(con, fuente, c):
    """Cómo se nombra una fila en la bitácora: el material por su nombre; lo demás por su código de la obra."""
    if fuente == "existencias":
        m = con.execute("SELECT nombre FROM materiales WHERE id=?", (c["id"],)).fetchone()
        return m[0] if m else c["id"]
    return c["id"] or "fila nueva"


def aplicar_carga(con, fuente, contenido, por, origen=None, registrar_sin_cambios=False):
    """Aplica una carga semanal: todo o nada. Con errores, ValueError y no escribe nada. Sin cambios, no escribe nada
    (salvo `registrar_sin_cambios=True`, que solo anota la carga para renovar su frescura). Registra la carga con
    `fuentes.registrar_carga` (quién y cuándo quedan en la bitácora)."""
    from . import fuentes
    actor = _actor(con, por, "carga")
    fuente, filas, cambios, errores, cuarentena = _analisis(con, fuente, contenido)
    if errores:
        raise ValueError(f"El archivo tiene {textos.contar(len(errores), 'error', 'errores')}; no se aplicó nada. "
                         + " ".join(f"Fila {e['fila']}: {e['texto']}" for e in errores[:3]))
    nuevas = [q for q in cuarentena if q.get("nuevo")]
    if not cambios and not nuevas and not registrar_sin_cambios:
        return {"aplicado": False, "carga_id": None, "cambios": 0, "cuarentena": len(cuarentena), "sin_cambios": True,
                "texto": "Sin cambios: no se aplicó nada."}
    _aplicar(con, fuente, cambios)
    for q in nuevas:
        fuentes.proponer_equivalencia(con, "material", q["codigo"], q["nombre"], q["unidad"])
    motivo = None
    if cuarentena:
        motivo = " ".join(f"Código ERP {q['codigo']} «{q['nombre']}»" + (f" (en {q['unidad'].upper()})" if q["unidad"] else "")
                          + " sin homologar." for q in cuarentena) + \
                 " No se usa hasta que oficina técnica lo confirme."
    base = CARGAS[fuente]["base"]
    archivo = origen or f"{_archivo(fuente).replace('plantilla_', 'carga_')} (subido en /obra por {_cargo(con, actor).lower()})"
    cid = fuentes.registrar_carga(con, base, archivo, len(filas), en_cuarentena=len(cuarentena), motivo=motivo, nivel=1)
    detalle = [c["texto"] for c in cambios[:8]] + ([f"+{len(cambios) - 8} más"] if len(cambios) > 8 else [])
    _anotar(con, actor, "carga", f"cargó {CARGAS[fuente]['nombre'][:1].lower() + CARGAS[fuente]['nombre'][1:]}: "
                                 f"{textos.contar(len(cambios), 'cambio', 'cambios')} ({cid})",
            [f"{_nombre_de(con, fuente, c)}: {_txt(c['antes'])}" for c in cambios[:8]] or "sin cambios",
            detalle or "sin cambios (se renovó la frescura)")
    texto = (f"Carga {cid} aplicada: {textos.contar(len(cambios), 'cambio', 'cambios')}"
             + (f", {textos.contar(len(cuarentena), 'código', 'códigos')} en cuarentena" if cuarentena else "")
             + ". El agente lo usa desde el próximo paso del reloj.")
    return {"aplicado": True, "carga_id": cid, "cambios": len(cambios), "cuarentena": len(cuarentena),
            "sin_cambios": not cambios and not nuevas, "texto": texto}


# ================================================================ receta (APU)
def receta(con, partida_id=None):
    """Por partida: materiales por unidad, requisitos (equipo, protocolo) y la tarea previa de la secuencia."""
    if partida_id and not con.execute("SELECT 1 FROM partidas WHERE id=?", (partida_id,)).fetchone():
        raise LookupError(f"No existe la partida {partida_id}.")
    partidas = con.execute("SELECT * FROM partidas ORDER BY orden").fetchall()
    salida = []
    for i, p in enumerate(partidas):
        if partida_id and p["id"] != partida_id:
            continue
        mats = [{"material_id": r[0], "nombre": r[1], "unidad": r[2], "cantidad_por_unidad": r[3]} for r in con.execute(
            "SELECT m.id, m.nombre, m.unidad, rm.cantidad_por_unidad FROM receta_material rm JOIN materiales m "
            "ON m.id=rm.material_id WHERE rm.partida_id=? ORDER BY m.id", (p["id"],))]
        reqs = []
        for r in con.execute("SELECT tipo, referencia FROM receta_requisito WHERE partida_id=? ORDER BY tipo, referencia",
                             (p["id"],)):
            if r[0] == "equipo":
                e = con.execute("SELECT nombre FROM equipos WHERE id=?", (r[1],)).fetchone()
                nombre = e[0] if e else r[1]
            else:
                nombre = "Protocolo de " + r[1].replace("_", " ")
            reqs.append({"tipo": r[0], "referencia": r[1], "nombre": nombre})
        previa = partidas[i - 1] if i > 0 else None
        salida.append({"partida_id": p["id"], "nombre": p["nombre"], "unidad": p["unidad"], "especialidad": p["especialidad"],
                       "materiales": mats, "requisitos": reqs,
                       "tarea_previa": {"partida_id": previa["id"], "nombre": previa["nombre"]} if previa else None})
    return salida


def _receta_al_dia(con, actor):
    """R8c: una edición de la receta en /obra es una carga de la fuente «receta» (nivel 1, con quién): la frescura de
    Datos la muestra al día desde ahora."""
    from . import fuentes
    filas = con.execute("SELECT (SELECT count(*) FROM receta_material) + (SELECT count(*) FROM receta_requisito)").fetchone()[0]
    return fuentes.registrar_carga(con, "receta", f"Receta editada en /obra por {_cargo(con, actor).lower()}", filas, nivel=1)


def editar_receta_material(con, partida_id, material_id, cantidad_por_unidad, por, quitar=False):
    """Agrega, cambia o quita (quitar=True) un material de la receta. Cantidad > 0; el material debe existir."""
    actor = _actor(con, por, "receta")
    p = con.execute("SELECT * FROM partidas WHERE id=?", (partida_id,)).fetchone()
    if not p:
        raise LookupError(f"No existe la partida {partida_id}.")
    m = con.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone()
    if not m:
        raise ValueError(f"No existe el material «{material_id}».")
    actual = con.execute("SELECT cantidad_por_unidad FROM receta_material WHERE partida_id=? AND material_id=?",
                         (partida_id, material_id)).fetchone()
    actual = actual[0] if actual else None
    por_unidad = f"{m['unidad']} por {p['unidad']}"
    if quitar:
        if actual is None:
            raise ValueError(f"La receta de {p['nombre']} no tiene {m['nombre'].lower()}.")
        con.execute("DELETE FROM receta_material WHERE partida_id=? AND material_id=?", (partida_id, material_id))
        _anotar(con, actor, "receta", f"quitó {m['nombre'].lower()} de la receta de {p['nombre']}",
                f"{textos.numero(actual)} {por_unidad}", "no lleva")
        _receta_al_dia(con, actor)
        return {**receta(con, partida_id)[0], "sin_cambios": False}
    cant = cantidad_por_unidad if isinstance(cantidad_por_unidad, (int, float)) else numero_csv(cantidad_por_unidad)
    if cant is None or cant <= 0:
        raise ValueError("La cantidad por unidad debe ser un número mayor que 0.")
    if cant > 10000:
        raise ValueError("La cantidad por unidad es demasiado grande; revísala.")
    cant = round(float(cant), 6)
    if actual is not None and abs(actual - cant) < 1e-9:
        return {**receta(con, partida_id)[0], "sin_cambios": True}
    con.execute("INSERT OR REPLACE INTO receta_material(partida_id, material_id, cantidad_por_unidad) VALUES(?,?,?)",
                (partida_id, material_id, cant))
    _anotar(con, actor, "receta", f"{'cambió' if actual is not None else 'agregó'} {m['nombre'].lower()} en la receta de "
                                  f"{p['nombre']}",
            f"{textos.numero(actual)} {por_unidad}" if actual is not None else "no llevaba",
            f"{textos.numero(cant)} {por_unidad}")
    _receta_al_dia(con, actor)
    return {**receta(con, partida_id)[0], "sin_cambios": False}


def editar_requisito(con, partida_id, tipo, referencia, agregar, por):
    """Agrega o quita un requisito (equipo o protocolo). El equipo debe existir; el protocolo, ser un tipo conocido."""
    actor = _actor(con, por, "receta")
    p = con.execute("SELECT * FROM partidas WHERE id=?", (partida_id,)).fetchone()
    if not p:
        raise LookupError(f"No existe la partida {partida_id}.")
    if tipo not in ("equipo", "protocolo"):
        raise ValueError("El requisito es un equipo o un protocolo. La tarea previa sale de la secuencia del programa.")
    ref = (referencia or "").strip()
    if tipo == "equipo":
        e = con.execute("SELECT id, nombre FROM equipos WHERE id=? OR lower(nombre)=lower(?)", (ref, ref)).fetchone()
        if not e:
            raise ValueError(f"No existe el equipo «{ref}».")
        ref, nombre = e[0], e[1]
    else:
        conocidos = {r[0] for r in con.execute("SELECT DISTINCT tipo FROM protocolos")} | \
                    {r[0] for r in con.execute("SELECT referencia FROM receta_requisito WHERE tipo='protocolo'")}
        ref = ref if ref in conocidos else ref.replace(" ", "_").lower()
        if ref not in conocidos:
            raise ValueError(f"No conozco el protocolo «{referencia}». Tipos: {', '.join(sorted(conocidos))}.")
        nombre = "protocolo de " + ref.replace("_", " ")
    existe = con.execute("SELECT 1 FROM receta_requisito WHERE partida_id=? AND tipo=? AND referencia=?",
                         (partida_id, tipo, ref)).fetchone()
    if bool(existe) == bool(agregar):
        return {**receta(con, partida_id)[0], "sin_cambios": True}
    if agregar:
        con.execute("INSERT INTO receta_requisito(partida_id, tipo, referencia) VALUES(?,?,?)", (partida_id, tipo, ref))
    else:
        con.execute("DELETE FROM receta_requisito WHERE partida_id=? AND tipo=? AND referencia=?", (partida_id, tipo, ref))
    _anotar(con, actor, "receta", f"{'agregó' if agregar else 'quitó'} el requisito {nombre.lower()} en {p['nombre']}",
            "no lo pedía" if agregar else "lo pedía", "lo pide" if agregar else "no lo pide")
    _receta_al_dia(con, actor)
    return {**receta(con, partida_id)[0], "sin_cambios": False}


# ================================================================ confirmaciones de oficina técnica
def _texto_homologacion(con, h):
    if h["tipo"] == "material":
        m = con.execute("SELECT nombre, unidad FROM materiales WHERE id=?", (h["codigo_apu"],)).fetchone()
        nombre, unidad = (m[0], m[1]) if m else (h["codigo_apu"], h["unidad_destino"])
        conv = (f" (1 {unidad} = {textos.numero(h['factor'])} {h['unidad_origen']})"
                if h["factor"] and h["factor"] != 1 and h["unidad_origen"] else "")
        return nombre, unidad, f"¿El código {h['codigo_erp']} «{h['nombre_bodega']}» es «{nombre}»?{conv}"
    p = con.execute("SELECT nombre, unidad FROM partidas WHERE id=?", (h["codigo_apu"],)).fetchone()
    nombre, unidad = (p[0], p[1]) if p else (h["codigo_apu"], None)
    return nombre, unidad, f"¿La línea {h['codigo_erp']} «{h['nombre_bodega']}» del programa es la partida «{nombre}»?"


def _lugar(con, recinto_id):
    r = con.execute("SELECT * FROM recintos WHERE id=?", (recinto_id,)).fetchone()
    return textos.lugar(r) if r else recinto_id


def _tareas_que_esperan(con, p):
    return [r[0] for r in con.execute(
        """SELECT t.id FROM tareas t JOIN receta_requisito rr ON rr.partida_id=t.partida_id AND rr.tipo='protocolo'
            WHERE t.recinto_id=? AND rr.referencia=? AND t.estado NOT IN ('cumplida','desviada') ORDER BY t.id""",
        (p["recinto_id"], p["tipo"]))]


def pendientes_ot(con):
    """{homologaciones, protocolos, historial}: lo que hoy le llega a oficina técnica por WhatsApp, también aquí."""
    from . import fuentes
    reloj = ahora(con)
    homs = []
    for h in fuentes.homologacion(con)["filas"]:
        if h["estado"] != "propuesta":
            continue
        nombre, unidad, texto = _texto_homologacion(con, h)
        homs.append({"id": h["id"], "tipo": h["tipo"], "codigo_erp": h["codigo_erp"], "nombre_bodega": h["nombre_bodega"],
                     "unidad_origen": h["unidad_origen"], "codigo_apu": h["codigo_apu"], "nombre_apu": nombre,
                     "unidad_apu": unidad, "factor": h["factor"], "similitud": h["similitud"],
                     "preguntado_en": h["preguntado_en"], "texto": texto})
    prots = [{"id": p["id"], "recinto_id": p["recinto_id"], "lugar": _lugar(con, p["recinto_id"]), "tipo": p["tipo"],
              "estado": p["estado"], "fecha": p["fecha"], "tareas": _tareas_que_esperan(con, p)}
             for p in con.execute("SELECT * FROM protocolos WHERE estado!='aprobado' ORDER BY id")]
    historial = []
    for h in con.execute("SELECT * FROM homologacion WHERE estado!='propuesta' AND confirmado_en IS NOT NULL "
                         "AND confirmado_en<=? ORDER BY confirmado_en DESC, id DESC", (reloj,)):
        nombre, _, _ = _texto_homologacion(con, h) if h["codigo_apu"] else (None, None, None)
        que = (f"Código {h['codigo_erp']} es «{nombre}»" if h["estado"] == "confirmada"
               else f"Código {h['codigo_erp']} no corresponde")
        historial.append({"fecha_hora": h["confirmado_en"], "quien": h["confirmado_por"] or "Oficina técnica",
                          "que": que, "detalle": f"Homologación {h['id']} {h['estado']}"})
    for p in con.execute("SELECT * FROM protocolos WHERE estado='aprobado' ORDER BY fecha DESC, id DESC"):
        web = ajuste(con, f"protocolo_aprobado_por:{p['id']}")
        if web:
            d = json.loads(web)
            quien, cuando, como = _cargo(con, d["por"]), d["en"], "aprobado en /obra"
        else:
            r = con.execute("""SELECT r.liberada_por, r.liberada_en, r.liberada_como FROM restricciones r JOIN tareas t
                                 ON t.id=r.tarea_id WHERE r.tipo='protocolo' AND r.estado='liberada' AND t.recinto_id=?
                               ORDER BY r.liberada_en DESC LIMIT 1""", (p["recinto_id"],)).fetchone()
            if r and r[0]:
                quien = _cargo(con, r[0]) if str(r[0]).startswith("PER-") else "Agente (por dato)"
                cuando = r[1] or p["fecha"]
                como = "aprobado por WhatsApp" if r[2] == "respuesta" else "llegó como dato"
            else:
                quien, cuando, como = "Planilla semanal de protocolos", p["fecha"], "planilla semanal"
        historial.append({"fecha_hora": cuando, "quien": quien,
                          "que": f"Protocolo {p['id']} de {_lugar(con, p['recinto_id'])} aprobado", "detalle": como})
    historial.sort(key=lambda x: (x["fecha_hora"] or ""), reverse=True)
    return {"homologaciones": homs, "protocolos": prots, "historial": historial[:60]}


def confirmar_homologacion(con, homologacion_id, aceptar, codigo_apu=None, factor=None, por=None):
    """Aceptar o corregir (otro código del presupuesto y su factor) o rechazar, con `fuentes.confirmar_equivalencia`.
    Al aceptar, la carga que tenía la fila en cuarentena queda disponible, igual que por WhatsApp. No manda mensajes."""
    from . import fuentes
    actor = _actor(con, por, "confirmaciones")
    h = con.execute("SELECT * FROM homologacion WHERE id=?", (homologacion_id,)).fetchone()
    if not h:
        raise LookupError(f"No existe {homologacion_id}.")
    if h["estado"] != "propuesta":
        raise ValueError(f"{h['codigo_erp']} ya quedó {h['estado']}.")
    if codigo_apu:
        tabla = "materiales" if h["tipo"] == "material" else "partidas"
        if not con.execute(f"SELECT 1 FROM {tabla} WHERE id=?", (codigo_apu,)).fetchone():
            raise ValueError(f"No existe «{codigo_apu}» en el presupuesto.")
    if factor is not None and str(factor).strip() != "":
        factor = factor if isinstance(factor, (int, float)) else numero_csv(factor)
        if factor is None or factor <= 0:
            raise ValueError("El factor de conversión debe ser un número mayor que 0.")
    else:
        factor = None
    # R8c (obra_config): «Corregir» manda aceptar=False con otro código. Un código elegido es una corrección ACEPTADA (el
    # cruce queda con ese código y su factor); solo aceptar=False sin código es rechazar.
    corrige = bool(codigo_apu) and codigo_apu != h["codigo_apu"] or (bool(codigo_apu) and not aceptar)
    aceptar = bool(aceptar) or bool(codigo_apu)
    propuesto = _texto_homologacion(con, h)[0] if h["codigo_apu"] else None
    fila = fuentes.confirmar_equivalencia(con, homologacion_id, actor, aceptar, codigo_apu=codigo_apu, factor=factor)
    nombre = _texto_homologacion(con, fila)[0] if fila["codigo_apu"] else None
    if aceptar:
        fuentes._sacar_de_cuarentena(con, h["codigo_erp"], f"Código {h['codigo_erp']} {'corregido' if corrige else 'confirmado'} "
                                                           f"por oficina técnica a las {ahora(con)[11:16]} en /obra: es «{nombre}».")
    if corrige:
        que = f"corrigió el código {h['codigo_erp']}: ahora es «{nombre}»"
    elif aceptar:
        que = f"confirmó el código {h['codigo_erp']} como «{nombre}»"
    else:
        que = f"rechazó el código {h['codigo_erp']}"
    _anotar(con, actor, "confirmaciones", que,
            {"estado": "propuesta", "material" if h["tipo"] == "material" else "partida": propuesto, "factor": h["factor"]},
            {"estado": fila["estado"], "material" if h["tipo"] == "material" else "partida": nombre, "factor": fila["factor"]})
    return {**fila, "corregida": corrige}


def aprobar_protocolo(con, protocolo_id, por):
    """Aprueba un protocolo. Si una restricción abierta lo espera, usa el mismo camino que la respuesta de oficina
    técnica por WhatsApp (seguimiento.aplicar_respuesta → _aplicar_dato → motor.reevaluar, con su acuse). Si nada lo
    espera, solo queda aprobado; motor.liberar_por_dato lo toma en el próximo paso del reloj."""
    actor = _actor(con, por, "confirmaciones")
    p = con.execute("SELECT * FROM protocolos WHERE id=?", (protocolo_id,)).fetchone()
    if not p:
        raise LookupError(f"No existe el protocolo {protocolo_id}.")
    lugar = _lugar(con, p["recinto_id"])
    if p["estado"] == "aprobado":
        return {"protocolo": dict(p), "liberadas": [], "ya_estaba": True,
                "texto": f"El protocolo de {lugar} ya estaba aprobado."}
    abiertas = [r[0] for r in con.execute(
        f"""SELECT r.id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id
              JOIN receta_requisito rr ON rr.partida_id=t.partida_id AND rr.tipo='protocolo'
             WHERE r.tipo='protocolo' AND r.estado IN {ABIERTAS} AND t.recinto_id=? AND rr.referencia=? ORDER BY r.id""",
        (p["recinto_id"], p["tipo"]))]
    liberadas = []
    if abiertas:
        from .seguimiento import aplicar_respuesta
        resultado = aplicar_respuesta(con, abiertas[0], {"intencion": "confirma"}, actor=actor)
        liberadas = list(resultado.get("liberadas") or [])
    if con.execute("SELECT estado FROM protocolos WHERE id=?", (protocolo_id,)).fetchone()[0] != "aprobado":
        con.execute("UPDATE protocolos SET estado='aprobado', fecha=? WHERE id=?", (fecha_hoy(con), protocolo_id))
    guardar_ajuste(con, f"protocolo_aprobado_por:{protocolo_id}", json.dumps({"por": actor, "en": ahora(con)}))
    tareas = sorted({r[0] for r in con.execute(
        f"SELECT tarea_id FROM restricciones WHERE id IN ({','.join('?' * len(liberadas))})", liberadas)}) if liberadas else []
    _anotar(con, actor, "confirmaciones", f"aprobó el protocolo {protocolo_id} de {lugar}",
            {"estado": p["estado"]}, {"estado": "aprobado", "tareas que esperaban": tareas or "ninguna"})
    libres = [t for t in tareas if con.execute("SELECT estado FROM tareas WHERE id=?", (t,)).fetchone()[0] == "liberada"]
    requieren = _tareas_que_esperan(con, p)
    if libres:
        texto = (f"Protocolo de {lugar} aprobado. Quedó liberado lo que lo esperaba ({', '.join(libres)}); el agente le "
                 "avisa a su capataz.")
    elif tareas:
        texto = (f"Protocolo de {lugar} aprobado. {', '.join(tareas)} ya no lo espera, pero sigue esperando otra cosa "
                 "(se ve en el panel).")
    elif requieren:
        # R8c: lo mismo que muestra /obra en «Tareas que lo requieren» (aún sin restricción abierta: la revisión las crea)
        texto = (f"Protocolo de {lugar} aprobado. Ninguna restricción abierta lo esperaba todavía; queda aprobado para "
                 f"{textos.unir(requieren)} cuando le toque.")
    else:
        texto = (f"Protocolo de {lugar} aprobado. Ninguna tarea lo requiere; el agente lo usa desde el próximo paso del "
                 "reloj.")
    return {"protocolo": dict(con.execute("SELECT * FROM protocolos WHERE id=?", (protocolo_id,)).fetchone()),
            "liberadas": liberadas, "tareas": tareas, "requieren": requieren, "ya_estaba": False, "texto": texto}


# ================================================================ reloj y umbrales
HORAS = [   # (clave, hito de agenda o None, qué pasa a esa hora); en orden del día
    ("hora_plan_dia", "plan_dia", "Plan del día a cada capataz"),
    ("hora_partio", "partio", "«¿Partió la cuadrilla?», solo si falta la respuesta"),
    ("hora_cierre", "cierre", "Cierre de jornada: «¿Qué se hizo hoy?»"),
    ("fin_jornada", None, "Término de la jornada"),
    ("hora_revision", "revision", "Revisión de la tarde: receta de los próximos días, un mensaje por persona"),
    ("hora_lista", "lista", "Lista corta al jefe de terreno"),
    ("hora_recordatorio", "recordatorio", "Un recordatorio a quien no respondió"),
    ("hora_escalamiento", "escalamiento", "Escalamiento al jefe de terreno, en un solo mensaje"),
    ("hora_corte", "corte", "Corte: si mañana parte y su reserva"),
]
SILENCIO = ("20:00", "07:00")


def _umbrales():
    import config
    from . import fuentes, reserva
    return [  # (clave, defecto, unidad, mínimo, máximo, entero, qué)
        ("media_jornada_minima", reserva.MEDIA_JORNADA, "jornada", 0.1, 1.0, False,
         "Trabajo mínimo para mover una cuadrilla a una reserva"),
        ("dias_mirada", 5, "días hábiles", 1, 10, True, "Días que mira la revisión de la tarde (D a D+5)"),
        ("umbral_stock_pct", round(fuentes.UMBRAL_STOCK * 100), "%", 1, 50, False,
         "Diferencia entre consumo teórico y salidas de bodega que dispara la alerta de stock"),
        ("margen_conteo", config.MARGEN_CONTEO, "veces lo requerido", 1.0, 3.0, False,
         "Pide conteo físico si el stock es menor que este margen sobre lo que se necesita mañana"),
    ]


def _hora_defecto(clave_hito):
    import config
    from . import agenda
    if clave_hito is None:
        return config.TFIN
    _, base, minutos, *_ = agenda.NOMBRES[clave_hito]
    ancla = datetime.strptime(config.TINI if base == "i" else config.TFIN, "%H:%M")
    return (ancla + timedelta(minutes=minutos)).strftime("%H:%M")


def config_reloj(con):
    """Las horas de los puntos fijos y los umbrales: valor guardado, valor por defecto y qué hacen. `en_uso: False`:
    el motor sigue con los valores por defecto (no lee estos ajustes)."""
    horas = []
    for clave, hito, que in HORAS:
        defecto = _hora_defecto(hito)
        valor = ajuste(con, f"config:{clave}") or defecto
        horas.append({"clave": clave, "hora": valor, "defecto": defecto, "que": que, "cambiado": valor != defecto})
    umbrales = []
    for clave, defecto, unidad, _, _, entero, que in _umbrales():
        guardado = ajuste(con, f"config:{clave}")
        valor = (int(float(guardado)) if entero else float(guardado)) if guardado is not None else defecto
        umbrales.append({"clave": clave, "valor": valor, "defecto": defecto, "unidad": unidad, "que": que,
                         "cambiado": guardado is not None and abs(float(valor) - float(defecto)) > 1e-9})
    return {"horas": horas, "umbrales": umbrales, "en_uso": False, "nota": NOTA_RELOJ}


def _validar_horas(valores):
    """valores: {clave: HH:MM} con todas las horas. Orden del día y nada de noche (20:00 a 07:00)."""
    nombres = {c: q for c, _, q in HORAS}
    for clave, hora in valores.items():
        if not (SILENCIO[1] <= hora < SILENCIO[0]):
            raise ValueError(f"{nombres[clave]}: {hora} cae en el silencio de la noche (20:00 a 07:00).")
    orden = [c for c, _, _ in HORAS]
    for a, b in zip(orden, orden[1:]):
        estricto = not (a == "fin_jornada" and b == "hora_revision")
        if valores[a] > valores[b] or (estricto and valores[a] == valores[b]):
            raise ValueError(f"El orden del día no calza: «{nombres[a]}» ({valores[a]}) debe ir antes de "
                             f"«{nombres[b]}» ({valores[b]}).")


def _valor_nuevo(horas, umbrales, clave, valor):
    """(antes, nuevo, vacío) de una hora o un umbral, validado por sí solo (el orden del día se valida en conjunto)."""
    if clave not in horas and clave not in umbrales:
        raise ValueError("Ajuste desconocido: " + str(clave))
    vacio = valor is None or str(valor).strip() == ""
    if clave in horas:
        nuevo = horas[clave]["defecto"] if vacio else hora_csv(str(valor))
        if not nuevo:
            raise ValueError("La hora va como HH:MM, por ejemplo 18:15.")
        return horas[clave]["hora"], nuevo, vacio
    _, defecto, unidad, minimo, maximo, entero, que = next(x for x in _umbrales() if x[0] == clave)
    if vacio:
        return umbrales[clave]["valor"], defecto, True
    n = valor if isinstance(valor, (int, float)) else numero_csv(valor)
    if n is None or not minimo <= n <= maximo or (entero and not float(n).is_integer()):
        raise ValueError(f"{que}: debe ser {'un número entero' if entero else 'un número'} entre "
                         f"{textos.numero(minimo)} y {textos.numero(maximo)} ({unidad}).")
    return umbrales[clave]["valor"], (int(n) if entero else float(n)), False


def guardar_reloj(con, valores, por):
    """Guarda varias horas y umbrales a la vez ({clave: valor}). El orden del día se valida con el conjunto nuevo
    (R8c: revisión 18:20 y lista 18:25 juntas es válido aunque una sola no lo sea). Todo o nada. Devuelve
    {cambios: [entradas de config_reloj que cambiaron], texto}."""
    actor = _actor(con, por, "reloj")
    actual = config_reloj(con)
    horas = {h["clave"]: h for h in actual["horas"]}
    umbrales = {u["clave"]: u for u in actual["umbrales"]}
    leidos = {clave: _valor_nuevo(horas, umbrales, clave, valor) for clave, valor in (valores or {}).items()}
    _validar_horas({**{k: h["hora"] for k, h in horas.items()},
                    **{k: v[1] for k, v in leidos.items() if k in horas}})
    cambiados = []
    for clave, (antes, nuevo, vacio) in leidos.items():
        if vacio:
            con.execute("DELETE FROM ajustes WHERE clave=?", (f"config:{clave}",))
        else:
            guardar_ajuste(con, f"config:{clave}", nuevo)
        if str(antes) != str(nuevo):
            if clave in horas:
                que = f"cambió la hora de «{horas[clave]['que'].split(':')[0].split(',')[0]}»"
            else:
                que = f"cambió el umbral «{umbrales[clave]['que']}»"
            _anotar(con, actor, "reloj", que, antes, nuevo)
            cambiados.append(clave)
    estado_ = config_reloj(con)
    salida = [x for x in estado_["horas"] + estado_["umbrales"] if x["clave"] in cambiados]
    return {"cambios": salida, "texto": (f"Guardado ({textos.contar(len(salida), 'cambio', 'cambios')}). "
                                         "Queda en la bitácora." if salida else "Sin cambios.")}


def guardar_config(con, clave, valor, por):
    """Guarda una hora o un umbral en `ajustes` («config:<clave>»). None o "" vuelve al valor por defecto. Para
    cambiar varias horas juntas, `guardar_reloj` (valida el conjunto)."""
    guardar_reloj(con, {clave: valor}, por)
    nuevo_estado = config_reloj(con)
    return next(x for x in nuevo_estado["horas"] + nuevo_estado["umbrales"] if x["clave"] == clave)


# ================================================================ todo junto, para /obra.json
def opciones(con):
    return {"roles": [{"rol": r, "nombre": n} for r, n in ROLES.items()],
            "empresas": [{"id": e[0], "nombre": e[1], "tipo": e[2]} for e in con.execute(
                "SELECT id, nombre, tipo FROM empresas ORDER BY tipo, id")],
            "especialidades": [{"codigo": q[0], "nombre": q[1]} for q in con.execute(
                "SELECT especialidad, min(nombre) FROM cuadrillas GROUP BY especialidad ORDER BY especialidad")],
            "capataces": [{"id": p[0], "cargo": p[1]} for p in con.execute(
                "SELECT id, nombre FROM personas WHERE rol='capataz' AND activo=1 ORDER BY nombre")],
            "materiales": [{"id": m[0], "nombre": m[1], "unidad": m[2]} for m in con.execute(
                "SELECT id, nombre, unidad FROM materiales ORDER BY id")],
            "equipos": [{"id": e[0], "nombre": e[1]} for e in con.execute("SELECT id, nombre FROM equipos ORDER BY id")],
            "tipos_protocolo": sorted({r[0] for r in con.execute("SELECT DISTINCT tipo FROM protocolos")}),
            "fuentes": list(CARGAS)}


def estado(con):
    """Todo lo que muestra /obra: {equipo, cuadrillas, fuentes, receta, confirmaciones, reloj, bitacora, opciones,
    permisos}."""
    _asegurar_columnas(con)
    return {"equipo": equipo(con), "cuadrillas": cuadrillas(con), "fuentes": fuentes_carga(con), "receta": receta(con),
            "confirmaciones": pendientes_ot(con), "reloj": config_reloj(con), "bitacora": bitacora(con, 50),
            "opciones": opciones(con), "permisos": PERMISOS, "ahora": ahora(con)}
