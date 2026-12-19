"""Exportar una escena ya modelada. Ejecutar en Blender en modo background."""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy


def exportar(args):
    scene = bpy.context.scene
    camera = scene.camera
    if camera is None:
        raise ValueError("Selecciona la cámara animada del recorrido.")
    planta = json.loads(args.planta.read_text())
    args.salida.mkdir(exist_ok=True,parents=True)
    if planta.get("imagen"):
        import shutil
        archivo = args.planta.parent/planta["imagen"]
        if archivo.resolve() != (args.salida/archivo.name).resolve():
            shutil.copyfile(archivo,args.salida/archivo.name)
        planta["imagen"] = archivo.name
    scene.render.engine = "CYCLES"
    camera.data.type = "PANO"
    configuracion = camera.data if hasattr(camera.data,"panorama_type") else camera.data.cycles
    configuracion.panorama_type = "EQUIRECTANGULAR"
    scene.render.resolution_x = args.ancho
    scene.render.resolution_y = args.ancho//2
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_border = False
    capturas = []
    anterior = None
    for frame in range(scene.frame_start,scene.frame_end+1):
        scene.frame_set(frame)
        matriz = camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
        pos = tuple(float(v)*scene.unit_settings.scale_length for v in matriz.translation)
        if anterior and math.dist(pos,anterior)<args.paso-.001 and frame!=scene.frame_end:
            continue
        anterior = pos
        codigo = f"{len(capturas):04d}"
        nombre = codigo+".png"
        scene.render.filepath = str((args.salida/nombre).resolve())
        bpy.ops.render.render(write_still=True)
        capturas.append(dict(id=codigo,archivo=nombre,x=pos[0],y=pos[1],z=pos[2],fotograma=frame))
    for recinto,(x,y,w,h) in planta["recintos"].items():
        opciones = [p for p in capturas if x<p["x"]<x+w and y<p["y"]<y+h]
        if opciones:
            p = min(opciones,key=lambda p: math.dist((p["x"],p["y"]),(x+w/2,y+h/2)))
            p["recinto"] = recinto
        else:
            print("Sin captura dentro de",recinto)
    data = dict(dia=args.dia,planta=planta,capturas=capturas)
    temporal = args.salida/"visita.json.tmp"
    temporal.write_text(json.dumps(data,indent=2))
    temporal.replace(args.salida/"visita.json")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dia",required=True,type=int,choices=range(1,6))
    parser.add_argument("--planta",type=Path,default=Path(__file__).resolve().parents[1]/"datos/planta.json")
    parser.add_argument("--salida",required=True,type=Path)
    parser.add_argument("--paso",type=float,default=.5)
    parser.add_argument("--ancho",type=int,default=2048)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    if args.ancho < 2048 or args.ancho%2 or args.paso <= 0:
        parser.error("Ancho par de al menos 2048 y paso positivo.")
    exportar(args)
