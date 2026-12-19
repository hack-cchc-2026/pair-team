# Testigo de Obra

**PAIR Team** | Hack CChC 2026 | Track 2, Agentes para la obra

El capataz reporta su avance por una nota de voz de WhatsApp. El agente lo compara con el plan semanal y con las imágenes de un recorrido 360°, y entrega a cada rol lo que necesita: tareas y seguimiento de bloqueos al capataz, desviaciones priorizadas al supervisor y el avance verificado a la oficina técnica. El agente no aprueba pagos ni cambia el plan.

## El problema

El avance se levanta dos veces porque nadie confía en el primer reporte: el capataz sabe cuánto avanzó y la oficina técnica lo vuelve a verificar antes de informar y de pagar. Las desviaciones se conocen cuando el día ya se perdió, y los recorridos 360° que algunas obras ya contratan solo se usan para mirar.

El enfoque nace de la mentoría con Gustavo Palma (Echeverría Izquierdo). La cámara sola no mide terminaciones, así que el avance lo declara el capataz y la imagen solo confirma lo que se puede ver. Además, el capataz solo lo usará si recibe algo a cambio.

## Cómo funciona

1. **Inicio de jornada.** El agente envía a cada capataz su checklist con la especificación técnica de cada tarea.
2. **Reporte.** El capataz manda una nota de voz o un texto. Gemini la transcribe y extrae tarea, avance declarado y causa del atraso. Si falta material, el agente abre un **bloqueo**, avisa a bodega y vuelve a preguntar hasta que alguien escribe `liberar N`.
3. **Verificación.** Con el recorrido 360° del día, Gemini describe el estado físico del recinto sin conocer lo declarado. Una función aparte compara ambos y deja la partida en uno de tres estados: *verificada*, *con diferencia* o *no verificable por imagen*.
4. **Supervisor.** Recibe por WhatsApp un informe que se actualiza con cada reporte y se cierra al final del día. Cada tarea se contrasta en tres fuentes (programa, declaración del capataz y registro 360°) con un veredicto: *conforme*, *avance inferior al programa*, *discrepancia declarado / observado*, *cumplimiento sin verificación visual*, *evidencia pendiente* o *sin reporte*. El informe incluye el PPC declarado y el verificado. Al día siguiente recibe un resumen de las desviaciones ordenadas por impacto en las tareas que dependen de ellas.
5. **Oficina técnica.** Recibe el estado de pago: partida, declarado, verificado, evidencia y motivo, acumulado hasta el corte. Se prepara el viernes al cierre y también puede descargarse en CSV.

La pintura queda siempre como *no verificable por imagen* por regla, aunque el modelo sugiera un número de manos. Las correcciones humanas (oficina técnica o jefe) quedan registradas con su motivo y prevalecen sobre cualquier nueva lectura del modelo.

## Las cinco preguntas del jurado

| Pregunta | Respuesta |
|---|---|
| Quién es su dueño | La oficina técnica. En terreno lo usan capataces y subcontratistas. |
| Cuándo actúa | Al inicio de la jornada, con cada reporte, al llegar un recorrido 360°, al cierre del día y al cierre de la semana. |
| Hasta dónde llega solo | Registra avance, clasifica causas, alerta y hace seguimiento. No cambia el plan ni aprueba pagos. |
| Cómo se corrige | El jefe de obra o la oficina técnica confirman o corrigen cada resultado en el visor. Queda el historial. |
| Qué necesita en una empresa real | Plan semanal, itemizado, planta por recintos, un canal de mensajería y un recorrido 360° periódico. |

## Probar en local

Requiere Python 3.12 y `venv`. Desde la raíz del repositorio:

```bash
bash whatsapp.sh simular
```

La primera ejecución instala las dependencias y genera las muestras en `.local/`. No necesita claves ni envía mensajes. En el dormitorio 302 se reporta el tabique terminado, pero la captura 0005 muestra solo la estructura.

