"""Reconstrucción opcional y registro 2D sobre la planta del piso 3."""
import json
import re
import shutil

import numpy as np

from .agente import recorrido, guardar_visita


def reconstruir(visita, fotos, salida, gpu=False):
    try:
        import pycolmap
        from pycolmap.panorama import (Matcher, Mapper, PanoramaReconstructionOptions,
                                       PanoRenderType, reconstruct)
    except ImportError as exc:
        raise RuntimeError("Instala una distribución de pycolmap[panorama] con pycolmap.panorama.") from exc
    entrada = salida/"panoramas"
    entrada.mkdir(parents=True,exist_ok=False)
    ids = {}
    for n,p in enumerate(visita["capturas"]):
        codigo = f"tdo{n:06d}"
        ids[codigo] = p["id"]
        archivo = fotos/p["archivo"]
        shutil.copyfile(archivo,entrada/(codigo+archivo.suffix))
    opciones = PanoramaReconstructionOptions(
        matcher=Matcher.SEQUENTIAL,mapper=Mapper.INCREMENTAL,
        render_type=PanoRenderType.PERSPECTIVE_OVERLAPPING,
        random_seed=0,num_threads=2,use_gpu=gpu)
    salida_sfm = salida/"sfm"
    reconstruct(entrada,salida_sfm,opciones)
    mejor = {}
    for archivo in list(salida_sfm.rglob("images.bin"))+list(salida_sfm.rglob("images.txt")):
        if not (archivo.parent/("cameras"+archivo.suffix)).exists():
            continue
        modelo = pycolmap.Reconstruction(archivo.parent)
        centros = {}
        for vista in modelo.images.values():
            m = re.search(r"tdo\d{6}",vista.name)
            if m and m[0] in ids:
                centros.setdefault(ids[m[0]],[]).append(vista.projection_center())
        if len(centros)>len(mejor):
            mejor = {i:np.median(xs,axis=0).tolist() for i,xs in centros.items()}
    if len(mejor)<4:
        raise ValueError("No hay una reconstrucción con cuatro posiciones identificables.")
    (salida/"centros.json").write_text(json.dumps(mejor,indent=2))
    return mejor


def alinear(visita, centros, controles):
    """Dos referencias fijan la semejanza. Otra resuelve la reflexión del plano."""
    if len(set(controles))!=3:
        raise ValueError("Se requieren dos referencias distintas y un control de orientación.")
    reales = {p["id"]: p for p in visita["capturas"]}
    ids = [i for i in reales if i in centros]
    if len(ids)<4 or not set(controles).issubset(ids):
        raise ValueError("Se necesitan los controles y al menos otra captura localizada.")
    xyz = np.array([centros[i] for i in ids],dtype=float)
    if xyz.shape!=(len(ids),3) or not np.isfinite(xyz).all():
        raise ValueError("Cada centro debe tener tres coordenadas finitas.")
    plano = np.array([[reales[i]["x"],reales[i]["y"]] for i in ids])
    base = xyz-xyz.mean(axis=0)
    _,valores,v = np.linalg.svd(base,full_matrices=False)
    if valores[1] < 1e-5 or valores[1] < .001*valores[0]:
        raise ValueError("Recorrido colineal. Incluye un segundo eje de movimiento.")
    xy = base @ v[:2].T
    a,b,c = (ids.index(i) for i in controles)

    def ejes(puntos):
        delta = puntos[b]-puntos[a]
        largo = np.linalg.norm(delta)
        if largo<1e-6:
            raise ValueError("Las referencias coinciden. Evita inicio y final del circuito.")
        ux,uy = delta/largo
        ejes = np.array([[ux, -uy], [uy,ux]])
        lado = ((puntos[c]-puntos[a]) @ ejes)[1]
        if abs(lado)<.001*largo:
            raise ValueError("El tercer control debe quedar fuera de la línea de ajuste.")
        ejes[:,1] *= np.sign(lado)
        return ejes,largo

    origen,ancho = ejes(xy)
    destino,metros = ejes(plano)
    ajuste = (xy-xy[a]) @ origen @ destino.T * (metros/ancho) + plano[a]
    errores = np.linalg.norm(ajuste-plano,axis=1)*100
    prueba = [float(errores[j]) for j,i in enumerate(ids) if i not in controles]
    trayectoria = {i:ajuste[j].round(5).tolist() for j,i in enumerate(ids)}
    correctas = []
    for punto in visita["capturas"]:
        recinto = punto["recinto"]
        if recinto:
            x,y,w,h = visita["planta"]["recintos"][recinto]
            xy_pred = trayectoria.get(punto["id"])
            if xy_pred and x<=xy_pred[0]<=x+w and y<=xy_pred[1]<=y+h:
                correctas.append(recinto)
    return {"piso":visita.get("piso",3),"revision":visita["revision"],"trayectoria":trayectoria,"controles":controles,
            "mediana_cm":round(float(np.median(prueba)),2),"p95_cm":round(float(np.percentile(prueba,95)),2),
            "evaluadas":len(prueba),"localizadas":len(ids),"total":len(reales),"recintos_correctos":correctas}


def publicar(agente, dia, resultado):
    obligatorios = {"P3-301-DOR","P3-302-DOR","P3-301-EST"}
    piso = resultado.get("piso",3)
    if piso==3 and not obligatorios.issubset(resultado["recintos_correctos"]):
        raise ValueError("El ajuste no recuperó los tres recintos obligatorios. Se conserva la ruta anterior.")
    with agente.conexion(True) as con:
        visita = recorrido(con,dia,piso)
        if not visita or not resultado["recintos_correctos"]:
            raise ValueError("No hay recintos alineados para publicar en el piso.")
        if visita["revision"]!=resultado["revision"] or visita["muestra"]:
            raise ValueError("Usa un recorrido de Blender vigente para publicar SfM.")
        visita["sfm"] = resultado
        visita["origen"] = "SfM alineado"
        guardar_visita(con,visita)
