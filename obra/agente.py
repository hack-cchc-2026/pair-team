"""Estado del agente y reglas de la oficina técnica. Las mutaciones son transaccionales."""
import json
import os
from datetime import datetime, timedelta, timezone

from herramientas.muestras import ruta_muestras
from . import gemini
from .base import Base, guardar, obtener
from .plan import (CAPATACES, ESTADOS, PLAN, PLANTA, TAREAS, Entrada,
                   Observacion, del_dia, etiqueta, nombre)
from .recorrido import importar
from .reportes import interpretar
from .supervision import checklist, cruce, desviar, indicadores, informe
from .vision import comparar, incierta, inspeccionar_muestra, vistas


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def recorrido(con, dia, piso=3):
    row = con.execute("SELECT datos FROM recorridos WHERE dia=? AND piso=?", (dia,piso)).fetchone()
    return json.loads(row[0]) if row else None


def guardar_visita(con, visita):
    dia, piso = visita["dia"], visita.get("piso",3)
    if piso==3:
        con.execute("INSERT OR REPLACE INTO visitas VALUES(?,?)",(dia,json.dumps(visita)))
    else:
        con.execute("INSERT OR REPLACE INTO visitas_extra VALUES(?,?,?)",(dia,piso,json.dumps(visita)))


def imagen(visita, recinto):
    if visita:
        return next((c for c in visita["capturas"] if c["recinto"] == recinto), None)


def resultado(con, reporte):
    t = TAREAS[reporte["tarea"]]
    obs = con.execute("SELECT * FROM observaciones WHERE dia=? AND tarea=?",
                      (reporte["dia"], t["id"])).fetchone()
    estado = "pendiente"
    motor = ""
    motivo = "Esperando el recorrido del día o la lectura de las vistas."
    observado = None
    vista = None
    yaw = 0
    if obs:
        dato = Observacion.model_validate_json(obs["datos"])
        estado, motivo = comparar(t, reporte["declarado"], dato)
        observado = dato.observado
        vista, motor, yaw = obs["vista"], obs["motor"], dato.vista*90
    else:
        visita = recorrido(con, reporte["dia"],int(t["recinto"][1]))
        captura = imagen(visita, t["recinto"])
        if visita and not captura:
            estado = "no_verificable_por_imagen"
            motivo = "El recorrido no incluye una toma de este recinto."
        elif captura:
            vista = captura["id"]
            motivo = "Captura disponible. Pendiente de análisis visual o de revisión en terreno."
    evidencia_visual = observado if obs and dato.suficiente and observado in t["estados"] else None
    historial = [dict(r) for r in con.execute(
        "SELECT * FROM revisiones WHERE reporte=? ORDER BY id", (reporte["id"],))]
    version = 0
    if historial:
        ultima = historial[-1]
        estado, motivo, version = ultima["estado"], ultima["motivo"], ultima["id"]
        if ultima["observado"]:
            observado = ultima["observado"]
    verificado = etiqueta(t, reporte["declarado"]) if estado=="verificada" else None
    if estado=="con_diferencia" and observado in t["estados"] and observado != reporte["declarado"]:
        verificado = etiqueta(t, observado)
    fila = {**dict(reporte), "recinto":t["recinto"], "lugar":nombre(t["recinto"]),
            "partida":t["partida"], "nombre":t["nombre"], "subcontrato":t["subcontrato"],
            "autor":CAPATACES[t["capataz"]], "estado":estado, "motivo":motivo,
            "avance":etiqueta(t,reporte["declarado"]), "verificado":verificado,
            "observado":observado, "evidencia":vista, "yaw":yaw, "motor":motor,
            "vista_texto":etiqueta(t,evidencia_visual) if evidencia_visual else None,
            "version":version, "revisiones":historial}
    fila["cruce"] = cruce(t, fila)
    return fila


def restricciones(con, dia):
    filas = con.execute("SELECT * FROM restricciones WHERE dia<=? ORDER BY id DESC",(dia,))
    return [{**dict(r), "recinto":TAREAS[r["tarea"]]["recinto"],
             "lugar":nombre(TAREAS[r["tarea"]]["recinto"])} for r in filas]


