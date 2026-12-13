@echo off
setlocal
chcp 65001 >nul
title Alterados PDF - Magazan e Supermercado
pushd "%~dp0"
if errorlevel 1 goto falha_pasta
if not exist "src\separar_departamentos.py" goto arquivos_faltando
if not exist "src\verificar_ambiente.py" goto arquivos_faltando
if not exist ".venv\Scripts\python.exe" goto preparar
".venv\Scripts\python.exe" -I "src\verificar_ambiente.py" --rapido >nul 2>&1
if errorlevel 1 goto preparar
goto executar

:preparar
if not exist "INSTALAR_DEPENDENCIAS.bat" goto arquivos_faltando
call "INSTALAR_DEPENDENCIAS.bat" --sem-pausa
if errorlevel 1 goto falha_instalacao

:executar
".venv\Scripts\python.exe" "src\separar_departamentos.py" %*
set "TASK_APP_EXIT=%ERRORLEVEL%"
if not "%TASK_APP_EXIT%"=="0" goto falha_execucao
popd
exit /b 0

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

:falha_execucao
echo O aplicativo terminou com erro. Confira a mensagem acima.
popd
pause
exit /b %TASK_APP_EXIT%

:falha_pasta
echo Nao foi possivel acessar a pasta do aplicativo.
pause
exit /b 1
