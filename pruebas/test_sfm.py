import json

import pytest

from herramientas.muestras import ruta_muestras
from obra.agente import Agente
from obra.sfm import alinear, publicar


def test_trayectoria_inclinada_y_controles_excluidos(tmp_path):
    a = Agente(tmp_path)
    visita = a.cargar(ruta_muestras()/"dia2.json")
    centros = {p["id"]:[-p["y"]*3+10,5,p["x"]*3-4] for p in visita["capturas"]}
    controles = ["0000","0001","0005"]
    r = alinear(visita,centros,controles)
    assert r["evaluadas"]==4 and r["p95_cm"]==0
    assert len(r["recintos_correctos"])==7
    publicar(a,2,r)
    assert a.estado(2)["visita"]["origen"]=="SfM alineado"
    centros["0002"][0]+=3
    r = alinear(visita,centros,controles)
    assert r["p95_cm"]>50
    with pytest.raises(ValueError):
        alinear(visita,centros,["0001","0001","0002"])
    with pytest.raises(ValueError):
        alinear(visita,{k:[int(k),0,0] for k in centros},controles)


def test_importacion_invalida_conserva_visita(tmp_path):
    agente = Agente(tmp_path/"base")
    anterior = agente.cargar(ruta_muestras()/"dia1.json")
    copia = json.loads((ruta_muestras()/"dia1.json").read_text())
    archivo = tmp_path/"erroneo.json"
    copia["capturas"][0]["archivo"]="../no-autorizado.png"
    archivo.write_text(json.dumps(copia))
    with pytest.raises(ValueError):
        agente.cargar(archivo)
    assert agente.estado(1)["visita"]["revision"]==anterior["revision"]
