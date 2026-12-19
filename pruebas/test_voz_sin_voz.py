"""R9 (IA-VIVO, escenario_vivo #1): con silencio o ruido el transcriptor inventaba texto («Oye, Pedro, mira… En el
402…», «T-020, 64 % de avance», «Piso 4, pasillo»). Ahora, sin voz medible, no se llama al modelo y la persona recibe
«No alcancé a escuchar…». Las señales de prueba son silencio y ruido hechos con numpy: no hay voz ni TTS. Ninguna
prueba sale a la red: httpx.post se reemplaza por uno que hace fallar la prueba si alguien lo llama."""
import base64
import importlib
import io
import json
import wave
from pathlib import Path

import httpx
import numpy as np
import pytest

from agente import demo
from agente.db import abrir
from ia import audio, contrato, gemini

llamar_mod = importlib.import_module("ia.llamar")
SR = 16000
rng = np.random.default_rng(11)


def wav(x, sr=SR):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def golpes(seg):
    x = rng.normal(size=int(SR * seg)) * 0.005
    for t in np.arange(0.1, seg - 0.2, 0.4):
        i, n = int(t * SR), int(0.15 * SR)
        x[i:i + n] += rng.normal(size=n) * np.exp(-np.arange(n) / (0.02 * SR)) * 0.5
    return x


SIN_VOZ = {
    "silencio_2s": np.zeros(SR * 2),
    "silencio_3s": np.zeros(SR * 3),
    "ruido_suave_3s": rng.normal(size=SR * 3) * 0.01,
    "ruido_blanco_-30dB_3s": rng.normal(size=SR * 3) * 10 ** (-30 / 20),
    "golpes_de_obra_4s": golpes(4),
    "toque_0.4s": np.zeros(int(SR * 0.4)),
}


def zumbido_modulado(seg=2.0, f0=120.0):
    """Señal periódica (armónicos de 120 Hz) que se prende y apaga 4 veces por segundo. NO es voz ni TTS: sirve para
    comprobar que el filtro deja pasar algo con tono y pausas, como lo tiene la voz."""
    t = np.arange(int(SR * seg)) / SR
    tono = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 8))
    envolvente = (np.sin(2 * np.pi * 4 * t) > 0).astype(float)
    return 0.2 * tono * envolvente + rng.normal(size=len(t)) * 0.001


