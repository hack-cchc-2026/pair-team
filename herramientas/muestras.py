"""Escena de prueba geométrica. Se usa solo para ensayar sin Blender."""
import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PLANTA = ROOT / "datos" / "planta.json"
DEST = ROOT / ".local" / "muestras"
ARCHIVOS = ("dia1.json", "dia2.json", "ductos.jpg", "losa.jpg", "montantes.jpg",
            "pintura.jpg", "placa.jpg", "sanitarios.jpg")
ANCHO = 1280
ALTO = 768


def textura(rng, color, fuerza=1.0, ancho=ANCHO, alto=ALTO):
    base = np.full((alto, ancho, 3), color, dtype=np.float32)
    for tam, desv in [(6, 12), (30, 7), (120, 6), (530, 5), (ancho, 6)]:
        semilla = rng.normal(0, desv, (tam, tam)).astype(np.float32)
        ruido = Image.fromarray(semilla).resize((ancho, alto), Image.Resampling.BICUBIC)
        base += np.array(ruido)[:, :, None] * fuerza
    return Image.fromarray(base.clip(0, 255).astype("uint8"))


def pared(rng):
    fondo = textura(rng, (156, 151, 140))
    d = ImageDraw.Draw(fondo, "RGBA")
    for x in range(32, ANCHO, 346):
        d.line((x, 0, x, ALTO), (55, 52, 48, 90), 2)
        d.line((x+3, 0, x+3, ALTO), (225, 224, 209, 65), 3)
        for y in (92, 414, 718):
            d.ellipse((x+44, y, x+54, y+11), (50, 46, 42, 148))
    for _ in range(850):
        x, y = rng.integers([0, 0], [ANCHO, ALTO])
        d.line((x, y, x+1, y+int(rng.integers(2, 17))), (58, 48, 40, 36), 2)
    return fondo


def tabique(rng, placa):
    img = pared(rng)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 0, ANCHO, ALTO), (6, 10, 18, 66))
    if placa:
        img = textura(rng, (212, 208, 196), 0.28)
        d = ImageDraw.Draw(img)
        for x in range(54, ANCHO, 384):
            d.line((x, 0, x, ALTO), "#8c8984", 3)
            for y in range(15, ALTO, 70):
                for dx in (-7, 8):
                    d.ellipse((x+dx, y, x+dx+3, y+3), "#6b6864")
        return img
    for x in range(0, ANCHO, 190):
        d.rectangle((x+12, 0, x+45, ALTO), (8, 12, 18, 82))
        d.rectangle((x, 0, x+20, ALTO), "#525759")
        d.rectangle((x+2, 0, x+16, ALTO), "#bfc4c4")
        d.line((x+4, 0, x+4, ALTO), "#f7f6ec", 4)
        d.line((x+13, 0, x+13, ALTO), "#838889", 3)
        for y in (16, 332, 747):
            d.ellipse((x+7, y, x+12, y+5), "#464a45")
    for y in (0, ALTO-18):
        d.rectangle((0, y, ANCHO, y+18), "#a3a4a0")
        d.line((0, y+4, ANCHO, y+4), "#dedcd1", 3)
    return img


def ventana(rng):
    img = pared(rng)
    d = ImageDraw.Draw(img)
    d.rectangle((100, 75, 1070, 632), "#635f58")
    d.rectangle((142, 81, 1050, 612), "#e0edf1")
    for x in range(142, 992, 70):
        y = int(rng.integers(300, 513))
        d.rectangle((x, y, x+65, 612), "#cdd1cd")
        for j in range(y+16, 600, 28):
            d.line((x+4, j, x+64, j), "#b5c6c9", 12)
    for x in (128, 422, 738, 1040):
        d.rectangle((x, 77, x+17, 615), "#364446")
        d.line((x+2, 80, x+2, 615), "#7a8380", 4)
    d.rectangle((100, 616, 1070, 629), "#dddcd5")
    return img


def bano(rng, abierto, artefactos):
    img = pared(rng)
    d = ImageDraw.Draw(img)
    if abierto:
        for x in (402, 465, 740):
            d.line((x, ALTO, x, 195, x+126, 195, x+126, 0), "#444848", 31)
            d.line((x, ALTO, x, 195, x+126, 195, x+126, 0), "#cb7843", 21)
    if artefactos:
        d.rounded_rectangle((260, 455, 470, 685), 18, "#dedfd7")
        d.rounded_rectangle((252, 575, 490, 725), 68, "#fafaf4")
        d.ellipse((260, 555, 480, 639), "#babbba", "#fffef6", 15)
        d.rounded_rectangle((731, 422, 1022, 508), 21, "#fcfdf8")
        d.rectangle((785, 508, 979, 752), "#eae7dc")
        d.line((865, 422, 865, 367, 890, 367), "#51585b", 16)
    return img


