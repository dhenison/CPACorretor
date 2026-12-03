@echo off
title CPA Gabarito
cd /d "%~dp0web_backend"
python run.py
echo.
echo O servidor parou. Feche esta janela ou pressione uma tecla.
pause > nul