def _pagina(posicion, paquetes, secuencia):
    lacing, cuerpo = b"", b""
    for p in paquetes:
        n = len(p)
        lacing += bytes([255] * (n // 255) + [n % 255])
        cuerpo += p
    return (b"OggS" + b"\x00\x00" + posicion.to_bytes(8, "little") + b"\x01\x00\x00\x00"
            + secuencia.to_bytes(4, "little") + b"\x00\x00\x00\x00" + bytes([len(lacing)]) + lacing + cuerpo)


def ogg_silk(seg, marco):
    """Ogg/Opus con paquetes SILK de banda ancha de 20 ms (TOC 0x48) cuyo primer marco es `marco`."""
    cabeza = b"OpusHead" + bytes([1, 1]) + (312).to_bytes(2, "little") + (16000).to_bytes(4, "little") + b"\x00\x00\x00"
    paginas = [_pagina(0, [cabeza], 0), _pagina(0, [b"OpusTags" + b"\x00" * 8], 1)]
    n = int(seg / 0.02)
    for i in range(0, n, 50):
        k = min(50, n - i)
        paginas.append(_pagina(312 + (i + k) * 960, [b"\x48" + marco] * k, 2 + i // 50))
    return b"".join(paginas)


@pytest.fixture
def activo(monkeypatch, tmp_path):
    """Modelo «encendido» con clave falsa, sin ffmpeg (resultado igual en cualquier equipo) y sin red."""
    monkeypatch.setenv("IA_APAGADA", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa-de-prueba")
    monkeypatch.setenv("AUDIO_FFMPEG", "0")
    monkeypatch.setattr(llamar_mod, "REGISTRO", tmp_path / "registro_ia.csv")
    gemini._SIN_NIVEL.clear()
    return tmp_path / "registro_ia.csv"


def sin_red(*a, **k):
    pytest.fail("no debía llamar al modelo")


def con_texto(texto):
    class R:
        status_code, is_success = 200, True

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": texto}]}}]}
    return R()


# ---------------------------------------------------------------- medir antes de llamar
@pytest.mark.parametrize("nombre", list(SIN_VOZ))
def test_silencio_y_ruido_no_tienen_voz(nombre):
    r = audio.analizar(wav(SIN_VOZ[nombre]), "audio/wav")
    assert r["decision"] == "sin_voz", r


@pytest.mark.parametrize("nombre", list(SIN_VOZ))
def test_sin_voz_no_se_llama_al_modelo(activo, monkeypatch, nombre):
    monkeypatch.setattr(httpx, "post", sin_red)
    from voz.transcribir import transcribir
    assert transcribir(wav(SIN_VOZ[nombre]), "audio/wav") is None
    assert not activo.exists()                         # ni una línea en el registro de llamadas al modelo


def test_una_senal_con_tono_y_pausas_si_pasa():
    r = audio.analizar(wav(zumbido_modulado()), "audio/wav")
    assert r["decision"] == "voz", r


NOTAS = Path(__file__).resolve().parents[2] / "obra_simulada" / "12_Registro_de_terreno" / "03_Notas_de_voz"


@pytest.mark.skipif(not NOTAS.exists(), reason="sin las notas de voz de la obra simulada")
def test_las_notas_de_voz_de_la_obra_simulada_pasan():
    """Calibración: las 97 notas (con ruido moderado a muy fuerte) dan «voz». Aquí, las 12 primeras en WAV."""
    archivos = sorted((NOTAS / "B_evaluacion" / "wav").glob("*.wav"))[:12]
    assert archivos
    for f in archivos:
        assert audio.analizar(f.read_bytes(), "audio/wav")["decision"] == "voz", f.name


def test_ogg_de_whatsapp_en_silencio_sin_ffmpeg(activo):
    """Sin ffmpeg, un Ogg/Opus se mide con la bandera VAD de SILK: un silencio (marcos de 1 byte) no tiene voz."""
    r = audio.analizar(ogg_silk(3.0, b""), "audio/ogg")
    assert r["decision"] == "sin_voz" and r["seg"] == 3.0, r
    con_bandera = audio.analizar(ogg_silk(3.0, b"\xff" + b"\x00" * 30), "audio/ogg")
    assert con_bandera["decision"] == "desconocido"     # VAD encendida: puede ser voz o ruido, que decida el modelo
    assert audio.analizar(ogg_silk(0.4, b"\xff" + b"\x00" * 30), "audio/ogg")["decision"] == "sin_voz"   # un toque


def test_bandera_vad_del_decodificador_de_rango():
    assert audio.bandera_vad(b"\xff" + b"\x00" * 10) == 1
    assert audio.bandera_vad(b"\x00" * 10) == 0


def test_analizar_nunca_lanza():
    for basura in (b"", b"RIFF", b"RIFF\x00\x00\x00\x00WAVEfmt ", b"OggS", b"\x00" * 50, None):
        assert audio.analizar(basura, "audio/ogg")["decision"] in ("sin_voz", "desconocido")


# ---------------------------------------------------------------- la instrucción y la defensa de después
def test_la_instruccion_pide_vacio_y_no_inventar():
    i = llamar_mod.INSTRUCCION_TRANSCRIBIR
    assert "VACIO" in i and "Nunca inventes nombres, cifras, códigos ni recintos" in i
    assert "T-017" not in i                             # un ejemplo de código empujaba a inventar «T-020»


@pytest.mark.parametrize("salida", ["VACIO", "VACÍO.", "vacío", "[silencio]", "(ruido de fondo)", "  ", "..."])
def test_vacio_es_none(activo, monkeypatch, salida):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto(salida))
    assert llamar_mod.llamar("transcribir", audio=wav(zumbido_modulado()), mime="audio/wav") is None


@pytest.mark.parametrize("salida", [
    "Oye, Pedro, mira, te cuento. En el 402, el baño principal, el revestimiento de cerámica está al 100 %.",
    "T-020, 64% de avance."])
def test_sin_voz_medida_un_nombre_o_un_codigo_se_descarta(activo, monkeypatch, salida):
    """Formato que no se puede medir (webm sin ffmpeg): si el modelo trae un nombre o un código, es inventado."""
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto(salida))
    assert llamar_mod.llamar("transcribir", audio=b"\x1aE\xdf\xa3" + b"\x00" * 3000, mime="audio/webm") is None


def test_con_voz_medida_el_nombre_se_quita(activo, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: con_texto("Oye, Pedro, terminamos el baño."))
    assert llamar_mod.llamar("transcribir", audio=wav(zumbido_modulado(3.0)), mime="audio/wav") == \
        "Oye, terminamos el baño."


def test_mas_palabras_de_las_que_caben_es_inventado():
    largo = " ".join(["palabra"] * 30)
    assert contrato.validar_transcripcion(largo, 2.0, "voz") is None
    assert contrato.validar_transcripcion(largo, 8.0, "voz") == largo
    assert contrato.validar_transcripcion("Partimos", 1.2, "voz") == "Partimos"
    assert contrato.validar_transcripcion("la pintura rosa del pilar", 3.0, "desconocido") == "la pintura rosa del pilar"


# ---------------------------------------------------------------- lo que recibe la persona
AUDIO_SIN_VOZ = "No alcancé a escuchar bien tu audio. ¿Me lo repites o me lo escribes?"


@pytest.fixture
def obra(tmp_path, monkeypatch, activo):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "obra.db"))
    for k, v in {"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "123456789012345", "WHATSAPP_APP_SECRET": "s",
                 "WHATSAPP_VERIFY_TOKEN": "v", "TELEFONOS_REALES": "PER-CAP-TAB:56911112222"}.items():
        monkeypatch.setenv(k, v)
    from canal import whatsapp
    monkeypatch.setattr(whatsapp, "_espaciar", lambda destino: None)
    monkeypatch.setattr(whatsapp, "escribiendo", lambda *a, **k: False)
    demo.reiniciar("demo")
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='+56 9 1111 2222' WHERE id='PER-CAP-TAB'")
    return whatsapp


def _ultimos(persona):
    with abrir() as c:
        return [dict(f) for f in c.execute("SELECT direccion, texto FROM mensajes WHERE persona_id=? ORDER BY rowid",
                                           (persona,))]


@pytest.mark.parametrize("cual", ["silencio", "ruido"])
def test_whatsapp_audio_sin_voz_pide_repetir_y_no_anota_nada(obra, monkeypatch, cual):
    whatsapp = obra
    monkeypatch.setattr(httpx, "post", sin_red)
    nota = ogg_silk(3.0, b"") if cual == "silencio" else wav(SIN_VOZ["ruido_suave_3s"])
    monkeypatch.setattr(whatsapp, "descargar_audio", lambda medio, env=None: (nota, "audio/ogg"))
    antes = _ultimos("PER-CAP-TAB")
    whatsapp.procesar({"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"id": f"wamid.SINVOZ{cual}", "from": "56911112222", "type": "audio", "audio": {"id": "9", "voice": True}}]}}]}]})
    nuevos = _ultimos("PER-CAP-TAB")[len(antes):]
    assert [m["direccion"] for m in nuevos] == ["saliente"]
    assert nuevos[0]["texto"].endswith(AUDIO_SIN_VOZ)          # con el saludo de la primera vez del día


def test_api_voz_plan_b_con_silencio_no_llama_al_modelo(obra, monkeypatch):
    from starlette.testclient import TestClient
    from agente import servidor
    monkeypatch.setattr(httpx, "post", sin_red)
    servidor._CACHE.update(huella=None, vista=None, t=0.0)
    cliente = TestClient(servidor.crear_app())
    cuerpo = {"persona": "PER-CAP-TAB", "audio": base64.b64encode(wav(np.zeros(SR * 2))).decode(), "mime": "audio/wav",
              "seg": 2}
    r = cliente.post("/api/voz", json=cuerpo, headers={"x-cancha": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["resultado"]["transcripcion"] is None
    salientes = [m["texto"] for m in _ultimos("PER-CAP-TAB") if m["direccion"] == "saliente"]
    assert salientes and "No alcancé a escuchar" in salientes[-1]          # hoy la del entrante vacío (CONVERSACION)
    assert "Pedro" not in json.dumps(_ultimos("PER-CAP-TAB"), ensure_ascii=False)
