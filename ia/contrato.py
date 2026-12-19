"""Lo que el modelo puede devolver, en el formato que el código acepta. Cualquier otra cosa se descarta."""
from .gemini import objeto

TAREAS = ("transcribir", "estructurar", "mirar", "redactar")

ESQUEMA_ESTRUCTURA = objeto({
    "texto_original": {"type": "STRING"},
    "tareas": {"type": "ARRAY", "items": objeto({
        "tarea_id": {"type": "STRING"}, "avance_declarado_pct": {"type": "NUMBER"},
        "cantidad": {"type": "NUMBER"}, "causa": {"type": "STRING"},
        "recinto_mencionado": {"type": "STRING"}}, ["tarea_id"])}}, ["texto_original", "tareas"])

ESQUEMA_VISION = objeto({
    "observado": {"type": "STRING", "enum": ["no_iniciada", "solo_estructura", "placa_instalada", "terminada", "indeterminado"]},
    "suficiente": {"type": "BOOLEAN"}, "motivo": {"type": "STRING"}})

ESQUEMA_PREGUNTA = objeto({
    "respuesta": {"type": "STRING", "enum": ["si", "no", "no_se"]},
    "confianza": {"type": "NUMBER"}})

CAUSAS = {"material", "equipo", "mano_obra", "subcontrato", "protocolo", "tarea_previa"}


def validar_estructura(data, catalogo):
    """Descarta ids inventados y causas fuera de la lista. Devuelve None si no queda nada que sirva."""
    if not isinstance(data, dict) or not isinstance(data.get("tareas"), list):
        return None
    limpias = []
    for t in data["tareas"]:
        if not isinstance(t, dict) or t.get("tarea_id") not in catalogo:
            continue
        causa = t.get("causa") if t.get("causa") in CAUSAS else None
        pct = t.get("avance_declarado_pct")
        limpias.append({"tarea_id": t["tarea_id"], "avance_declarado_pct": pct if isinstance(pct, (int, float)) else None,
                        "cantidad": t.get("cantidad") if isinstance(t.get("cantidad"), (int, float)) else None,
                        "causa": causa})
    return {"texto_original": str(data.get("texto_original") or ""), "tareas": limpias} if limpias else None