def panorama(fondo, otros, salida):
    # Intersección de cada rayo esférico con las seis caras de una habitación.
    piso, cielo, izq, der, atras = otros
    paredes = [fondo, der, atras, izq, piso, cielo]
    ancho, alto = 2048, 1024
    ang = np.linspace(-np.pi, np.pi, ancho, endpoint=False, dtype="float32")[None, :]
    lat = np.linspace(np.pi/2, -np.pi/2, alto, dtype="float32")[:, None]
    x, z = np.sin(ang), np.cos(ang)
    y = np.tan(np.clip(lat, -1.5707, 1.5707))
    lateral = np.maximum(abs(x), abs(z))
    t = np.minimum(2/lateral, np.where(y > 0, .8, 1.6) / (abs(y)+1e-7))
    X, Z, Y = x*t, z*t, y*t+1.6
    caras = np.where(abs(x) > abs(z), np.where(x>0, 1, 3), np.where(z>0, 0, 2))
    caras = np.where(Y <= .0001, 4, np.where(Y >= 2.3999, 5, caras))
    col = np.zeros((alto, ancho, 3), dtype=np.float32)
    for i, img in enumerate(paredes):
        sel = caras == i
        u = (X, -Z, -X, Z, X, X)[i][sel]
        v = (.8 + 1.6 - Y[sel]) / 2.4 if i < 4 else (Z[sel]+2)/4
        ix = ((u+2)*img.width/4).astype(int).clip(0, img.width-1)
        iy = (v*img.height).astype(int).clip(0, img.height-1)
        col[sel] = np.asarray(img)[iy, ix]
    luz = 1.01 - .115*X - .1*(Y<.08) - .13*(Y>2.36)
    borde = np.maximum(0, np.minimum(2-abs(X), 2-abs(Z)))
    luz -= .22 * np.exp(-borde*6) * (caras>=4)
    luz -= .23 * np.exp(-(2-np.minimum(abs(X),abs(Z)))*6)
    luz += .52 * ((caras==4) & (Z+X*.54>-.6) & (Z+X*.54<1.6) & (X<.25))
    pix = (col*luz[:, :, None]).clip(0,255).astype("uint8")
    Image.fromarray(pix).save(salida, quality=92, subsampling=0)


def generar(destino):
    rng = np.random.default_rng(302)
    base = json.loads(PLANTA.read_text())
    piso = textura(rng, (148, 139, 122), 1.15, ANCHO, ANCHO)
    d = ImageDraw.Draw(piso)
    for i in range(0, ANCHO, 320):
        d.line((i, 0, i, ANCHO), "#777268", 2)
        d.line((0, i, ANCHO, i), "#777268", 2)
    otros = (piso, textura(rng, (174,172,165), .68, ANCHO, ANCHO), ventana(rng), pared(rng), pared(rng))
    for nombre, pared_fondo in {
        "montantes": tabique(rng, False), "placa": tabique(rng, True),
        "pintura": textura(rng, (227, 221, 208), .23), "losa": pared(rng),
        "ductos": bano(rng, True, False), "sanitarios": bano(rng, False, True)
    }.items():
        panorama(pared_fondo, otros, destino/(nombre+".jpg"))
    # Cada muestra es independiente. La ruta de ensayo solo conecta los nodos.
    mapas = [
        ["losa", "pintura", "montantes", "losa", "losa", "montantes", "ductos"],
        ["losa", "pintura", "placa", "sanitarios", "losa", "montantes", "placa"],
    ]
    orden = ["P3-PAS", "P3-301-EST", "P3-301-DOR", "P3-301-BAN",
             "P3-302-EST", "P3-302-DOR", "P3-302-BAN"]
    for dia, archivos in enumerate(mapas,1):
        puntos = []
        for n,(recinto, archivo) in enumerate(zip(orden, archivos)):
            x,y,w,h = base["recintos"][recinto]
            puntos.append(dict(id=f"{n:04d}", archivo=archivo+".jpg", x=x+w/2,
                               y=y+h/2, z=1.6, recinto=recinto))
        manifiesto = dict(dia=dia, planta=base, capturas=puntos)
        (destino/f"dia{dia}.json").write_text(json.dumps(manifiesto,indent=2)+"\n")


def ruta_muestras():
    """Prepara los dos recorridos solo para la demo y las pruebas."""
    version = max(PLANTA.stat().st_mtime_ns, Path(__file__).stat().st_mtime_ns)
    archivos = [DEST / nombre for nombre in ARCHIVOS]
    if all(p.is_file() and p.stat().st_mtime_ns >= version for p in archivos):
        return DEST

    DEST.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEST) as tmp:
        generar(Path(tmp))
        for p in archivos:
            (Path(tmp) / p.name).replace(p)
    return DEST


if __name__ == "__main__":
    print(ruta_muestras())
