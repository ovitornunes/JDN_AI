@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist "reports\server.pid" (
    echo Nenhum servidor em execucao encontrado - reports\server.pid nao existe.
    pause
    exit /b 0
)

set /p SERVER_PID=<reports\server.pid
echo Parando servidor local - PID !SERVER_PID! ...
taskkill /F /PID !SERVER_PID! >nul 2>&1
if errorlevel 1 (
    echo Nao foi possivel encerrar o processo !SERVER_PID! - talvez ja tenha sido fechado.
) else (
    echo Servidor encerrado com sucesso.
)
del /q "reports\server.pid" >nul 2>&1

pause
