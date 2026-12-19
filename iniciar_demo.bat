@echo off
rem Cancha Lista: reinicia la obra simulada, levanta el servidor y abre el simulador y la vista.
rem Uso: doble clic, o «iniciar_demo.bat sin_modelo» para correr solo con reglas (sin internet).
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem La clave del modelo vive en el .env de la carpeta de arriba; no se copia aquí ni se muestra.
if exist "%~dp0..\.env" set "CANCHA_ENV_FILE=%~dp0..\.env"
if /i "%~1"=="sin_modelo" set "IA_APAGADA=1"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo No encuentro el entorno .venv en esta carpeta.
  echo Crealo con:  python -m venv .venv  y luego  .venv\Scripts\python -m pip install -r requirements.txt
  pause
  exit /b 1
)
if "%PUERTO_VISTA%"=="" set "PUERTO_VISTA=8770"
set "PYTHONIOENCODING=utf-8"

echo Reiniciando la obra simulada: martes 15 de diciembre, 12:35...
"%PY%" -m agente.demo reiniciar demo >nul
if errorlevel 1 (
  echo No pude reiniciar la demo.
  pause
  exit /b 1
)

echo Levantando el servidor en http://127.0.0.1:%PUERTO_VISTA% ...
start "Cancha Lista - servidor" "%PY%" -m agente.servidor

rem Espera a que el servidor conteste (hasta 20 segundos).
set /a intentos=0
:esperar
set /a intentos+=1
curl -s -o nul "http://127.0.0.1:%PUERTO_VISTA%/" && goto abrir
if %intentos% geq 20 goto abrir
timeout /t 1 /nobreak >nul
goto esperar

:abrir
start "" "http://127.0.0.1:%PUERTO_VISTA%/simulador?dividida=1"
start "" "http://127.0.0.1:%PUERTO_VISTA%/"
if "%IA_APAGADA%"=="1" (
  echo Modelo: apagado ^(reglas^).
) else (
  echo Modelo: primero las reglas; el modelo solo si las reglas no entienden, con tope de tiempo.
)
echo Listo. Para apagar, cierra la ventana «Cancha Lista - servidor».
endlocal