class Agente(Base):
    def __init__(self, directorio, telegram=False, *, whatsapp=False):
        super().__init__(directorio)
        self.telegram = telegram
        self.whatsapp = whatsapp
        self.intervalo = timedelta(minutes=max(1, int(os.getenv("RECORDAR_MINUTOS","60"))))

    def mensaje(self, con, clave, para, texto):
        estado = "pendiente" if self.telegram or self.whatsapp else "local"
        con.execute("""INSERT OR IGNORE INTO mensajes(clave,para,texto,fecha,estado)
                       VALUES(?,?,?,?,?)""",(clave,para,texto,ahora(),estado))

    def _supervisar(self, con, dia, cerrar=False):
        """Un cambio relevante produce un solo informe en la misma transacción."""
        if cerrar:
            guardar(con,f"fin:{dia}","1")
        final = bool(obtener(con,f"fin:{dia}"))
        filas = [resultado(con,r) for r in con.execute(
            "SELECT * FROM vigentes WHERE dia=? ORDER BY tarea",(dia,))]
        bloqueos = restricciones(con,dia)
        tareas = checklist(dia,filas,bloqueos)
        if not (filas or final or any(b["dia"]==dia for b in bloqueos)):
            return
        if final:
            for t in tareas:
                if t["plan"]=="Sin reporte":
                    self.mensaje(con,"faltante:"+t["id"],t["capataz"],
                                 f"Día {dia} · {t['lugar']}. Falta reportar {t['nombre']}. Indica qué se hizo y qué quedó pendiente.")
        for r in filas:
            con.execute("UPDATE mensajes SET estado='cancelado' WHERE estado='pendiente' AND clave=?",
                        ("faltante:"+r["tarea"],))
            if r["evidencia"] or r["version"]:
                con.execute("UPDATE mensajes SET estado='cancelado' WHERE estado='pendiente' AND clave=?",
                            ("inspeccion:"+r["tarea"],))
            else:
                self.mensaje(con,"inspeccion:"+r["tarea"],"inspector",
                             f"Día {dia} · Falta una vista 360 de {r['lugar']} para contrastar {r['nombre']}.")
        alertas = desviar(filas,bloqueos,dia,final)
        texto = informe(dia,tareas,filas,alertas,final,bloqueos)
        resueltos = [b for b in bloqueos if b["dia"]==dia and b["hasta"]]
        if resueltos:
            texto += "\nBloqueos liberados: "+", ".join(f"{b['lugar']} ({b['recurso']})" for b in resueltos)+"."
        # Incluir los resultados sin alertas y los bloqueos cerrados en la firma.
        firma = json.dumps([texto,[(r["tarea"],r["estado"],r["avance"],r["evidencia"],
                                   r["vista_texto"],r["version"],r["motor"],r["origen"]) for r in filas],
                            [(b["id"],b["hasta"]) for b in bloqueos if b["dia"]==dia]])
        key = f"supervision:{dia}"
        if obtener(con,key)==firma:
            return
        guardar(con,key,firma)
        num = int(obtener(con,key+":n","0"))+1
        guardar(con,key+":n",num)
        # Si el bot aún no despachó un borrador, lo sustituye el corte actualizado.
        con.execute("UPDATE mensajes SET estado='cancelado' WHERE clave LIKE ? AND estado='pendiente'",
                    (f"informe:{dia}:%",))
        self.mensaje(con,f"informe:{dia}:{num}","jefe",texto)

    def supervisar(self, dia, cerrar=False):
        with self.conexion(True) as con:
            self._supervisar(con,dia,cerrar)

    def preparar(self, demo):
        with self.conexion() as con:
            listo = obtener(con,"preparado")
        if not listo and demo:
            self.programar("inicio",2)
            for dia in [1,2]:
                self.cargar(ruta_muestras()/f"dia{dia}.json", muestra=True)
            for usuario,texto in [("CAP-01","Terminamos los tabiques del 301."),
                                  ("CAP-02","Terminamos los tabiques del 302."),
                                  ("CAP-03","Segunda mano lista en el 301.")]:
                self.registrar(Entrada(capataz=usuario,dia=2,texto=texto,evento="ensayo:"+usuario),
                               origen="Ejemplo")
        with self.conexion(True) as con:
            if not listo:
                guardar(con,"preparado","demo" if demo else "obra")
            for dia, in con.execute("SELECT dia FROM vigentes UNION SELECT dia FROM restricciones").fetchall():
                self._supervisar(con,dia)

    def cargar(self, path, muestra=False):
        visita = importar(path,self.fotos,muestra)
        dia, piso = visita["dia"], visita["piso"]
        tareas = [t["id"] for t in del_dia(dia) if t["recinto"].startswith(f"P{piso}-")]
        with self.conexion(True) as con:
            previa = recorrido(con,dia,piso)
            if previa and previa["revision"] == visita["revision"]:
                return previa
            guardar_visita(con,visita)
            con.executemany("DELETE FROM observaciones WHERE dia=? AND tarea=?",[(dia,t) for t in tareas])
        self.analizar(dia,local=True,piso=piso)
        with self.conexion(True) as con:
            for row in con.execute("SELECT * FROM vigentes WHERE dia=?", (dia,)).fetchall():
                if row["tarea"] in tareas:
                    self.notificar_revision(con, row)
            self._supervisar(con,dia)
        return visita

    def analizar(self, dia, local=False, forzar=False, piso=3):
        with self.conexion() as con:
            visita = recorrido(con,dia,piso)
        if not visita:
            raise ValueError("Falta cargar el recorrido de ese día.")
        procesadas = 0
        for t in del_dia(dia):
            captura = imagen(visita,t["recinto"])
            if not captura:
                continue
            motor = "Regla de visibilidad" if t["partida"]=="pintura" else (
                "Prueba local" if local else gemini.VISION)
            with self.conexion() as con:
                anterior = con.execute("SELECT motor FROM observaciones WHERE dia=? AND tarea=?",
                                       (dia,t["id"])).fetchone()
            if anterior and (anterior[0]==motor or local) and not forzar:
                continue
            ruta = self.fotos/captura["archivo"]
            if t["partida"] == "pintura":
                obs = incierta("La imagen no acredita el número de capas.")
            elif local and visita["muestra"] and not self.whatsapp:
                obs = inspeccionar_muestra(ruta,t["partida"])
            elif local or not os.environ.get("GEMINI_API_KEY"):
                continue
            else:
                obs = gemini.observar(t,vistas(ruta,t["partida"]=="ceramica"))
            with self.conexion(True) as con:
                if recorrido(con,dia,piso)["revision"] != visita["revision"]:
                    raise ValueError("El recorrido cambió durante el análisis. Vuelve a procesarlo.")
                con.execute("INSERT OR REPLACE INTO observaciones VALUES(?,?,?,?,?,?)",
                            (dia,t["id"],visita["revision"],obs.model_dump_json(),motor,captura["id"]))
                previo = con.execute("SELECT * FROM vigentes WHERE tarea=?", (t["id"],)).fetchone()
                if previo:
                    self.notificar_revision(con,previo)
            procesadas += 1
        if not local:
            self.supervisar(dia)
        return procesadas

    def notificar_revision(self,con,row):
        r = resultado(con,row)
        estado = r["estado"]
        texto = f"{r['lugar']} · {r['nombre']}. {ESTADOS[estado]}. {r['motivo']}"
        if estado=="pendiente":
            texto += " La comparación se actualizará automáticamente."
        elif estado=="no_verificable_por_imagen":
            texto += " Coordina una revisión en terreno o aporta otra vista si corresponde."
        clave = f"reporte:{r['id']}:{estado}:{r['version']}"
        self.mensaje(con,clave,r["capataz"],texto)
        if estado!="verificada":
            self.mensaje(con,clave+":oficina","oficina",texto)

    def registrar(self, entrada, declaracion=None, origen="Texto"):
        with self.conexion(True) as con:
            repetido = con.execute("SELECT datos FROM eventos WHERE id=?",(entrada.evento,)).fetchone()
            if repetido:
                anterior = json.loads(repetido["datos"])
                if anterior["entrada"] != entrada.model_dump():
                    raise ValueError("Este identificador ya pertenece a otro reporte.")
                return anterior["respuesta"]
            notas = declaracion if isinstance(declaracion,list) else [declaracion or interpretar(entrada)]
            if not notas or len({dec.tarea_id for dec in notas})!=len(notas):
                raise ValueError("Confirma cada tarea una sola vez por nota.")
            items = [self._registrar_item(con,entrada,dec,origen) for dec in notas]
            respuesta = {**items[0],"items":items}
            registro = {"entrada":entrada.model_dump(),"declaraciones":[d.model_dump() for d in notas],"respuesta":respuesta}
            con.execute("INSERT INTO eventos VALUES (?,?,?)",(entrada.evento,json.dumps(registro),ahora()))
            if origen!="Ejemplo" or obtener(con,"preparado"):
                self._supervisar(con,entrada.dia)
            return respuesta

    def _registrar_item(self,con,entrada,dec,origen):
        t = TAREAS.get(dec.tarea_id)
        if not t or t not in del_dia(entrada.dia,entrada.capataz):
            raise ValueError("La tarea debe estar asignada a este capataz y día.")
        if dec.declarado and dec.declarado not in t["estados"] and dec.declarado not in ("incompleto","no_iniciado"):
            raise ValueError("El avance no corresponde a los estados de esa partida.")
        if not dec.causa and not dec.declarado:
            raise ValueError("Falta un avance o una causa de bloqueo.")
        respuesta = {"tarea":t["id"],"recinto":t["recinto"],"texto":entrada.texto}
        if dec.declarado:
            cur = con.execute("""INSERT INTO reportes(tarea,dia,declarado,texto,capataz,origen,fecha)
                                 VALUES(?,?,?,?,?,?,?)""",
                              (t["id"],entrada.dia,dec.declarado,entrada.texto,entrada.capataz,origen,ahora()))
            row = con.execute("SELECT * FROM reportes WHERE id=?",(cur.lastrowid,)).fetchone()
            self.notificar_revision(con,row)
            respuesta["reporte"] = resultado(con,row)
        if dec.causa:
            material = dec.causa=="materiales"
            recurso = ((dec.material or "Material por precisar").strip().capitalize()
                       if material else dec.causa.replace("_"," ").capitalize())
            proximo = (datetime.now(timezone.utc)+self.intervalo).isoformat(timespec="seconds")
            con.execute("""INSERT OR IGNORE INTO restricciones
                         (tarea,dia,causa,recurso,texto,desde,proximo) VALUES(?,?,?,?,?,?,?)""",
                        (t["id"],entrada.dia,dec.causa,recurso,entrada.texto,ahora(),proximo))
            b = con.execute("""SELECT * FROM restricciones WHERE tarea=? AND causa=? AND recurso=?
                               AND hasta IS NULL""",(t["id"],dec.causa,recurso)).fetchone()
            destino = "bodega" if material else "jefe"
            aviso = f"Bloqueo #{b['id']} · {nombre(t['recinto'])}. Falta {recurso}. Confirma con /liberar {b['id']}."
            self.mensaje(con,f"bloqueo:{b['id']}",destino,aviso)
            self.mensaje(con,f"recibido:{b['id']}",entrada.capataz,
                         f"Registré el bloqueo #{b['id']} para {destino}. Te avisaré cuando se libere.")
            respuesta["bloqueo"] = dict(b)
        return respuesta

    def revisar(self, reporte_id, rev):
        with self.conexion(True) as con:
            row = con.execute("SELECT * FROM vigentes WHERE id=?",(reporte_id,)).fetchone()
            if not row or rev.version != resultado(con,row)["version"]:
                raise ValueError("El reporte cambió. Actualiza la vista antes de revisar.")
            t = TAREAS[row["tarea"]]
            if rev.observado and rev.observado not in t["estados"]:
                raise ValueError("Estado físico inválido.")
            if rev.estado=="verificada" and rev.observado and rev.observado!=row["declarado"]:
                raise ValueError("El estado confirmado debe coincidir con lo declarado.")
            if rev.estado=="con_diferencia" and rev.observado==row["declarado"]:
                raise ValueError("La diferencia requiere un estado distinto del declarado.")
            con.execute("""INSERT INTO revisiones(reporte,estado,observado,motivo,rol,fecha)
                         VALUES(?,?,?,?,?,?)""",(reporte_id,rev.estado,rev.observado,rev.motivo,rev.rol,ahora()))
            self.notificar_revision(con,row)
            self._supervisar(con,row["dia"])
            return resultado(con,row)

    def liberar(self, numero, rol):
        with self.conexion(True) as con:
            b = con.execute("SELECT * FROM restricciones WHERE id=?",(numero,)).fetchone()
            if not b or rol != ("bodega" if b["causa"]=="materiales" else "jefe"):
                raise ValueError("La confirmación requiere el rol responsable de este bloqueo.")
            if not b["hasta"]:
                con.execute("UPDATE restricciones SET hasta=?,actor=? WHERE id=?",(ahora(),rol,numero))
                con.execute("""UPDATE mensajes SET estado='cancelado' WHERE estado='pendiente'
                              AND (clave=? OR clave LIKE ?)""",(f"bloqueo:{numero}",f"recordar:{numero}:%"))
                self.mensaje(con,f"liberado:{numero}",TAREAS[b["tarea"]]["capataz"],
                             f"{rol.capitalize()} liberó el bloqueo #{numero} · {b['recurso']}. Reporta el avance al terminar.")
                self._supervisar(con,b["dia"])
            return {"liberado":numero}

    def recordar(self, numero=None):
        with self.conexion(True) as con:
            abiertos = con.execute("SELECT * FROM restricciones WHERE hasta IS NULL").fetchall()
            for b in abiertos:
                if numero is not None and numero!=b["id"]:
                    continue
                if numero is None and b["proximo"]>ahora():
                    continue
                n = b["recordatorios"]+1
                proximo = (datetime.now(timezone.utc)+self.intervalo).isoformat(timespec="seconds")
                self.mensaje(con,f"recordar:{b['id']}:{n}","bodega" if b["causa"]=="materiales" else "jefe",
                             f"Seguimiento #{b['id']} · {b['recurso']}. ¿Se resolvió? Confirma con /liberar {b['id']}.")
                con.execute("UPDATE restricciones SET recordatorios=?,proximo=? WHERE id=?",(n,proximo,b["id"]))

    def estado(self,dia):
        with self.conexion() as con:
            con.execute("BEGIN")
            pisos = {r["piso"]:json.loads(r["datos"]) for r in con.execute(
                "SELECT * FROM recorridos WHERE dia=? ORDER BY piso",(dia,))}
            visita = pisos.get(3)
            filas = [resultado(con,r) for r in con.execute("SELECT * FROM vigentes WHERE dia<=? ORDER BY id DESC",(dia,))]
            pendientes = restricciones(con,dia)
            hoy = [f for f in filas if f["dia"]==dia]
            mensajes = [dict(m) for m in con.execute("SELECT * FROM mensajes ORDER BY id DESC LIMIT 100")]
            anterior = [dict(r) for r in con.execute("SELECT * FROM reportes WHERE dia=? ORDER BY id DESC",(dia,))]
            final = bool(obtener(con,f"fin:{dia}"))
            corte = con.execute("SELECT * FROM mensajes WHERE clave LIKE ? ORDER BY id DESC LIMIT 1",
                                (f"informe:{dia}:%",)).fetchone()
            return {"supervisor":dict(corte) if corte else None,"final":final,
                    "pisos":pisos,"semana":[dict(id=t["id"],dia=t["dia"],lugar=nombre(t["recinto"]),
                         recinto=t["recinto"],autor=CAPATACES[t["capataz"]],nombre=t["nombre"],
                         objetivo=etiqueta(t,t["meta"]),depende=t.get("depende")) for t in TAREAS.values()],
                    "obra":PLAN["obra"],"dia":dia,"capataces":CAPATACES,"estados":ESTADOS,
                    "modo":obtener(con,"preparado"),"tareas":checklist(dia,hoy,pendientes),"reportes":hoy,"historial":anterior,
                    "visita":visita,"planta":visita["planta"] if visita else PLANTA,
                    "bloqueos":pendientes,"resumen":desviar(hoy,pendientes,dia,final),"pago":filas,
                    "indicadores":indicadores(dia,hoy,pendientes),
                    "mensajes":mensajes, "telegram":self.telegram, "whatsapp":self.whatsapp,
                    "gemini":bool(os.getenv("GEMINI_API_KEY")),"whisper":bool(os.getenv("WHISPER_DIR")),
                    "visitas":[v[0] for v in con.execute("SELECT DISTINCT dia FROM recorridos ORDER BY dia")]}

    def programar(self,accion,dia):
        if accion=="inicio":
            with self.conexion(True) as con:
                for capataz in CAPATACES:
                    tareas = del_dia(dia,capataz)
                    if not tareas:
                        continue
                    lineas = [f"{i}. {nombre(t['recinto'])} · {t['nombre']}. {t['especificacion']}"
                              for i,t in enumerate(tareas,1)]
                    texto = (f"Checklist del día {dia}\n"+"\n".join(lineas)+
                             "\nReporta por voz el recinto, qué se hizo, qué quedó pendiente y por qué.")
                    self.mensaje(con,f"checklist:{dia}:{capataz}",capataz,texto)
            return
        datos = self.estado(dia)
        if accion=="resumen":
            para = "jefe"
            alertas = desviar(datos["reportes"],datos["bloqueos"],dia,True)
            texto = "Resumen matutino\n"+informe(dia,datos["tareas"],datos["reportes"],alertas,True,datos["bloqueos"])
        elif accion=="cierre":
            para = "oficina"
            lineas = [f"{r['subcontrato']} · {r['lugar']} · {r['nombre']}. Declarado: {r['avance']}. "
                      f"Verificado: {r['verificado'] or 'Por revisar'}. {ESTADOS[r['estado']]}. "
                      f"Evidencia: día {r['dia']}, {r['evidencia'] or 'pendiente'}."
                      for r in datos["pago"]]
            texto = f"Estado de pago hasta el día {dia} · Para revisión\n"+("\n".join(lineas) or "Sin reportes.")
        else:
            raise ValueError("Acción desconocida.")
        with self.conexion(True) as con:
            self.mensaje(con,f"{accion}:{dia}",para,texto)
