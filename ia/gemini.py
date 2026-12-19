"""Cliente REST de Gemini. Lee GEMINI_API_KEY del entorno; nunca la imprime ni la escribe."""
import base64
import json
import os
import re
import threading

import httpx

_POST_ORIGINAL = httpx.post
_CLIENTE = None
_CANDADO = threading.Lock()
_SIN_NIVEL = set()          # modelos que rechazaron el nivel de pensamiento: no se les vuelve a pedir (ahorra una vuelta)


def adjunto(data, tipo):
    return {"inlineData": {"mimeType": tipo, "data": base64.b64encode(data).decode()}}


def _post(url, headers, cuerpo, limite_s):
    """Una conexión que se mantiene abierta entre llamadas (ahorra el saludo TLS en cada mensaje). Si una prueba
    reemplazó httpx.post por un doble del modelo, se usa ese doble."""
    global _CLIENTE
    if httpx.post is not _POST_ORIGINAL:
        return httpx.post(url, headers=headers, json=cuerpo, timeout=limite_s)
    with _CANDADO:
        if _CLIENTE is None:
            _CLIENTE = httpx.Client(limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120))
    return _CLIENTE.post(url, headers=headers, json=cuerpo,
                         timeout=httpx.Timeout(limite_s, connect=min(3.0, limite_s)))


def calentar(modelo, limite_s=4):
    """Abre la conexión con el proveedor antes del primer mensaje (DNS + TLS, unos 0,3-0,8 s menos en la primera nota
    de voz). Consulta la ficha del modelo, que no genera texto ni gasta tokens. Nunca lanza."""
    clave = os.environ.get("GEMINI_API_KEY")
    if not clave or not re.fullmatch(r"[\w.\-]+", modelo or ""):
        return False
    try:
        global _CLIENTE
        with _CANDADO:
            if _CLIENTE is None:
                _CLIENTE = httpx.Client(limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120))
        r = _CLIENTE.get(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}",
                         headers={"x-goog-api-key": clave}, timeout=limite_s)
        return r.is_success
    except Exception:          # sin red: el primer mensaje la abrirá igual
        return False


def _json_de(texto):
    """El JSON del modelo, aunque venga con cercas ```json o con texto alrededor."""
    t = (texto or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", t).strip()
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def generar(modelo, partes, esquema=None, limite_s=30, uso=None, pensamiento=None):
    """Devuelve el texto (o el JSON ya cargado, si hay esquema). Lanza RuntimeError con un mensaje sin secretos.

    Si se pasa un dict en `uso`, se llena con los tokens que informó el proveedor (para el registro de gasto)."""
    if not re.fullmatch(r"[\w.\-]+", modelo or ""):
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
    if pensamiento and modelo not in _SIN_NIVEL:   # «low» recorta a la mitad el tiempo de gemini-3.8-flash (19-dic-2026)
        sin_pensamiento = {**cuerpo, "generationConfig": dict(config_gen)} if config_gen else {**cuerpo}
        config_gen["thinkingConfig"] = {"thinkingLevel": pensamiento}
    if config_gen:
        cuerpo["generationConfig"] = config_gen
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
    cabeceras = {"x-goog-api-key": clave}
    try:
        resp = _post(url, cabeceras, cuerpo, limite_s)
        if resp.status_code == 400 and sin_pensamiento is not None:      # el modelo no admite ese nivel: se repite sin él
            resp = _post(url, cabeceras, sin_pensamiento, limite_s)
            if resp.is_success:
                _SIN_NIVEL.add(modelo)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"No se pudo llamar al modelo ({type(exc).__name__}).") from exc
    if not resp.is_success:
        raise RuntimeError(f"El modelo devolvió HTTP {resp.status_code}.")
    try:
        datos = resp.json()
        if uso is not None:
            uso.update(datos.get("usageMetadata") or {})
        texto = "".join(p["text"] for p in datos["candidates"][0]["content"]["parts"]
                        if "text" in p and not p.get("thought"))
        return _json_de(texto) if esquema else texto.strip()
    except (IndexError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise RuntimeError("El modelo no devolvió un resultado utilizable.") from exc


def objeto(campos, requeridos=None):
    return {"type": "OBJECT", "properties": campos, "required": list(requeridos or campos)}
