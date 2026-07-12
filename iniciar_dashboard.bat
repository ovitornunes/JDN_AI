@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERRO] Ambiente virtual nao encontrado em .venv
    echo Crie com: python -m venv .venv
    echo Depois instale as dependencias: .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo ============================================
echo   JDN AI Manager - Dashboard Executivo
echo ============================================
echo.
echo Iniciando o servidor local...
echo Painel disponivel em: http://localhost:8000
echo.
echo Atualiza sozinho a cada 30 minutos, mais o botao
echo ATUALIZAR AGORA dentro do painel.
echo.
echo Somente leitura - nenhuma campanha da Meta e alterada.
echo Deixe esta janela aberta enquanto usa o painel.
echo Feche esta janela ou rode parar_dashboard.bat para encerrar.
echo.

".venv\Scripts\python.exe" main.py dashboard --server

pause
