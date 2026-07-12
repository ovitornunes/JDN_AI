@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Ambiente virtual nao encontrado em .venv
    pause
    exit /b 1
)

echo Pedindo atualizacao imediata ao servidor em http://localhost:8000 ...
echo.

".venv\Scripts\python.exe" -c "import urllib.request as u; r = u.Request('http://localhost:8000/api/atualizar', method='POST', data=b''); resp = u.urlopen(r, timeout=10); print('OK - resposta do servidor:', resp.status, resp.read().decode())"

if errorlevel 1 (
    echo.
    echo [ERRO] Nao foi possivel falar com o servidor.
    echo O servidor esta rodando? Use iniciar_dashboard.bat primeiro.
    pause
    exit /b 1
)

echo.
echo Atualizacao disparada. Acompanhe o progresso na propria pagina do painel
echo ou em http://localhost:8000/api/status
pause
