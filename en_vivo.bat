@echo off
rem Cancha Lista EN VIVO: el agente escribe por WhatsApp a los teléfonos de TELEFONOS_REALES (.env.whatsapp).
rem Uso:  en_vivo.bat              comprueba el token y levanta webhook + túnel + vista
rem       en_vivo.bat verificar    solo comprueba el token y el número con Meta (no envía mensajes)
rem       en_vivo.bat reiniciar    deja la obra en vivo como al principio (martes 12:35) y levanta todo
rem       en_vivo.bat apertura     envía la plantilla hello_world a cada teléfono registrado
rem Solo con este lanzador valen CANAL=whatsapp y TELEFONOS_REALES; iniciar_demo.bat, las pruebas y los ensayos usan la bandeja.
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "CANCHA_EN_VIVO=1"
set "OBRA_DB=%~dp0.local\envivo.db"
if exist "%~dp0..\.env" set "CANCHA_ENV_FILE=%~dp0..\.env"
set "PYTHONIOENCODING=utf-8"
if "%PUERTO_VISTA%"=="" set "PUERTO_VISTA=8770"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo No encuentro el entorno .venv en esta carpeta.
  pause
  exit /b 1
)
if not exist ".env.whatsapp" (
  echo Falta .env.whatsapp con las claves de la app de Meta.
  pause
  exit /b 1
)
if not exist "%~dp0.local" mkdir "%~dp0.local"

echo Comprobando el token y el número de WhatsApp con Meta (no envía mensajes)...
"%PY%" -m canal.whatsapp verificar
if errorlevel 1 (
  echo.
  echo El token no sirve. Pide a quien administra la app de Meta un token nuevo y pégalo en .env.whatsapp.
  pause
  exit /b 1
)
if /i "%~1"=="verificar" exit /b 0

if /i "%~1"=="apertura" (
  "%PY%" -m canal.whatsapp apertura
  pause
  exit /b 0
)

if /i "%~1"=="reiniciar" goto reiniciar
if exist "%OBRA_DB%" goto levantar
:reiniciar
echo Dejando la obra en vivo en su estado inicial: martes 15 de diciembre, 12:35...
"%PY%" -m agente.demo reiniciar demo >nul
if errorlevel 1 (
  echo No pude reiniciar la obra en vivo.
  pause
  exit /b 1
)

:levantar
echo Levantando el webhook de WhatsApp (puerto 8766)...
start "Cancha Lista EN VIVO - webhook WhatsApp" cmd /k ""%PY%" -m canal.whatsapp"
set /a intentos=0
:esperar_webhook
set /a intentos+=1
curl -s -o nul "http://127.0.0.1:8766/webhook/whatsapp" && goto tunel
if %intentos% geq 20 goto tunel
timeout /t 1 /nobreak >nul
goto esperar_webhook

:tunel
echo Abriendo el túnel: en su ventana aparece la URL que va en Meta.
start "Cancha Lista EN VIVO - tunel (URL para Meta)" cmd /k ""%PY%" -m canal.tunel"

echo Levantando la vista en http://127.0.0.1:%PUERTO_VISTA% ...
start "Cancha Lista EN VIVO - vista" cmd /k ""%PY%" -m agente.servidor"
set /a intentos=0
:esperar_vista
set /a intentos+=1
curl -s -o nul "http://127.0.0.1:%PUERTO_VISTA%/" && goto abrir
if %intentos% geq 20 goto abrir
timeout /t 1 /nobreak >nul
goto esperar_vista

:abrir
start "" "http://127.0.0.1:%PUERTO_VISTA%/"
start "" "http://127.0.0.1:%PUERTO_VISTA%/web/celulares.html?wifi=1"
echo.
echo Pantalla del escenario (proyector): http://127.0.0.1:%PUERTO_VISTA%/web/celulares.html?wifi=1
echo P = vincular ventana de scrcpy. O = operador. Preparar historia reinicia la obra de prueba.
echo Listo. Pasos que faltan (una vez por URL nueva del túnel):
echo   1. En Meta, app de prueba, WhatsApp, Configuración: pegar la URL del túnel y el WHATSAPP_VERIFY_TOKEN; Verificar y guardar; campo messages suscrito.
echo   2. Desde cada teléfono autorizado, escribir «hola» al número de prueba (abre la ventana de 24 horas).
echo   3. El capataz manda su nota de voz; la respuesta llega a su WhatsApp y se ve en la vista.
echo Para apagar: cerrar las tres ventanas «Cancha Lista EN VIVO».
endlocal
