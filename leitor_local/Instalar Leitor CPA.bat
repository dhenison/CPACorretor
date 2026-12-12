@echo off
setlocal
cd /d "%~dp0"
title Instalar Leitor Local CPA

echo ============================================================
echo   Instalar Leitor Local de Gabaritos - CPA
echo ============================================================
echo.

if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if errorlevel 1 (
        echo Ambiente anterior incompativel com este computador. Recriando...
        rmdir /s /q "%~dp0.venv"
    )
)

set "PYTHON_EXE="
call :find_python
if defined PYTHON_EXE goto have_python

echo Python 3.10+ nao encontrado neste computador.
where winget >nul 2>&1
if errorlevel 1 goto no_python
echo Tentando instalar o Python 3.12 automaticamente (winget)...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
call :find_python
if defined PYTHON_EXE goto have_python

:no_python
echo.
echo [ERRO] Nao foi possivel localizar ou instalar o Python 3.10+.
echo Instale o Python 3.12 em https://www.python.org/downloads/
echo marcando "Add python.exe to PATH", e rode este instalador de novo.
if /i not "%~1"=="--no-pause" pause
exit /b 1

:have_python
echo Python encontrado: %PYTHON_EXE%
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Criando ambiente local .venv ...
    "%PYTHON_EXE%" -m venv "%~dp0.venv"
    if errorlevel 1 goto install_error
)
echo Instalando as bibliotecas do leitor (precisa de internet so agora)...
"%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip
"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements-leitor.txt"
if errorlevel 1 goto install_error
"%~dp0.venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, r'%~dp0.'); import leitor_app.omr_local" 
if errorlevel 1 goto install_error
echo.
echo Instalacao concluida. Use "Leitor CPA.bat" para abrir o leitor.
if /i not "%~1"=="--no-pause" pause
exit /b 0

:install_error
echo.
echo [ERRO] A instalacao falhou. Confira a internet e rode de novo.
if /i not "%~1"=="--no-pause" pause
exit /b 1

:find_python
for %%P in (py python) do (
    if not defined PYTHON_EXE (
        %%P -c "import sys; exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if not errorlevel 1 (
            for /f "delims=" %%E in ('%%P -c "import sys; print(sys.executable)"') do set "PYTHON_EXE=%%E"
        )
    )
)
exit /b 0
