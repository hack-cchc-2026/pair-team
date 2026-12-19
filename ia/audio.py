"""¿Hay voz en el audio? Se mira ANTES de mandar un audio al modelo (R9, escenario_vivo #1: con silencio o ruido el
transcriptor inventaba texto, hasta un nombre propio). Sin dependencias nuevas:
- WAV/PCM (el plan B del micrófono manda WAV 16 kHz): energía por tramos de 20 ms y periodicidad (la voz tiene tono,
  el silencio y el ruido no). Con numpy, que ya está en requirements.
- Ogg/Opus (las notas de voz de WhatsApp) y otros formatos: si hay ffmpeg en el equipo (PATH o FFMPEG=ruta), se
  decodifica a PCM 16 kHz y se mide igual que un WAV (0,1–0,4 s, medido). Sin ffmpeg: la duración (posición de muestra) y la
  bandera de actividad de voz (VAD) que el codificador SILK escribe al comienzo de cada paquete (RFC 6716 §4.2.3).
  Esa bandera detecta el silencio, pero no el ruido (SILK marca el ruido blanco como voz): ahí quedan la instrucción
  del modelo («VACIO») y los filtros de después.
- Formato que no se puede medir: «desconocido». Se transcribe y quedan la instrucción y los filtros de después.
AUDIO_FFMPEG=0 apaga el uso de ffmpeg.

    from ia.audio import analizar
    a = analizar(audio, "audio/wav")
    a["decision"]     # "voz" | "sin_voz" | "desconocido"
    a["seg"], a["voz_seg"], a["motivo"]
"""
import os
import shutil
import struct
import subprocess

try:
    import numpy as np
except Exception:  # pragma: no cover - numpy está en requirements; sin él, WAV queda «desconocido»
    np = None

MIN_SEG = 0.6            # menos que esto no es una nota de voz (un toque sin querer)
MIN_VOZ_SEG = 0.35       # voz si hay al menos 0,35 s con voz (tramos con energía sobre el fondo y con tono)…
MIN_VOZ_CORTA = 0.15     # …o, en una nota corta, 0,15 s que sean al menos el 8 % de la nota («Partimos»)
MIN_FRACCION = 0.08
MARCO_S = 0.02
VENTANA_S = 0.04         # para medir el tono: alcanza para dos periodos de una voz grave (70 Hz)
SOBRE_FONDO_DB = 8.0     # un tramo cuenta si sube al menos esto sobre el fondo (percentil 10)
MINIMO_DB = -55.0        # y si está sobre este nivel absoluto (dBFS)
TONO_MIN = 0.45          # autocorrelación normalizada mínima en el rango de la voz (70–400 Hz)
OPUS_VOZ_MIN = 0.3       # Ogg/Opus: segundos con la bandera VAD encendida


def _resultado(decision, motivo, seg=0.0, voz_seg=0.0, formato=""):
    return {"decision": decision, "motivo": motivo, "seg": round(float(seg), 2), "voz_seg": round(float(voz_seg), 2),
            "formato": formato}


def analizar(audio, mime="audio/ogg"):
    """Nunca lanza. Ante la duda, «desconocido» (se transcribe): solo dice «sin_voz» cuando lo puede medir."""
    try:
        datos = bytes(audio or b"")
        if not datos:
            return _resultado("sin_voz", "audio vacío")
        if datos[:4] == b"RIFF" and datos[8:12] == b"WAVE":
            r = _analizar_wav(datos)
            if r["decision"] != "desconocido":
                return r
        ogg = datos[:4] == b"OggS"
        pcm = decodificar(datos)
        if pcm is not None:
            return _decidir_pcm(*pcm, formato="ogg" if ogg else "otro", via="ffmpeg")
        if ogg:
            return _analizar_ogg(datos)
        return _resultado("desconocido", f"formato {str(mime or '').split(';')[0] or 'sin tipo'} no medible",
                          formato="otro")
    except Exception as exc:  # el análisis nunca puede tumbar una nota de voz
        return _resultado("desconocido", f"no se pudo medir ({type(exc).__name__})")


