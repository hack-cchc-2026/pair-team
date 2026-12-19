"""Importación de recorridos con archivo JSON e imágenes locales."""
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, Field

from .plan import PLANTA


class Captura(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    archivo: str
    x: float
    y: float
    z: float
    recinto: str | None = None


class Planta(BaseModel):
    ancho: float = Field(gt=0)
    alto: float = Field(gt=0)
    recintos: dict[str, tuple[float, float, float, float]]
    imagen: str | None = None


class Visita(BaseModel):
    dia: int = Field(ge=1, le=5)
    planta: Planta
    capturas: list[Captura] = Field(min_length=1)


def cargar_archivo(base, nombre, destino, panorama):
    archivo = (base / nombre).resolve()
    if not archivo.is_relative_to(base) or not archivo.is_file():
        raise ValueError(f"Archivo inválido o ausente: {nombre}")
    with Image.open(archivo) as foto:
        if foto.format not in ("JPEG", "PNG"):
            raise ValueError("Usa imágenes JPEG o PNG")
        if panorama and (foto.width != 2*foto.height or foto.width < 2048):
            raise ValueError(f"{nombre} debe ser 2:1 de al menos 2048 × 1024.")
        extension = "png" if foto.format == "PNG" else "jpg"
        foto.load()
    with archivo.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    target = destino / f"{digest}.{extension}"
    if not target.exists():
        with archivo.open("rb") as stream, tempfile.NamedTemporaryFile(dir=destino,delete=False) as tmp:
            shutil.copyfileobj(stream, tmp)
        os.replace(tmp.name,target)
    return target.name


def importar(path: Path, destino: Path, muestra=False):
    base = path.resolve().parent
    visita = Visita.model_validate_json(path.read_text())
    planta = visita.planta
    pisos = set()
    for codigo in planta.recintos:
        if not re.fullmatch(r"P([1-5])-(?:PAS|\1[0-9]{2}-(?:DOR|EST|BAN))", codigo):
            raise ValueError("Código de recinto inválido. Usa el formato P3-301-DOR o P3-PAS.")
        pisos.add(int(codigo[1]))
    if len(pisos)!=1:
        raise ValueError("Cada visita debe contener una sola planta.")
    piso = pisos.pop()
    if piso==3 and set(planta.recintos) != set(PLANTA["recintos"]):
        raise ValueError("La planta debe conservar los siete códigos oficiales del piso 3.")
    for x,y,w,h in planta.recintos.values():
        if not (min(x,y)>=0 and min(w,h)>0 and x+w<=planta.ancho+.001 and y+h<=planta.alto+.001):
            raise ValueError("Revisa los rectángulos de la planta y su escala en metros.")
    if len({p.id for p in visita.capturas}) != len(visita.capturas):
        raise ValueError("Hay identificadores de captura duplicados.")
    destino.mkdir(exist_ok=True,parents=True)
    if planta.imagen:
        planta.imagen = cargar_archivo(base, planta.imagen, destino, False)
    elegidas = {}
    for p in visita.capturas:
        if not (0 <= p.x <= planta.ancho and 0 <= p.y <= planta.alto and math.isfinite(p.z)):
            raise ValueError(f"La posición {p.id} queda fuera de la planta.")
        if p.recinto:
            if p.recinto not in planta.recintos or p.recinto in elegidas:
                raise ValueError(f"Marca una sola imagen por recinto. Revisa {p.id}.")
            x,y,w,h = planta.recintos[p.recinto]
            if not (x <= p.x <= x+w and y <= p.y <= y+h):
                raise ValueError(f"{p.id} queda fuera del recinto asignado.")
            elegidas[p.recinto] = p.id
        p.archivo = cargar_archivo(base,p.archivo,destino,True)
    for recinto,(x,y,w,h) in planta.recintos.items():
        candidatos = [p for p in visita.capturas if x < p.x < x+w and y < p.y < y+h]
        if recinto not in elegidas and candidatos:
            centro = (x+w/2, y+h/2)
            cercano = min(candidatos,key=lambda p: math.dist(centro,(p.x,p.y)))
            cercano.recinto = recinto
            elegidas[recinto] = cercano.id
    data = visita.model_dump()
    data["origen"] = "Muestra local" if muestra else "Posiciones de Blender"
    data["muestra"] = muestra
    data["revision"] = hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    data["piso"] = piso
    return data
