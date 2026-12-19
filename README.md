# Cancha Lista

**La obra de mañana, lista hoy.**

**PAIR Team** | Hack CChC 2026 | Track 2, Agentes para la obra

Cancha Lista es un agente que vive en el WhatsApp de la obra y trabaja para el jefe de terreno. La tarde anterior revisa qué necesita cada tarea de mañana, le pregunta a quien corresponde y deja cada frente **liberado** o **bloqueado**. Si un frente queda bloqueado, propone una tarea de reserva para que la cuadrilla no pierda el día. Durante la jornada recibe el avance del capataz por nota de voz. Cuando una tarea declarada terminada tiene otra que depende de ella mañana, la contrasta con una imagen.

El agente propone y las personas deciden. No cambia el plan, no reasigna cuadrillas y no aprueba pagos.

## El problema

Una cuadrilla llega en la mañana y no puede partir porque falta la tarea previa, el material, el equipo, la confirmación del subcontrato o el protocolo. Se descubre cuando el día ya se perdió.

En los edificios en altura de Chile, la desviación promedio de plazo es de 15,9 % (Índice de Productividad en la Construcción, IPLC 2025, CChC y CDT, sobre 74 edificios).

El jefe de terreno se entera tarde y tiene muchos problemas a la vez, sin un orden. Pasa el día persiguiendo confirmaciones por teléfono. El capataz sabe cuánto avanzó, pero reportar no le devuelve nada, así que reporta poco y tarde.

En la mentoría del evento, un gerente de una constructora grande insistió en dos ideas que guían el diseño:

- detectar la desviación antes de que termine el día;
- que cada persona que usa el agente reciba algo a cambio.

## Qué recibe cada uno

| Rol | Qué recibe |
|---|---|
| **Capataz** | Sabe la tarde anterior si mañana parte, con una tarea de reserva si no. Recibe la especificación de lo que le toca. Reporta hablando, sin instalar nada. |
| **Jefe de terreno** (dueño del agente) | Se entera el mismo día y recibe una lista corta, ordenada por impacto. Deja de perseguir confirmaciones por teléfono. |
| **Bodega** | Sabe hoy qué piden las tareas de mañana, con preguntas concretas en vez de urgencias. |
| **Oficina técnica** | Tiene lo declarado con hora y estado, y sabe dónde ir a medir. |
| **Empresa** | Pierde menos horas de cuadrilla detenida y guarda un registro de causas para aprender. |

## Cómo funciona: un día de obra

1. **La tarde anterior.** Para cada tarea de mañana, el agente revisa su *receta*: tarea previa, material, cuadrilla, equipo, subcontrato y protocolo. Lo que no puede confirmar con los datos lo pregunta por WhatsApp a quien corresponde: bodega, subcontrato o capataz. Con las respuestas marca la tarea como liberada o bloqueada, y si está bloqueada propone una reserva.
2. **Durante el día.** El capataz manda una nota de voz. El agente la convierte en un reporte y se lo lee de vuelta para que lo confirme o lo corrija. Si falta algo, tipifica la causa (mano de obra, equipos, materiales o subcontrato), abre un bloqueo, avisa al responsable y vuelve a preguntar hasta que alguien lo libera.
3. **Una imagen solo cuando importa.** Si una tarea declarada terminada tiene una sucesora mañana, el agente la contrasta con una imagen del recinto. El modelo describe lo que ve sin conocer lo declarado, y una función aparte compara ambas cosas. El resultado es uno de tres estados: *verificada*, *con diferencia* o *no verificable por imagen*. Ante una diferencia, el agente le pregunta primero al capataz con dos botones. Nunca lo acusa.
4. **Para el jefe de terreno.** Recibe una lista corta de lo que viene, ordenada por el impacto en las tareas que dependen de cada problema.
5. **Al cierre de la semana.** El diseño prevé que el agente entregue el porcentaje del plan cumplido (PPC), declarado y verificado, y las causas de incumplimiento, con un recorrido 360° periódico como registro. Esta parte todavía no está construida en esta entrega.

## Las cinco preguntas del jurado

| Pregunta | Respuesta |
|---|---|
| ¿Quién es su dueño? | El jefe de terreno, con el patrocinio del jefe de obra. En terreno lo usan capataces, bodega y subcontratos. |
| ¿Cuándo actúa? | La tarde anterior, con cada reporte, al llegar una imagen, al cierre del día y al cierre de la semana. |
| ¿Hasta dónde llega solo? | Pregunta, registra, tipifica causas, alerta, persigue lo pendiente y propone reservas. No cambia el plan, no reasigna cuadrillas y no aprueba pagos. |
| ¿Cómo se corrige? | Las personas confirman o corrigen cada resultado en WhatsApp. El capataz tiene derecho a réplica. La corrección humana queda en el historial y prevalece sobre cualquier nueva lectura del modelo. |
| ¿Qué necesita en una empresa real? | Plan semanal con dependencias, itemizado, planta por recintos, los contactos de cada rol y WhatsApp Business. El recorrido 360° es opcional. |