Para revisar el recorrido y la evidencia, ejecuta `bash iniciar.sh` y abre [el visor](http://127.0.0.1:8765).

El informe oficial de la jornada, listo para imprimir o guardar como PDF, está en `http://127.0.0.1:8765/informe?dia=2` y en el botón «Informe oficial» del visor.

Pruebas automatizadas:

```bash
.venv/bin/python -m pytest -q
```

## Conectar WhatsApp

Copia `.env.example` a `.env` y completa `GEMINI_API_KEY`. Para analizar también las muestras con Gemini, usa `ANALIZAR_MUESTRAS=1`.

1. `bash whatsapp.sh configurar` con los datos de Meta y los teléfonos del capataz y del supervisor. `bash whatsapp.sh verificar` comprueba el acceso.
2. Deja `bash whatsapp.sh iniciar` y `bash whatsapp.sh tunel` en terminales separadas.
3. En Meta, configura el webhook con la URL del túnel y el token de `bash whatsapp.sh webhook`. Suscribe el campo `messages`.
4. Cada teléfono envía «Hola» al número de prueba. WhatsApp solo permite escribir libremente dentro de las 24 horas siguientes al último mensaje del usuario. El capataz ya puede enviar su audio.

El token de prueba y el túnel son temporales. Al cambiar el túnel hay que actualizar el webhook en Meta. Las credenciales viven en `.env` y `.env.whatsapp`, ambos fuera de Git.

## Recorrido 360° y Blender

El edificio es sintético. Se modela el piso 3 en Blender y se recorre con una cámara panorámica en dos días de obra. [El exportador](herramientas/exportar_blender.py) deja una carpeta con las imágenes, sus posiciones y el manifiesto `visita.json`. El agente importa la carpeta cuando aparece ese archivo en `.local/whatsapp-obra/entrada/`. Para usar Blender en vez de las muestras, pon `WHATSAPP_MUESTRAS=0` en `.env.whatsapp` y reinicia el agente.

La ubicación sobre la planta se rotula según su origen: «Posiciones de Blender» o «SfM alineado». [El módulo SfM](obra/sfm.py) usa COLMAP, que es opcional y no está en `requirements.txt`.

## Medir la verificación

[`herramientas/evaluar.py`](herramientas/evaluar.py) compara el resultado visual con la tabla de verdad de [`pruebas/verdad.json`](pruebas/verdad.json), que nunca se envía al modelo.

```bash
.venv/bin/python -m herramientas.evaluar --visita RUTA/visita.json
.venv/bin/python -m herramientas.evaluar --visita RUTA/visita.json --intercambiar
```

Con Gemini en vivo informa los aciertos por caso y el tiempo por análisis. El control `--intercambiar` cambia entre sí las capturas de dos recintos, y el resultado debe seguir a la evidencia.

## Arquitectura

| Pieza | Archivo |
|---|---|
| Plan, itemizado, planta y modelos de datos | `datos/`, `obra/plan.py` |
| Estado y reglas del agente, en SQLite con transacciones | `obra/agente.py`, `obra/base.py` |
| Extracción de voz y observación visual con Gemini | `obra/gemini.py`, `obra/reportes.py` |
| Vistas en perspectiva y comparación declarado contra observado | `obra/vision.py` |
| Contraste de las tres fuentes, PPC, desviaciones priorizadas e informe de texto | `obra/supervision.py` |
| Informe de avance diario imprimible | `obra/documento.py` |
| Canal WhatsApp Cloud API: webhook firmado, envío y reintentos | `obra/whatsapp.py`, `obra/meta.py` |
| Reloj de obra y canal alternativo de Telegram | `obra/canal.py` |
| Importación de recorridos y ubicación SfM | `obra/recorrido.py`, `obra/inspector.py`, `obra/sfm.py` |
| API y visor web | `obra/api.py`, `web/` |

Decisiones:

- **El modelo describe y el programa decide.** Gemini solo ve las imágenes y devuelve el estado físico. La comparación con lo declarado y las reglas de la obra son código determinista y reproducible.
- **Cada evento se procesa una sola vez.** Los reportes, los avisos y los recordatorios llevan una clave única, de modo que un reintento no duplica un bloqueo ni un mensaje.
- **Nada depende de la conexión en tiempo real.** La nota se procesa cuando llega y el recorrido se importa después. El resultado se actualiza al completarse ambos.
- **WhatsApp y visor.** Nada esencial requiere abrir el visor, que sirve para consultar la evidencia y corregir.

## Estado de lo construido

| Parte | Estado |
|---|---|
| Voz por WhatsApp, extracción con Gemini y bloqueos | Probado con WhatsApp real y Gemini real el 19 de diciembre. |
| Informe al supervisor por WhatsApp | Probado con WhatsApp real. |
| Verificación visual | Probada sobre muestras sintéticas. Pendiente con el recorrido de Blender. |
| Recorrido de Blender y SfM | Importación y alineación implementadas. Pendiente probar con el proyecto real. |
| Resumen matutino y estado de pago | Implementados. Se disparan por reloj o desde el visor. |
| Plantillas de WhatsApp para iniciar conversaciones | Opcionales. No configuradas. |

Las muestras de `.local/muestras` son imágenes geométricas generadas por [`herramientas/muestras.py`](herramientas/muestras.py) para ensayar sin Blender. No son resultados de una obra.

## Herramientas y trabajo previo

- **Lenguaje y servidor:** Python 3.12, FastAPI, Uvicorn, Pydantic, httpx, NumPy y Pillow.
- **Datos:** SQLite en modo WAL y archivos locales.
- **Modelos:** Gemini por API REST, `gemini-3.8-flash` para voz y `gemini-3.1-pro-preview` para visión. Ambos son configurables en `.env`.
- **Mensajería:** WhatsApp Cloud API de Meta. Túnel temporal con Cloudflare para exponer el webhook.
- **Simulación:** Blender con Cycles. Reconstrucción opcional con COLMAP.
- **Interfaz:** HTML, CSS y JavaScript nativos, con visor panorámico propio.

El código de este repositorio se escribió durante la Hack con asistencia de IA. No reutiliza el desarrollo 360 de PAIR.cl. Las texturas y modelos de terceros que se agreguen deberán declararse aquí con su origen y licencia.
