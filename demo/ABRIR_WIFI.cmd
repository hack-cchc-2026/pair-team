@echo off
setlocal EnableDelayedExpansion
pushd "%~dp0"
if not exist scrcpy.exe goto falta
if not exist adb.exe goto falta
echo Cancha Lista - Android por Wi-Fi
echo Usa la misma red de confianza y activa Depuracion inalambrica en Android.
choice /C SN /M "El telefono ya esta vinculado a este PC?"
if errorlevel 2 (
  echo Pulsa Vincular con codigo en Android. ADB te pedira las seis cifras en esta ventana.
  set "puerto="
  set /p "puerto=IP:puerto del cuadro de vinculacion > "
  call :validar || goto error
  adb.exe pair "!puerto!" || goto error
)
echo Ahora toma la IP y el puerto de la pantalla principal de Depuracion inalambrica.
echo Es un puerto distinto al de vinculacion.
set "puerto="
set /p "puerto=IP:puerto de conexion > "
call :validar || goto error
adb.exe connect "!puerto!" || goto error
adb.exe -s "!puerto!" get-state | findstr /X "device" >nul || goto error
choice /C CBJ /M "[C]apataz, [B]odega o [J]efe?"
if errorlevel 3 (
  set "rol=Jefe"
) else if errorlevel 2 (
  set "rol=Bodega"
) else (
  set "rol=Capataz"
)
echo En la vista pulsa P y comparte solo Cancha Lista - !rol!.
scrcpy.exe --serial="!puerto!" --window-title="Cancha Lista - !rol!" --no-audio --no-control --max-size=1280 --max-fps=30 --video-bit-rate=3M
echo Al terminar desactiva la depuracion inalambrica en Android.
goto salir
:validar
if not defined puerto exit /b 1
for /f "delims=0123456789.:" %%v in ("!puerto!") do exit /b 1
exit /b 0
:falta
echo Coloca este archivo junto a adb.exe y scrcpy.exe.
goto salir
:error
echo Comprueba los puertos y la red. Vuelve a abrir el archivo para reintentar.
:salir
popd
pause
