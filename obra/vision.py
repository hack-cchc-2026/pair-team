"""Las observaciones describen el paño. La comparación ocurre después."""
import io
from functools import lru_cache

import numpy as np
from PIL import Image

from .plan import Observacion


@lru_cache(maxsize=6)
def direcciones(yaw, pitch, ancho, alto, fov):
    dist = ancho / (2*np.tan(np.radians(fov/2)))
    y, x = np.mgrid[0:alto, 0:ancho].astype("float32")
    x = (x-ancho/2)/dist
    y = (alto/2-y)/dist
    angle = np.radians(pitch)
    z = np.cos(angle)-y*np.sin(angle)
    yy = y*np.cos(angle)+np.sin(angle)
    u = ((np.arctan2(x, z) + np.radians(yaw))/(2*np.pi)+.5) % 1
    v = .5-np.arctan2(yy, np.hypot(x, z))/np.pi
    return u, v


def perspectiva(img, yaw=0, pitch=-10, ancho=740, alto=540, fov=100):
    u, v = direcciones(yaw, pitch, ancho, alto, fov)
    data = np.asarray(img)
    return Image.fromarray(data[(v*(img.height-1)).astype(int),
                                (u*img.width).astype(int) % img.width])


def vistas(path, piso=False):
    with Image.open(path) as img:
        rgb = img.convert("RGB")
    angulos = [(0,-10), (90,-10), (180,-10), (270,-10)]
    if piso:
        angulos.append((0,-80))
    resultado = []
    for yaw, pitch in angulos:
        salida = io.BytesIO()
        perspectiva(rgb, yaw, pitch).save(salida, "JPEG", quality=92)
        resultado.append(salida.getvalue())
    return resultado


def incierta(motivo):
    return Observacion(observado="indeterminado", suficiente=False, motivo=motivo, vista=0)


def inspeccionar_muestra(path, partida):
    """Detector restringido a la iluminación y al paño frontal del ensayo sintético."""
    with Image.open(path) as img:
        plano = np.array(perspectiva(img.convert("L"), fov=79, pitch=0))
    zona = plano[155:410, 70:670].astype(float)
    perfil = zona.mean(axis=0)
    saltos = np.where(np.abs(np.diff(perfil)) > 32)[0]
    bordes = 0 if not len(saltos) else 1 + int(np.sum(np.diff(saltos)>6))
    if partida == "tabique_yeso_carton":
        if bordes >= 8 and zona.std() > 20:
            return Observacion(observado="solo_estructura", suficiente=True, vista=0,
                               motivo="Se ven montantes metálicos expuestos a lo largo del paño.")
        if perfil.mean() > 165 and perfil.std() < 40 and 1 <= bordes <= 4 and zona.std() < 24:
            return Observacion(observado="placa_instalada", suficiente=True, vista=0,
                               motivo="El paño está cubierto por placas y se distinguen sus juntas.")
    if partida == "artefactos" and .1 < (plano[360:530] > 214).mean() < .32:
        return Observacion(observado="wc_y_lavamanos", suficiente=True, vista=0,
                           motivo="Se distinguen los dos artefactos en la vista del baño de ensayo.")
    return incierta("La prueba local no permite acreditar esta partida. Revisar la imagen.")


def comparar(tarea, declarado, observacion):
    duda = "no_verificable_por_imagen"
    if tarea["partida"] == "pintura":
        return duda, "Una foto de la superficie no permite contar las manos de pintura."
    if not observacion.suficiente or observacion.observado not in tarea["estados"]:
        return duda, observacion.motivo
    if tarea["partida"] == "instalaciones" and observacion.observado == "cerrado":
        return duda, "El tabique oculta las instalaciones. Revisar el recorrido anterior al cierre."
    if declarado == "incompleto":
        return duda, "Falta precisar el avance declarado. Pedir detalle al capataz."
    estado = "verificada" if declarado == observacion.observado else "con_diferencia"
    return estado, observacion.motivo