# ---------------------------------------------------------------- WAV
def leer_wav(datos):
    """(muestras float en [-1, 1] mono, frecuencia) o None. PCM 8/16/24/32 bits y float 32/64, con o sin EXTENSIBLE."""
    if np is None:
        return None
    i, fmt, pcm = 12, None, None
    while i + 8 <= len(datos):
        cid = datos[i:i + 4]
        n = int.from_bytes(datos[i + 4:i + 8], "little")
        if cid == b"data":
            pcm = datos[i + 8:] if n in (0, 0xFFFFFFFF) or i + 8 + n > len(datos) else datos[i + 8:i + 8 + n]
            break
        if cid == b"fmt ":
            fmt = datos[i + 8:i + 8 + n]
        i += 8 + n + (n & 1)
    if not fmt or pcm is None or len(fmt) < 16:
        return None
    formato, canales, sr, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if formato == 0xFFFE and len(fmt) >= 26:
        formato = int.from_bytes(fmt[24:26], "little")
    canales = max(1, canales)
    ancho = bits // 8
    if not sr or ancho not in (1, 2, 3, 4, 8):
        return None
    pcm = pcm[:len(pcm) - len(pcm) % (ancho * canales)]
    if formato == 1 and ancho == 1:
        x = (np.frombuffer(pcm, np.uint8).astype(np.float32) - 128.0) / 128.0
    elif formato == 1 and ancho == 2:
        x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768.0
    elif formato == 1 and ancho == 3:
        b = np.frombuffer(pcm, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (np.where(v >= 1 << 23, v - (1 << 24), v)).astype(np.float32) / float(1 << 23)
    elif formato == 1 and ancho == 4:
        x = np.frombuffer(pcm, "<i4").astype(np.float32) / float(1 << 31)
    elif formato == 3 and ancho in (4, 8):
        x = np.frombuffer(pcm, "<f4" if ancho == 4 else "<f8").astype(np.float32)
    else:
        return None
    if canales > 1:
        x = x.reshape(-1, canales).mean(axis=1)
    return np.nan_to_num(x), int(sr)


def medir_pcm(x, sr):
    """(seg, voz_seg, fondo_db, alto_db) de muestras mono en [-1, 1]."""
    seg = len(x) / float(sr)
    hop = max(1, int(sr * MARCO_S))
    n = len(x) // hop
    if n < 3:
        return seg, 0.0, -120.0, -120.0
    marcos = x[:n * hop].reshape(n, hop).astype(np.float64)
    marcos = marcos - marcos.mean(axis=1, keepdims=True)
    db = 10.0 * np.log10((marcos ** 2).mean(axis=1) + 1e-12)
    fondo, alto = float(np.percentile(db, 10)), float(np.percentile(db, 95))
    activos = np.nonzero((db > fondo + SOBRE_FONDO_DB) & (db > MINIMO_DB))[0]
    if not len(activos):
        return seg, 0.0, fondo, alto
    # tono: autocorrelación normalizada de una ventana de 40 ms en el rango de la voz (70–400 Hz)
    largo = max(hop, int(sr * VENTANA_S))
    lag_min, lag_max = max(2, int(sr / 400)), min(largo - 2, int(sr / 70))
    xp = np.concatenate([np.asarray(x, np.float64), np.zeros(largo + 1)])
    inicio = np.clip(activos * hop + hop // 2 - largo // 2, 0, max(0, len(x) - largo))
    v = np.stack([xp[s:s + largo + 1] for s in inicio])
    v = v[:, 1:] - 0.95 * v[:, :-1]          # preénfasis: el ruido grave (rosa, marrón) deja de parecer periódico
    v = (v - v.mean(axis=1, keepdims=True)) * np.hanning(largo)
    nfft = 1 << int(np.ceil(np.log2(2 * largo)))
    esp = np.fft.rfft(v, nfft, axis=1)
    ac = np.fft.irfft(esp * np.conj(esp), nfft, axis=1)[:, :largo]
    norma = np.hanning(largo)
    ac_ventana = np.correlate(norma, norma, "full")[largo - 1:]        # corrige el sesgo de la ventana
    ac = ac / np.maximum(ac_ventana, 1e-9)
    r = ac / np.maximum(ac[:, :1], 1e-12)
    centro = r[:, lag_min:lag_max + 1]
    pico = (centro >= r[:, lag_min - 1:lag_max]) & (centro >= r[:, lag_min + 1:lag_max + 2])   # un pico, no la caída
    tono = np.where(pico, centro, -1.0).max(axis=1)
    voz_seg = float((tono >= TONO_MIN).sum()) * hop / sr
    return seg, voz_seg, fondo, alto


def _analizar_wav(datos):
    leido = leer_wav(datos)
    if leido is None:
        return _resultado("desconocido", "WAV que no sé leer", formato="wav")
    return _decidir_pcm(*leido, formato="wav")


def _decidir_pcm(x, sr, formato, via=""):
    seg, voz_seg, fondo, alto = medir_pcm(x, sr)
    extra = f", {via}" if via else ""
    if seg < MIN_SEG:
        return _resultado("sin_voz", f"dura {seg:.1f} s{extra}", seg, voz_seg, formato)
    if not hay_voz(seg, voz_seg):
        return _resultado("sin_voz", f"sin voz: {voz_seg:.2f} s con voz (fondo {fondo:.0f} dBFS, alto {alto:.0f} dBFS)"
                                     f"{extra}", seg, voz_seg, formato)
    return _resultado("voz", f"{voz_seg:.1f} s con voz{extra}", seg, voz_seg, formato)


def hay_voz(seg, voz_seg):
    """Calibrado (R9) con las 97 notas de la obra simulada en WAV y Ogg (todas pasan, la peor con 0,48 s) y con
    silencio, ruido blanco, rosa, marrón, zumbido, motor, golpes y un tono, sin voz (ninguno pasa; el peor, 0,30 s)."""
    return voz_seg >= MIN_VOZ_SEG or (voz_seg >= MIN_VOZ_CORTA and seg > 0 and voz_seg / seg >= MIN_FRACCION)


def _ruta_ffmpeg():
    if os.environ.get("AUDIO_FFMPEG", "1") == "0":
        return None
    return os.environ.get("FFMPEG") or shutil.which("ffmpeg")


def decodificar(datos, limite_s=4.0):
    """(muestras mono 16 kHz en [-1, 1], 16000) con ffmpeg, o None (sin ffmpeg, sin numpy, falla o tarda)."""
    ruta = _ruta_ffmpeg()
    if not ruta or np is None:
        return None
    try:
        p = subprocess.run([ruta, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar",
                            "16000", "-f", "s16le", "pipe:1"], input=datos, capture_output=True, timeout=limite_s,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
    except Exception:
        return None
    if p.returncode != 0 or len(p.stdout) < 2:
        return None
    return np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], "<i2").astype(np.float32) / 32768.0, 16000


# ---------------------------------------------------------------- Ogg/Opus
def paquetes_ogg(datos):
    """(paquetes, última posición de muestra) de un Ogg con un solo flujo."""
    paquetes, actual, i, granulo = [], b"", 0, 0
    while i + 27 <= len(datos) and datos[i:i + 4] == b"OggS":
        n = datos[i + 26]
        tabla = datos[i + 27:i + 27 + n]
        j = i + 27 + n
        pos = int.from_bytes(datos[i + 6:i + 14], "little")
        for largo in tabla:
            actual += datos[j:j + largo]
            j += largo
            if largo < 255:
                paquetes.append(actual)
                actual = b""
        if pos != 0xFFFFFFFFFFFFFFFF:
            granulo = max(granulo, pos)
        i = j
    return paquetes, granulo


_MS_SILK, _MS_HIBRIDO, _MS_CELT = (10, 20, 40, 60), (10, 20), (2.5, 5, 10, 20)


def _modo_y_ms(toc):
    config = toc >> 3
    if config < 12:
        return "silk", _MS_SILK[config % 4]
    if config < 16:
        return "hibrido", _MS_HIBRIDO[config % 2]
    return "celt", _MS_CELT[config % 4]


def _primer_marco(p):
    """Bytes del primer marco Opus de un paquete (RFC 6716 §3.2), o b"" si no se puede."""
    c = p[0] & 3
    if c == 0:
        return p[1:], 1
    if c == 1:
        return p[1:1 + (len(p) - 1) // 2], 2
    if c == 2:
        if len(p) < 2:
            return b"", 2
        if p[1] < 252:
            return p[2:2 + p[1]], 2
        return (p[3:3 + p[1] + 4 * p[2]], 2) if len(p) > 2 else (b"", 2)
    if len(p) < 2:
        return b"", 0
    m = p[1] & 0x3F
    off, relleno = 2, 0
    if p[1] & 0x40:
        while off < len(p):
            b = p[off]
            off += 1
            relleno += 254 if b == 255 else b
            if b != 255:
                break
    if not p[1] & 0x80:                                    # CBR: marcos del mismo tamaño
        return p[off:off + max(0, (len(p) - off - relleno) // max(1, m))], m
    largos = []
    for _ in range(max(0, m - 1)):
        if off >= len(p):
            return b"", m
        if p[off] < 252:
            largos.append(p[off])
            off += 1
        else:
            largos.append(p[off] + 4 * (p[off + 1] if off + 1 < len(p) else 0))
            off += 2
    return p[off:off + (largos[0] if largos else len(p) - off - relleno)], m


def bandera_vad(marco):
    """La primera bandera VAD de un marco SILK: el primer bit del decodificador de rango (ec_dec_bit_logp(·, 1))."""
    pos = 0

    def leer():
        nonlocal pos
        b = marco[pos] if pos < len(marco) else 0
        pos += 1
        return b
    rng = 128
    rem = leer()
    val = rng - 1 - (rem >> 1)
    while rng <= 1 << 23:
        rng <<= 8
        sym = rem
        rem = leer()
        sym = ((sym << 8) | rem) >> 1
        val = ((val << 8) + (255 & ~sym)) & ((1 << 31) - 1)
    return 1 if val < (rng >> 1) else 0


def medir_opus(datos):
    """(seg, voz_seg, fraccion_silk, paquetes_de_audio)."""
    paquetes, granulo = paquetes_ogg(datos)
    pre = 0
    audio = []
    for p in paquetes:
        if p[:8] == b"OpusHead":
            pre = int.from_bytes(p[10:12], "little") if len(p) >= 12 else 0
        elif p[:8] != b"OpusTags" and p:
            audio.append(p)
    seg = max(0.0, (granulo - pre) / 48000.0)
    voz_ms, silk, total_ms = 0.0, 0, 0.0
    for p in audio:
        modo, ms = _modo_y_ms(p[0])
        marco, cuantos = _primer_marco(p)
        total_ms += ms * max(1, cuantos)
        if modo == "celt":
            continue
        silk += 1
        if len(marco) > 2 and bandera_vad(marco):           # 1–2 bytes es transmisión discontinua (silencio)
            voz_ms += ms * max(1, cuantos)
    if not seg and total_ms:
        seg = total_ms / 1000.0
    return seg, voz_ms / 1000.0, (silk / len(audio)) if audio else 0.0, len(audio)


def _analizar_ogg(datos):
    seg, voz_seg, fraccion_silk, n = medir_opus(datos)
    if not n:                          # Ogg que no sé leer: que lo intente el modelo (con «VACIO» y los filtros)
        return _resultado("desconocido", "Ogg sin paquetes que yo sepa leer", formato="ogg")
    if seg and seg < MIN_SEG:
        return _resultado("sin_voz", f"dura {seg:.1f} s", seg, voz_seg, "ogg")
    if fraccion_silk < 0.8:
        return _resultado("desconocido", "Opus sin modo de voz (SILK): no leo la bandera VAD", seg, 0.0, "ogg")
    if voz_seg < OPUS_VOZ_MIN:
        return _resultado("sin_voz", f"sin voz: {voz_seg:.2f} s con la bandera VAD", seg, voz_seg, "ogg")
    # la bandera VAD de SILK también se enciende con ruido blanco: sin ffmpeg no se distingue voz de ruido
    return _resultado("desconocido", f"bandera VAD encendida {voz_seg:.1f} s (sin ffmpeg no distingo voz de ruido)",
                      seg, voz_seg, "ogg")
