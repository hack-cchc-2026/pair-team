import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BASE = Path(__file__).resolve().parents[1]
DATOS = BASE / "datos"
PLAN = json.loads((DATOS / "plan.json").read_text())
ITEMS = PLAN["itemizado"]
CAPATACES = PLAN["capataces"]
PLANTA = json.loads((DATOS / "planta.json").read_text())
TAREAS = {t["id"]: {**ITEMS[t["partida"]], **t} for t in PLAN["tareas"]}
CAUSAS = ("materiales", "mano_de_obra", "equipos", "subcontrato")
ESTADOS = {
    "verificada": "Verificada",
    "con_diferencia": "Con diferencia",
    "no_verificable_por_imagen": "No verificable por imagen",
    "pendiente": "Pendiente de evidencia",
}
OTROS = {"incompleto": "Trabajo incompleto", "no_iniciado": "Sin iniciar",
         "indeterminado": "Evidencia insuficiente"}


def nombre(recinto):
    if recinto.endswith("PAS"):
        return "Pasillo común"
    _, numero, tipo = recinto.split("-")
    zona = {"DOR": "Dormitorio", "EST": "Estar", "BAN": "Baño"}[tipo]
    return f"{zona} {numero}"


def etiqueta(tarea, valor):
    return tarea["estados"].get(valor, OTROS.get(valor, valor))


def del_dia(dia, capataz=None):
    return [t for t in TAREAS.values() if t["dia"] == dia
            and (capataz is None or t["capataz"] == capataz)]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    dia: int = Field(ge=1, le=5)
    capataz: str
    texto: str = Field(min_length=2, max_length=2500)
    tarea_id: str | None = None
    evento: str = Field(min_length=1, max_length=100)


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rol: Literal["oficina", "jefe"]
    estado: Literal["verificada", "con_diferencia", "no_verificable_por_imagen"]
    motivo: str = Field(min_length=3, max_length=500)
    version: int = Field(ge=0)
    observado: str | None = None


class Declaracion(BaseModel):
    tarea_id: str
    declarado: str | None = None
    causa: Literal["materiales", "mano_de_obra", "equipos", "subcontrato"] | None = None
    material: str | None = Field(None, max_length=150)


class Observacion(BaseModel):
    observado: str
    motivo: str = Field(min_length=3, max_length=500)
    suficiente: bool
    vista: int = Field(ge=0, le=4)


def comprobar_plan():
    if len(TAREAS) != len(PLAN["tareas"]):
        raise ValueError("Código de tarea repetido")
    for t in TAREAS.values():
        if t["capataz"] not in CAPATACES or t["meta"] not in t["estados"]:
            raise ValueError(f"Tarea inválida {t['id']}")
        if "depende" in t and TAREAS[t["depende"]]["dia"] >= t["dia"]:
            raise ValueError(f"Dependencia inválida en {t['id']}")
        if t["recinto"].startswith("P3-") and t["recinto"] not in PLANTA["recintos"]:
            raise ValueError(f"Recinto desconocido en {t['id']}")


comprobar_plan()
