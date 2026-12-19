# Testigo de Obra

**PAIR Team** | Hack 2026 CChC | Agentes para la obra

El capataz reporta el avance por voz. El agente compara lo declarado con el plan y las imágenes del recorrido 360° y avisa al supervisor cuando encuentra diferencias. El visor permite revisar la evidencia.

## Probar en local

Con Python 3.12 y `venv`, ejecuta desde la raíz del repositorio.

```bash
bash whatsapp.sh simular
```

La primera ejecución instala las dependencias y genera las muestras en `.local/`. La simulación no necesita claves ni envía mensajes. En el dormitorio 302 se reporta el tabique terminado, pero la captura 0005 muestra solo la estructura.

Para revisar el recorrido, ejecuta `bash iniciar.sh` y abre [el visor](http://127.0.0.1:8765).

## Conectar WhatsApp

Copia `.env.example` a `.env` y completa `GEMINI_API_KEY` para procesar voz e imágenes. Para analizar también las muestras con Gemini, usa `ANALIZAR_MUESTRAS=1`.

1. Ejecuta `bash whatsapp.sh configurar` con los datos de Meta y los teléfonos del capataz y del supervisor. Comprueba el acceso con `bash whatsapp.sh verificar`.
2. Deja `bash whatsapp.sh iniciar` y `bash whatsapp.sh tunel` en terminales separadas.
3. En Meta, configura el webhook con la URL del túnel y el token de `bash whatsapp.sh webhook`. Suscribe el campo `messages`.
4. Desde ambos teléfonos, envía «Hola» al número de prueba. El capataz ya puede enviar su audio.

## Recorridos y pruebas

Para usar Blender, cambia `WHATSAPP_MUESTRAS=0` en `.env.whatsapp` y reinicia el agente. El inspector exporta cada visita en una carpeta de `.local/whatsapp-obra/entrada/` con [el exportador de Blender](herramientas/exportar_blender.py). El agente importa las imágenes cuando aparece `visita.json`.

Ejecuta las pruebas con `.venv/bin/python -m pytest -q`.
