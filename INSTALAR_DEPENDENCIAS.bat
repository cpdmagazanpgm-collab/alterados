@echo off
setlocal
chcp 65001 >nul
title Instalar dependencias - Alterados PDF
pushd "%~dp0"
if errorlevel 1 goto falha_pasta
if not exist "instalar_dependencias.ps1" goto arquivos_faltando
if not exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" goto sem_powershell
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_dependencias.ps1"
set "TASK_INSTALL_EXIT=%ERRORLEVEL%"
popd
if /i "%~1"=="--sem-pausa" exit /b %TASK_INSTALL_EXIT%
pause
exit /b %TASK_INSTALL_EXIT%

:arquivos_faltando
echo Extraia TODOS os arquivos do ZIP para a mesma pasta.
popd
if /i "%~1"=="--sem-pausa" exit /b 1
pause
exit /b 1

:sem_powershell
echo O Windows PowerShell nao foi encontrado.
echo Este instalador foi preparado para Windows 10 ou 11 de 64 bits.
popd
if /i "%~1"=="--sem-pausa" exit /b 1
pause
exit /b 1

:falha_pasta
echo Nao foi possivel acessar a pasta do aplicativo.
if /i "%~1"=="--sem-pausa" exit /b 1
pause
exit /b 1