## Principios

- **El modelo entiende y redacta; el código decide y calcula.** Gemini transcribe, extrae y describe imágenes. Las reglas de la obra, la comparación con lo declarado y el orden por impacto son código determinista y reproducible.
- **Las personas deciden.** El agente propone. Ninguna decisión del modelo se aplica sin una regla o una confirmación humana.
- **Cada evento se procesa una sola vez.** Los reportes, avisos y recordatorios llevan una clave única, así que un reintento no duplica un bloqueo ni un mensaje.
- **Todo pasa por WhatsApp.** La vista web sirve para ver el estado y mover la demo, pero nada esencial obliga a abrirla.

<!-- EQUIPO: actualizar esta tabla el domingo a las 08:00, solo con lo que funciona de verdad. Borrar este comentario. -->
## Estado de lo construido

| Parte | Estado |
|---|---|
| Revisión de la tarde anterior: seis chequeos por tarea de mañana, restricciones, tarea de reserva y lista priorizada | Construida. `python evaluar.py --correr` encuentra los 10 problemas sembrados y el de la verificación (PS-11), con 0 falsas alarmas. |
| Seguimiento: pregunta agrupada, recordatorio a los 30 min, escalamiento a los 60 min, derecho a réplica de 30 min | Construido y probado con reloj simulado. |
| Batería de 81 escenarios | 67 pasan. Los otros 14 necesitan WhatsApp real, una falla inyectada o una orden del operador: no se ejecutan aquí y no se cuentan como aprobados. |
| Voz por WhatsApp, extracción y bloqueos con seguimiento | El agente anterior se probó con WhatsApp y Gemini reales el 19 de diciembre. El canal nuevo (`canal/`) está probado con mensajes simulados y con Gemini real en llamadas sueltas; la prueba con teléfonos reales sobre el canal nuevo está pendiente. |
| Verificación con imagen: verificada, con diferencia o no verificable | Los resultados de la demo son guardados sobre imágenes ficticias. La llamada al modelo con recortes está probada con un modelo simulado; falta medirla con las capturas del modelo 3D (`vision/medir.py`). |
| Resumen matutino, informe diario imprimible, PPC semanal y estado de pago en CSV | No incluidos. Estaban en un prototipo anterior (obra «Los Olmos») que se retiró de este repositorio; siguen en el historial de Git. |
| Plantillas de WhatsApp para iniciar conversaciones | Solo `hello_world`, para abrir la ventana de 24 horas. |

## La obra simulada

Todo es ficticio: la obra, las empresas y las personas. El Edificio Mirador es un edificio habitacional de 5 pisos y 10 departamentos, en terminaciones. Tiene 42 tareas en el plan y 10 problemas sembrados con su respuesta correcta conocida. Su esquema y su semilla son [`schema.sql`](schema.sql) y [`seed.sql`](seed.sql); la batería de 81 escenarios está en [`pruebas/escenarios_en_vivo`](pruebas/escenarios_en_vivo/LEEME.md).

Las personas simuladas (bodega, subcontratos y capataces sin teléfono) contestan desde [`datos/respuestas_simuladas.csv`](datos/respuestas_simuladas.csv). Esas respuestas son inventadas para la demo. Solo los teléfonos registrados en `TELEFONOS_REALES` reciben WhatsApp de verdad; a los demás el agente les escribe en la bandeja.

Alrededor de esa base se generó la documentación de una obra real: contrato, planos, programa y Last Planner, costos, subcontratos, bodega, calidad, prevención, libro de obra, partes diarios, fotos y notas de voz. Pesa cerca de 1 GB. En el repositorio van los generadores que la recrean, su índice y una muestra.

## Probar en local

Requiere Python 3.12 y `venv`. No necesita claves, internet ni teléfonos. Desde la raíz del repositorio:

```bash
bash cancha.sh demo        # crea la obra: martes 15 de diciembre, 12:35 simulado
bash cancha.sh vista       # vista y mando de la demo en http://127.0.0.1:8770
```

En la vista se avanza el reloj y se escribe como cualquier persona de la obra. Lo mismo, por línea de comandos:

```bash
python -m agente.demo avanzar 12:40
python -m agente.demo entrante PER-CAP-TAB "Terminamos los tabiques del 301 y del 302."
python -m agente.demo avanzar 18:00     # revisión de la tarde anterior y verificación con imagen
python -m agente.demo bandeja           # todos los mensajes
python -m agente.demo stock MAT-PASTA 60   # cambio en vivo: bodega repone y el agente vuelve a revisar
```

Para medir al agente y correr las pruebas:

```bash
python evaluar.py --correr             # marcador contra los problemas sembrados
bash cancha.sh escenarios              # la batería de 81 escenarios
.venv/bin/python -m pytest -q          # pruebas automáticas
```

## Conectar WhatsApp

Copia `.env.example` a `.env` y completa lo que uses. Las claves viven solo en `.env` (o en `.env.whatsapp`), ambos fuera de Git.

