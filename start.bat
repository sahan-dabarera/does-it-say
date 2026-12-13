@echo off
cd /d "%~dp0"
.venv\Scripts\python -m refcheck serve --open
pause
