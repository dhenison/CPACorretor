@echo off
setlocal
cd /d "%~dp0"
title Leitor Local de Gabaritos - CPA

if not exist "%~dp0.venv\Scripts\python.exe" goto auto_install
"%~dp0.venv\Scripts\python.exe" -c "import fastapi, uvicorn, cv2, pypdfium2, httpx, openpyxl, PIL, multipart" >nul 2>&1
if not errorlevel 1 goto run

:auto_install
echo Primeira execucao neste computador: instalando...
call "%~dp0Instalar Leitor CPA.bat" --no-pause
if errorlevel 1 (
    pause
    exit /b 1
)

:run
"%~dp0.venv\Scripts\python.exe" "%~dp0leitor.py"
if errorlevel 1 pause
