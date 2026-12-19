"""El inspector publica una carpeta terminada por piso y día, con el manifiesto al final."""
import logging

from .base import obtener, guardar

LOG = logging.getLogger("uvicorn.error")


class EntradaInspector:
    def __init__(self, agente):
        self.agente = agente
        self.ruta = agente.ruta/"entrada"
        self.ruta.mkdir(exist_ok=True)
        self.errores = {}

    def revisar(self):
        # Nunca recorrer el resto del equipo ni importar archivos auxiliares de Blender.
        manifiestos = []
        problemas = {}
        for archivo in self.ruta.glob("*/visita.json"):
            if archivo.parent.is_symlink() or archivo.is_symlink() or not archivo.is_file():
                continue
            try:
                marca = archivo.stat().st_mtime_ns
            except OSError:
                continue
            manifiestos.append((marca,archivo))
        for marca,archivo in sorted(manifiestos):
            carpeta = archivo.parent.name
            clave = "entrada:"+carpeta
            with self.agente.conexion() as con:
                if obtener(con,clave)==str(marca):
                    continue
            try:
                visita = self.agente.cargar(archivo)
            except (OSError,ValueError,RuntimeError) as exc:
                problemas[carpeta] = "Revisa el manifiesto y las imágenes de "+carpeta+"."
                if carpeta not in self.errores:
                    LOG.warning("No se pudo importar %s (%s)",carpeta,type(exc).__name__)
                continue
            with self.agente.conexion(True) as con:
                guardar(con,clave,marca)
            LOG.info("Recorrido recibido, día %s, piso %s.",visita["dia"],visita["piso"])
        self.errores = problemas
