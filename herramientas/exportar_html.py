"""Empaqueta un ensayo navegable en HTML con datos de prueba, sin servicios externos."""
import argparse
import base64
import json
import tempfile
from pathlib import Path

from obra.agente import Agente
from obra.plan import BASE, Entrada

WEB = BASE / "web"


def incrustar(ruta, mime):
    return f"data:{mime};base64," + base64.b64encode(ruta.read_bytes()).decode()


def simular(directorio):
    agente = Agente(directorio)
    agente.preparar(True)
    agente.programar("inicio",2)
    pasos = []

    def foto(tab, siguiente, mensaje):
        pasos.append(dict(tab=tab, siguiente=siguiente, mensaje=mensaje,
                          dias={dia:agente.estado(dia) for dia in range(1,6)}))

    foto("avance","Reportar faltante",
         "El capataz declaró terminado el tabique del 302. La imagen muestra la estructura expuesta. Arrastra la vista o selecciona otro recinto.")
    r = agente.registrar(Entrada(capataz="CAP-02",dia=2,texto="Nos faltó yeso cartón para el 302.",
                                evento="ejemplo-bodega"),origen="Ejemplo")
    foto("bodega","Enviar recordatorio",
         "El capataz reportó que faltó yeso cartón. El agente dejó un aviso para bodega. Puedes leerlo en la campana.")
    agente.recordar(r["bloqueo"]["id"])
    foto("bodega","Confirmar recepción",
         "La restricción sigue abierta. Bodega recibió un recordatorio en la bandeja simulada.")
    agente.liberar(r["bloqueo"]["id"],"bodega")
    agente.programar("resumen",2)
    foto("resumen","Ver estado de pago",
         "Bodega confirmó la recepción. El tabique sigue pendiente de verificación y encabeza las desviaciones de la mañana siguiente.")
    agente.programar("cierre",2)
    foto("pago","Reiniciar ensayo",
         "Corte de prueba del subcontrato. Oficina técnica puede consultar la evidencia de cada partida antes de decidir.")
    imagenes = {p.name:incrustar(p,"image/jpeg") for p in agente.fotos.glob("*.jpg")}
    return dict(pasos=pasos, imagenes=imagenes)


def exportar(destino):
    with tempfile.TemporaryDirectory() as temp:
        carga = json.dumps(simular(temp),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    html = (WEB/"index.html").read_text()
    html = html.replace("/web/brand.svg",incrustar(WEB/"brand.svg","image/svg+xml"))
    html = html.replace('<link rel="stylesheet" href="/web/app.css">',
                        "<style>"+(WEB/"app.css").read_text()+
                        "#warning{background:#e5efff;color:#244c8a;margin-bottom:16px;font-size:14px}</style>")
    for archivo in ["panorama.js","app.js"]:
        html=html.replace(f'<script defer src="/web/{archivo}"></script>',"")
    scripts = "<script>window.ensayo="+carga+"</script>"
    for archivo in ["panorama.js","app.js"]:
        scripts+="<script>"+(WEB/archivo).read_text()+"</script>"
    destino.write_text(html.replace("</body>",scripts+"</body>"))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destino",type=Path)
    exportar(parser.parse_args().destino)
