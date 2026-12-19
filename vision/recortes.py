"""Recortes en perspectiva a partir de una panorámica equirrectangular (portado del visor anterior)."""
import io
from functools import lru_cache

import numpy as np
from PIL import Image


@lru_cache(maxsize=6)
def direcciones(yaw, pitch, ancho, alto, fov):
    dist = ancho / (2 * np.tan(np.radians(fov / 2)))
    y, x = np.mgrid[0:alto, 0:ancho].astype("float32")
    x = (x - ancho / 2) / dist
    y = (alto / 2 - y) / dist
    angulo = np.radians(pitch)
    z = np.cos(angulo) - y * np.sin(angulo)
    yy = y * np.cos(angulo) + np.sin(angulo)
    u = ((np.arctan2(x, z) + np.radians(yaw)) / (2 * np.pi) + .5) % 1
    v = .5 - np.arctan2(yy, np.hypot(x, z)) / np.pi
    return u, v


def perspectiva(img, yaw=0, pitch=-10, ancho=740, alto=540, fov=100):
    u, v = direcciones(yaw, pitch, ancho, alto, fov)
    datos = np.asarray(img)
    return Image.fromarray(datos[(v * (img.height - 1)).astype(int), (u * img.width).astype(int) % img.width])


def recortar(ruta_panoramica, yaw, pitch, fov, ruta_salida=None, ancho=1024, alto=768):
    """Un recorte en perspectiva (JPEG, en bytes). pitch positivo mira hacia arriba. Si se da ruta_salida, también lo guarda."""
    with Image.open(ruta_panoramica) as img:
        rgb = img.convert("RGB")
    buf = io.BytesIO()
    perspectiva(rgb, yaw, pitch, ancho, alto, fov).save(buf, "JPEG", quality=92)
    if ruta_salida:
        from pathlib import Path
        Path(ruta_salida).parent.mkdir(parents=True, exist_ok=True)
        Path(ruta_salida).write_bytes(buf.getvalue())
    return buf.getvalue()


def vistas(ruta, piso=False):
    """Cuatro vistas horizontales (y una al piso si se pide) en JPEG."""
    with Image.open(ruta) as img:
        rgb = img.convert("RGB")
    angulos = [(0, -10), (90, -10), (180, -10), (270, -10)] + ([(0, -80)] if piso else [])
    salida = []
    for yaw, pitch in angulos:
        buf = io.BytesIO()
        perspectiva(rgb, yaw, pitch).save(buf, "JPEG", quality=92)
        salida.append(buf.getvalue())
    return salida
