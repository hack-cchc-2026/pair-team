"""Vista y mando de la demo, solo en este computador (127.0.0.1).

    python -m agente.servidor            # http://127.0.0.1:8770

La vista lee la base cada pocos segundos. Los botones del operador mueven el reloj simulado y mandan mensajes como si
los escribiera una persona de la obra; nada de esto se expone a internet: el webhook de WhatsApp es otra aplicación.
"""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import db, demo
from .db import abrir
from .lista import estado_para_la_vista

PAGINA = Path(__file__).resolve().parents[1] / "web" / "cancha.html"


def crear_app():
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/")
    def inicio():
        return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})

    @app.get("/estado.json")
    def estado():
        with abrir() as c:
            return JSONResponse(estado_para_la_vista(c), headers={"Cache-Control": "no-store"})

    @app.post("/api/{accion}")
    async def accion(accion: str, request: Request):
        # La cabecera propia obliga a una petición «con permiso previo»: otra página abierta en el navegador no puede mandarla.
        if request.headers.get("x-cancha") != "1":
            raise HTTPException(403, "Falta la cabecera de la vista.")
        datos = await request.json() if await request.body() else {}
        try:
            if accion == "reiniciar":
                demo.reiniciar(datos.get("modo", "demo"))
            elif accion == "avanzar":
                demo.avanzar(datos["hasta"])
            elif accion == "entrante":
                demo.entrante(datos["persona"], datos.get("texto"), datos.get("boton"), datos.get("mensaje"))
            elif accion == "stock":
                demo.stock(datos["material"], datos["cantidad"], datos.get("persona", "PER-BOD"))
            else:
                raise HTTPException(404, "Acción desconocida.")
        except (KeyError, ValueError, SystemExit) as exc:
            raise HTTPException(400, str(exc) or "Datos inválidos.") from exc
        return {"ok": True}

    return app


app = crear_app()


def main():
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PUERTO_VISTA", "8770")), log_level="warning")


if __name__ == "__main__":
    main()
