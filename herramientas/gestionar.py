"""Importación y herramientas de geometría. Ejecutar con --help para ver las opciones."""
import argparse
import json
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parents[1]
load_dotenv(BASE/".env")

from obra.agente import Agente, recorrido
from obra.sfm import alinear, publicar, reconstruir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="accion",required=True)
    imp = cmds.add_parser("importar",help="Importar una visita de Blender a la base de obra.")
    imp.add_argument("manifiesto",type=Path)
    evaluacion = cmds.add_parser("evaluar",help="Contrastar el corte vigente con una tabla de verdad independiente.")
    evaluacion.add_argument("--verdad", type=Path, default=BASE/"pruebas/verdad.json")
    evaluacion.add_argument("--ensayo", action="store_true",help="Evaluar las muestras locales.")
    for nombre in ("sfm","alinear"):
        cmd = cmds.add_parser(nombre)
        cmd.add_argument("dia",type=int)
        cmd.add_argument("--piso",type=int,choices=range(1,6),default=3)
        cmd.add_argument("--controles",nargs=3,required=True,metavar=("A","B","ORIENTACION"))
        cmd.add_argument("--publicar",action="store_true")
        if nombre=="alinear":
            cmd.add_argument("centros",type=Path)
        else:
            cmd.add_argument("--gpu",action="store_true")
    args = parser.parse_args()
    raiz = BASE/os.getenv("TESTIGO_DIR",".local")
    if args.accion=="evaluar":
        agente = Agente(raiz/("ensayo" if args.ensayo else "obra"))
        agente.preparar(args.ensayo)
        verdad = json.loads(args.verdad.read_text())
        correctas = 0
        falsas = 0
        for caso in verdad:
            filas = agente.estado(caso["dia"])["reportes"]
            fila = next((r for r in filas if r["recinto"]==caso["recinto"]
                         and r["partida"]==caso["partida"]),None)
            estado = fila["estado"] if fila else "sin_reporte"
            motor = fila["motor"] if fila else ""
            if fila and fila["revisiones"]:
                motor = "Revisión humana"
            correcta = estado==caso["estado"]
            correctas += int(correcta)
            falsas += int(estado=="verificada" and not correcta)
            print(caso["caso"], caso["recinto"], estado, motor, "OK" if correcta else "Revisar")
        print(f"Resultados correctos: {correctas}/{len(verdad)}. Verificaciones falsas: {falsas}.")
        return
    agente = Agente(raiz/"obra")
    if args.accion=="importar":
        visita = agente.cargar(args.manifiesto)
        print(f"Día {visita['dia']}: {len(visita['capturas'])} panoramas.")
        print("Vistas de verificación:",{p["recinto"]:p["id"] for p in visita["capturas"] if p["recinto"]})
        print("Arranca con TESTIGO_DEMO=0 para consultar los datos importados.")
        return
    with agente.conexion() as con:
        visita = recorrido(con,args.dia,args.piso)
    if not visita:
        raise ValueError("Primero importa el recorrido de ese día.")
    directorio = Path(tempfile.mkdtemp(dir=agente.ruta,prefix=f"sfm_d{args.dia}_"))
    print("Salida:",directorio)
    if args.accion=="sfm":
        centros = reconstruir(visita,agente.fotos,directorio,args.gpu)
    else:
        centros = json.loads(args.centros.read_text())
    resultado = alinear(visita,centros,args.controles)
    (directorio/"trayectoria.json").write_text(json.dumps(resultado,indent=2))
    print({k:v for k,v in resultado.items() if k!="trayectoria"})
    if args.publicar:
        publicar(agente,args.dia,resultado)
        print(f"Ruta publicada en la vista del piso {args.piso}.")


if __name__=="__main__":
    try:
        main()
    except (ValueError,RuntimeError,OSError) as e:
        raise SystemExit(str(e))
