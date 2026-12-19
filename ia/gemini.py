"""Cliente REST de Gemini. Lee GEMINI_API_KEY del entorno; nunca la imprime ni la escribe."""
import base64
import json
import os
import re

import httpx


def adjunto(data, tipo):
    return {"inlineData": {"mimeType": tipo, "data": base64.b64encode(data).decode()}}


def generar(modelo, partes, esquema=None, limite_s=30, uso=None, pensamiento=None):
    """Devuelve el texto (o el JSON ya cargado, si hay esquema). Lanza RuntimeError con un mensaje sin secretos.

    Si se pasa un dict en `uso`, se llena con los tokens que informó el proveedor (para el registro de gasto)."""
    if not re.fullmatch(r"[\w.\-]+", modelo):
        raise RuntimeError("Revisa el identificador del modelo configurado.")
    clave = os.environ.get("GEMINI_API_KEY")
    if not clave:
        raise RuntimeError("Falta GEMINI_API_KEY en el entorno.")
    cuerpo = {"contents": [{"role": "user", "parts": partes}]}
    config_gen = {}
    if esquema:
        config_gen.update({"responseMimeType": "application/json", "responseSchema": esquema})
    temperatura = os.environ.get("TEMPERATURA", "").strip()
    if temperatura:        # opcional: baja donde se pueda; Google recomienda dejar la de fábrica en los modelos 3
        try:
            config_gen["temperature"] = float(temperatura)
        except ValueError:
            pass
    sin_pensamiento = None
    if pensamiento:        # «low» recorta a la mitad el tiempo de respuesta de gemini-3.8-flash (medido el 19-dic-2026)
        sin_pensamiento = {**cuerpo, "generationConfig": dict(config_gen)} if config_gen else {**cuerpo}
        config_gen["thinkingConfig"] = {"thinkingLevel": pensamiento}
    if config_gen:
        cuerpo["generationConfig"] = config_gen
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
    try:
        resp = httpx.post(url, headers={"x-goog-api-key": clave}, json=cuerpo, timeout=limite_s)
        if resp.status_code == 400 and sin_pensamiento is not None:      # el modelo no admite ese nivel: se repite sin él
            resp = httpx.post(url, headers={"x-goog-api-key": clave}, json=sin_pensamiento, timeout=limite_s)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"No se pudo llamar al modelo ({type(exc).__name__}).") from exc
    if not resp.is_success:
        raise RuntimeError(f"El modelo devolvió HTTP {resp.status_code}.")
    try:
        if uso is not None:
            uso.update(resp.json().get("usageMetadata") or {})
        texto = "".join(p["text"] for p in resp.json()["candidates"][0]["content"]["parts"]
                        if "text" in p and not p.get("thought"))
        return json.loads(texto) if esquema else texto.strip()
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("El modelo no devolvió un resultado utilizable.") from exc


def objeto(campos, requeridos=None):
    return {"type": "OBJECT", "properties": campos, "required": list(requeridos or campos)}