1. En `.env`: `GEMINI_API_KEY`, las variables `WHATSAPP_*` de la app de Meta (token permanente de un usuario del sistema, no el temporal) y `TELEFONOS_REALES=PER-CAP-TAB:569...,PER-BOD:569...` con los teléfonos de prueba (máximo 5).
2. `bash cancha.sh whatsapp verificar` comprueba el token y el número. `bash cancha.sh whatsapp apertura` envía la plantilla `hello_world` a cada teléfono registrado.
3. `bash cancha.sh whatsapp` levanta el webhook en el puerto 8766. Para exponerlo, `bash cancha.sh tunel` (túnel de Cloudflare solo hacia el webhook; con `CLOUDFLARE_TUNEL_TOKEN` en `.env` usa un dominio fijo, que es lo que conviene para la final). En Meta, configura el webhook con la URL del túnel y `WHATSAPP_VERIFY_TOKEN`, y suscribe el campo `messages`.
4. Cada teléfono escribe «hola» al número de prueba: WhatsApp solo permite escribir libremente dentro de las 24 horas siguientes al último mensaje de la persona. Con `CANAL=whatsapp` el agente usa WhatsApp para esos teléfonos; lo que no pueda entregar queda en la bandeja.

Límites de WhatsApp que el canal respeta: un mensaje cada 6 segundos por usuario, hasta 3 botones de 20 caracteres, el enlace del audio vence a los 5 minutos y el webhook valida la firma y descarta mensajes repetidos. Fuera de la ventana de 24 horas los envíos fallan con el error 131047: el agente abre la ventana con la plantilla `hello_world` y deja el mensaje en la bandeja.

## Imágenes 360° y Blender

El piso 3 del edificio está modelado en Blender y se recorre con una cámara panorámica en dos días de obra. Cada panorámica se recorta en perspectiva sobre la cara que importa (`vision/recortes.py`, `vision/recortes.csv`) y al modelo se le hace una pregunta de sí, no o no sé por partida. El modelo no conoce lo que declaró el capataz: una función compara ambas cosas, y el texto que lee la persona sale de una plantilla del código.

```bash
python -m vision.medir                 # 66 pares del piso 3, tres corridas cada uno, más el caso B
python -m pruebas.probar_ia            # las cuatro tareas del modelo, con tiempos
python -m pruebas.comparar_modelos mirar --modelos gemini-3.1-pro-preview,gemini-3.8-flash
python -m pruebas.medir_conversacion   # aciertos por intención y «confirma» mal leídos
```

`vision/medir.py` y `evaluar.py` son los únicos archivos que leen la verdad del terreno y los problemas sembrados; el agente nunca los lee, y una prueba lo comprueba. Sin las panorámicas o sin clave, estos scripts lo dicen y terminan: no inventan resultados. Los resultados que muestra la demo con `VISION=prueba` son fijos, de imágenes ficticias, y se rotulan así en la vista.

## Arquitectura

| Pieza | Archivo |
|---|---|
| Base de datos de la obra (SQLite, transacciones) y reloj simulado | `agente/db.py`, `schema.sql`, `seed.sql` |
| Seis chequeos, restricciones, reservas y revisión de la tarde anterior | `agente/motor.py` |
| Estados de las tareas y quién puede cambiarlos | `agente/estados.py` |
| Seguimiento, escalamiento, réplica y reloj | `agente/seguimiento.py` |
| Herramientas del agente (avisar, preguntar, escalar, registrar) | `agente/herramientas.py` |
| Mensajes: plantillas en español de obra | `agente/avisos.py`, `agente/textos.py` |
| Lista priorizada y estado para la vista | `agente/lista.py` |
| Consultas y órdenes de las personas | `agente/consultas.py` |
| Mando de la demo y batería de escenarios | `agente/demo.py`, `agente/pruebas.py` |
| Canales: bandeja, WhatsApp, Telegram (plan B), túnel y personas simuladas | `canal/` |
| Voz: transcripción y extracción de reportes | `voz/` |
| Imagen: recortes, verificación y medición | `vision/` |
| Una sola puerta al modelo, con límite de tiempo y registro de gasto | `ia/` |
| Vista y mando de la demo | `agente/servidor.py`, `web/cancha.html` |

## Herramientas

- **Lenguaje y servidor:** Python 3.12, FastAPI, Uvicorn, Pydantic, httpx, NumPy y Pillow.
- **Datos:** SQLite en modo WAL y archivos locales.
- **Modelos del agente:** Gemini por API, configurables en `.env`. Cada llamada se registra en `demo/registro_ia.csv` con tiempo y tokens.
- **Mensajería:** WhatsApp Cloud API de Meta, con un túnel de Cloudflare para el webhook.
- **Simulación:** Blender con Cycles.
- **Interfaz:** HTML, CSS y JavaScript nativos.

## Uso de IA y trabajo previo

Herramientas de IA usadas en el desarrollo: Claude Code y Gemini.

El código se escribió durante la Hack y no reutiliza el desarrollo 360 de PAIR.cl. Las texturas y los modelos de terceros que se agreguen se declararán aquí, con su origen y su licencia.
