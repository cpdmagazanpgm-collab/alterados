@echo off
setlocal
chcp 65001 >nul
title Alterados PDF - Grupo Lider e Supermercado
pushd "%~dp0"
if errorlevel 1 goto falha_pasta
if not exist "src\separar_departamentos.py" goto arquivos_faltando
if not exist "src\instalar_dependencias.ps1" goto arquivos_faltando
if not exist ".venv\Scripts\pythonw.exe" goto preparar
".venv\Scripts\python.exe" -I "src\verificar_ambiente.py" --rapido >nul 2>&1
if errorlevel 1 goto preparar
goto executar

:preparar
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "src\instalar_dependencias.ps1"
if errorlevel 1 goto falha_instalacao

:executar
if not "%~1"=="" goto terminal
rem Sem argumentos: abre a janela e fecha este console.
start "" ".venv\Scripts\pythonw.exe" "src\separar_departamentos.py"
popd
exit /b 0

:terminal
".venv\Scripts\python.exe" "src\separar_departamentos.py" %*
set "TASK_APP_EXIT=%ERRORLEVEL%"
popd
exit /b %TASK_APP_EXIT%

:arquivos_faltando
echo Extraia TODOS os arquivos do ZIP para a mesma pasta antes de iniciar.
popd
pause
exit /b 1

:falha_instalacao
echo A preparacao nao foi concluida. Veja a mensagem acima e logs\instalacao.log.
popd
pause
exit /b 1

:falha_pasta
echo Nao foi possivel acessar a pasta do aplicativo.
pause
exit /b 1
